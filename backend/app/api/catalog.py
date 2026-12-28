from __future__ import annotations

import calendar
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import AuthContext, get_ctx
from ..errors import conflict, not_found, validation_error
from ..models import (
    utcnow,
    Favorite,
    Subscription,
    SubscriptionRenewal,
    Tagging,
    User,
    UserSettings,
    Asset,
    Document,
    InsurancePolicy,
)
from ..schemas import (
    AssetCreate,
    AssetUpdate,
    DocumentCreate,
    DocumentUpdate,
    InsuranceCreate,
    InsuranceUpdate,
    RenewalRequest,
    SubscriptionCreate,
    SubscriptionUpdate,
)
from ..serializers import (
    cancel_source_jobs,
    cleanup_entity_refs,
    entity_tags,
    favorite_ids,
    get_owned,
    iso_date,
    money,
    page_result,
    parse_uuid,
    serialize_asset,
    serialize_document,
    serialize_insurance,
    serialize_renewal,
    serialize_subscription,
    tags_for_entities,
)
from .wardrobe import _apply_sort, _paginate_args, escape_like

router = APIRouter(tags=["catalog"])


def _default_remind_days(db: Session, user_id) -> list[int]:
    us = db.get(UserSettings, user_id)
    if us and us.default_remind_days:
        return list(us.default_remind_days)
    return [7, 1, 0]


def add_months(day: date, months: int) -> date:
    total = day.year * 12 + (day.month - 1) + months
    year = total // 12
    month = total % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last_day))


def advance_renewal(day: date, billing_cycle: str, cycle_days: int | None) -> date:
    if billing_cycle == "weekly":
        return day + timedelta(days=7)
    if billing_cycle == "monthly":
        return add_months(day, 1)
    if billing_cycle == "quarterly":
        return add_months(day, 3)
    if billing_cycle == "yearly":
        return add_months(day, 12)
    if billing_cycle == "custom":
        if not cycle_days:
            raise validation_error("自定义周期缺少天数")
        return day + timedelta(days=cycle_days)
    raise validation_error("周期取值不合法")


# ---------------- Subscriptions ----------------


