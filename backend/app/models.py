from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base

ENTITY_TYPES = (
    "brand",
    "purchase",
    "wishlist",
    "subscription",
    "asset",
    "document",
    "insurance",
    "vault_item",
    "todo",
)
CATEGORIES = ("top", "bottom", "outerwear", "shoes", "underwear", "accessory", "other")
FITS = ("tight", "slightly_tight", "true_to_size", "slightly_loose", "loose")
ITEM_TYPES = ("api_key", "password", "ssh_key", "recovery_codes", "other")
BILLING_CYCLES = ("weekly", "monthly", "quarterly", "yearly", "custom")
SUBSCRIPTION_STATUSES = ("active", "paused", "cancelled")
WISHLIST_STATUSES = ("wanted", "ordered", "acquired", "dropped")
ASSET_STATUSES = ("in_use", "stored", "sold", "retired")
DOC_TYPES = ("passport", "id_card", "driver_license", "other")
TODO_STATUSES = ("open", "done", "cancelled")
CHANNELS = ("in_app", "email", "feishu", "webhook")
REMINDER_STATUSES = ("pending", "sending", "sent", "failed", "cancelled")
SOURCE_TYPES = ("subscription", "asset", "document", "insurance", "todo")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


def _enum_check(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    quoted = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({quoted})", name=name)


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    totp_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    totp_nonce: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    totp_key_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    totp_last_used_step: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (Index("uq_users_lower_email", func.lower(email), unique=True),)


class MfaChallenge(Base):
    __tablename__ = "mfa_challenges"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (Index("ix_mfa_challenges_user_expires", "user_id", "expires_at"),)


class Session(Base):
    __tablename__ = "sessions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    csrf_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    step_up_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    __table_args__ = (
        Index("ix_sessions_user_expires", "user_id", "expires_at"),
        Index("ix_sessions_expires", "expires_at"),
    )


class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    email_lower: Mapped[str] = mapped_column(String(320), nullable=False)
    ip: Mapped[str] = mapped_column(String(64), nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        Index("ix_login_attempts_email_time", "email_lower", "created_at"),
        Index("ix_login_attempts_ip_time", "ip", "created_at"),
        Index("ix_login_attempts_time", "created_at"),
    )


class RegistrationAttempt(Base):
    __tablename__ = "registration_attempts"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    email_lower: Mapped[str] = mapped_column(String(320), nullable=False)
    ip: Mapped[str] = mapped_column(String(64), nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        Index("ix_registration_attempts_email_time", "email_lower", "created_at"),
        Index("ix_registration_attempts_ip_time", "ip", "created_at"),
        Index("ix_registration_attempts_time", "created_at"),
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    extra_metadata: Mapped[dict] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        Index("ix_audit_events_user_time", "user_id", "created_at"),
        Index("ix_audit_events_action_time", "action", "created_at"),
    )


class Tag(Base):
    __tablename__ = "tags"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    color: Mapped[str] = mapped_column(String(7), nullable=False, default="#409EFF")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        Index("uq_tags_user_lower_name", "user_id", func.lower(name), unique=True),
        Index("ix_tags_user", "user_id"),
        CheckConstraint("color ~ '^#[0-9A-Fa-f]{6}$'", name="ck_tags_color"),
    )


class Tagging(Base):
    __tablename__ = "taggings"
    tag_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
    )
    entity_type: Mapped[str] = mapped_column(String(32), primary_key=True)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    __table_args__ = (
        Index("ix_taggings_entity", "entity_type", "entity_id"),
        Index("ix_taggings_user_entity", "user_id", "entity_type", "entity_id"),
        _enum_check("entity_type", ENTITY_TYPES, "ck_taggings_entity_type"),
    )


class Favorite(Base):
    __tablename__ = "favorites"
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    entity_type: Mapped[str] = mapped_column(String(32), primary_key=True)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        Index("ix_favorites_user_type_time", "user_id", "entity_type", "created_at"),
        _enum_check("entity_type", ENTITY_TYPES, "ck_favorites_entity_type"),
    )


class Brand(Base):
    __tablename__ = "brands"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    price_min: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    price_max: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="CNY")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        Index("uq_brands_user_lower_name", "user_id", func.lower(name), unique=True),
        Index("ix_brands_user", "user_id"),
        CheckConstraint("price_min IS NULL OR price_min >= 0", name="ck_brands_price_min"),
        CheckConstraint("price_max IS NULL OR price_max >= 0", name="ck_brands_price_max"),
        CheckConstraint(
            "price_min IS NULL OR price_max IS NULL OR price_min <= price_max", name="ck_brands_price_range"
        ),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_brands_currency"),
    )


