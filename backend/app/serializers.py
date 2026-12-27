from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .errors import not_found
from .models import (
    ENTITY_MODEL_MAP,
    Asset,
    AuditEvent,
    Brand,
    BrandStore,
    Document,
    Favorite,
    InsurancePolicy,
    Notification,
    Purchase,
    ReminderJob,
    SizeProfile,
    Subscription,
    SubscriptionRenewal,
    Tag,
    Tagging,
    Todo,
    User,
    UserSettings,
    VaultItem,
    WishlistItem,
)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def iso_date(d: date | None) -> str | None:
    return d.isoformat() if d else None


def money(value: Decimal | float | None) -> str | None:
    if value is None:
        return None
    return f"{Decimal(str(value)).quantize(Decimal('0.01')):.2f}"


def parse_uuid(value: Any) -> uuid.UUID | None:
    try:
        return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
    except Exception:
        return None


def mask_ip(ip: str | None) -> str | None:
    return ip


def client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def user_agent(request: Request) -> str | None:
    ua = request.headers.get("user-agent")
    return ua[:512] if ua else None


def audit(
    db: Session,
    action: str,
    *,
    user_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    request: Request | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditEvent(
            user_id=user_id,
            session_id=session_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            ip=client_ip(request) if request else None,
            user_agent=user_agent(request) if request else None,
            extra_metadata=metadata or {},
        )
    )


def get_owned(
    db: Session,
    model,
    raw_id: Any,
    user_id: uuid.UUID,
    *,
    for_update: bool = False,
    message: str = "资源不存在",
):
    uid = parse_uuid(raw_id)
    if uid is None:
        raise not_found(message)
    stmt = select(model).where(model.id == uid, model.user_id == user_id)
    if for_update:
        stmt = stmt.with_for_update()
    obj = db.scalars(stmt).first()
    if obj is None:
        raise not_found(message)
    return obj


def get_or_create_settings(db: Session, user: User) -> UserSettings:
    settings = db.get(UserSettings, user.id)
    if settings is None:
        settings = UserSettings(
            user_id=user.id,
            timezone="Asia/Shanghai",
            notification_email=user.email,
            email_enabled=False,
            feishu_enabled=False,
            webhook_enabled=False,
            default_remind_days=[7, 1, 0],
        )
        db.add(settings)
        db.flush()
    return settings


def serialize_tag(tag: Tag) -> dict[str, Any]:
    return {
        "id": str(tag.id),
        "name": tag.name,
        "color": tag.color,
        "created_at": iso(tag.created_at),
        "updated_at": iso(tag.updated_at),
    }


def tags_for_entities(
    db: Session, user_id: uuid.UUID, entity_type: str, entity_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[dict[str, Any]]]:
    result: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    if not entity_ids:
        return result
    rows = db.execute(
        select(Tagging.entity_id, Tag)
        .join(Tag, Tag.id == Tagging.tag_id)
        .where(
            Tagging.user_id == user_id,
            Tag.user_id == user_id,
            Tagging.entity_type == entity_type,
            Tagging.entity_id.in_(entity_ids),
        )
        .order_by(Tag.name)
    ).all()
    for entity_id, tag in rows:
        result[entity_id].append(serialize_tag(tag))
    return result


