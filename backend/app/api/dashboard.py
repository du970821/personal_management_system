from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import AuthContext, ensure_aware, get_ctx
from ..errors import validation_error
from ..models import (
    Asset,
    Brand,
    Document,
    Favorite,
    InsurancePolicy,
    Notification,
    Purchase,
    Subscription,
    Todo,
    UserSettings,
    VaultItem,
    WishlistItem,
)
from ..serializers import entity_link, iso

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
def dashboard(
    request: Request,
    days: int = Query(default=30, ge=1, le=180),
    db: Session = Depends(get_db),
):
    ctx: AuthContext = get_ctx(request)
    us = db.get(UserSettings, ctx.user.id)
    try:
        tz = ZoneInfo((us.timezone if us else None) or "Asia/Shanghai")
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo("Asia/Shanghai")
    today = datetime.now(tz).date()
    horizon = today + timedelta(days=days)

    def count(model, *conds):
        stmt = select(func.count(model.id)).where(model.user_id == ctx.user.id)
        for c in conds:
            stmt = stmt.where(c)
        return int(db.scalar(stmt) or 0)

    counts = {
        "brands": count(Brand),
        "purchases": count(Purchase),
        "wishlist": count(WishlistItem),
        "active_subscriptions": count(Subscription, Subscription.status == "active"),
        "assets": count(Asset),
        "documents": count(Document),
        "insurance_policies": count(InsurancePolicy),
        "vault_items": count(VaultItem),
        "open_todos": count(Todo, Todo.status == "open"),
        "unread_notifications": count(Notification, Notification.read_at.is_(None)),
    }

    upcoming: list[dict] = []
    for s in db.scalars(
        select(Subscription).where(
            Subscription.user_id == ctx.user.id,
            Subscription.status == "active",
            Subscription.next_renewal_date <= horizon,
        )
    ).all():
        d = s.next_renewal_date
        upcoming.append(
            {
                "type": "subscription",
                "id": str(s.id),
                "title": f"订阅续费：{s.service_name}",
                "date": d.isoformat(),
                "days_until": (d - today).days,
                "link": entity_link("subscription", s.id),
            }
        )
    for a in db.scalars(
        select(Asset).where(
            Asset.user_id == ctx.user.id,
            Asset.status.in_(["in_use", "stored"]),
            Asset.warranty_expires_on.is_not(None),
            Asset.warranty_expires_on <= horizon,
        )
    ).all():
        d = a.warranty_expires_on
        upcoming.append(
            {
                "type": "asset",
                "id": str(a.id),
                "title": f"保修到期：{a.name}",
                "date": d.isoformat(),
                "days_until": (d - today).days,
                "link": entity_link("asset", a.id),
            }
        )
    for doc in db.scalars(
        select(Document).where(
            Document.user_id == ctx.user.id,
            Document.expires_on.is_not(None),
            Document.expires_on <= horizon,
        )
    ).all():
        d = doc.expires_on
        upcoming.append(
            {
                "type": "document",
                "id": str(doc.id),
                "title": f"证件到期：{doc.name}",
                "date": d.isoformat(),
                "days_until": (d - today).days,
                "link": entity_link("document", doc.id),
            }
        )
    for pol in db.scalars(
        select(InsurancePolicy).where(
            InsurancePolicy.user_id == ctx.user.id,
            InsurancePolicy.expires_on.is_not(None),
            InsurancePolicy.expires_on <= horizon,
        )
    ).all():
        d = pol.expires_on
        upcoming.append(
            {
                "type": "insurance",
                "id": str(pol.id),
                "title": f"保险到期：{pol.name}",
                "date": d.isoformat(),
                "days_until": (d - today).days,
                "link": entity_link("insurance", pol.id),
            }
        )
    for todo in db.scalars(
        select(Todo).where(
            Todo.user_id == ctx.user.id,
            Todo.status == "open",
            Todo.due_at.is_not(None),
        )
    ).all():
        due = ensure_aware(todo.due_at).date()
        if due <= horizon:
            upcoming.append(
                {
                    "type": "todo",
                    "id": str(todo.id),
                    "title": f"待办：{todo.title}",
                    "date": due.isoformat(),
                    "days_until": (due - today).days,
                    "link": entity_link("todo", todo.id),
                }
            )
    upcoming.sort(key=lambda x: x["date"])
    upcoming = upcoming[:50]

    recent: list[dict] = []
    for p in db.scalars(
        select(Purchase)
        .where(Purchase.user_id == ctx.user.id)
        .order_by(Purchase.created_at.desc())
        .limit(5)
    ).all():
        recent.append(
            {
                "type": "purchase",
                "id": str(p.id),
                "title": p.item_name,
                "date": iso(p.created_at),
                "link": entity_link("purchase", p.id),
            }
        )
    for n in db.scalars(
        select(Notification)
        .where(Notification.user_id == ctx.user.id)
        .order_by(Notification.created_at.desc())
        .limit(5)
    ).all():
        recent.append(
            {
                "type": "notification",
                "id": str(n.id),
                "title": n.title,
                "date": iso(n.created_at),
                "link": n.link or "/notifications",
            }
        )
    recent.sort(key=lambda x: x["date"] or "", reverse=True)
    recent = recent[:5]
    return {"counts": counts, "upcoming": upcoming, "recent": recent}
