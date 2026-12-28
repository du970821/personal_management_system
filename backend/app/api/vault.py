from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import AuthContext, enforce_rate_limit, get_ctx, require_step_up
from ..errors import APIError, VaultDecryptFailed, VaultKeyUnavailable, not_found, validation_error
from ..models import Favorite, Tag, Tagging, VaultItem
from ..schemas import VaultItemCreate, VaultItemUpdate
from ..security.crypto import VaultCrypto
from ..serializers import (
    audit,
    cleanup_entity_refs,
    favorite_ids,
    iso,
    page_result,
    parse_uuid,
    serialize_vault_public,
    tags_for_entities,
)
from .wardrobe import _apply_sort, _paginate_args, escape_like

router = APIRouter(prefix="/vault", tags=["vault"])


def _get_item(db: Session, user_id, item_id: str) -> VaultItem:
    uid = parse_uuid(item_id)
    item = db.get(VaultItem, uid) if uid else None
    if item is None or item.user_id != user_id:
        raise not_found("保险库条目不存在")
    return item


def _validate_tag_ids(db: Session, user_id, tag_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    if not tag_ids:
        return []
    unique = list(dict.fromkeys(tag_ids))
    found = set(db.scalars(select(Tag.id).where(Tag.id.in_(unique), Tag.user_id == user_id)).all())
    if len(found) != len(unique):
        raise not_found("标签不存在")
    return unique


def _replace_tags(db: Session, user_id, entity_id: uuid.UUID, tag_ids: list[uuid.UUID]) -> None:
    db.query(Tagging).filter(
        Tagging.user_id == user_id,
        Tagging.entity_type == "vault_item",
        Tagging.entity_id == entity_id,
    ).delete(synchronize_session=False)
    for tid in tag_ids:
        db.add(Tagging(user_id=user_id, tag_id=tid, entity_type="vault_item", entity_id=entity_id))


@router.get("/items")
def list_vault_items(
    request: Request,
    item_type: str | None = None,
    q: str | None = Query(default=None, max_length=100),
    tag_id: str | None = None,
    favorite: bool | None = None,
    sort: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    ctx: AuthContext = get_ctx(request)
    offset, limit = _paginate_args(page, page_size)
    if item_type and item_type not in ("api_key", "password", "ssh_key", "recovery_codes", "other"):
        raise validation_error("类型取值不合法")
    stmt = select(VaultItem).where(VaultItem.user_id == ctx.user.id)
    count_stmt = select(func.count(VaultItem.id)).where(VaultItem.user_id == ctx.user.id)
    conds = []
    if item_type:
        conds.append(VaultItem.item_type == item_type)
    if q and q.strip():
        pattern = f"%{escape_like(q.strip())}%"
        conds.append(
            or_(
                VaultItem.name.ilike(pattern, escape="\\"),
                VaultItem.account_label.ilike(pattern, escape="\\"),
                VaultItem.url.ilike(pattern, escape="\\"),
            )
        )
    if tag_id:
        tid = parse_uuid(tag_id)
        if tid is None:
            raise validation_error("tag_id 不合法")
        conds.append(
            VaultItem.id.in_(
                select(Tagging.entity_id).where(
                    Tagging.user_id == ctx.user.id,
                    Tagging.entity_type == "vault_item",
                    Tagging.tag_id == tid,
                )
            )
        )
    if favorite is not None:
        sub = select(Favorite.entity_id).where(
            Favorite.user_id == ctx.user.id, Favorite.entity_type == "vault_item"
        )
        conds.append(VaultItem.id.in_(sub) if favorite else VaultItem.id.not_in(sub))
    for c in conds:
        stmt = stmt.where(c)
        count_stmt = count_stmt.where(c)
    total = int(db.scalar(count_stmt) or 0)
    stmt = _apply_sort(
        stmt,
        VaultItem,
        sort,
        {
            "name": VaultItem.name,
            "created_at": VaultItem.created_at,
            "updated_at": VaultItem.updated_at,
            "last_revealed_at": VaultItem.last_revealed_at,
        },
        "-updated_at",
    ).offset(offset).limit(limit)
    rows = db.scalars(stmt).all()
    ids = [r.id for r in rows]
    tags_map = tags_for_entities(db, ctx.user.id, "vault_item", ids)
    favs = favorite_ids(db, ctx.user.id, "vault_item", ids)
    return page_result(
        [serialize_vault_public(db, r, tags=tags_map.get(r.id, []), fav=r.id in favs) for r in rows],
        total,
        page,
        page_size,
    )


@router.post("/items", status_code=201)
def create_vault_item(payload: VaultItemCreate, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    require_step_up(ctx)
    settings = get_settings()
    crypto = VaultCrypto.from_settings(settings)
    tag_ids = _validate_tag_ids(db, ctx.user.id, payload.tag_ids or [])
    item_id = uuid.uuid4()
    try:
        enc = crypto.encrypt_payload(
            item_id=str(item_id),
            user_id=str(ctx.user.id),
            secret=payload.secret,
            note=payload.note,
        )
    except VaultKeyUnavailable:
        raise APIError(503, "VAULT_KEY_UNAVAILABLE", "主密钥版本不可用")
    item = VaultItem(
        id=item_id,
        user_id=ctx.user.id,
        name=payload.name,
        item_type=payload.item_type,
        account_label=payload.account_label,
        url=payload.url,
        has_note=enc.has_note,
        ciphertext=enc.ciphertext,
        nonce=enc.nonce,
        wrapped_dek=enc.wrapped_dek,
        dek_nonce=enc.dek_nonce,
        key_version=enc.key_version,
        alg="AES-256-GCM",
        payload_version=1,
    )
    db.add(item)
    for tid in tag_ids:
        db.add(Tagging(user_id=ctx.user.id, tag_id=tid, entity_type="vault_item", entity_id=item.id))
    audit(
        db,
        "vault_create",
        user_id=ctx.user.id,
        session_id=ctx.session.id,
        entity_type="vault_item",
        entity_id=item.id,
        request=request,
        metadata={"item_type": item.item_type},
    )
    db.commit()
    return serialize_vault_public(db, item)


@router.get("/items/{item_id}")
def get_vault_item(item_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    item = _get_item(db, ctx.user.id, item_id)
    return serialize_vault_public(db, item)


@router.patch("/items/{item_id}")
def update_vault_item(
    item_id: str, payload: VaultItemUpdate, request: Request, db: Session = Depends(get_db)
):
    ctx: AuthContext = get_ctx(request)
    item = _get_item(db, ctx.user.id, item_id)
    data = payload.model_dump(exclude_unset=True)
    sensitive = "secret" in data or "note" in data
    if sensitive:
        require_step_up(ctx)
    if "secret" in data and data["secret"] is None:
        raise validation_error("密钥不能为空")
    if sensitive:
        settings = get_settings()
        crypto = VaultCrypto.from_settings(settings)
        try:
            current_secret, current_note = crypto.decrypt_payload(
                item_id=str(item.id),
                user_id=str(ctx.user.id),
                ciphertext=item.ciphertext,
                nonce=item.nonce,
                wrapped_dek=item.wrapped_dek,
                dek_nonce=item.dek_nonce,
                key_version=item.key_version,
                payload_version=item.payload_version,
                alg=item.alg,
            )
        except VaultKeyUnavailable:
            raise APIError(503, "VAULT_KEY_UNAVAILABLE", "主密钥版本不可用")
        except VaultDecryptFailed:
            raise APIError(500, "VAULT_DECRYPT_FAILED", "保险库数据完整性校验失败")
        new_secret = data["secret"] if "secret" in data else current_secret
        new_note = data["note"] if "note" in data else current_note
        try:
            enc = crypto.encrypt_payload(
                item_id=str(item.id),
                user_id=str(ctx.user.id),
                secret=new_secret,
                note=new_note,
            )
        except VaultKeyUnavailable:
            raise APIError(503, "VAULT_KEY_UNAVAILABLE", "主密钥版本不可用")
        item.ciphertext = enc.ciphertext
        item.nonce = enc.nonce
        item.wrapped_dek = enc.wrapped_dek
        item.dek_nonce = enc.dek_nonce
        item.key_version = enc.key_version
        item.alg = "AES-256-GCM"
        item.payload_version = 1
        item.has_note = enc.has_note
    if "tag_ids" in data:
        tag_ids = _validate_tag_ids(db, ctx.user.id, data["tag_ids"] or [])
        _replace_tags(db, ctx.user.id, item.id, tag_ids)
    for field in ("name", "item_type", "account_label", "url"):
        if field in data:
            setattr(item, field, data[field])
    audit(
        db,
        "vault_update",
        user_id=ctx.user.id,
        session_id=ctx.session.id,
        entity_type="vault_item",
        entity_id=item.id,
        request=request,
        metadata={"secret_changed": "secret" in data, "note_changed": "note" in data},
    )
    db.commit()
    return serialize_vault_public(db, item)


@router.delete("/items/{item_id}", status_code=204)
def delete_vault_item(item_id: str, request: Request, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    require_step_up(ctx)
    item = _get_item(db, ctx.user.id, item_id)
    cleanup_entity_refs(db, ctx.user.id, "vault_item", item.id)
    audit(
        db,
        "vault_delete",
        user_id=ctx.user.id,
        session_id=ctx.session.id,
        entity_type="vault_item",
        entity_id=item.id,
        request=request,
        metadata={},
    )
    db.delete(item)
    db.commit()
    return Response(status_code=204)


@router.post("/items/{item_id}/reveal")
def reveal_vault_item(item_id: str, request: Request, response: Response, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    response.headers["Cache-Control"] = "no-store"
    enforce_rate_limit(
        db,
        action="vault_reveal_attempt",
        user_id=ctx.user.id,
        limit=30,
        window_seconds=60,
        message="查看过于频繁，请稍后再试",
    )
    audit(
        db,
        "vault_reveal_attempt",
        user_id=ctx.user.id,
        session_id=ctx.session.id,
        entity_type="vault_item",
        entity_id=parse_uuid(item_id),
        request=request,
        metadata={},
    )
    db.commit()
    require_step_up(ctx)
    item = _get_item(db, ctx.user.id, item_id)
    settings = get_settings()
    crypto = VaultCrypto.from_settings(settings)
    try:
        secret, note = crypto.decrypt_payload(
            item_id=str(item.id),
            user_id=str(ctx.user.id),
            ciphertext=item.ciphertext,
            nonce=item.nonce,
            wrapped_dek=item.wrapped_dek,
            dek_nonce=item.dek_nonce,
            key_version=item.key_version,
            payload_version=item.payload_version,
            alg=item.alg,
        )
    except VaultKeyUnavailable:
        audit(
            db,
            "vault_reveal_failed",
            user_id=ctx.user.id,
            session_id=ctx.session.id,
            entity_type="vault_item",
            entity_id=item.id,
            request=request,
            metadata={"reason": "key_unavailable"},
        )
        db.commit()
        raise APIError(503, "VAULT_KEY_UNAVAILABLE", "主密钥版本不可用，请联系运维")
    except VaultDecryptFailed:
        audit(
            db,
            "vault_reveal_failed",
            user_id=ctx.user.id,
            session_id=ctx.session.id,
            entity_type="vault_item",
            entity_id=item.id,
            request=request,
            metadata={"reason": "decrypt_failed"},
        )
        db.commit()
        raise APIError(500, "VAULT_DECRYPT_FAILED", "保险库数据完整性校验失败")
    now = datetime.now(timezone.utc)
    item.last_revealed_at = now
    audit(
        db,
        "vault_reveal",
        user_id=ctx.user.id,
        session_id=ctx.session.id,
        entity_type="vault_item",
        entity_id=item.id,
        request=request,
        metadata={"auto_hide_seconds": 30},
    )
    db.commit()
    return {
        "id": str(item.id),
        "secret": secret,
        "note": note,
        "revealed_at": iso(now),
        "auto_hide_seconds": 30,
    }
