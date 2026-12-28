from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import AuthContext, get_ctx
from ..errors import not_found
from ..models import Notification
from ..serializers import page_result, parse_uuid, serialize_notification

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("")
def list_notifications(
    request: Request,
    unread: bool | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    ctx: AuthContext = get_ctx(request)
    stmt = select(Notification).where(Notification.user_id == ctx.user.id)
    count_stmt = select(func.count(Notification.id)).where(Notification.user_id == ctx.user.id)
    if unread is True:
        stmt = stmt.where(Notification.read_at.is_(None))
        count_stmt = count_stmt.where(Notification.read_at.is_(None))
    elif unread is False:
        stmt = stmt.where(Notification.read_at.is_not(None))
        count_stmt = count_stmt.where(Notification.read_at.is_not(None))
    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(
        stmt.order_by(Notification.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return page_result([serialize_notification(n) for n in rows], total, page, page_size)


@router.get("/unread-count")
def unread_count(request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    count = db.scalar(
        select(func.count(Notification.id)).where(
            Notification.user_id == ctx.user.id, Notification.read_at.is_(None)
        )
    )
    return {"count": int(count or 0)}


@router.post("/read-all")
def read_all(request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    now = datetime.now(timezone.utc)
    result = db.execute(
        update(Notification)
        .where(Notification.user_id == ctx.user.id, Notification.read_at.is_(None))
        .values(read_at=now)
    )
    db.commit()
    return {"updated": int(result.rowcount or 0)}


@router.post("/{notification_id}/read")
def read_one(notification_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    uid = parse_uuid(notification_id)
    item = db.get(Notification, uid) if uid else None
    if item is None or item.user_id != ctx.user.id:
        raise not_found("通知不存在")
    if item.read_at is None:
        item.read_at = datetime.now(timezone.utc)
        db.commit()
    return serialize_notification(item)