def favorite_ids(db: Session, user_id: uuid.UUID, entity_type: str, entity_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    if not entity_ids:
        return set()
    rows = db.scalars(
        select(Favorite.entity_id).where(
            Favorite.user_id == user_id,
            Favorite.entity_type == entity_type,
            Favorite.entity_id.in_(entity_ids),
        )
    ).all()
    return set(rows)


def entity_tags(db: Session, user_id: uuid.UUID, entity_type: str, entity_id: uuid.UUID) -> list[dict[str, Any]]:
    return tags_for_entities(db, user_id, entity_type, [entity_id]).get(entity_id, [])


def is_favorite(db: Session, user_id: uuid.UUID, entity_type: str, entity_id: uuid.UUID) -> bool:
    return (
        db.scalars(
            select(Favorite.entity_id).where(
                Favorite.user_id == user_id,
                Favorite.entity_type == entity_type,
                Favorite.entity_id == entity_id,
            )
        ).first()
        is not None
    )


def ensure_entity(db: Session, user_id: uuid.UUID, entity_type: str, entity_id: uuid.UUID | str) -> Any:
    model = ENTITY_MODEL_MAP.get(entity_type)
    uid = parse_uuid(entity_id)
    if model is None or uid is None:
        raise not_found("实体不存在")
    obj = db.scalars(select(model).where(model.id == uid, model.user_id == user_id)).first()
    if obj is None:
        raise not_found("实体不存在")
    return obj


def exists_entity(db: Session, user_id: uuid.UUID, entity_type: str, entity_id: uuid.UUID) -> bool:
    model = ENTITY_MODEL_MAP.get(entity_type)
    if model is None:
        return False
    return db.scalars(select(model.id).where(model.id == entity_id, model.user_id == user_id)).first() is not None


def cleanup_entity_refs(db: Session, user_id: uuid.UUID, entity_type: str, entity_id: uuid.UUID) -> None:
    db.query(Tagging).filter(
        Tagging.user_id == user_id,
        Tagging.entity_type == entity_type,
        Tagging.entity_id == entity_id,
    ).delete(synchronize_session=False)
    db.query(Favorite).filter(
        Favorite.user_id == user_id,
        Favorite.entity_type == entity_type,
        Favorite.entity_id == entity_id,
    ).delete(synchronize_session=False)


def cancel_source_jobs(db: Session, user_id: uuid.UUID, source_type: str, source_id: uuid.UUID) -> None:
    db.execute(
        update(ReminderJob)
        .where(
            ReminderJob.user_id == user_id,
            ReminderJob.source_type == source_type,
            ReminderJob.source_id == source_id,
            ReminderJob.status.in_(["pending", "failed"]),
        )
        .values(status="cancelled")
    )


def cancel_channel_jobs(db: Session, user_id: uuid.UUID, channel: str) -> None:
    db.execute(
        update(ReminderJob)
        .where(
            ReminderJob.user_id == user_id,
            ReminderJob.channel == channel,
            ReminderJob.status.in_(["pending", "failed"]),
        )
        .values(status="cancelled")
    )


def serialize_store(store: BrandStore) -> dict[str, Any]:
    return {
        "id": str(store.id),
        "label": store.label,
        "url": store.url,
        "sort_order": store.sort_order,
    }


def serialize_size(size: SizeProfile) -> dict[str, Any]:
    return {
        "category": size.category,
        "size_label": size.size_label,
        "fit": size.fit,
        "note": size.note,
        "updated_at": iso(size.updated_at),
    }


def serialize_brand(
    db: Session,
    brand: Brand,
    *,
    tags: list[dict[str, Any]] | None = None,
    fav: bool | None = None,
) -> dict[str, Any]:
    stores = db.scalars(
        select(BrandStore).where(BrandStore.brand_id == brand.id).order_by(BrandStore.sort_order, BrandStore.created_at)
    ).all()
    sizes = db.scalars(select(SizeProfile).where(SizeProfile.brand_id == brand.id).order_by(SizeProfile.category)).all()
    return {
        "id": str(brand.id),
        "name": brand.name,
        "notes": brand.notes,
        "price_min": money(brand.price_min),
        "price_max": money(brand.price_max),
        "currency": brand.currency,
        "stores": [serialize_store(s) for s in stores],
        "size_profiles": [serialize_size(s) for s in sizes],
        "tags": tags if tags is not None else entity_tags(db, brand.user_id, "brand", brand.id),
        "is_favorite": fav if fav is not None else is_favorite(db, brand.user_id, "brand", brand.id),
        "created_at": iso(brand.created_at),
        "updated_at": iso(brand.updated_at),
    }


def serialize_purchase(
    db: Session,
    p: Purchase,
    *,
    brand_name: str | None = None,
    tags: list[dict[str, Any]] | None = None,
    fav: bool | None = None,
) -> dict[str, Any]:
    if brand_name is None:
        brand = db.scalars(
            select(Brand).where(Brand.id == p.brand_id, Brand.user_id == p.user_id)
        ).first()
        brand_name = brand.name if brand else ""
    return {
        "id": str(p.id),
        "brand_id": str(p.brand_id),
        "brand_name": brand_name,
        "item_name": p.item_name,
        "category": p.category,
        "size_label": p.size_label,
        "price": money(p.price),
        "currency": p.currency,
        "purchased_at": iso_date(p.purchased_at),
        "source_url": p.source_url,
        "fit_rating": p.fit_rating,
        "fit_note": p.fit_note,
        "note": p.note,
        "tags": tags if tags is not None else entity_tags(db, p.user_id, "purchase", p.id),
        "is_favorite": fav if fav is not None else is_favorite(db, p.user_id, "purchase", p.id),
        "created_at": iso(p.created_at),
        "updated_at": iso(p.updated_at),
    }


def serialize_wishlist(
    db: Session,
    w: WishlistItem,
    *,
    brand_name: str | None = None,
    tags: list[dict[str, Any]] | None = None,
    fav: bool | None = None,
) -> dict[str, Any]:
    if brand_name is None:
        if w.brand_id:
            brand = db.scalars(
                select(Brand).where(Brand.id == w.brand_id, Brand.user_id == w.user_id)
            ).first()
            brand_name = brand.name if brand else None
        else:
            brand_name = None
    return {
        "id": str(w.id),
        "brand_id": str(w.brand_id) if w.brand_id else None,
        "brand_name": brand_name,
        "name": w.name,
        "category": w.category,
        "size_label": w.size_label,
        "target_price": money(w.target_price),
        "currency": w.currency,
        "url": w.url,
        "priority": w.priority,
        "status": w.status,
        "note": w.note,
        "tags": tags if tags is not None else entity_tags(db, w.user_id, "wishlist", w.id),
        "is_favorite": fav if fav is not None else is_favorite(db, w.user_id, "wishlist", w.id),
        "created_at": iso(w.created_at),
        "updated_at": iso(w.updated_at),
    }


def serialize_renewal(r: SubscriptionRenewal) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "subscription_id": str(r.subscription_id),
        "previous_renewal_date": iso_date(r.previous_renewal_date),
        "next_renewal_date": iso_date(r.next_renewal_date),
        "renewed_at": iso(r.renewed_at),
        "amount": money(r.amount),
        "note": r.note,
        "created_at": iso(r.created_at),
    }


