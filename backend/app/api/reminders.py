from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import AuthContext, enforce_rate_limit, get_ctx
from ..errors import APIError, not_found, validation_error
from ..models import ReminderJob, UserSettings
from ..schemas import ReminderTestRequest
from ..serializers import audit, iso, page_result, parse_uuid, serialize_reminder_job
from ..services import channels

router = APIRouter(prefix="/reminders", tags=["reminders"])


@router.get("")
def list_reminders(
    request: Request,
    status: str | None = None,
    channel: str | None = None,
    source_type: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    ctx: AuthContext = get_ctx(request)
    if status and status not in ("pending", "sending", "sent", "failed", "cancelled"):
        raise validation_error("状态取值不合法")
    if channel and channel not in ("in_app", "email", "feishu", "webhook"):
        raise validation_error("渠道取值不合法")
    if source_type and source_type not in ("subscription", "asset", "document", "insurance", "todo"):
        raise validation_error("来源类型不合法")
    stmt = select(ReminderJob).where(ReminderJob.user_id == ctx.user.id)
    count_stmt = select(func.count(ReminderJob.id)).where(ReminderJob.user_id == ctx.user.id)
    conds = []
    if status:
        conds.append(ReminderJob.status == status)
    if channel:
        conds.append(ReminderJob.channel == channel)
    if source_type:
        conds.append(ReminderJob.source_type == source_type)
    for c in conds:
        stmt = stmt.where(c)
        count_stmt = count_stmt.where(c)
    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(
        stmt.order_by(ReminderJob.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return page_result([serialize_reminder_job(j) for j in rows], total, page, page_size)


@router.post("/test")
def test_reminder(payload: ReminderTestRequest, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    settings = get_settings()
    enforce_rate_limit(
        db,
        action="reminder_test",
        user_id=ctx.user.id,
        limit=5,
        window_seconds=60,
        message="测试发送过于频繁，请稍后再试",
    )
    channel = payload.channel
    us = db.get(UserSettings, ctx.user.id)
    notification_email = us.notification_email if us else None
    if not settings.channel_configured(channel):
        raise APIError(409, "CHANNEL_NOT_CONFIGURED", "该提醒渠道尚未配置环境变量")
    if channel == "email" and not notification_email:
        raise APIError(409, "NOTIFICATION_EMAIL_MISSING", "尚未配置通知邮箱")
    tested_at = datetime.now(timezone.utc)
    try:
        ok, provider_code = channels.send_test_message(settings, channel, notification_email)
    except channels.DeliveryError as exc:
        audit(
            db,
            "reminder_test",
            user_id=ctx.user.id,
            session_id=ctx.session.id,
            request=request,
            metadata={"channel": channel, "ok": False, "provider_code": exc.provider_code or ""},
        )
        db.commit()
        raise APIError(502, "REMINDER_DELIVERY_FAILED", f"{channel} 测试消息发送失败")
    audit(
        db,
        "reminder_test",
        user_id=ctx.user.id,
        session_id=ctx.session.id,
        request=request,
        metadata={"channel": channel, "ok": bool(ok), "provider_code": provider_code or ""},
    )
    db.commit()
    return {
        "channel": channel,
        "ok": True,
        "tested_at": iso(tested_at),
        "provider_code": provider_code,
    }


@router.post("/{job_id}/retry")
def retry_reminder(job_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    enforce_rate_limit(
        db,
        action="reminder_retry",
        user_id=ctx.user.id,
        limit=10,
        window_seconds=60,
        message="重试过于频繁，请稍后再试",
    )
    uid = parse_uuid(job_id)
    job = db.get(ReminderJob, uid) if uid else None
    if job is None or job.user_id != ctx.user.id:
        raise not_found("提醒作业不存在")
    if job.status != "failed":
        raise APIError(409, "REMINDER_NOT_RETRYABLE", "仅失败状态的提醒作业可重试")
    job.status = "pending"
    job.attempts = 0
    job.next_attempt_at = datetime.now(timezone.utc)
    job.last_error = None
    audit(
        db,
        "reminder_retry",
        user_id=ctx.user.id,
        session_id=ctx.session.id,
        entity_type="reminder_job",
        entity_id=job.id,
        request=request,
        metadata={"channel": job.channel},
    )
    db.commit()
    return serialize_reminder_job(job)
