from __future__ import annotations

import sys
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select

from ..config import ConfigError, get_settings
from ..db import get_session_factory
from ..models import (
    Asset,
    Brand,
    BrandStore,
    Document,
    Favorite,
    InsurancePolicy,
    Purchase,
    SizeProfile,
    Subscription,
    Tag,
    Tagging,
    Todo,
    User,
    UserSettings,
    VaultItem,
    WishlistItem,
)
from ..security.crypto import VaultCrypto
from .common import ScriptError

DEMO_SECRET = "PMS-DEMO-NOT-A-REAL-KEY"


def _tag(db, user_id, name: str, color: str) -> Tag:
    existing = db.scalars(
        select(Tag).where(Tag.user_id == user_id, func.lower(Tag.name) == name.lower())
    ).first()
    if existing:
        return existing
    tag = Tag(user_id=user_id, name=name, color=color)
    db.add(tag)
    db.flush()
    return tag


def _link(db, user_id, tag: Tag, entity_type: str, entity_id) -> None:
    existing = db.get(Tagging, {"tag_id": tag.id, "entity_type": entity_type, "entity_id": entity_id})
    if existing is None:
        db.add(
            Tagging(
                user_id=user_id,
                tag_id=tag.id,
                entity_type=entity_type,
                entity_id=entity_id,
            )
        )


def _fav(db, user_id, entity_type: str, entity_id) -> None:
    existing = db.get(
        Favorite,
        {"user_id": user_id, "entity_type": entity_type, "entity_id": entity_id},
    )
    if existing is None:
        db.add(Favorite(user_id=user_id, entity_type=entity_type, entity_id=entity_id))