def serialize_subscription(
    db: Session,
    s: Subscription,
    *,
    tags: list[dict[str, Any]] | None = None,
    fav: bool | None = None,
    include_renewals: bool = False,
) -> dict[str, Any]:
    days = (s.next_renewal_date - date.today()).days
    data = {
        "id": str(s.id),
        "service_name": s.service_name,
        "plan": s.plan,
        "amount": money(s.amount),
        "currency": s.currency,
        "billing_cycle": s.billing_cycle,
        "cycle_days": s.cycle_days,
        "next_renewal_date": iso_date(s.next_renewal_date),
        "auto_renew": s.auto_renew,
        "cancel_url": s.cancel_url,
        "account_label": s.account_label,
        "status": s.status,
        "note": s.note,
        "reminders_enabled": s.reminders_enabled,
        "remind_days": list(s.remind_days or []),
        "days_until_renewal": days,
        "tags": tags if tags is not None else entity_tags(db, s.user_id, "subscription", s.id),
        "is_favorite": fav if fav is not None else is_favorite(db, s.user_id, "subscription", s.id),
        "created_at": iso(s.created_at),
        "updated_at": iso(s.updated_at),
    }
    if include_renewals:
        renewals = db.scalars(
            select(SubscriptionRenewal)
            .where(SubscriptionRenewal.subscription_id == s.id)
            .order_by(SubscriptionRenewal.renewed_at.desc())
            .limit(20)
        ).all()
        data["renewals"] = [serialize_renewal(r) for r in renewals]
    return data


def serialize_asset(
    db: Session,
    a: Asset,
    *,
    tags: list[dict[str, Any]] | None = None,
    fav: bool | None = None,
) -> dict[str, Any]:
    return {
        "id": str(a.id),
        "name": a.name,
        "category": a.category,
        "manufacturer": a.manufacturer,
        "model": a.model,
        "purchase_date": iso_date(a.purchase_date),
        "purchase_price": money(a.purchase_price),
        "currency": a.currency,
        "warranty_expires_on": iso_date(a.warranty_expires_on),
        "warranty_provider": a.warranty_provider,
        "location": a.location,
        "status": a.status,
        "note": a.note,
        "reminders_enabled": a.reminders_enabled,
        "remind_days": list(a.remind_days or []),
        "tags": tags if tags is not None else entity_tags(db, a.user_id, "asset", a.id),
        "is_favorite": fav if fav is not None else is_favorite(db, a.user_id, "asset", a.id),
        "created_at": iso(a.created_at),
        "updated_at": iso(a.updated_at),
    }


