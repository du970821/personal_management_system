from __future__ import annotations

import logging
import threading
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_engine, get_session_factory
from ..serializers import entity_link
from ..models import (
    Asset,
    Document,
    InsurancePolicy,
    Notification,
    ReminderJob,
    Subscription,
    Todo,
    UserSettings,
)
from . import channels

logger = logging.getLogger("pms.reminders")
ADVISORY_LOCK_KEY = 0x504D5301


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _local_time(settings: Settings) -> time:
    raw = (settings.reminder_local_time or "09:00").strip()
    try:
        hh, mm = raw.split(":")
        return time(int(hh), int(mm))
    except Exception:
        return time(9, 0)


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("Asia/Shanghai")


def local_nine_utc(day: date, tz_name: str, local_time: time) -> datetime:
    tz = _zone(tz_name)
    local_dt = datetime.combine(day, local_time, tzinfo=tz)
    return local_dt.astimezone(timezone.utc)


def _absolute_link(public_url: str, link: str | None) -> str | None:
    if not link:
        return None
    if link.startswith("http://") or link.startswith("https://"):
        return link
    return f"{public_url.rstrip('/')}/{link.lstrip('/')}"


def _format_date_source(
    source_type: str,
    name: str,
    due: date,
    extra: str,
    public_url: str,
    entity_id: str,
) -> tuple[str, str, str]:
    if source_type == "subscription":
        title = f"订阅续费提醒：{name}"
        body = f"{name} 将于 {due.isoformat()} 续费（{extra}）。"
    elif source_type == "asset":
        title = f"保修即将到期：{name}"
        body = f"{name} 的保修将于 {due.isoformat()} 到期。"
    elif source_type == "document":
        title = f"证件即将到期：{name}"
        body = f"{name} 将于 {due.isoformat()} 到期。"
    elif source_type == "insurance":
        title = f"保险即将到期：{name}"
        body = f"{name} 将于 {due.isoformat()} 到期。"
    else:
        title = f"待办提醒：{name}"
        body = f"{name} 的提醒时间已到。"
    path = entity_link(source_type, entity_id)
    full_link = _absolute_link(public_url, path) or path
    return title, f"{body}查看：{full_link}", path


def build_date_candidates(
    *,
    settings: Settings,
    tz_name: str,
    source_type: str,
    source_id: str,
    name: str,
    due: date,
    remind_days: list[int],
    extra: str,
    now: datetime,
) -> tuple[dict[str, str], date, int] | None:
    local_time = _local_time(settings)
    candidates: list[tuple[datetime, int]] = []
    for lead in remind_days:
        if lead < 0 or lead > 365:
            continue
        day = due - timedelta(days=lead)
        scheduled = local_nine_utc(day, tz_name, local_time)
        if scheduled <= now:
            candidates.append((scheduled, lead))
    if not candidates:
        return None
    candidates.sort(key=lambda x: (x[0], x[1]))
    best_scheduled, best_lead = candidates[-1]
    title, body, link = _format_date_source(
        source_type, name, due, extra, settings.effective_public_url, source_id
    )
    return (
        {
            "title": title,
            "body": body,
            "link": link,
            "due_key": due.isoformat(),
            "lead_days": best_lead,
            "scheduled_at": best_scheduled,
        },
        due,
        best_lead,
    )


def enabled_channels(db: Session, user_settings: UserSettings, settings: Settings) -> list[str]:
    chans = ["in_app"]
    if user_settings.email_enabled and channels.smtp_configured(settings):
        chans.append("email")
    if user_settings.feishu_enabled and channels.feishu_configured(settings):
        chans.append("feishu")
    if user_settings.webhook_enabled and channels.webhook_configured(settings):
        chans.append("webhook")
    return chans