class BrandStore(Base):
    __tablename__ = "brand_stores"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (Index("ix_brand_stores_brand", "brand_id"),)


class SizeProfile(Base):
    __tablename__ = "size_profiles"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    size_label: Mapped[str] = mapped_column(String(50), nullable=False)
    fit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        UniqueConstraint("brand_id", "category", name="uq_size_profiles_brand_category"),
        Index("ix_size_profiles_brand", "brand_id"),
        _enum_check("category", CATEGORIES, "ck_size_profiles_category"),
        CheckConstraint("fit IS NULL OR fit IN ('tight','slightly_tight','true_to_size','slightly_loose','loose')", name="ck_size_profiles_fit"),
    )


class Purchase(Base):
    __tablename__ = "purchases"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="RESTRICT"), nullable=False
    )
    item_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    size_label: Mapped[str] = mapped_column(String(50), nullable=False)
    price: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="CNY")
    purchased_at: Mapped[date] = mapped_column(Date, nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    fit_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fit_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        Index("ix_purchases_user", "user_id"),
        Index("ix_purchases_brand", "brand_id"),
        Index("ix_purchases_purchased_at", "purchased_at"),
        Index("ix_purchases_category", "category"),
        _enum_check("category", CATEGORIES, "ck_purchases_category"),
        CheckConstraint("price IS NULL OR price >= 0", name="ck_purchases_price"),
        CheckConstraint("fit_rating IS NULL OR (fit_rating BETWEEN 1 AND 5)", name="ck_purchases_fit_rating"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_purchases_currency"),
    )


class WishlistItem(Base):
    __tablename__ = "wishlist_items"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    brand_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brands.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    size_label: Mapped[str | None] = mapped_column(String(50), nullable=True)
    target_price: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="CNY")
    url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="wanted")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        Index("ix_wishlist_user", "user_id"),
        Index("ix_wishlist_status", "status"),
        Index("ix_wishlist_brand", "brand_id"),
        Index("ix_wishlist_created", "created_at"),
        _enum_check("category", CATEGORIES, "ck_wishlist_category"),
        _enum_check("status", WISHLIST_STATUSES, "ck_wishlist_status"),
        CheckConstraint("target_price IS NULL OR target_price >= 0", name="ck_wishlist_target_price"),
        CheckConstraint("priority BETWEEN 1 AND 5", name="ck_wishlist_priority"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_wishlist_currency"),
    )


class Subscription(Base):
    __tablename__ = "subscriptions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    service_name: Mapped[str] = mapped_column(String(120), nullable=False)
    plan: Mapped[str | None] = mapped_column(String(120), nullable=True)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="CNY")
    billing_cycle: Mapped[str] = mapped_column(String(32), nullable=False)
    cycle_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    next_renewal_date: Mapped[date] = mapped_column(Date, nullable=False)
    auto_renew: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cancel_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    account_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reminders_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    remind_days: Mapped[list[int]] = mapped_column(ARRAY(Integer), nullable=False, default=lambda: [7, 1, 0])
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        Index("ix_subscriptions_user", "user_id"),
        Index("ix_subscriptions_status_renewal", "status", "next_renewal_date"),
        Index("ix_subscriptions_created", "created_at"),
        _enum_check("billing_cycle", BILLING_CYCLES, "ck_subscriptions_cycle"),
        _enum_check("status", SUBSCRIPTION_STATUSES, "ck_subscriptions_status"),
        CheckConstraint("amount >= 0", name="ck_subscriptions_amount"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_subscriptions_currency"),
        CheckConstraint(
            "(billing_cycle = 'custom' AND cycle_days IS NOT NULL AND cycle_days BETWEEN 1 AND 3650) "
            "OR (billing_cycle <> 'custom' AND cycle_days IS NULL)",
            name="ck_subscriptions_custom_days",
        ),
        CheckConstraint("cardinality(remind_days) <= 5", name="ck_subscriptions_remind_days"),
    )


class SubscriptionRenewal(Base):
    __tablename__ = "subscription_renewals"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subscriptions.id", ondelete="CASCADE"), nullable=False
    )
    previous_renewal_date: Mapped[date] = mapped_column(Date, nullable=False)
    next_renewal_date: Mapped[date] = mapped_column(Date, nullable=False)
    renewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    amount: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (Index("ix_renewals_subscription_time", "subscription_id", "renewed_at"),)