def serialize_document(
    db: Session,
    d: Document,
    *,
    tags: list[dict[str, Any]] | None = None,
    fav: bool | None = None,
) -> dict[str, Any]:
    return {
        "id": str(d.id),
        "name": d.name,
        "doc_type": d.doc_type,
        "expires_on": iso_date(d.expires_on),
        "location": d.location,
        "note": d.note,
        "reminders_enabled": d.reminders_enabled,
        "remind_days": list(d.remind_days or []),
        "tags": tags if tags is not None else entity_tags(db, d.user_id, "document", d.id),
        "is_favorite": fav if fav is not None else is_favorite(db, d.user_id, "document", d.id),
        "created_at": iso(d.created_at),
        "updated_at": iso(d.updated_at),
    }


def serialize_insurance(
    db: Session,
    p: InsurancePolicy,
    *,
    tags: list[dict[str, Any]] | None = None,
    fav: bool | None = None,
) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "name": p.name,
        "insurer": p.insurer,
        "coverage_type": p.coverage_type,
        "expires_on": iso_date(p.expires_on),
        "location": p.location,
        "note": p.note,
        "reminders_enabled": p.reminders_enabled,
        "remind_days": list(p.remind_days or []),
        "premium": money(p.premium),
        "currency": p.currency,
        "tags": tags if tags is not None else entity_tags(db, p.user_id, "insurance", p.id),
        "is_favorite": fav if fav is not None else is_favorite(db, p.user_id, "insurance", p.id),
        "created_at": iso(p.created_at),
        "updated_at": iso(p.updated_at),
    }


def serialize_vault_public(
    db: Session,
    item: VaultItem,
    *,
    tags: list[dict[str, Any]] | None = None,
    fav: bool | None = None,
) -> dict[str, Any]:
    return {
        "id": str(item.id),
        "name": item.name,
        "item_type": item.item_type,
        "account_label": item.account_label,
        "url": item.url,
        "has_note": bool(item.has_note),
        "key_version": item.key_version,
        "tags": tags if tags is not None else entity_tags(db, item.user_id, "vault_item", item.id),
        "is_favorite": fav if fav is not None else is_favorite(db, item.user_id, "vault_item", item.id),
        "created_at": iso(item.created_at),
        "updated_at": iso(item.updated_at),
        "last_revealed_at": iso(item.last_revealed_at),
    }


def serialize_todo(
    db: Session,
    t: Todo,
    *,
    tags: list[dict[str, Any]] | None = None,
    fav: bool | None = None,
) -> dict[str, Any]:
    return {
        "id": str(t.id),
        "title": t.title,
        "note": t.note,
        "due_at": iso(t.due_at),
        "remind_at": iso(t.remind_at),
        "priority": t.priority,
        "status": t.status,
        "completed_at": iso(t.completed_at),
        "tags": tags if tags is not None else entity_tags(db, t.user_id, "todo", t.id),
        "is_favorite": fav if fav is not None else is_favorite(db, t.user_id, "todo", t.id),
        "created_at": iso(t.created_at),
        "updated_at": iso(t.updated_at),
    }


def serialize_notification(n: Notification) -> dict[str, Any]:
    return {
        "id": str(n.id),
        "type": n.type,
        "title": n.title,
        "body": n.body,
        "link": n.link,
        "read_at": iso(n.read_at),
        "created_at": iso(n.created_at),
    }


def serialize_reminder_job(j: ReminderJob) -> dict[str, Any]:
    return {
        "id": str(j.id),
        "source_type": j.source_type,
        "source_id": str(j.source_id) if j.source_id else None,
        "title": j.title,
        "body": j.body,
        "link": j.link,
        "channel": j.channel,
        "scheduled_at": iso(j.scheduled_at),
        "status": j.status,
        "attempts": j.attempts,
        "max_attempts": j.max_attempts,
        "next_attempt_at": iso(j.next_attempt_at),
        "sent_at": iso(j.sent_at),
        "last_error": j.last_error,
        "created_at": iso(j.created_at),
    }