def generate_jobs(db: Session, settings: Settings, now: datetime | None = None) -> int:
    now = now or utcnow()
    created = 0
    settings_rows = db.scalars(select(UserSettings)).all()
    for us in settings_rows:
        tz_name = us.timezone or "Asia/Shanghai"
        default_days = list(us.default_remind_days or [7, 1, 0])
        chans = enabled_channels(db, us, settings)
        jobs: list[dict] = []

        def add_job(
            source_type: str,
            source_id,
            candidate: dict,
            channel: str,
            dedupe: str,
        ) -> None:
            jobs.append(
                {
                    "user_id": us.user_id,
                    "source_type": source_type,
                    "source_id": source_id,
                    "title": candidate["title"],
                    "body": candidate["body"],
                    "link": candidate["link"],
                    "channel": channel,
                    "dedupe_key": dedupe,
                    "scheduled_at": candidate["scheduled_at"],
                    "status": "pending",
                    "attempts": 0,
                    "max_attempts": settings.reminder_max_attempts,
                    "next_attempt_at": now,
                }
            )

        subs = db.scalars(
            select(Subscription).where(
                Subscription.user_id == us.user_id, Subscription.status == "active"
            )
        ).all()
        for sub in subs:
            if not sub.reminders_enabled or sub.next_renewal_date is None:
                continue
            days = list(sub.remind_days) if sub.remind_days is not None else default_days
            extra = f"{sub.amount} {sub.currency}/{sub.billing_cycle}"
            built = build_date_candidates(
                settings=settings,
                tz_name=tz_name,
                source_type="subscription",
                source_id=str(sub.id),
                name=sub.service_name,
                due=sub.next_renewal_date,
                remind_days=days,
                extra=extra,
                now=now,
            )
            if not built:
                continue
            cand, due, lead = built
            for ch in chans:
                add_job(
                    "subscription",
                    sub.id,
                    cand,
                    ch,
                    f"subscription:{sub.id}:{due.isoformat()}:{lead}:{ch}",
                )

        assets = db.scalars(
            select(Asset).where(
                Asset.user_id == us.user_id, Asset.reminders_enabled.is_(True)
            )
        ).all()
        for a in assets:
            if a.warranty_expires_on is None:
                continue
            days = list(a.remind_days) if a.remind_days is not None else default_days
            built = build_date_candidates(
                settings=settings,
                tz_name=tz_name,
                source_type="asset",
                source_id=str(a.id),
                name=a.name,
                due=a.warranty_expires_on,
                remind_days=days,
                extra="",
                now=now,
            )
            if not built:
                continue
            cand, due, lead = built
            for ch in chans:
                add_job("asset", a.id, cand, ch, f"asset:{a.id}:{due.isoformat()}:{lead}:{ch}")

        docs = db.scalars(
            select(Document).where(
                Document.user_id == us.user_id, Document.reminders_enabled.is_(True)
            )
        ).all()
        for d in docs:
            if d.expires_on is None:
                continue
            days = list(d.remind_days) if d.remind_days is not None else default_days
            built = build_date_candidates(
                settings=settings,
                tz_name=tz_name,
                source_type="document",
                source_id=str(d.id),
                name=d.name,
                due=d.expires_on,
                remind_days=days,
                extra="",
                now=now,
            )
            if not built:
                continue
            cand, due, lead = built
            for ch in chans:
                add_job("document", d.id, cand, ch, f"document:{d.id}:{due.isoformat()}:{lead}:{ch}")

        policies = db.scalars(
            select(InsurancePolicy).where(
                InsurancePolicy.user_id == us.user_id,
                InsurancePolicy.reminders_enabled.is_(True),
            )
        ).all()
        for p in policies:
            if p.expires_on is None:
                continue
            days = list(p.remind_days) if p.remind_days is not None else default_days
            built = build_date_candidates(
                settings=settings,
                tz_name=tz_name,
                source_type="insurance",
                source_id=str(p.id),
                name=p.name,
                due=p.expires_on,
                remind_days=days,
                extra="",
                now=now,
            )
            if not built:
                continue
            cand, due, lead = built
            for ch in chans:
                add_job(
                    "insurance", p.id, cand, ch, f"insurance:{p.id}:{due.isoformat()}:{lead}:{ch}"
                )

        todos = db.scalars(
            select(Todo).where(Todo.user_id == us.user_id, Todo.status == "open")
        ).all()
        for t in todos:
            if t.remind_at is None:
                continue
            remind_at = ensure_aware(t.remind_at)
            if remind_at > now:
                continue
            title = f"待办提醒：{t.title}"
            link = entity_link("todo", t.id)
            full_link = _absolute_link(settings.effective_public_url, link) or link
            body = f"{t.title} 的提醒时间已到。查看：{full_link}"
            key_time = remind_at.astimezone(timezone.utc).isoformat()
            for ch in chans:
                jobs.append(
                    {
                        "user_id": us.user_id,
                        "source_type": "todo",
                        "source_id": t.id,
                        "title": title,
                        "body": body,
                        "link": link,
                        "channel": ch,
                        "dedupe_key": f"todo:{t.id}:{key_time}:0:{ch}",
                        "scheduled_at": remind_at,
                        "status": "pending",
                        "attempts": 0,
                        "max_attempts": settings.reminder_max_attempts,
                        "next_attempt_at": now,
                    }
                )

        if jobs:
            insert_stmt = pg_insert(ReminderJob).values(jobs)
            stmt = (
                insert_stmt.on_conflict_do_update(
                    index_elements=["user_id", "dedupe_key"],
                    set_={
                        "title": insert_stmt.excluded.title,
                        "body": insert_stmt.excluded.body,
                        "link": insert_stmt.excluded.link,
                        "scheduled_at": insert_stmt.excluded.scheduled_at,
                        "status": "pending",
                        "attempts": 0,
                        "max_attempts": insert_stmt.excluded.max_attempts,
                        "next_attempt_at": now,
                        "last_error": None,
                        "updated_at": now,
                    },
                    where=(ReminderJob.status == "cancelled"),
                )
                .returning(ReminderJob.id)
            )
            result = db.execute(stmt)
            created += len(result.all())
            db.commit()
    return created


