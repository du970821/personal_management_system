from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import AuthContext, enforce_rate_limit, get_ctx
from ..errors import APIError
from ..models import (
    Asset,
    Brand,
    Document,
    Favorite,
    InsurancePolicy,
    Notification,
    Purchase,
    Subscription,
    SubscriptionRenewal,
    Tag,
    Todo,
    UserSettings,
    VaultItem,
    WishlistItem,
)
from ..schemas import ExportRequest
from ..serializers import (
    audit,
    entity_title,
    favorite_ids,
    get_or_create_settings,
    iso,
    serialize_asset,
    serialize_brand,
    serialize_document,
    serialize_insurance,
    serialize_notification,
    serialize_purchase,
    serialize_renewal,
    serialize_subscription,
    serialize_tag,
    serialize_todo,
    serialize_vault_public,
    serialize_wishlist,
    tags_for_entities,
)

router = APIRouter(tags=["export"])


@router.get("/export")
def export_method_not_allowed():
    raise APIError(405, "METHOD_NOT_ALLOWED", "请使用 POST /api/v1/export")


@router.post("/export")
def export_data(
    request: Request,
    payload: ExportRequest | None = None,
    db: Session = Depends(get_db),
):
    ctx: AuthContext = get_ctx(request)
    include_vault = bool(payload.include_vault_metadata) if payload else False
    enforce_rate_limit(
        db,
        action="export",
        user_id=ctx.user.id,
        limit=10,
        window_seconds=3600,
        message="导出过于频繁，请稍后再试",
    )
    user_id = ctx.user.id
    settings = get_settings()
    us = get_or_create_settings(db, ctx.user)

    brand_rows = db.scalars(
        select(Brand).where(Brand.user_id == user_id).order_by(Brand.created_at)
    ).all()
    brand_ids = [b.id for b in brand_rows]
    b_tags = tags_for_entities(db, user_id, "brand", brand_ids)
    b_favs = favorite_ids(db, user_id, "brand", brand_ids)
    brands = [
        serialize_brand(db, b, tags=b_tags.get(b.id, []), fav=b.id in b_favs) for b in brand_rows
    ]

    purchase_rows = db.scalars(
        select(Purchase).where(Purchase.user_id == user_id).order_by(Purchase.created_at)
    ).all()
    brand_names = {b.id: b.name for b in brand_rows}
    p_tags = tags_for_entities(db, user_id, "purchase", [p.id for p in purchase_rows])
    p_favs = favorite_ids(db, user_id, "purchase", [p.id for p in purchase_rows])
    purchases = [
        serialize_purchase(
            db, p, brand_name=brand_names.get(p.brand_id, ""), tags=p_tags.get(p.id, []), fav=p.id in p_favs
        )
        for p in purchase_rows
    ]

    wishlist_rows = db.scalars(
        select(WishlistItem)
        .where(WishlistItem.user_id == user_id)
        .order_by(WishlistItem.created_at)
    ).all()
    w_tags = tags_for_entities(db, user_id, "wishlist", [w.id for w in wishlist_rows])
    w_favs = favorite_ids(db, user_id, "wishlist", [w.id for w in wishlist_rows])
    wishlist = [
        serialize_wishlist(
            db,
            w,
            brand_name=brand_names.get(w.brand_id) if w.brand_id else None,
            tags=w_tags.get(w.id, []),
            fav=w.id in w_favs,
        )
        for w in wishlist_rows
    ]

    sub_rows = db.scalars(
        select(Subscription)
        .where(Subscription.user_id == user_id)
        .order_by(Subscription.created_at)
    ).all()
    s_tags = tags_for_entities(db, user_id, "subscription", [s.id for s in sub_rows])
    s_favs = favorite_ids(db, user_id, "subscription", [s.id for s in sub_rows])
    subscriptions = [
        serialize_subscription(db, s, tags=s_tags.get(s.id, []), fav=s.id in s_favs)
        for s in sub_rows
    ]
    renewal_rows = db.scalars(
        select(SubscriptionRenewal)
        .where(
            SubscriptionRenewal.subscription_id.in_(
                select(Subscription.id).where(Subscription.user_id == user_id)
            )
        )
        .order_by(SubscriptionRenewal.created_at)
    ).all()
    renewals = [serialize_renewal(r) for r in renewal_rows]

    asset_rows = db.scalars(
        select(Asset).where(Asset.user_id == user_id).order_by(Asset.created_at)
    ).all()
    a_tags = tags_for_entities(db, user_id, "asset", [a.id for a in asset_rows])
    a_favs = favorite_ids(db, user_id, "asset", [a.id for a in asset_rows])
    assets = [serialize_asset(db, a, tags=a_tags.get(a.id, []), fav=a.id in a_favs) for a in asset_rows]

    doc_rows = db.scalars(
        select(Document).where(Document.user_id == user_id).order_by(Document.created_at)
    ).all()
    d_tags = tags_for_entities(db, user_id, "document", [d.id for d in doc_rows])
    d_favs = favorite_ids(db, user_id, "document", [d.id for d in doc_rows])
    documents = [
        serialize_document(db, d, tags=d_tags.get(d.id, []), fav=d.id in d_favs) for d in doc_rows
    ]

    pol_rows = db.scalars(
        select(InsurancePolicy)
        .where(InsurancePolicy.user_id == user_id)
        .order_by(InsurancePolicy.created_at)
    ).all()
    i_tags = tags_for_entities(db, user_id, "insurance", [p.id for p in pol_rows])
    i_favs = favorite_ids(db, user_id, "insurance", [p.id for p in pol_rows])
    insurance = [
        serialize_insurance(db, p, tags=i_tags.get(p.id, []), fav=p.id in i_favs) for p in pol_rows
    ]

    todo_rows = db.scalars(
        select(Todo).where(Todo.user_id == user_id).order_by(Todo.created_at)
    ).all()
    t_tags = tags_for_entities(db, user_id, "todo", [t.id for t in todo_rows])
    t_favs = favorite_ids(db, user_id, "todo", [t.id for t in todo_rows])
    todos = [serialize_todo(db, t, tags=t_tags.get(t.id, []), fav=t.id in t_favs) for t in todo_rows]

    tags = [
        serialize_tag(t)
        for t in db.scalars(select(Tag).where(Tag.user_id == user_id).order_by(Tag.name)).all()
    ]

    favorite_rows = db.scalars(
        select(Favorite).where(Favorite.user_id == user_id).order_by(Favorite.created_at)
    ).all()
    favorites = []
    for f in favorite_rows:
        try:
            title, subtitle, link = entity_title(db, user_id, f.entity_type, f.entity_id)
        except KeyError:
            continue
        favorites.append(
            {
                "entity_type": f.entity_type,
                "entity_id": str(f.entity_id),
                "title": title,
                "subtitle": subtitle,
                "link": link,
                "created_at": iso(f.created_at),
            }
        )

    notifications = [
        serialize_notification(n)
        for n in db.scalars(
            select(Notification)
            .where(Notification.user_id == ctx.user.id)
            .order_by(Notification.created_at)
        ).all()
    ]

    data = {
        "brands": brands,
        "purchases": purchases,
        "wishlist": wishlist,
        "subscriptions": subscriptions,
        "renewals": renewals,
        "assets": assets,
        "documents": documents,
        "insurance_policies": insurance,
        "todos": todos,
        "tags": tags,
        "favorites": favorites,
        "notifications": notifications,
        "settings": {
            "timezone": us.timezone,
            "notification_email": us.notification_email,
            "email_enabled": us.email_enabled,
            "feishu_enabled": us.feishu_enabled,
            "webhook_enabled": us.webhook_enabled,
            "default_remind_days": list(us.default_remind_days or []),
        },
    }
    exported_at = datetime.now(timezone.utc)
    output: dict = {
        "schema_version": "1.0",
        "exported_at": iso(exported_at),
        "user": {"email": ctx.user.email, "timezone": us.timezone},
        "data": data,
    }
    if include_vault:
        vault_rows = db.scalars(
            select(VaultItem).where(VaultItem.user_id == ctx.user.id).order_by(VaultItem.created_at)
        ).all()
        v_ids = [v.id for v in vault_rows]
        v_tags = tags_for_entities(db, user_id, "vault_item", v_ids)
        v_favs = favorite_ids(db, user_id, "vault_item", v_ids)
        output["vault"] = {
            "metadata": [
                serialize_vault_public(db, v, tags=v_tags.get(v.id, []), fav=v.id in v_favs)
                for v in vault_rows
            ]
        }
    audit(
        db,
        "export",
        user_id=ctx.user.id,
        session_id=ctx.session.id,
        request=request,
        metadata={"include_vault_metadata": include_vault},
    )
    db.commit()
    filename = f"pms-export-{exported_at.strftime('%Y%m%dT%H%M%SZ')}.json"
    body = json.dumps(output, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return Response(
        content=body,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
