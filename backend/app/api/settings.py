from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import AuthContext, get_ctx
from ..errors import APIError, validation_error
from ..models import UserSettings, VaultItem
from ..schemas import SettingsUpdate
from ..serializers import cancel_channel_jobs, get_or_create_settings, iso

router = APIRouter(prefix="/settings", tags=["settings"])


def _settings_payload(db: Session, ctx: AuthContext) -> dict:
    config = get_settings()
    us = get_or_create_settings(db, ctx.user)
    item_count = db.scalar(
        select(func.count(VaultItem.id)).where(VaultItem.user_id == ctx.user.id)
    )
    try:
        available = sorted(config.vault_keys().keys())
    except Exception:
        available = [config.vault_master_key_version]
    return {
        "timezone": us.timezone,
        "notification_email": us.notification_email,
        "email_enabled": us.email_enabled,
        "feishu_enabled": us.feishu_enabled,
        "webhook_enabled": us.webhook_enabled,
        "default_remind_days": list(us.default_remind_days or [7, 1, 0]),
        "channels": {
            "smtp": {"configured": config.channel_configured("email")},
            "feishu": {"configured": config.channel_configured("feishu")},
            "webhook": {"configured": config.channel_configured("webhook")},
        },
        "vault": {
            "key_version": config.vault_master_key_version,
            "available_versions": available,
            "item_count": int(item_count or 0),
        },
        "app": {
            "version": config.app_version,
            "public_url": config.effective_public_url,
        },
    }


@router.get("")
def get_user_settings(request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    payload = _settings_payload(db, ctx)
    db.commit()
    return payload


@router.patch("")
def update_settings(payload: SettingsUpdate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    config = get_settings()
    us = get_or_create_settings(db, ctx.user)
    data = payload.model_dump(exclude_unset=True)
    if "timezone" in data:
        tz = data["timezone"]
        try:
            ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            raise validation_error("时区不合法")
    for flag, channel in (
        ("email_enabled", "email"),
        ("feishu_enabled", "feishu"),
        ("webhook_enabled", "webhook"),
    ):
        if data.get(flag) is True and not config.channel_configured(channel):
            raise APIError(409, "CHANNEL_NOT_CONFIGURED", "该提醒渠道尚未配置环境变量")
        if data.get(flag) is False and getattr(us, flag):
            cancel_channel_jobs(db, ctx.user.id, channel)
    if "notification_email" in data and data["notification_email"] is not None:
        data["notification_email"] = str(data["notification_email"])
    for k, v in data.items():
        setattr(us, k, v)
    db.commit()
    return _settings_payload(db, ctx)
