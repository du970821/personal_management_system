from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import validation_error
from ..models import (
    ENTITY_TYPES,
    Asset,
    Brand,
    Document,
    Favorite,
    InsurancePolicy,
    Purchase,
    Subscription,
    Tag,
    Tagging,
    Todo,
    VaultItem,
    WishlistItem,
)
from ..serializers import (
    entity_link,
    favorite_ids,
    iso,
    iso_date,
    money,
    page_result,
    parse_uuid,
    tags_for_entities,
)
from .wardrobe import _paginate_args, escape_like

router = APIRouter(tags=["search"])


def _text_conds(model, columns, pattern: str, entity_type: str):
    conds = [col.ilike(pattern, escape="\\") for col in columns]
    tag_sub = (
        select(Tagging.entity_id)
        .join(Tag, Tag.id == Tagging.tag_id)
        .where(Tagging.entity_type == entity_type, Tag.name.ilike(pattern, escape="\\"))
    )
    conds.append(model.id.in_(tag_sub))
    return or_(*conds)


def _apply_common(stmt, model, entity_type: str, tag_id, favorite):
    if tag_id:
        tid = parse_uuid(tag_id)
        if tid is None:
            raise validation_error("tag_id 不合法")
        stmt = stmt.where(
            model.id.in_(
                select(Tagging.entity_id).where(
                    Tagging.entity_type == entity_type, Tagging.tag_id == tid
                )
            )
        )
    if favorite is not None:
        sub = select(Favorite.entity_id).where(Favorite.entity_type == entity_type)
        stmt = stmt.where(model.id.in_(sub) if favorite else model.id.not_in(sub))
    return stmt


def _search_type(
    db: Session, entity_type: str, pattern: str, tag_id, favorite
) -> list[tuple]:
    if entity_type == "brand":
        stmt = select(Brand).where(_text_conds(Brand, [Brand.name, Brand.notes], pattern, "brand"))
        stmt = _apply_common(stmt, Brand, "brand", tag_id, favorite)
        out = []
        for b in db.scalars(stmt).all():
            price = ""
            if b.price_min is not None or b.price_max is not None:
                price = f"{money(b.price_min) or '?'} - {money(b.price_max) or '?'} {b.currency}"
            out.append((b.id, b.name, price or "品牌", iso(b.updated_at)))
            _ = out[-1]
        return out
    if entity_type == "purchase":
        stmt = select(Purchase).where(
            _text_conds(Purchase, [Purchase.item_name, Purchase.note, Purchase.fit_note], pattern, "purchase")
        )
        stmt = _apply_common(stmt, Purchase, "purchase", tag_id, favorite)
        out = []
        brand_names = {b.id: b.name for b in db.scalars(select(Brand)).all()}
        for p in db.scalars(stmt).all():
            out.append(
                (
                    p.id,
                    p.item_name,
                    f"{brand_names.get(p.brand_id, '')} · {iso_date(p.purchased_at)} · {p.size_label}",
                    iso(p.updated_at),
                )
            )
        return out
    if entity_type == "wishlist":
        stmt = select(WishlistItem).where(
            _text_conds(WishlistItem, [WishlistItem.name, WishlistItem.note], pattern, "wishlist")
        )
        stmt = _apply_common(stmt, WishlistItem, "wishlist", tag_id, favorite)
        out = []
        for w in db.scalars(stmt).all():
            out.append((w.id, w.name, w.status, iso(w.updated_at)))
        return out
    if entity_type == "subscription":
        stmt = select(Subscription).where(
            _text_conds(
                Subscription,
                [Subscription.service_name, Subscription.plan, Subscription.account_label, Subscription.note],
                pattern,
                "subscription",
            )
        )
        stmt = _apply_common(stmt, Subscription, "subscription", tag_id, favorite)
        out = []
        for s in db.scalars(stmt).all():
            out.append(
                (
                    s.id,
                    s.service_name,
                    f"{money(s.amount)} {s.currency} · {s.billing_cycle} · {iso_date(s.next_renewal_date)}",
                    iso(s.updated_at),
                )
            )
        return out
    if entity_type == "asset":
        stmt = select(Asset).where(
            _text_conds(
                Asset,
                [Asset.name, Asset.manufacturer, Asset.model, Asset.location, Asset.note],
                pattern,
                "asset",
            )
        )
        stmt = _apply_common(stmt, Asset, "asset", tag_id, favorite)
        return [
            (a.id, a.name, " · ".join(x for x in [a.manufacturer, a.model, a.location] if x), iso(a.updated_at))
            for a in db.scalars(stmt).all()
        ]
    if entity_type == "document":
        stmt = select(Document).where(
            _text_conds(Document, [Document.name, Document.location, Document.note], pattern, "document")
        )
        stmt = _apply_common(stmt, Document, "document", tag_id, favorite)
        return [
            (d.id, d.name, f"{d.doc_type} · {iso_date(d.expires_on) or ''}".strip(" ·"), iso(d.updated_at))
            for d in db.scalars(stmt).all()
        ]
    if entity_type == "insurance":
        stmt = select(InsurancePolicy).where(
            _text_conds(
                InsurancePolicy, [InsurancePolicy.name, InsurancePolicy.insurer, InsurancePolicy.note], pattern, "insurance"
            )
        )
        stmt = _apply_common(stmt, InsurancePolicy, "insurance", tag_id, favorite)
        return [
            (p.id, p.name, f"{p.insurer or ''} · {iso_date(p.expires_on) or ''}".strip(" ·"), iso(p.updated_at))
            for p in db.scalars(stmt).all()
        ]
    if entity_type == "vault_item":
        stmt = select(VaultItem).where(
            _text_conds(VaultItem, [VaultItem.name, VaultItem.account_label, VaultItem.url], pattern, "vault_item")
        )
        stmt = _apply_common(stmt, VaultItem, "vault_item", tag_id, favorite)
        return [
            (v.id, v.name, f"仅元数据 · {v.account_label or ''}".strip(" ·"), iso(v.updated_at))
            for v in db.scalars(stmt).all()
        ]
    if entity_type == "todo":
        stmt = select(Todo).where(_text_conds(Todo, [Todo.title, Todo.note], pattern, "todo"))
        stmt = _apply_common(stmt, Todo, "todo", tag_id, favorite)
        return [(t.id, t.title, t.status, iso(t.updated_at)) for t in db.scalars(stmt).all()]
    return []


