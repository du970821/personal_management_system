from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import AuthContext, get_ctx
from ..errors import conflict, not_found, validation_error
from ..models import (
    utcnow,
    ENTITY_MODEL_MAP,
    ENTITY_TYPES,
    Favorite,
    Tag,
    Tagging,
    Todo,
)
from ..schemas import TodoCreate, TodoUpdate, TagCreate, TagLinksRequest, TagUpdate
from ..serializers import (
    cancel_source_jobs,
    cleanup_entity_refs,
    ensure_entity,
    entity_link,
    entity_tags,
    entity_title,
    favorite_ids,
    get_owned,
    iso,
    page_result,
    parse_uuid,
    serialize_tag,
    serialize_todo,
    tags_for_entities,
)
from .wardrobe import _apply_sort, _paginate_args, escape_like

router = APIRouter(tags=["todos-tags-favorites"])


# ---------------- Todos ----------------


@router.get("/todos")
def list_todos(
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
    if status and status not in ("open", "done", "cancelled"):
        raise validation_error("状态取值不合法")
    stmt = select(Todo)
    count_stmt = select(func.count(Todo.id))
    conds = [Todo.user_id == user_id]
    if status:
        conds.append(Todo.status == status)
    if q and q.strip():
        pattern = f"%{escape_like(q.strip())}%"
        conds.append(or_(Todo.title.ilike(pattern, escape="\\"), Todo.note.ilike(pattern, escape="\\")))
    if due_before:
        conds.append(Todo.due_at <= datetime.combine(due_before, datetime.max.time(), tzinfo=timezone.utc))
    if tag_id:
        tid = parse_uuid(tag_id)
        if tid is None:
            raise validation_error("tag_id 不合法")
        conds.append(
            Todo.id.in_(
                select(Tagging.entity_id).where(
                    Tagging.user_id == user_id,
                    Tagging.entity_type == "todo",
                    Tagging.tag_id == tid,
                )
            )
        )
    if favorite is not None:
        sub = select(Favorite.entity_id).where(
            Favorite.user_id == user_id, Favorite.entity_type == "todo"
        )
        conds.append(Todo.id.in_(sub) if favorite else Todo.id.not_in(sub))
    for c in conds:
        stmt = stmt.where(c)
        count_stmt = count_stmt.where(c)
    total = int(db.scalar(count_stmt) or 0)
    stmt = _apply_sort(
        stmt,
        Todo,
        sort,
        {
            "due_at": Todo.due_at,
            "remind_at": Todo.remind_at,
            "created_at": Todo.created_at,
            "updated_at": Todo.updated_at,
            "priority": Todo.priority,
        },
        "due_at",
    ).offset(offset).limit(limit)
    rows = db.scalars(stmt).all()
    ids = [r.id for r in rows]
    tags_map = tags_for_entities(db, user_id, "todo", ids)
    favs = favorite_ids(db, user_id, "todo", ids)
    return page_result(
        [serialize_todo(db, r, tags=tags_map.get(r.id, []), fav=r.id in favs) for r in rows],
        total,
        page,
        page_size,
    )


@router.post("/todos", status_code=201)
def create_todo(payload: TodoCreate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    data = payload.model_dump()
    if data["status"] == "done":
        data["completed_at"] = utcnow()
    item = Todo(user_id=ctx.user.id, **data)
    db.add(item)
    db.commit()
    return serialize_todo(db, item)


def _get_todo(db: Session, todo_id: str, user_id) -> Todo:
    uid = parse_uuid(todo_id)
    item = db.scalars(select(Todo).where(Todo.id == uid, Todo.user_id == user_id)).first() if uid else None
    if item is None:
        raise not_found("待办不存在")
    return item


@router.get("/todos/{todo_id}")
def get_todo(todo_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    return serialize_todo(db, _get_todo(db, todo_id, ctx.user.id))


@router.patch("/todos/{todo_id}")
def update_todo(todo_id: str, payload: TodoUpdate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    item = _get_todo(db, todo_id, ctx.user.id)
    data = payload.model_dump(exclude_unset=True)
    changed_reminder = False
    if "status" in data:
        if data["status"] == "done" and item.status != "done":
            item.completed_at = utcnow()
        elif data["status"] != "done":
            item.completed_at = None
        if data["status"] != "open" or item.status != "open":
            changed_reminder = True
    if "remind_at" in data and data["remind_at"] != item.remind_at:
        changed_reminder = True
    for k, v in data.items():
        setattr(item, k, v)
    if changed_reminder:
        cancel_source_jobs(db, ctx.user.id, "todo", item.id)
    db.commit()
    return serialize_todo(db, item)


@router.delete("/todos/{todo_id}", status_code=204)
def delete_todo(todo_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    item = _get_todo(db, todo_id, ctx.user.id)
    cancel_source_jobs(db, ctx.user.id, "todo", item.id)
    cleanup_entity_refs(db, ctx.user.id, "todo", item.id)
    db.delete(item)
    db.commit()
    return Response(status_code=204)


# ---------------- Tags ----------------


@router.get("/tags")
def list_tags(request: Request, q: str | None = Query(default=None, max_length=100), db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    stmt = select(Tag).where(Tag.user_id == ctx.user.id).order_by(Tag.name)
    if q and q.strip():
        pattern = f"%{escape_like(q.strip())}%"
        stmt = stmt.where(Tag.name.ilike(pattern, escape="\\"))
    return {"items": [serialize_tag(t) for t in db.scalars(stmt).all()]}


@router.post("/tags", status_code=201)
def create_tag(payload: TagCreate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    existing = db.scalars(
        select(Tag).where(Tag.user_id == ctx.user.id, func.lower(Tag.name) == payload.name.lower())
    ).first()
    if existing:
        raise conflict("标签名称已存在")
    tag = Tag(user_id=ctx.user.id, name=payload.name, color=payload.color)
    db.add(tag)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("标签名称已存在")
    return serialize_tag(tag)


@router.patch("/tags/{tag_id}")
def update_tag(tag_id: str, payload: TagUpdate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    tag = get_owned(db, Tag, tag_id, ctx.user.id, message="标签不存在")
    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        existing = db.scalars(
            select(Tag).where(
                Tag.user_id == ctx.user.id,
                func.lower(Tag.name) == data["name"].lower(),
                Tag.id != tag.id,
            )
        ).first()
        if existing:
            raise conflict("标签名称已存在")
    for k, v in data.items():
        setattr(tag, k, v)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("标签名称已存在")
    return serialize_tag(tag)


@router.delete("/tags/{tag_id}", status_code=204)
def delete_tag(tag_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    tag = get_owned(db, Tag, tag_id, ctx.user.id, message="标签不存在")
    db.delete(tag)
    db.commit()
    return Response(status_code=204)


@router.put("/tags/links")
def replace_tag_links(payload: TagLinksRequest, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    user_id = ctx.user.id
    if payload.entity_type not in ENTITY_TYPES:
        raise validation_error("entity_type 不合法")
    entity = ensure_entity(db, user_id, payload.entity_type, payload.entity_id)
    unique = list(dict.fromkeys(payload.tag_ids))
    if unique:
        found = set(
            db.scalars(select(Tag.id).where(Tag.id.in_(unique), Tag.user_id == user_id)).all()
        )
        if len(found) != len(unique):
            raise not_found("标签不存在")
    db.query(Tagging).filter(
        Tagging.user_id == user_id,
        Tagging.entity_type == payload.entity_type,
        Tagging.entity_id == entity.id,
    ).delete(synchronize_session=False)
    for tid in unique:
        db.add(Tagging(user_id=user_id, tag_id=tid, entity_type=payload.entity_type, entity_id=entity.id))
    db.commit()
    tags = db.scalars(
        select(Tag)
        .join(Tagging, Tagging.tag_id == Tag.id)
        .where(
            Tag.user_id == user_id,
            Tagging.user_id == user_id,
            Tagging.entity_type == payload.entity_type,
            Tagging.entity_id == entity.id,
        )
        .order_by(Tag.name)
    ).all()
    return {
        "entity_type": payload.entity_type,
        "entity_id": str(entity.id),
        "tags": [serialize_tag(t) for t in tags],
    }


# ---------------- Favorites ----------------


@router.get("/favorites")
def list_favorites(
    request: Request,
    entity_type: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    ctx: AuthContext = get_ctx(request)
    user_id = ctx.user.id
    offset, limit = _paginate_args(page, page_size)
    if entity_type is not None and entity_type not in ENTITY_TYPES:
        raise validation_error("entity_type 不合法")
    stmt = select(Favorite).where(Favorite.user_id == user_id)
    count_stmt = select(func.count()).select_from(Favorite).where(Favorite.user_id == user_id)
    if entity_type:
        stmt = stmt.where(Favorite.entity_type == entity_type)
        count_stmt = count_stmt.where(Favorite.entity_type == entity_type)
    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(
        stmt.order_by(Favorite.created_at.desc()).offset(offset).limit(limit)
    ).all()
    items = []
    cleaned = False
    for fav in rows:
        try:
            title, subtitle, link = entity_title(db, user_id, fav.entity_type, fav.entity_id)
        except KeyError:
            cleanup_entity_refs(db, user_id, fav.entity_type, fav.entity_id)
            cleaned = True
            continue
        items.append(
            {
                "entity_type": fav.entity_type,
                "entity_id": str(fav.entity_id),
                "title": title,
                "subtitle": subtitle,
                "link": link,
                "created_at": iso(fav.created_at),
            }
        )
    db.commit()
    if cleaned:
        total = int(db.scalar(count_stmt) or 0)
    return page_result(items, total, page, page_size)


@router.put("/favorites/{entity_type}/{entity_id}", status_code=204)
def add_favorite(entity_type: str, entity_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    user_id = ctx.user.id
    if entity_type not in ENTITY_TYPES:
        raise validation_error("entity_type 不合法")
    entity = ensure_entity(db, user_id, entity_type, entity_id)
    existing = db.get(
        Favorite,
        {"user_id": user_id, "entity_type": entity_type, "entity_id": entity.id},
    )
    if existing is None:
        db.add(Favorite(user_id=user_id, entity_type=entity_type, entity_id=entity.id))
        db.commit()
    return Response(status_code=204)


@router.delete("/favorites/{entity_type}/{entity_id}", status_code=204)
def remove_favorite(entity_type: str, entity_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    if entity_type not in ENTITY_TYPES:
        raise validation_error("entity_type 不合法")
    uid = parse_uuid(entity_id)
    if uid is None:
        return Response(status_code=204)
    db.query(Favorite).filter(
        Favorite.user_id == ctx.user.id,
        Favorite.entity_type == entity_type,
        Favorite.entity_id == uid,
    ).delete(synchronize_session=False)
    db.commit()
    return Response(status_code=204)