class Asset(Base):
    __tablename__ = "assets"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    manufacturer: Mapped[str | None] = mapped_column(String(120), nullable=True)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    purchase_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    purchase_price: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="CNY")
    warranty_expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    warranty_provider: Mapped[str | None] = mapped_column(String(200), nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="in_use")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reminders_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    remind_days: Mapped[list[int]] = mapped_column(ARRAY(Integer), nullable=False, default=lambda: [7, 1, 0])
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        Index("ix_assets_user", "user_id"),
        Index("ix_assets_warranty", "warranty_expires_on"),
        Index("ix_assets_status", "status"),
        _enum_check("status", ASSET_STATUSES, "ck_assets_status"),
        CheckConstraint("purchase_price IS NULL OR purchase_price >= 0", name="ck_assets_price"),
        CheckConstraint("cardinality(remind_days) <= 5", name="ck_assets_remind_days"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_assets_currency"),
    )


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(32), nullable=False, default="other")
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reminders_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    remind_days: Mapped[list[int]] = mapped_column(ARRAY(Integer), nullable=False, default=lambda: [7, 1, 0])
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        Index("ix_documents_user", "user_id"),
        Index("ix_documents_expires", "expires_on"),
        Index("ix_documents_type", "doc_type"),
        _enum_check("doc_type", DOC_TYPES, "ck_documents_type"),
        CheckConstraint("cardinality(remind_days) <= 5", name="ck_documents_remind_days"),
    )


class InsurancePolicy(Base):
    __tablename__ = "insurance_policies"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    insurer: Mapped[str | None] = mapped_column(String(120), nullable=True)
    coverage_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reminders_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    remind_days: Mapped[list[int]] = mapped_column(ARRAY(Integer), nullable=False, default=lambda: [7, 1, 0])
    premium: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="CNY")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        Index("ix_insurance_user", "user_id"),
        Index("ix_insurance_expires", "expires_on"),
        CheckConstraint("premium IS NULL OR premium >= 0", name="ck_insurance_premium"),
        CheckConstraint("cardinality(remind_days) <= 5", name="ck_insurance_remind_days"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_insurance_currency"),
    )


class VaultItem(Base):
    __tablename__ = "vault_items"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    item_type: Mapped[str] = mapped_column(String(32), nullable=False)
    account_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    has_note: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    nonce: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    wrapped_dek: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    dek_nonce: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False)
    alg: Mapped[str] = mapped_column(String(32), nullable=False, default="AES-256-GCM")
    payload_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    last_revealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (
        Index("ix_vault_items_user_created", "user_id", "created_at"),
        Index("ix_vault_items_type", "item_type"),
        _enum_check("item_type", ITEM_TYPES, "ck_vault_items_type"),
        CheckConstraint("alg = 'AES-256-GCM'", name="ck_vault_items_alg"),
    )


class Todo(Base):
    __tablename__ = "todos"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    remind_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        Index("ix_todos_user", "user_id"),
        Index("ix_todos_status_due", "status", "due_at"),
        Index("ix_todos_remind_at", "remind_at"),
        _enum_check("status", TODO_STATUSES, "ck_todos_status"),
        CheckConstraint("priority BETWEEN 1 AND 5", name="ck_todos_priority"),
    )


class UserSettings(Base):
    __tablename__ = "user_settings"
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Shanghai")
    notification_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    email_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    feishu_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    webhook_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    default_remind_days: Mapped[list[int]] = mapped_column(ARRAY(Integer), nullable=False, default=lambda: [7, 1, 0])
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (CheckConstraint("cardinality(default_remind_days) <= 5", name="ck_settings_remind_days"),)


class ReminderJob(Base):
    __tablename__ = "reminder_jobs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    link: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(300), nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        UniqueConstraint("user_id", "dedupe_key", name="uq_reminder_jobs_user_dedupe"),
        Index("ix_reminder_jobs_status_next", "status", "next_attempt_at"),
        Index("ix_reminder_jobs_user_created", "user_id", "created_at"),
        Index("ix_reminder_jobs_source", "source_type", "source_id"),
        _enum_check("channel", CHANNELS, "ck_reminder_jobs_channel"),
        _enum_check("status", REMINDER_STATUSES, "ck_reminder_jobs_status"),
        _enum_check("source_type", SOURCE_TYPES, "ck_reminder_jobs_source_type"),
    )


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    reminder_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reminder_jobs.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    type: Mapped[str] = mapped_column(String(64), nullable=False, default="reminder")
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    link: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        Index("ix_notifications_user_read", "user_id", "read_at"),
        Index("ix_notifications_user_created", "user_id", "created_at"),
    )


ENTITY_MODEL_MAP = {
    "brand": Brand,
    "purchase": Purchase,
    "wishlist": WishlistItem,
    "subscription": Subscription,
    "asset": Asset,
    "document": Document,
    "insurance": InsurancePolicy,
    "vault_item": VaultItem,
    "todo": Todo,
}