def main() -> int:
    try:
        settings = get_settings()
        settings.validate_runtime_secrets()
        email = (settings.admin_email or "").strip().lower()
        if not email:
            raise ScriptError("缺少 ADMIN_EMAIL")
        with get_session_factory()() as db:
            user = db.scalars(select(User).where(func.lower(User.email) == email)).first()
            if user is None:
                raise ScriptError("请先运行 init_user 创建管理员账号")
            user_id = user.id
            if db.get(UserSettings, user_id) is None:
                db.add(
                    UserSettings(
                        user_id=user_id,
                        timezone="Asia/Shanghai",
                        notification_email=user.email,
                        default_remind_days=[7, 1, 0],
                    )
                )
                db.flush()

            tag = _tag(db, user_id, "演示", "#409EFF")

            brand = db.scalars(
                select(Brand).where(
                    Brand.user_id == user_id,
                    func.lower(Brand.name) == "演示品牌 demo brand",
                )
            ).first()
            if brand is None:
                brand = Brand(
                    user_id=user_id,
                    name="演示品牌 Demo Brand",
                    notes="虚构示例品牌，可安全删除",
                    price_min=99,
                    price_max=399,
                    currency="CNY",
                )
                db.add(brand)
                db.flush()
                db.add(BrandStore(brand_id=brand.id, label="演示商店", url="https://example.invalid/store", sort_order=0))
                db.add(SizeProfile(brand_id=brand.id, category="top", size_label="M", fit="true_to_size", note="示例常穿尺码"))
                _link(db, user_id, tag, "brand", brand.id)
                _fav(db, user_id, "brand", brand.id)

            if db.scalars(
                select(Purchase).where(Purchase.user_id == user_id, Purchase.item_name == "演示 T 恤")
            ).first() is None:
                purchase = Purchase(
                    user_id=user_id,
                    brand_id=brand.id,
                    item_name="演示 T 恤",
                    category="top",
                    size_label="M",
                    price=129,
                    currency="CNY",
                    purchased_at=date.today() - timedelta(days=20),
                    fit_rating=5,
                    fit_note="示例合身评价",
                )
                db.add(purchase)
                db.flush()
                _link(db, user_id, tag, "purchase", purchase.id)

            if db.scalars(
                select(WishlistItem).where(
                    WishlistItem.user_id == user_id, WishlistItem.name == "演示外套"
                )
            ).first() is None:
                item = WishlistItem(
                    user_id=user_id,
                    brand_id=brand.id,
                    name="演示外套",
                    category="outerwear",
                    size_label="L",
                    target_price=299,
                    currency="CNY",
                    url="https://example.invalid/item",
                    priority=4,
                    status="wanted",
                    note="虚构愿望单条目",
                )
                db.add(item)
                db.flush()
                _link(db, user_id, tag, "wishlist", item.id)

            if db.scalars(
                select(Subscription).where(
                    Subscription.user_id == user_id,
                    Subscription.service_name == "Demo Subscription",
                )
            ).first() is None:
                sub = Subscription(
                    user_id=user_id,
                    service_name="Demo Subscription",
                    plan="示例套餐",
                    amount=25,
                    currency="CNY",
                    billing_cycle="monthly",
                    next_renewal_date=date.today() + timedelta(days=3),
                    auto_renew=False,
                    cancel_url="https://example.invalid/cancel",
                    account_label="demo@example.invalid",
                    status="active",
                    note="虚构示例订阅",
                    reminders_enabled=True,
                    remind_days=[7, 1, 0],
                )
                db.add(sub)
                db.flush()
                _link(db, user_id, tag, "subscription", sub.id)
                _fav(db, user_id, "subscription", sub.id)

            if db.scalars(
                select(Asset).where(Asset.user_id == user_id, Asset.name == "演示笔记本电脑")
            ).first() is None:
                asset = Asset(
                    user_id=user_id,
                    name="演示笔记本电脑",
                    category="电子设备",
                    manufacturer="DemoTech",
                    model="DT-1000",
                    purchase_date=date.today() - timedelta(days=100),
                    purchase_price=4999,
                    currency="CNY",
                    warranty_expires_on=date.today() + timedelta(days=10),
                    warranty_provider="DemoCare",
                    location="书房",
                    status="in_use",
                    note="虚构示例设备",
                    reminders_enabled=True,
                    remind_days=[7, 1, 0],
                )
                db.add(asset)
                db.flush()
                _link(db, user_id, tag, "asset", asset.id)

            if db.scalars(
                select(Document).where(Document.user_id == user_id, Document.name == "演示护照")
            ).first() is None:
                doc = Document(
                    user_id=user_id,
                    name="演示护照",
                    doc_type="passport",
                    expires_on=date.today() + timedelta(days=30),
                    location="保险柜",
                    note="虚构示例证件，不含证件号码",
                    reminders_enabled=True,
                    remind_days=[7, 1, 0],
                )
                db.add(doc)
                db.flush()
                _link(db, user_id, tag, "document", doc.id)

            if db.scalars(
                select(InsurancePolicy).where(
                    InsurancePolicy.user_id == user_id, InsurancePolicy.name == "演示医疗险"
                )
            ).first() is None:
                policy = InsurancePolicy(
                    user_id=user_id,
                    name="演示医疗险",
                    insurer="Demo Insurance",
                    coverage_type="医疗",
                    expires_on=date.today() + timedelta(days=45),
                    location="书房",
                    note="虚构示例保险，不含保单号",
                    reminders_enabled=True,
                    remind_days=[7, 1, 0],
                    premium=365,
                    currency="CNY",
                )
                db.add(policy)
                db.flush()
                _link(db, user_id, tag, "insurance", policy.id)

            if db.scalars(
                select(Todo).where(Todo.user_id == user_id, Todo.title == "演示待办：整理衣橱")
            ).first() is None:
                todo = Todo(
                    user_id=user_id,
                    title="演示待办：整理衣橱",
                    note="虚构示例待办",
                    due_at=datetime.now(timezone.utc) + timedelta(days=2),
                    remind_at=datetime.now(timezone.utc) + timedelta(days=1),
                    priority=3,
                    status="open",
                )
                db.add(todo)
                db.flush()
                _link(db, user_id, tag, "todo", todo.id)

            if db.scalars(
                select(VaultItem).where(
                    VaultItem.user_id == user_id, VaultItem.name == "演示 API Key（非真实）"
                )
            ).first() is None:
                crypto = VaultCrypto.from_settings(settings)
                item_id = uuid.uuid4()
                enc = crypto.encrypt_payload(
                    item_id=str(item_id),
                    user_id=str(user.id),
                    secret=DEMO_SECRET,
                    note="虚构演示密钥，不是真实凭据",
                )
                vault = VaultItem(
                    id=item_id,
                    user_id=user_id,
                    name="演示 API Key（非真实）",
                    item_type="api_key",
                    account_label="demo@example.invalid",
                    url="https://example.invalid",
                    has_note=enc.has_note,
                    ciphertext=enc.ciphertext,
                    nonce=enc.nonce,
                    wrapped_dek=enc.wrapped_dek,
                    dek_nonce=enc.dek_nonce,
                    key_version=enc.key_version,
                    alg="AES-256-GCM",
                    payload_version=1,
                )
                db.add(vault)
                _link(db, user_id, tag, "vault_item", vault.id)

            db.commit()
            print("demo data ready (all fictional)")
            return 0
    except (ScriptError, ConfigError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"error: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