def pagination(total: int, page: int, page_size: int) -> dict[str, Any]:
    total_pages = (total + page_size - 1) // page_size if page_size else 0
    return {"total": total, "page": page, "page_size": page_size, "total_pages": total_pages}


def page_result(items: list[Any], total: int, page: int, page_size: int) -> dict[str, Any]:
    return {"items": items, **pagination(total, page, page_size)}


ENTITY_LINKS = {
    "brand": "/wardrobe?brand={id}",
    "purchase": "/purchases?highlight={id}",
    "wishlist": "/wishlist?highlight={id}",
    "subscription": "/subscriptions?highlight={id}",
    "asset": "/assets?highlight={id}",
    "document": "/documents?highlight={id}",
    "insurance": "/insurance?highlight={id}",
    "vault_item": "/vault?highlight={id}",
    "todo": "/todos?highlight={id}",
}


def entity_link(entity_type: str, entity_id: uuid.UUID | str) -> str:
    return ENTITY_LINKS.get(entity_type, "/").format(id=entity_id)


def entity_title(db: Session, user_id: uuid.UUID, entity_type: str, entity_id: uuid.UUID) -> tuple[str, str, str]:
    """Return (title, subtitle, link) for an owned entity; raises KeyError if missing."""
    if entity_type == "brand":
        obj = db.scalars(select(Brand).where(Brand.id == entity_id, Brand.user_id == user_id)).first()
        if not obj:
            raise KeyError
        return obj.name, obj.notes or "", entity_link(entity_type, entity_id)
    if entity_type == "purchase":
        obj = db.scalars(select(Purchase).where(Purchase.id == entity_id, Purchase.user_id == user_id)).first()
        if not obj:
            raise KeyError
        brand = db.scalars(select(Brand).where(Brand.id == obj.brand_id, Brand.user_id == user_id)).first()
        return obj.item_name, f"{brand.name if brand else ''} · {iso_date(obj.purchased_at)}", entity_link(entity_type, entity_id)
    if entity_type == "wishlist":
        obj = db.scalars(select(WishlistItem).where(WishlistItem.id == entity_id, WishlistItem.user_id == user_id)).first()
        if not obj:
            raise KeyError
        return obj.name, obj.status, entity_link(entity_type, entity_id)
    if entity_type == "subscription":
        obj = db.scalars(select(Subscription).where(Subscription.id == entity_id, Subscription.user_id == user_id)).first()
        if not obj:
            raise KeyError
        return obj.service_name, f"{iso_date(obj.next_renewal_date)}", entity_link(entity_type, entity_id)
    if entity_type == "asset":
        obj = db.scalars(select(Asset).where(Asset.id == entity_id, Asset.user_id == user_id)).first()
        if not obj:
            raise KeyError
        return obj.name, obj.model or "", entity_link(entity_type, entity_id)
    if entity_type == "document":
        obj = db.scalars(select(Document).where(Document.id == entity_id, Document.user_id == user_id)).first()
        if not obj:
            raise KeyError
        return obj.name, obj.doc_type, entity_link(entity_type, entity_id)
    if entity_type == "insurance":
        obj = db.scalars(select(InsurancePolicy).where(InsurancePolicy.id == entity_id, InsurancePolicy.user_id == user_id)).first()
        if not obj:
            raise KeyError
        return obj.name, obj.insurer or "", entity_link(entity_type, entity_id)
    if entity_type == "vault_item":
        obj = db.scalars(select(VaultItem).where(VaultItem.id == entity_id, VaultItem.user_id == user_id)).first()
        if not obj:
            raise KeyError
        return obj.name, obj.account_label or "仅元数据", entity_link(entity_type, entity_id)
    if entity_type == "todo":
        obj = db.scalars(select(Todo).where(Todo.id == entity_id, Todo.user_id == user_id)).first()
        if not obj:
            raise KeyError
        return obj.title, obj.status, entity_link(entity_type, entity_id)
    raise KeyError