def recover_stale_jobs(db: Session, settings: Settings, now: datetime | None = None) -> int:
    now = now or utcnow()
    cutoff = now - timedelta(seconds=settings.reminder_stale_sending_seconds)
    stale = db.scalars(
        select(ReminderJob).where(ReminderJob.status == "sending", ReminderJob.updated_at < cutoff)
    ).all()
    count = 0
    for job in stale:
        if job.attempts < job.max_attempts:
            job.status = "pending"
            job.next_attempt_at = now
            job.last_error = "delivery attempt timed out"
        else:
            job.status = "failed"
            job.last_error = "delivery attempt timed out"
        count += 1
    if count:
        db.commit()
    return count


def claim_jobs(db: Session, settings: Settings, now: datetime) -> list[ReminderJob]:
    jobs = db.scalars(
        select(ReminderJob)
        .where(
            ReminderJob.status == "pending",
            ReminderJob.next_attempt_at <= now,
        )
        .order_by(ReminderJob.next_attempt_at.asc())
        .limit(settings.reminder_batch_size)
        .with_for_update(skip_locked=True)
    ).all()
    for job in jobs:
        job.status = "sending"
        job.updated_at = now
    if jobs:
        db.commit()
    return list(jobs)


def deliver_one(db: Session, jobs_settings: Settings, job: ReminderJob) -> None:
    now = utcnow()
    try:
        if job.channel == "in_app":
            stmt = (
                pg_insert(Notification)
                .values(
                    user_id=job.user_id,
                    reminder_job_id=job.id,
                    type="reminder",
                    title=job.title,
                    body=job.body,
                    link=job.link,
                    created_at=now,
                )
                .on_conflict_do_nothing(index_elements=["reminder_job_id"])
            )
            db.execute(stmt)
            job.status = "sent"
            job.sent_at = now
            job.last_attempt_at = now
            job.last_error = None
            db.commit()
            return
        us = db.get(UserSettings, job.user_id)
        external_link = _absolute_link(jobs_settings.effective_public_url, job.link)
        if job.channel == "email":
            to_addr = us.notification_email if us else None
            channels.send_email(jobs_settings, to_addr or "", job.title, job.body, external_link)
        elif job.channel == "feishu":
            channels.send_feishu(jobs_settings, job.title, job.body, external_link)
        elif job.channel == "webhook":
            raw = channels.webhook_payload(
                event="pms.reminder",
                title=job.title,
                body=job.body,
                link=external_link,
                scheduled_at=ensure_aware(job.scheduled_at).isoformat().replace("+00:00", "Z"),
                source_type=job.source_type,
                source_id=str(job.source_id) if job.source_id else None,
            )
            channels.send_webhook(jobs_settings, raw)
        else:
            raise channels.DeliveryError("unsupported channel", "unsupported_channel")
        job.status = "sent"
        job.sent_at = now
        job.last_attempt_at = now
        job.last_error = None
        db.commit()
    except channels.DeliveryError as exc:
        fail_job(db, jobs_settings, job, now, exc.message)
    except Exception as exc:  # pragma: no cover - defensive
        fail_job(db, jobs_settings, job, now, channels.sanitize_error(type(exc).__name__, jobs_settings))
    finally:
        db.close()


