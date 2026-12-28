from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import AuthContext, get_ctx
from ..errors import conflict, not_found, validation_error
from ..models import (
    CATEGORIES,
    Brand,
    BrandStore,
    Favorite,
    Purchase,
    SizeProfile,
    Tagging,
    WishlistItem,
)
from ..schemas import (
    BrandCreate,
    BrandStoreCreate,
    BrandStoreUpdate,
    BrandUpdate,
    PurchaseCreate,
    PurchaseUpdate,
    SizeProfileUpsert,
    WishlistConvertRequest,
    WishlistItemCreate,
    WishlistItemUpdate,
)
from ..serializers import (
    cleanup_entity_refs,
    entity_tags,
    favorite_ids,
    get_owned,
    page_result,
    serialize_brand,
    serialize_purchase,
    serialize_size,
    serialize_store,
    serialize_wishlist,
    tags_for_entities,
)

router = APIRouter(tags=["wardrobe"])


def escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _apply_sort(stmt, model, sort: str | None, allowed: dict[str, object], default: str):
    key = (sort or default).strip()
    desc = key.startswith("-")
    field = key[1:] if desc else key
    if field not in allowed:
        field = default.lstrip("-")
        desc = default.startswith("-")
    column = allowed[field]
    return stmt.order_by(column.desc() if desc else column.asc(), model.created_at.desc())


def _paginate_args(page: int, page_size: int):
    if page < 1:
        raise validation_error("page 必须大于等于 1")
    if page_size < 1 or page_size > 100:
        raise validation_error("page_size 范围 1-100")
    return (page - 1) * page_size, page_size


# ---------------- Brands ----------------