@router.get("/subscriptions")
def list_subscriptions(
    request: Request,
    status: str | None = None,
    q: str | None = Query(default=None, max_length=100),
    due_before: date | None = None,
    tag_id: str | None = None,
    favorite: bool | None = None,
    sort: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    ctx: AuthContext = get_ctx(request)
    user_id = ctx.user.id
    offset, limit = _paginate_args(page, page_size)
    if status and status not in ("active", "paused", "cancelled"):
        raise validation_error("状态取值不合法")
    stmt = select(Subscription)
    count_stmt = select(func.count(Subscription.id))
    conds = [Subscription.user_id == user_id]
    if status:
        conds.append(Subscription.status == status)
    if due_before:
        conds.append(Subscription.next_renewal_date <= due_before)
    if q and q.strip():
        pattern = f"%{escape_like(q.strip())}%"
        conds.append(
            or_(
                Subscription.service_name.ilike(pattern, escape="\\"),
                Subscription.plan.ilike(pattern, escape="\\"),
                Subscription.account_label.ilike(pattern, escape="\\"),
                Subscription.note.ilike(pattern, escape="\\"),
            )
        )
    if tag_id:
        tid = parse_uuid(tag_id)
        if tid is None:
            raise validation_error("tag_id 不合法")
        conds.append(
            Subscription.id.in_(
                select(Tagging.entity_id).where(
                    Tagging.user_id == user_id,
                    Tagging.entity_type == "subscription",
                    Tagging.tag_id == tid,
                )
            )
        )
    if favorite is not None:
        sub = select(Favorite.entity_id).where(
            Favorite.user_id == user_id, Favorite.entity_type == "subscription"
        )
        conds.append(Subscription.id.in_(sub) if favorite else Subscription.id.not_in(sub))
    for c in conds:
        stmt = stmt.where(c)
        count_stmt = count_stmt.where(c)
    total = int(db.scalar(count_stmt) or 0)
    stmt = _apply_sort(
        stmt,
        Subscription,
        sort,
        {
            "next_renewal_date": Subscription.next_renewal_date,
            "created_at": Subscription.created_at,
            "updated_at": Subscription.updated_at,
            "amount": Subscription.amount,
        },
        "next_renewal_date",
    ).offset(offset).limit(limit)
    rows = db.scalars(stmt).all()
    ids = [r.id for r in rows]
    tags_map = tags_for_entities(db, user_id, "subscription", ids)
    favs = favorite_ids(db, user_id, "subscription", ids)
    items = [
        serialize_subscription(db, r, tags=tags_map.get(r.id, []), fav=r.id in favs) for r in rows
    ]
    return page_result(items, total, page, page_size)


@router.post("/subscriptions", status_code=201)
def create_subscription(payload: SubscriptionCreate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    user_id = ctx.user.id
    data = payload.model_dump()
    if data["billing_cycle"] == "custom":
        if not data.get("cycle_days"):
            raise validation_error("自定义周期必须提供 1-3650 天")
    else:
        data["cycle_days"] = None
    if data.get("remind_days") is None:
        data["remind_days"] = _default_remind_days(db, user_id)
    sub = Subscription(user_id=user_id, **data)
    db.add(sub)
    db.commit()
    return serialize_subscription(db, sub)


def _get_sub(db: Session, subscription_id: str, user_id, *, for_update: bool = False) -> Subscription:
    uid = parse_uuid(subscription_id)
    if uid is None:
        raise not_found("订阅不存在")
    stmt = select(Subscription).where(Subscription.id == uid, Subscription.user_id == user_id)
    if for_update:
        stmt = stmt.with_for_update()
    sub = db.scalars(stmt).first()
    if sub is None:
        raise not_found("订阅不存在")
    return sub


@router.get("/subscriptions/{subscription_id}")
def get_subscription(subscription_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    sub = _get_sub(db, subscription_id, ctx.user.id)
    return serialize_subscription(db, sub, include_renewals=True)


@router.patch("/subscriptions/{subscription_id}")
def update_subscription(subscription_id: str, payload: SubscriptionUpdate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    sub = _get_sub(db, subscription_id, ctx.user.id)
    data = payload.model_dump(exclude_unset=True)
    new_cycle = data.get("billing_cycle", sub.billing_cycle)
    new_days = data.get("cycle_days", sub.cycle_days)
    if new_cycle == "custom":
        if not new_days:
            raise validation_error("自定义周期必须提供 1-3650 天")
    else:
        new_days = None
        data["cycle_days"] = None
    changed_reminder = False
    if "next_renewal_date" in data and data["next_renewal_date"] != sub.next_renewal_date:
        changed_reminder = True
    if "remind_days" in data and data["remind_days"] != list(sub.remind_days or []):
        changed_reminder = True
    if "reminders_enabled" in data and data["reminders_enabled"] is False:
        changed_reminder = True
    if "status" in data and data["status"] in ("paused", "cancelled") and data["status"] != sub.status:
        changed_reminder = True
    for k, v in data.items():
        setattr(sub, k, v)
    if changed_reminder:
        cancel_source_jobs(db, ctx.user.id, "subscription", sub.id)
    db.commit()
    return serialize_subscription(db, sub, include_renewals=True)


@router.delete("/subscriptions/{subscription_id}", status_code=204)
def delete_subscription(subscription_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    sub = _get_sub(db, subscription_id, ctx.user.id)
    cancel_source_jobs(db, ctx.user.id, "subscription", sub.id)
    cleanup_entity_refs(db, ctx.user.id, "subscription", sub.id)
    db.delete(sub)
    db.commit()
    return Response(status_code=204)


@router.post("/subscriptions/{subscription_id}/renew")
def renew_subscription(
    subscription_id: str, payload: RenewalRequest, request: Request, db: Session = Depends(get_db)
):
    ctx: AuthContext = get_ctx(request)
    sub = _get_sub(db, subscription_id, ctx.user.id, for_update=True)
    if payload.expected_next_renewal_date != sub.next_renewal_date:
        raise conflict(
            "续费日已被更新，请刷新后重试",
            details={"current_next_renewal_date": iso_date(sub.next_renewal_date)},
        )
    previous = sub.next_renewal_date
    next_date = advance_renewal(previous, sub.billing_cycle, sub.cycle_days)
    renewal = SubscriptionRenewal(
        subscription_id=sub.id,
        previous_renewal_date=previous,
        next_renewal_date=next_date,
        renewed_at=payload.renewed_at or utcnow(),
        amount=payload.amount if payload.amount is not None else sub.amount,
        note=payload.note,
    )
    sub.next_renewal_date = next_date
    cancel_source_jobs(db, ctx.user.id, "subscription", sub.id)
    db.add(renewal)
    db.commit()
    return {
        "subscription": serialize_subscription(db, sub, include_renewals=True),
        "renewal": serialize_renewal(renewal),
    }


@router.get("/subscriptions/{subscription_id}/renewals")
def list_renewals(
    subscription_id: str,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    ctx: AuthContext = get_ctx(request)
    sub = _get_sub(db, subscription_id, ctx.user.id)
    offset, limit = _paginate_args(page, page_size)
    total = int(
        db.scalar(
            select(func.count(SubscriptionRenewal.id)).where(
                SubscriptionRenewal.subscription_id == sub.id
            )
        )
        or 0
    )
    rows = db.scalars(
        select(SubscriptionRenewal)
        .where(SubscriptionRenewal.subscription_id == sub.id)
        .order_by(SubscriptionRenewal.renewed_at.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return page_result([serialize_renewal(r) for r in rows], total, page, page_size)


# ---------------- Assets ----------------


@router.get("/assets")
def list_assets(
    request: Request,
    status: str | None = None,
    category: str | None = None,
    q: str | None = Query(default=None, max_length=100),
    warranty_expiring_before: date | None = None,
    tag_id: str | None = None,
    favorite: bool | None = None,
    sort: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    ctx: AuthContext = get_ctx(request)
    user_id = ctx.user.id
    offset, limit = _paginate_args(page, page_size)
    if status and status not in ("in_use", "stored", "sold", "retired"):
        raise validation_error("状态取值不合法")
    stmt = select(Asset)
    count_stmt = select(func.count(Asset.id))
    conds = [Asset.user_id == user_id]
    if status:
        conds.append(Asset.status == status)
    if category:
        conds.append(Asset.category == category)
    if warranty_expiring_before:
        conds.append(Asset.warranty_expires_on <= warranty_expiring_before)
    if q and q.strip():
        pattern = f"%{escape_like(q.strip())}%"
        conds.append(
            or_(
                Asset.name.ilike(pattern, escape="\\"),
                Asset.manufacturer.ilike(pattern, escape="\\"),
                Asset.model.ilike(pattern, escape="\\"),
                Asset.location.ilike(pattern, escape="\\"),
                Asset.note.ilike(pattern, escape="\\"),
            )
        )
    if tag_id:
        tid = parse_uuid(tag_id)
        if tid is None:
            raise validation_error("tag_id 不合法")
        conds.append(
            Asset.id.in_(
                select(Tagging.entity_id).where(
                    Tagging.user_id == user_id,
                    Tagging.entity_type == "asset",
                    Tagging.tag_id == tid,
                )
            )
        )
    if favorite is not None:
        sub = select(Favorite.entity_id).where(
            Favorite.user_id == user_id, Favorite.entity_type == "asset"
        )
        conds.append(Asset.id.in_(sub) if favorite else Asset.id.not_in(sub))
    for c in conds:
        stmt = stmt.where(c)
        count_stmt = count_stmt.where(c)
    total = int(db.scalar(count_stmt) or 0)
    stmt = _apply_sort(
        stmt,
        Asset,
        sort,
        {
            "warranty_expires_on": Asset.warranty_expires_on,
            "purchase_date": Asset.purchase_date,
            "created_at": Asset.created_at,
            "updated_at": Asset.updated_at,
            "name": Asset.name,
        },
        "warranty_expires_on",
    ).offset(offset).limit(limit)
    rows = db.scalars(stmt).all()
    ids = [r.id for r in rows]
    tags_map = tags_for_entities(db, user_id, "asset", ids)
    favs = favorite_ids(db, user_id, "asset", ids)
    return page_result(
        [serialize_asset(db, r, tags=tags_map.get(r.id, []), fav=r.id in favs) for r in rows],
        total,
        page,
        page_size,
    )


@router.post("/assets", status_code=201)
def create_asset(payload: AssetCreate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    data = payload.model_dump()
    if data.get("remind_days") is None:
        data["remind_days"] = _default_remind_days(db, ctx.user.id)
    item = Asset(user_id=ctx.user.id, **data)
    db.add(item)
    db.commit()
    return serialize_asset(db, item)


def _get_asset(db: Session, asset_id: str, user_id) -> Asset:
    uid = parse_uuid(asset_id)
    item = db.scalars(select(Asset).where(Asset.id == uid, Asset.user_id == user_id)).first() if uid else None
    if item is None:
        raise not_found("设备不存在")
    return item


@router.get("/assets/{asset_id}")
def get_asset(asset_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    return serialize_asset(db, _get_asset(db, asset_id, ctx.user.id))


@router.patch("/assets/{asset_id}")
def update_asset(asset_id: str, payload: AssetUpdate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    item = _get_asset(db, asset_id, ctx.user.id)
    data = payload.model_dump(exclude_unset=True)
    changed = False
    if "warranty_expires_on" in data and data["warranty_expires_on"] != item.warranty_expires_on:
        changed = True
    if "remind_days" in data and data["remind_days"] != list(item.remind_days or []):
        changed = True
    if data.get("reminders_enabled") is False:
        changed = True
    for k, v in data.items():
        setattr(item, k, v)
    if changed:
        cancel_source_jobs(db, ctx.user.id, "asset", item.id)
    db.commit()
    return serialize_asset(db, item)


@router.delete("/assets/{asset_id}", status_code=204)
def delete_asset(asset_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    item = _get_asset(db, asset_id, ctx.user.id)
    cancel_source_jobs(db, ctx.user.id, "asset", item.id)
    cleanup_entity_refs(db, ctx.user.id, "asset", item.id)
    db.delete(item)
    db.commit()
    return Response(status_code=204)


# ---------------- Documents ----------------


@router.get("/documents")
def list_documents(
    request: Request,
    doc_type: str | None = None,
    q: str | None = Query(default=None, max_length=100),
    expiring_before: date | None = None,
    tag_id: str | None = None,
    favorite: bool | None = None,
    sort: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    ctx: AuthContext = get_ctx(request)
    user_id = ctx.user.id
    offset, limit = _paginate_args(page, page_size)
    if doc_type and doc_type not in ("passport", "id_card", "driver_license", "other"):
        raise validation_error("证件类型不合法")
    stmt = select(Document)
    count_stmt = select(func.count(Document.id))
    conds = [Document.user_id == user_id]
    if doc_type:
        conds.append(Document.doc_type == doc_type)
    if expiring_before:
        conds.append(Document.expires_on <= expiring_before)
    if q and q.strip():
        pattern = f"%{escape_like(q.strip())}%"
        conds.append(
            or_(
                Document.name.ilike(pattern, escape="\\"),
                Document.location.ilike(pattern, escape="\\"),
                Document.note.ilike(pattern, escape="\\"),
            )
        )
    if tag_id:
        tid = parse_uuid(tag_id)
        if tid is None:
            raise validation_error("tag_id 不合法")
        conds.append(
            Document.id.in_(
                select(Tagging.entity_id).where(
                    Tagging.user_id == user_id,
                    Tagging.entity_type == "document",
                    Tagging.tag_id == tid,
                )
            )
        )
    if favorite is not None:
        sub = select(Favorite.entity_id).where(
            Favorite.user_id == user_id, Favorite.entity_type == "document"
        )
        conds.append(Document.id.in_(sub) if favorite else Document.id.not_in(sub))
    for c in conds:
        stmt = stmt.where(c)
        count_stmt = count_stmt.where(c)
    total = int(db.scalar(count_stmt) or 0)
    stmt = _apply_sort(
        stmt,
        Document,
        sort,
        {
            "expires_on": Document.expires_on,
            "created_at": Document.created_at,
            "updated_at": Document.updated_at,
            "name": Document.name,
        },
        "expires_on",
    ).offset(offset).limit(limit)
    rows = db.scalars(stmt).all()
    ids = [r.id for r in rows]
    tags_map = tags_for_entities(db, user_id, "document", ids)
    favs = favorite_ids(db, user_id, "document", ids)
    return page_result(
        [serialize_document(db, r, tags=tags_map.get(r.id, []), fav=r.id in favs) for r in rows],
        total,
        page,
        page_size,
    )


@router.post("/documents", status_code=201)
def create_document(payload: DocumentCreate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    data = payload.model_dump()
    if data.get("remind_days") is None:
        data["remind_days"] = _default_remind_days(db, ctx.user.id)
    item = Document(user_id=ctx.user.id, **data)
    db.add(item)
    db.commit()
    return serialize_document(db, item)


def _get_document(db: Session, doc_id: str, user_id) -> Document:
    uid = parse_uuid(doc_id)
    item = db.scalars(select(Document).where(Document.id == uid, Document.user_id == user_id)).first() if uid else None
    if item is None:
        raise not_found("证件不存在")
    return item


@router.get("/documents/{document_id}")
def get_document(document_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    return serialize_document(db, _get_document(db, document_id, ctx.user.id))


@router.patch("/documents/{document_id}")
def update_document(document_id: str, payload: DocumentUpdate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    item = _get_document(db, document_id, ctx.user.id)
    data = payload.model_dump(exclude_unset=True)
    changed = False
    if "expires_on" in data and data["expires_on"] != item.expires_on:
        changed = True
    if "remind_days" in data and data["remind_days"] != list(item.remind_days or []):
        changed = True
    if data.get("reminders_enabled") is False:
        changed = True
    for k, v in data.items():
        setattr(item, k, v)
    if changed:
        cancel_source_jobs(db, ctx.user.id, "document", item.id)
    db.commit()
    return serialize_document(db, item)


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    item = _get_document(db, document_id, ctx.user.id)
    cancel_source_jobs(db, ctx.user.id, "document", item.id)
    cleanup_entity_refs(db, ctx.user.id, "document", item.id)
    db.delete(item)
    db.commit()
    return Response(status_code=204)


# ---------------- Insurance ----------------

DOC_TYPE_LABELS = {
    "passport": "护照",
    "id_card": "身份证",
    "driver_license": "驾驶证",
    "other": "其他",
}


@router.get("/insurance-policies")
def list_insurance(
    request: Request,
    q: str | None = Query(default=None, max_length=100),
    expiring_before: date | None = None,
    tag_id: str | None = None,
    favorite: bool | None = None,
    sort: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    ctx: AuthContext = get_ctx(request)
    user_id = ctx.user.id
    offset, limit = _paginate_args(page, page_size)
    stmt = select(InsurancePolicy)
    count_stmt = select(func.count(InsurancePolicy.id))
    conds = [InsurancePolicy.user_id == user_id]
    if expiring_before:
        conds.append(InsurancePolicy.expires_on <= expiring_before)
    if q and q.strip():
        pattern = f"%{escape_like(q.strip())}%"
        conds.append(
            or_(
                InsurancePolicy.name.ilike(pattern, escape="\\"),
                InsurancePolicy.insurer.ilike(pattern, escape="\\"),
                InsurancePolicy.note.ilike(pattern, escape="\\"),
            )
        )
    if tag_id:
        tid = parse_uuid(tag_id)
        if tid is None:
            raise validation_error("tag_id 不合法")
        conds.append(
            InsurancePolicy.id.in_(
                select(Tagging.entity_id).where(
                    Tagging.user_id == user_id,
                    Tagging.entity_type == "insurance",
                    Tagging.tag_id == tid,
                )
            )
        )
    if favorite is not None:
        sub = select(Favorite.entity_id).where(
            Favorite.user_id == user_id, Favorite.entity_type == "insurance"
        )
        conds.append(InsurancePolicy.id.in_(sub) if favorite else InsurancePolicy.id.not_in(sub))
    for c in conds:
        stmt = stmt.where(c)
        count_stmt = count_stmt.where(c)
    total = int(db.scalar(count_stmt) or 0)
    stmt = _apply_sort(
        stmt,
        InsurancePolicy,
        sort,
        {
            "expires_on": InsurancePolicy.expires_on,
            "created_at": InsurancePolicy.created_at,
            "updated_at": InsurancePolicy.updated_at,
            "name": InsurancePolicy.name,
        },
        "expires_on",
    ).offset(offset).limit(limit)
    rows = db.scalars(stmt).all()
    ids = [r.id for r in rows]
    tags_map = tags_for_entities(db, user_id, "insurance", ids)
    favs = favorite_ids(db, user_id, "insurance", ids)
    return page_result(
        [serialize_insurance(db, r, tags=tags_map.get(r.id, []), fav=r.id in favs) for r in rows],
        total,
        page,
        page_size,
    )


@router.post("/insurance-policies", status_code=201)
def create_insurance(payload: InsuranceCreate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    data = payload.model_dump()
    if data.get("remind_days") is None:
        data["remind_days"] = _default_remind_days(db, ctx.user.id)
    item = InsurancePolicy(user_id=ctx.user.id, **data)
    db.add(item)
    db.commit()
    return serialize_insurance(db, item)


def _get_insurance(db: Session, policy_id: str, user_id) -> InsurancePolicy:
    uid = parse_uuid(policy_id)
    item = db.scalars(select(InsurancePolicy).where(InsurancePolicy.id == uid, InsurancePolicy.user_id == user_id)).first() if uid else None
    if item is None:
        raise not_found("保险不存在")
    return item


@router.get("/insurance-policies/{policy_id}")
def get_insurance(policy_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    return serialize_insurance(db, _get_insurance(db, policy_id, ctx.user.id))


@router.patch("/insurance-policies/{policy_id}")
def update_insurance(policy_id: str, payload: InsuranceUpdate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    item = _get_insurance(db, policy_id, ctx.user.id)
    data = payload.model_dump(exclude_unset=True)
    changed = False
    if "expires_on" in data and data["expires_on"] != item.expires_on:
        changed = True
    if "remind_days" in data and data["remind_days"] != list(item.remind_days or []):
        changed = True
    if data.get("reminders_enabled") is False:
        changed = True
    for k, v in data.items():
        setattr(item, k, v)
    if changed:
        cancel_source_jobs(db, ctx.user.id, "insurance", item.id)
    db.commit()
    return serialize_insurance(db, item)


@router.delete("/insurance-policies/{policy_id}", status_code=204)
def delete_insurance(policy_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    item = _get_insurance(db, policy_id, ctx.user.id)
    cancel_source_jobs(db, ctx.user.id, "insurance", item.id)
    cleanup_entity_refs(db, ctx.user.id, "insurance", item.id)
    db.delete(item)
    db.commit()
    return Response(status_code=204)