def fail_job(db: Session, settings: Settings, job: ReminderJob, now: datetime, error: str) -> None:
    # Reload to avoid stale state.
    fresh = db.get(ReminderJob, job.id)
    if fresh is None:
        return
    fresh.attempts = (fresh.attempts or 0) + 1
    fresh.last_attempt_at = now
    fresh.last_error = channels.sanitize_error(error, settings)
    if fresh.attempts >= fresh.max_attempts:
        fresh.status = "failed"
    else:
        fresh.status = "pending"
        backoff = settings.backoff_seconds
        delay = backoff[min(fresh.attempts - 1, len(backoff) - 1)]
        fresh.next_attempt_at = now + timedelta(seconds=delay)
    db.commit()


def deliver_pending(session_factory, settings: Settings, now: datetime | None = None) -> int:
    now = now or utcnow()
    with session_factory() as db:
        recover_stale_jobs(db, settings, now)
        jobs = claim_jobs(db, settings, now)
    delivered = 0
    for job in jobs:
        with session_factory() as db:
            fresh = db.get(ReminderJob, job.id)
            if fresh is None or fresh.status != "sending":
                continue
            deliver_one(db, settings, fresh)
            delivered += 1
    return delivered


def run_once(settings: Settings | None = None, *, force_no_lock: bool = False) -> tuple[int, int]:
    settings = settings or get_settings()
    engine = get_engine()
    session_factory = get_session_factory()
    lock_conn = None
    got_lock = False
    if not force_no_lock:
        lock_conn = engine.connect()
        got_lock = bool(
            lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": ADVISORY_LOCK_KEY}).scalar()
        )
        lock_conn.commit()
        if not got_lock:
            lock_conn.close()
            return 0, 0
    try:
        with session_factory() as db:
            created = generate_jobs(db, settings)
        delivered = deliver_pending(session_factory, settings)
        return created, delivered
    finally:
        if lock_conn is not None:
            if got_lock:
                try:
                    lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": ADVISORY_LOCK_KEY})
                    lock_conn.commit()
                except Exception:
                    pass
            lock_conn.close()


class Scheduler:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="pms-reminder-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        settings = get_settings()
        while not self._stop.is_set():
            try:
                created, delivered = run_once(settings)
                if created or delivered:
                    logger.info("reminder scan completed", extra={"created": created, "delivered": delivered})
            except Exception as exc:
                logger.error("reminder scan failed: %s", type(exc).__name__)
            interval = max(1, settings.reminder_scan_interval_seconds)
            if self._stop.wait(interval):
                break


scheduler = Scheduler()