@router.get("/brands")
def list_brands(
    request: Request,
    q: str | None = Query(default=None, max_length=100),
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
    stmt = select(Brand)
    count_stmt = select(func.count(Brand.id))
    conds = [Brand.user_id == user_id]
    if q and q.strip():
        from ..models import Tag

        pattern = f"%{escape_like(q.strip())}%"
        tag_sub = (
            select(Tagging.entity_id)
            .join(Tag, Tag.id == Tagging.tag_id)
            .where(
                Tagging.user_id == user_id,
                Tag.user_id == user_id,
                Tagging.entity_type == "brand",
                Tag.name.ilike(pattern, escape="\\"),
            )
        )
        conds.append(
            or_(
                Brand.name.ilike(pattern, escape="\\"),
                Brand.notes.ilike(pattern, escape="\\"),
                Brand.id.in_(tag_sub),
            )
        )
    if tag_id:
        from ..serializers import parse_uuid

        tid = parse_uuid(tag_id)
        if tid is None:
            raise validation_error("tag_id 不合法")
        conds.append(
            Brand.id.in_(
                select(Tagging.entity_id).where(
                    Tagging.user_id == user_id,
                    Tagging.entity_type == "brand",
                    Tagging.tag_id == tid,
                )
            )
        )
    if favorite is not None:
        sub = select(Favorite.entity_id).where(
            Favorite.user_id == user_id, Favorite.entity_type == "brand"
        )
        conds.append(Brand.id.in_(sub) if favorite else Brand.id.not_in(sub))
    for c in conds:
        stmt = stmt.where(c)
        count_stmt = count_stmt.where(c)
    total = int(db.scalar(count_stmt) or 0)
    stmt = _apply_sort(
        stmt,
        Brand,
        sort,
        {
            "name": Brand.name,
            "created_at": Brand.created_at,
            "updated_at": Brand.updated_at,
            "price_min": Brand.price_min,
            "price_max": Brand.price_max,
        },
        "-updated_at",
    ).offset(offset).limit(limit)
    brands = db.scalars(stmt).all()
    ids = [b.id for b in brands]
    tags_map = tags_for_entities(db, user_id, "brand", ids)
    favs = favorite_ids(db, user_id, "brand", ids)
    items = [
        serialize_brand(db, b, tags=tags_map.get(b.id, []), fav=b.id in favs) for b in brands
    ]
    return page_result(items, total, page, page_size)


@router.post("/brands", status_code=201)
def create_brand(payload: BrandCreate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    user_id = ctx.user.id
    existing = db.scalars(
        select(Brand).where(Brand.user_id == user_id, func.lower(Brand.name) == payload.name.lower())
    ).first()
    if existing:
        raise conflict("品牌名称已存在")
    if payload.price_min is not None and payload.price_max is not None and payload.price_min > payload.price_max:
        raise validation_error("最低价不能高于最高价")
    brand = Brand(user_id=user_id, **payload.model_dump())
    db.add(brand)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("品牌名称已存在")
    return serialize_brand(db, brand)


@router.get("/brands/{brand_id}")
def get_brand(brand_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    brand = get_owned(db, Brand, brand_id, ctx.user.id, message="品牌不存在")
    return serialize_brand(db, brand)


@router.patch("/brands/{brand_id}")
def update_brand(brand_id: str, payload: BrandUpdate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    user_id = ctx.user.id
    brand = get_owned(db, Brand, brand_id, user_id, message="品牌不存在")
    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        existing = db.scalars(
            select(Brand).where(
                Brand.user_id == user_id,
                func.lower(Brand.name) == data["name"].lower(),
                Brand.id != brand.id,
            )
        ).first()
        if existing:
            raise conflict("品牌名称已存在")
    new_min = data.get("price_min", brand.price_min)
    new_max = data.get("price_max", brand.price_max)
    if new_min is not None and new_max is not None and new_min > new_max:
        raise validation_error("最低价不能高于最高价")
    for k, v in data.items():
        setattr(brand, k, v)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("品牌名称已存在")
    return serialize_brand(db, brand)


@router.delete("/brands/{brand_id}", status_code=204)
def delete_brand(brand_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    user_id = ctx.user.id
    brand = get_owned(db, Brand, brand_id, user_id, message="品牌不存在")
    has_purchase = db.scalar(
        select(func.count(Purchase.id)).where(Purchase.brand_id == brand.id, Purchase.user_id == user_id)
    )
    if has_purchase:
        raise conflict("存在购买记录，不能删除该品牌")
    cleanup_entity_refs(db, user_id, "brand", brand.id)
    db.delete(brand)
    db.commit()
    return Response(status_code=204)


@router.post("/brands/{brand_id}/stores", status_code=201)
def add_store(brand_id: str, payload: BrandStoreCreate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    brand = get_owned(db, Brand, brand_id, ctx.user.id, message="品牌不存在")
    store = BrandStore(brand_id=brand.id, **payload.model_dump())
    db.add(store)
    db.commit()
    return serialize_store(store)


@router.patch("/brands/{brand_id}/stores/{store_id}")
def update_store(brand_id: str, store_id: str, payload: BrandStoreUpdate, request: Request, db: Session = Depends(get_db)):
    from ..serializers import parse_uuid

    ctx: AuthContext = get_ctx(request)
    sid = parse_uuid(store_id)
    brand = get_owned(db, Brand, brand_id, ctx.user.id, message="品牌不存在")
    store = db.get(BrandStore, sid) if sid else None
    if store is None or store.brand_id != brand.id:
        raise not_found("店铺链接不存在")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(store, k, v)
    db.commit()
    return serialize_store(store)


@router.delete("/brands/{brand_id}/stores/{store_id}", status_code=204)
def delete_store(brand_id: str, store_id: str, request: Request, db: Session = Depends(get_db)):
    from ..serializers import parse_uuid

    ctx: AuthContext = get_ctx(request)
    sid = parse_uuid(store_id)
    brand = get_owned(db, Brand, brand_id, ctx.user.id, message="品牌不存在")
    store = db.get(BrandStore, sid) if sid else None
    if store is None or store.brand_id != brand.id:
        raise not_found("店铺链接不存在")
    db.delete(store)
    db.commit()
    return Response(status_code=204)


@router.put("/brands/{brand_id}/sizes/{category}")
def upsert_size(brand_id: str, category: str, payload: SizeProfileUpsert, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    brand = get_owned(db, Brand, brand_id, ctx.user.id, message="品牌不存在")
    if category not in CATEGORIES:
        raise validation_error("品类取值不合法")
    size = db.scalars(
        select(SizeProfile).where(SizeProfile.brand_id == brand.id, SizeProfile.category == category)
    ).first()
    if size is None:
        size = SizeProfile(brand_id=brand.id, category=category, **payload.model_dump())
        db.add(size)
    else:
        for k, v in payload.model_dump().items():
            setattr(size, k, v)
    db.commit()
    return serialize_size(size)


@router.delete("/brands/{brand_id}/sizes/{category}", status_code=204)
def delete_size(brand_id: str, category: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    brand = get_owned(db, Brand, brand_id, ctx.user.id, message="品牌不存在")
    size = db.scalars(
        select(SizeProfile).where(SizeProfile.brand_id == brand.id, SizeProfile.category == category)
    ).first()
    if size is None:
        raise not_found("尺码档案不存在")
    db.delete(size)
    db.commit()
    return Response(status_code=204)


# ---------------- Purchases ----------------


@router.get("/purchases")
def list_purchases(
    request: Request,
    brand_id: str | None = None,
    category: str | None = None,
    q: str | None = Query(default=None, max_length=100),
    tag_id: str | None = None,
    favorite: bool | None = None,
    purchased_from: date | None = None,
    purchased_to: date | None = None,
    sort: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    from ..serializers import parse_uuid

    ctx: AuthContext = get_ctx(request)
    user_id = ctx.user.id
    offset, limit = _paginate_args(page, page_size)
    if purchased_from and purchased_to and purchased_from > purchased_to:
        raise validation_error("开始日期不能晚于结束日期")
    if category is not None and category not in CATEGORIES:
        raise validation_error("品类取值不合法")
    stmt = select(Purchase)
    count_stmt = select(func.count(Purchase.id))
    conds = [Purchase.user_id == user_id]
    if brand_id:
        bid = parse_uuid(brand_id)
        if bid is None:
            raise validation_error("brand_id 不合法")
        conds.append(Purchase.brand_id == bid)
    if category:
        conds.append(Purchase.category == category)
    if q and q.strip():
        pattern = f"%{escape_like(q.strip())}%"
        conds.append(
            or_(
                Purchase.item_name.ilike(pattern, escape="\\"),
                Purchase.note.ilike(pattern, escape="\\"),
                Purchase.fit_note.ilike(pattern, escape="\\"),
            )
        )
    if tag_id:
        tid = parse_uuid(tag_id)
        if tid is None:
            raise validation_error("tag_id 不合法")
        conds.append(
            Purchase.id.in_(
                select(Tagging.entity_id).where(
                    Tagging.user_id == user_id,
                    Tagging.entity_type == "purchase",
                    Tagging.tag_id == tid,
                )
            )
        )
    if favorite is not None:
        sub = select(Favorite.entity_id).where(
            Favorite.user_id == user_id, Favorite.entity_type == "purchase"
        )
        conds.append(Purchase.id.in_(sub) if favorite else Purchase.id.not_in(sub))
    if purchased_from:
        conds.append(Purchase.purchased_at >= purchased_from)
    if purchased_to:
        conds.append(Purchase.purchased_at <= purchased_to)
    for c in conds:
        stmt = stmt.where(c)
        count_stmt = count_stmt.where(c)
    total = int(db.scalar(count_stmt) or 0)
    stmt = _apply_sort(
        stmt,
        Purchase,
        sort,
        {
            "purchased_at": Purchase.purchased_at,
            "created_at": Purchase.created_at,
            "updated_at": Purchase.updated_at,
            "price": Purchase.price,
            "fit_rating": Purchase.fit_rating,
        },
        "-purchased_at",
    ).offset(offset).limit(limit)
    rows = db.scalars(stmt).all()
    ids = [r.id for r in rows]
    brand_ids = {r.brand_id for r in rows}
    brands = {b.id: b.name for b in db.scalars(select(Brand).where(Brand.id.in_(brand_ids), Brand.user_id == user_id)).all()} if brand_ids else {}
    tags_map = tags_for_entities(db, user_id, "purchase", ids)
    favs = favorite_ids(db, user_id, "purchase", ids)
    items = [
        serialize_purchase(
            db, r, brand_name=brands.get(r.brand_id, ""), tags=tags_map.get(r.id, []), fav=r.id in favs
        )
        for r in rows
    ]
    return page_result(items, total, page, page_size)


@router.post("/purchases", status_code=201)
def create_purchase(payload: PurchaseCreate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    brand = get_owned(db, Brand, payload.brand_id, ctx.user.id, message="品牌不存在")
    purchase = Purchase(user_id=ctx.user.id, **payload.model_dump())
    db.add(purchase)
    db.commit()
    return serialize_purchase(db, purchase)


@router.get("/purchases/{purchase_id}")
def get_purchase(purchase_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    p = get_owned(db, Purchase, purchase_id, ctx.user.id, message="购买记录不存在")
    return serialize_purchase(db, p)


@router.patch("/purchases/{purchase_id}")
def update_purchase(purchase_id: str, payload: PurchaseUpdate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    p = get_owned(db, Purchase, purchase_id, ctx.user.id, message="购买记录不存在")
    data = payload.model_dump(exclude_unset=True)
    if "brand_id" in data and data["brand_id"] is not None:
        get_owned(db, Brand, data["brand_id"], ctx.user.id, message="品牌不存在")
    for k, v in data.items():
        setattr(p, k, v)
    db.commit()
    return serialize_purchase(db, p)


@router.delete("/purchases/{purchase_id}", status_code=204)
def delete_purchase(purchase_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    p = get_owned(db, Purchase, purchase_id, ctx.user.id, message="购买记录不存在")
    cleanup_entity_refs(db, ctx.user.id, "purchase", p.id)
    db.delete(p)
    db.commit()
    return Response(status_code=204)


# ---------------- Wishlist ----------------


@router.get("/wishlist")
def list_wishlist(
    request: Request,
    status: str | None = None,
    brand_id: str | None = None,
    q: str | None = Query(default=None, max_length=100),
    tag_id: str | None = None,
    favorite: bool | None = None,
    sort: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    from ..serializers import parse_uuid

    ctx: AuthContext = get_ctx(request)
    user_id = ctx.user.id
    offset, limit = _paginate_args(page, page_size)
    if status and status not in ("wanted", "ordered", "acquired", "dropped"):
        raise validation_error("状态取值不合法")
    stmt = select(WishlistItem)
    count_stmt = select(func.count(WishlistItem.id))
    conds = [WishlistItem.user_id == user_id]
    if status:
        conds.append(WishlistItem.status == status)
    if brand_id:
        bid = parse_uuid(brand_id)
        if bid is None:
            raise validation_error("brand_id 不合法")
        conds.append(WishlistItem.brand_id == bid)
    if q and q.strip():
        pattern = f"%{escape_like(q.strip())}%"
        conds.append(
            or_(WishlistItem.name.ilike(pattern, escape="\\"), WishlistItem.note.ilike(pattern, escape="\\"))
        )
    if tag_id:
        tid = parse_uuid(tag_id)
        if tid is None:
            raise validation_error("tag_id 不合法")
        conds.append(
            WishlistItem.id.in_(
                select(Tagging.entity_id).where(
                    Tagging.user_id == user_id,
                    Tagging.entity_type == "wishlist",
                    Tagging.tag_id == tid,
                )
            )
        )
    if favorite is not None:
        sub = select(Favorite.entity_id).where(
            Favorite.user_id == user_id, Favorite.entity_type == "wishlist"
        )
        conds.append(WishlistItem.id.in_(sub) if favorite else WishlistItem.id.not_in(sub))
    for c in conds:
        stmt = stmt.where(c)
        count_stmt = count_stmt.where(c)
    total = int(db.scalar(count_stmt) or 0)
    stmt = _apply_sort(
        stmt,
        WishlistItem,
        sort,
        {
            "created_at": WishlistItem.created_at,
            "updated_at": WishlistItem.updated_at,
            "priority": WishlistItem.priority,
            "target_price": WishlistItem.target_price,
        },
        "-created_at",
    ).offset(offset).limit(limit)
    rows = db.scalars(stmt).all()
    ids = [r.id for r in rows]
    brand_ids = {r.brand_id for r in rows if r.brand_id}
    brands = {b.id: b.name for b in db.scalars(select(Brand).where(Brand.id.in_(brand_ids), Brand.user_id == user_id)).all()} if brand_ids else {}
    tags_map = tags_for_entities(db, user_id, "wishlist", ids)
    favs = favorite_ids(db, user_id, "wishlist", ids)
    items = [
        serialize_wishlist(
            db,
            r,
            brand_name=brands.get(r.brand_id) if r.brand_id else None,
            tags=tags_map.get(r.id, []),
            fav=r.id in favs,
        )
        for r in rows
    ]
    return page_result(items, total, page, page_size)


@router.post("/wishlist", status_code=201)
def create_wishlist(payload: WishlistItemCreate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    if payload.brand_id is not None:
        get_owned(db, Brand, payload.brand_id, ctx.user.id, message="品牌不存在")
    item = WishlistItem(user_id=ctx.user.id, **payload.model_dump())
    db.add(item)
    db.commit()
    return serialize_wishlist(db, item)


@router.get("/wishlist/{item_id}")
def get_wishlist(item_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    item = get_owned(db, WishlistItem, item_id, ctx.user.id, message="愿望单条目不存在")
    return serialize_wishlist(db, item)


@router.patch("/wishlist/{item_id}")
def update_wishlist(item_id: str, payload: WishlistItemUpdate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    item = get_owned(db, WishlistItem, item_id, ctx.user.id, message="愿望单条目不存在")
    data = payload.model_dump(exclude_unset=True)
    if "brand_id" in data and data["brand_id"] is not None:
        get_owned(db, Brand, data["brand_id"], ctx.user.id, message="品牌不存在")
    for k, v in data.items():
        setattr(item, k, v)
    db.commit()
    return serialize_wishlist(db, item)


@router.delete("/wishlist/{item_id}", status_code=204)
def delete_wishlist(item_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    item = get_owned(db, WishlistItem, item_id, ctx.user.id, message="愿望单条目不存在")
    cleanup_entity_refs(db, ctx.user.id, "wishlist", item.id)
    db.delete(item)
    db.commit()
    return Response(status_code=204)


@router.post("/wishlist/{item_id}/convert", status_code=201)
def convert_wishlist(item_id: str, payload: WishlistConvertRequest, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    user_id = ctx.user.id
    item = get_owned(db, WishlistItem, item_id, user_id, message="愿望单条目不存在")
    if item.status not in ("wanted", "ordered"):
        raise conflict("该愿望单条目当前状态不可转换")
    brand_id = payload.brand_id or item.brand_id
    if brand_id is None:
        raise validation_error("愿望单缺少品牌，请选择品牌")
    brand = get_owned(db, Brand, brand_id, user_id, message="品牌不存在")
    size_label = payload.size_label if payload.size_label is not None else item.size_label
    if not size_label or not size_label.strip():
        raise validation_error("购买尺码不能为空")
    purchase = Purchase(
        user_id=user_id,
        brand_id=brand.id,
        item_name=item.name,
        category=item.category,
        size_label=size_label.strip(),
        price=payload.price if payload.price is not None else item.target_price,
        currency=item.currency,
        purchased_at=payload.purchased_at,
        source_url=item.url,
        fit_rating=payload.fit_rating,
        fit_note=payload.fit_note,
    )
    db.add(purchase)
    item.status = "acquired"
    db.commit()
    return {"purchase": serialize_purchase(db, purchase), "wishlist_item": serialize_wishlist(db, item)}