@router.get("/search")
def search(
    q: str = Query(min_length=1, max_length=100),
    types: str | None = None,
    tag_id: str | None = None,
    favorite: bool | None = None,
    sort: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    text = q.strip()
    if not text:
        raise validation_error("搜索关键词不能为空")
    offset, limit = _paginate_args(page, page_size)
    if types:
        selected = [t.strip() for t in types.split(",") if t.strip()]
        if not selected or any(t not in ENTITY_TYPES for t in selected):
            raise validation_error("types 取值不合法")
    else:
        selected = list(ENTITY_TYPES)
    if sort and sort not in ("-updated_at", "updated_at"):
        raise validation_error("排序字段不合法")
    pattern = f"%{escape_like(text)}%"
    combined: list[dict] = []
    for entity_type in selected:
        rows = _search_type(db, entity_type, pattern, tag_id, favorite)
        ids = [r[0] for r in rows]
        tags_map = tags_for_entities(db, entity_type, ids)
        favs = favorite_ids(db, entity_type, ids)
        for entity_id, title, subtitle, updated_at in rows:
            combined.append(
                {
                    "entity_type": entity_type,
                    "entity_id": str(entity_id),
                    "title": title,
                    "subtitle": subtitle,
                    "tags": tags_map.get(entity_id, []),
                    "is_favorite": entity_id in favs,
                    "link": entity_link(entity_type, entity_id),
                    "updated_at": updated_at,
                    "_sort": updated_at or "",
                }
            )
    reverse = sort != "updated_at"
    combined.sort(key=lambda r: r["_sort"], reverse=reverse)
    total = len(combined)
    page_rows = combined[offset : offset + limit]
    for row in page_rows:
        row.pop("_sort", None)
    return page_result(page_rows, total, page, page_size)
