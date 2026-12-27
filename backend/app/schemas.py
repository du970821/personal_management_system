from __future__ import annotations

import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, ClassVar
from urllib.parse import urlparse
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .models import (
    ASSET_STATUSES,
    BILLING_CYCLES,
    CATEGORIES,
    CHANNELS,
    DOC_TYPES,
    FITS,
    ITEM_TYPES,
    TODO_STATUSES,
    WISHLIST_STATUSES,
)

MONEY_MAX = Decimal("9999999999.99")
CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")
PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 512
PASSWORD_PLACEHOLDER = "change-me"


def normalize_email(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("邮箱格式不合法")
    normalized = value.strip().lower()
    if len(normalized) > 320 or not EMAIL_RE.match(normalized):
        raise ValueError("邮箱格式不合法")
    return normalized


def validate_password_policy(value: Any) -> str:
    """Validate the shared password policy without echoing submitted values."""
    if not isinstance(value, str):
        raise ValueError("密码格式不合法")
    if len(value) < PASSWORD_MIN_LENGTH:
        raise ValueError(f"密码长度至少 {PASSWORD_MIN_LENGTH} 位")
    if len(value) > PASSWORD_MAX_LENGTH:
        raise ValueError(f"密码长度不能超过 {PASSWORD_MAX_LENGTH} 位")
    if not value.strip():
        raise ValueError("密码不能全为空白字符")
    if PASSWORD_PLACEHOLDER in value.lower():
        raise ValueError("密码不能包含占位符 change-me")
    return value


def ensure_money(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("金额格式不合法")
    if not dec.is_finite():
        raise ValueError("金额格式不合法")
    if dec < 0 or dec > MONEY_MAX:
        raise ValueError("金额超出允许范围")
    if -dec.as_tuple().exponent > 2:
        raise ValueError("金额最多两位小数")
    return dec.quantize(Decimal("0.01"))


def ensure_currency(value: Any) -> str:
    if value is None or value == "":
        return "CNY"
    cur = str(value).upper()
    if not CURRENCY_RE.match(cur):
        raise ValueError("币种须为三个大写字母")
    return cur


def ensure_url(value: Any) -> str | None:
    if value is None or value == "":
        return None
    text = str(value).strip()
    if len(text) > 2048:
        raise ValueError("URL 过长")
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL 仅允许 http/https")
    return text


def ensure_dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, str):
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            raise ValueError("日期时间格式不合法")
    elif isinstance(value, datetime):
        dt = value
    else:
        raise ValueError("日期时间格式不合法")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def ensure_days(value: Any) -> list[int]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("提前天数须为整数数组")
    out: list[int] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int):
            raise ValueError("提前天数须为整数")
        if item < 0 or item > 365:
            raise ValueError("提前天数范围为 0-365")
        if item not in out:
            out.append(item)
    if len(out) > 5:
        raise ValueError("最多 5 个提前天数")
    return sorted(out, reverse=True)


def ensure_tags(value: Any) -> list[UUID] | None:
    if value is None:
        return None
    if not isinstance(value, list):
        raise ValueError("tag_ids 须为数组")
    if len(value) > 50:
        raise ValueError("tag_ids 最多 50 个")
    out: list[UUID] = []
    for item in value:
        try:
            uid = item if isinstance(item, UUID) else UUID(str(item))
        except ValueError:
            raise ValueError("标签 ID 不合法")
        if uid not in out:
            out.append(uid)
    return out


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class UpdateModel(StrictModel):
    """PATCH 基类：显式提交 null 时拒绝非空数据库列，统一返回 422。"""

    NON_NULL_FIELDS: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="before")
    @classmethod
    def reject_explicit_nulls(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for field in cls.NON_NULL_FIELDS:
                if field in data and data[field] is None:
                    raise ValueError(f"{field} 不能为空")
        return data


class LoginRequest(StrictModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=512)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v)


class RegisterRequest(StrictModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return validate_password_policy(v)


class ChangePasswordRequest(StrictModel):
    current_password: str
    new_password: str

    @field_validator("current_password")
    @classmethod
    def validate_current_password(cls, v: str) -> str:
        if not isinstance(v, str) or len(v) < 1:
            raise ValueError("当前密码不能为空")
        if len(v) > PASSWORD_MAX_LENGTH:
            raise ValueError(f"当前密码长度不能超过 {PASSWORD_MAX_LENGTH} 位")
        return v

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        return validate_password_policy(v)


class TotpVerifyRequest(StrictModel):
    code: str = Field(pattern=r"^\d{6}$")


class StepUpRequest(StrictModel):
    password: str = Field(min_length=1, max_length=512)
    code: str | None = Field(default=None, pattern=r"^\d{6}$")


class BrandCreate(StrictModel):
    name: str = Field(min_length=1, max_length=80)
    notes: str | None = Field(default=None, max_length=5000)
    price_min: Decimal | None = None
    price_max: Decimal | None = None
    currency: str = "CNY"

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("名称不能为空")
        return v

    @field_validator("price_min", "price_max", mode="before")
    @classmethod
    def validate_money(cls, v: Any) -> Decimal | None:
        return ensure_money(v)

    @field_validator("currency", mode="before")
    @classmethod
    def validate_currency(cls, v: Any) -> str:
        return ensure_currency(v)


class BrandUpdate(UpdateModel):
    NON_NULL_FIELDS: ClassVar[frozenset[str]] = frozenset({'currency', 'name'})
    name: str | None = Field(default=None, min_length=1, max_length=80)
    notes: str | None = Field(default=None, max_length=5000)
    price_min: Decimal | None = None
    price_max: Decimal | None = None
    currency: str | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not v:
            raise ValueError("名称不能为空")
        return v

    @field_validator("price_min", "price_max", mode="before")
    @classmethod
    def validate_money(cls, v: Any) -> Decimal | None:
        return ensure_money(v)

    @field_validator("currency", mode="before")
    @classmethod
    def validate_currency(cls, v: Any) -> str:
        return ensure_currency(v)


class BrandStoreCreate(StrictModel):
    label: str = Field(min_length=1, max_length=120)
    url: str
    sort_order: int = Field(default=0, ge=0, le=100000)

    @field_validator("label")
    @classmethod
    def strip_label(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("标签不能为空")
        return v

    @field_validator("url", mode="before")
    @classmethod
    def validate_url(cls, v: Any) -> str:
        out = ensure_url(v)
        if not out:
            raise ValueError("URL 不能为空")
        return out


class BrandStoreUpdate(UpdateModel):
    NON_NULL_FIELDS: ClassVar[frozenset[str]] = frozenset({'label', 'sort_order', 'url'})
    label: str | None = Field(default=None, min_length=1, max_length=120)
    url: str | None = None
    sort_order: int | None = Field(default=None, ge=0, le=100000)

    @field_validator("url", mode="before")
    @classmethod
    def validate_url(cls, v: Any) -> str | None:
        if v is None:
            return None
        out = ensure_url(v)
        if not out:
            raise ValueError("URL 不能为空")
        return out


class SizeProfileUpsert(StrictModel):
    size_label: str = Field(min_length=1, max_length=50)
    fit: str | None = None
    note: str | None = Field(default=None, max_length=5000)

    @field_validator("size_label")
    @classmethod
    def strip_size(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("尺码不能为空")
        return v

    @field_validator("fit")
    @classmethod
    def validate_fit(cls, v: str | None) -> str | None:
        if v is not None and v not in FITS:
            raise ValueError("合身度取值不合法")
        return v


class PurchaseCreate(StrictModel):
    brand_id: UUID
    item_name: str = Field(min_length=1, max_length=120)
    category: str
    size_label: str = Field(min_length=1, max_length=50)
    price: Decimal | None = None
    currency: str = "CNY"
    purchased_at: date
    source_url: str | None = None
    fit_rating: int | None = Field(default=None, ge=1, le=5)
    fit_note: str | None = Field(default=None, max_length=5000)
    note: str | None = Field(default=None, max_length=5000)

    @field_validator("item_name", "size_label")
    @classmethod
    def strip_required(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("字段不能为空")
        return v

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        if v not in CATEGORIES:
            raise ValueError("品类取值不合法")
        return v

    @field_validator("price", mode="before")
    @classmethod
    def validate_money(cls, v: Any) -> Decimal | None:
        return ensure_money(v)

    @field_validator("currency", mode="before")
    @classmethod
    def validate_currency(cls, v: Any) -> str:
        return ensure_currency(v)

    @field_validator("source_url", mode="before")
    @classmethod
    def validate_url(cls, v: Any) -> str | None:
        return ensure_url(v)


class PurchaseUpdate(UpdateModel):
    NON_NULL_FIELDS: ClassVar[frozenset[str]] = frozenset({'brand_id', 'category', 'currency', 'item_name', 'purchased_at', 'size_label'})
    brand_id: UUID | None = None
    item_name: str | None = Field(default=None, min_length=1, max_length=120)
    category: str | None = None
    size_label: str | None = Field(default=None, min_length=1, max_length=50)
    price: Decimal | None = None
    currency: str | None = None
    purchased_at: date | None = None
    source_url: str | None = None
    fit_rating: int | None = Field(default=None, ge=1, le=5)
    fit_note: str | None = Field(default=None, max_length=5000)
    note: str | None = Field(default=None, max_length=5000)

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str | None) -> str | None:
        if v is not None and v not in CATEGORIES:
            raise ValueError("品类取值不合法")
        return v

    @field_validator("price", mode="before")
    @classmethod
    def validate_money(cls, v: Any) -> Decimal | None:
        return ensure_money(v)

    @field_validator("currency", mode="before")
    @classmethod
    def validate_currency(cls, v: Any) -> str | None:
        if v is None:
            return None
        return ensure_currency(v)

    @field_validator("source_url", mode="before")
    @classmethod
    def validate_url(cls, v: Any) -> str | None:
        return ensure_url(v)


class WishlistItemCreate(StrictModel):
    brand_id: UUID | None = None
    name: str = Field(min_length=1, max_length=120)
    category: str
    size_label: str | None = Field(default=None, max_length=50)
    target_price: Decimal | None = None
    currency: str = "CNY"
    url: str | None = None
    priority: int = Field(default=3, ge=1, le=5)
    status: str = "wanted"
    note: str | None = Field(default=None, max_length=5000)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("名称不能为空")
        return v

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        if v not in CATEGORIES:
            raise ValueError("品类取值不合法")
        return v

    @field_validator("target_price", mode="before")
    @classmethod
    def validate_money(cls, v: Any) -> Decimal | None:
        return ensure_money(v)

    @field_validator("currency", mode="before")
    @classmethod
    def validate_currency(cls, v: Any) -> str:
        return ensure_currency(v)

    @field_validator("url", mode="before")
    @classmethod
    def validate_url(cls, v: Any) -> str | None:
        return ensure_url(v)

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        if v not in WISHLIST_STATUSES:
            raise ValueError("状态取值不合法")
        return v


class WishlistItemUpdate(UpdateModel):
    NON_NULL_FIELDS: ClassVar[frozenset[str]] = frozenset({'category', 'currency', 'name', 'priority', 'status'})
    brand_id: UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=120)
    category: str | None = None
    size_label: str | None = Field(default=None, max_length=50)
    target_price: Decimal | None = None
    currency: str | None = None
    url: str | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    status: str | None = None
    note: str | None = Field(default=None, max_length=5000)

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str | None) -> str | None:
        if v is not None and v not in CATEGORIES:
            raise ValueError("品类取值不合法")
        return v

    @field_validator("target_price", mode="before")
    @classmethod
    def validate_money(cls, v: Any) -> Decimal | None:
        return ensure_money(v)

    @field_validator("currency", mode="before")
    @classmethod
    def validate_currency(cls, v: Any) -> str | None:
        if v is None:
            return None
        return ensure_currency(v)

    @field_validator("url", mode="before")
    @classmethod
    def validate_url(cls, v: Any) -> str | None:
        return ensure_url(v)

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str | None) -> str | None:
        if v is not None and v not in WISHLIST_STATUSES:
            raise ValueError("状态取值不合法")
        return v


class WishlistConvertRequest(StrictModel):
    brand_id: UUID | None = None
    purchased_at: date
    price: Decimal | None = None
    size_label: str | None = Field(default=None, max_length=50)
    fit_rating: int | None = Field(default=None, ge=1, le=5)
    fit_note: str | None = Field(default=None, max_length=5000)

    @field_validator("price", mode="before")
    @classmethod
    def validate_money(cls, v: Any) -> Decimal | None:
        return ensure_money(v)


class SubscriptionCreate(StrictModel):
    service_name: str = Field(min_length=1, max_length=120)
    plan: str | None = Field(default=None, max_length=120)
    amount: Decimal
    currency: str = "CNY"
    billing_cycle: str
    cycle_days: int | None = Field(default=None, ge=1, le=3650)
    next_renewal_date: date
    auto_renew: bool = False
    cancel_url: str | None = None
    account_label: str | None = Field(default=None, max_length=200)
    status: str = "active"
    note: str | None = Field(default=None, max_length=5000)
    reminders_enabled: bool = True
    remind_days: list[int] | None = None

    @field_validator("service_name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("服务名不能为空")
        return v

    @field_validator("amount", mode="before")
    @classmethod
    def validate_money(cls, v: Any) -> Decimal:
        out = ensure_money(v)
        if out is None:
            raise ValueError("金额不能为空")
        return out

    @field_validator("currency", mode="before")
    @classmethod
    def validate_currency(cls, v: Any) -> str:
        return ensure_currency(v)

    @field_validator("billing_cycle")
    @classmethod
    def validate_cycle(cls, v: str) -> str:
        if v not in BILLING_CYCLES:
            raise ValueError("周期取值不合法")
        return v

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        if v not in ("active", "paused", "cancelled"):
            raise ValueError("状态取值不合法")
        return v

    @field_validator("cancel_url", mode="before")
    @classmethod
    def validate_url(cls, v: Any) -> str | None:
        return ensure_url(v)

    @field_validator("remind_days", mode="before")
    @classmethod
    def validate_days(cls, v: Any) -> list[int] | None:
        if v is None:
            return None
        return ensure_days(v)


class SubscriptionUpdate(UpdateModel):
    NON_NULL_FIELDS: ClassVar[frozenset[str]] = frozenset({'amount', 'auto_renew', 'billing_cycle', 'currency', 'next_renewal_date', 'remind_days', 'reminders_enabled', 'service_name', 'status'})
    service_name: str | None = Field(default=None, min_length=1, max_length=120)
    plan: str | None = Field(default=None, max_length=120)
    amount: Decimal | None = None
    currency: str | None = None
    billing_cycle: str | None = None
    cycle_days: int | None = Field(default=None, ge=1, le=3650)
    next_renewal_date: date | None = None
    auto_renew: bool | None = None
    cancel_url: str | None = None
    account_label: str | None = Field(default=None, max_length=200)
    status: str | None = None
    note: str | None = Field(default=None, max_length=5000)
    reminders_enabled: bool | None = None
    remind_days: list[int] | None = None

    @field_validator("amount", mode="before")
    @classmethod
    def validate_money(cls, v: Any) -> Decimal | None:
        return ensure_money(v)

    @field_validator("currency", mode="before")
    @classmethod
    def validate_currency(cls, v: Any) -> str | None:
        if v is None:
            return None
        return ensure_currency(v)

    @field_validator("billing_cycle")
    @classmethod
    def validate_cycle(cls, v: str | None) -> str | None:
        if v is not None and v not in BILLING_CYCLES:
            raise ValueError("周期取值不合法")
        return v

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str | None) -> str | None:
        if v is not None and v not in ("active", "paused", "cancelled"):
            raise ValueError("状态取值不合法")
        return v

    @field_validator("cancel_url", mode="before")
    @classmethod
    def validate_url(cls, v: Any) -> str | None:
        return ensure_url(v)

    @field_validator("remind_days", mode="before")
    @classmethod
    def validate_days(cls, v: Any) -> list[int] | None:
        if v is None:
            return None
        return ensure_days(v)


class RenewalRequest(StrictModel):
    expected_next_renewal_date: date
    renewed_at: datetime | None = None
    amount: Decimal | None = None
    note: str | None = Field(default=None, max_length=5000)

    @field_validator("renewed_at", mode="before")
    @classmethod
    def validate_dt(cls, v: Any) -> datetime | None:
        return ensure_dt(v)

    @field_validator("amount", mode="before")
    @classmethod
    def validate_money(cls, v: Any) -> Decimal | None:
        return ensure_money(v)


class AssetCreate(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    category: str | None = Field(default=None, max_length=80)
    manufacturer: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    purchase_date: date | None = None
    purchase_price: Decimal | None = None
    currency: str = "CNY"
    warranty_expires_on: date | None = None
    warranty_provider: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    status: str = "in_use"
    note: str | None = Field(default=None, max_length=5000)
    reminders_enabled: bool = True
    remind_days: list[int] | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("名称不能为空")
        return v

    @field_validator("purchase_price", mode="before")
    @classmethod
    def validate_money(cls, v: Any) -> Decimal | None:
        return ensure_money(v)

    @field_validator("currency", mode="before")
    @classmethod
    def validate_currency(cls, v: Any) -> str:
        return ensure_currency(v)

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        if v not in ASSET_STATUSES:
            raise ValueError("状态取值不合法")
        return v

    @field_validator("remind_days", mode="before")
    @classmethod
    def validate_days(cls, v: Any) -> list[int] | None:
        if v is None:
            return None
        return ensure_days(v)


class AssetUpdate(UpdateModel):
    NON_NULL_FIELDS: ClassVar[frozenset[str]] = frozenset({'currency', 'name', 'remind_days', 'reminders_enabled', 'status'})
    name: str | None = Field(default=None, min_length=1, max_length=120)
    category: str | None = Field(default=None, max_length=80)
    manufacturer: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    purchase_date: date | None = None
    purchase_price: Decimal | None = None
    currency: str | None = None
    warranty_expires_on: date | None = None
    warranty_provider: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    status: str | None = None
    note: str | None = Field(default=None, max_length=5000)
    reminders_enabled: bool | None = None
    remind_days: list[int] | None = None

    @field_validator("purchase_price", mode="before")
    @classmethod
    def validate_money(cls, v: Any) -> Decimal | None:
        return ensure_money(v)

    @field_validator("currency", mode="before")
    @classmethod
    def validate_currency(cls, v: Any) -> str | None:
        if v is None:
            return None
        return ensure_currency(v)

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str | None) -> str | None:
        if v is not None and v not in ASSET_STATUSES:
            raise ValueError("状态取值不合法")
        return v

    @field_validator("remind_days", mode="before")
    @classmethod
    def validate_days(cls, v: Any) -> list[int] | None:
        if v is None:
            return None
        return ensure_days(v)


class DocumentCreate(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    doc_type: str = "other"
    expires_on: date | None = None
    location: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=5000)
    reminders_enabled: bool = True
    remind_days: list[int] | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("名称不能为空")
        return v

    @field_validator("doc_type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        if v not in DOC_TYPES:
            raise ValueError("证件类型不合法")
        return v

    @field_validator("remind_days", mode="before")
    @classmethod
    def validate_days(cls, v: Any) -> list[int] | None:
        if v is None:
            return None
        return ensure_days(v)


class DocumentUpdate(UpdateModel):
    NON_NULL_FIELDS: ClassVar[frozenset[str]] = frozenset({'doc_type', 'name', 'remind_days', 'reminders_enabled'})
    name: str | None = Field(default=None, min_length=1, max_length=120)
    doc_type: str | None = None
    expires_on: date | None = None
    location: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=5000)
    reminders_enabled: bool | None = None
    remind_days: list[int] | None = None

    @field_validator("doc_type")
    @classmethod
    def validate_type(cls, v: str | None) -> str | None:
        if v is not None and v not in DOC_TYPES:
            raise ValueError("证件类型不合法")
        return v

    @field_validator("remind_days", mode="before")
    @classmethod
    def validate_days(cls, v: Any) -> list[int] | None:
        if v is None:
            return None
        return ensure_days(v)


class InsuranceCreate(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    insurer: str | None = Field(default=None, max_length=120)
    coverage_type: str | None = Field(default=None, max_length=120)
    expires_on: date | None = None
    location: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=5000)
    reminders_enabled: bool = True
    remind_days: list[int] | None = None
    premium: Decimal | None = None
    currency: str = "CNY"

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("名称不能为空")
        return v

    @field_validator("premium", mode="before")
    @classmethod
    def validate_money(cls, v: Any) -> Decimal | None:
        return ensure_money(v)

    @field_validator("currency", mode="before")
    @classmethod
    def validate_currency(cls, v: Any) -> str:
        return ensure_currency(v)

    @field_validator("remind_days", mode="before")
    @classmethod
    def validate_days(cls, v: Any) -> list[int] | None:
        if v is None:
            return None
        return ensure_days(v)


class InsuranceUpdate(UpdateModel):
    NON_NULL_FIELDS: ClassVar[frozenset[str]] = frozenset({'currency', 'name', 'remind_days', 'reminders_enabled'})
    name: str | None = Field(default=None, min_length=1, max_length=120)
    insurer: str | None = Field(default=None, max_length=120)
    coverage_type: str | None = Field(default=None, max_length=120)
    expires_on: date | None = None
    location: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=5000)
    reminders_enabled: bool | None = None
    remind_days: list[int] | None = None
    premium: Decimal | None = None
    currency: str | None = None

    @field_validator("premium", mode="before")
    @classmethod
    def validate_money(cls, v: Any) -> Decimal | None:
        return ensure_money(v)

    @field_validator("currency", mode="before")
    @classmethod
    def validate_currency(cls, v: Any) -> str | None:
        if v is None:
            return None
        return ensure_currency(v)

    @field_validator("remind_days", mode="before")
    @classmethod
    def validate_days(cls, v: Any) -> list[int] | None:
        if v is None:
            return None
        return ensure_days(v)


class VaultItemCreate(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    item_type: str
    account_label: str | None = Field(default=None, max_length=200)
    url: str | None = None
    secret: str
    note: str | None = Field(default=None, max_length=5000)
    tag_ids: list[UUID] | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("名称不能为空")
        return v

    @field_validator("item_type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        if v not in ITEM_TYPES:
            raise ValueError("类型取值不合法")
        return v

    @field_validator("url", mode="before")
    @classmethod
    def validate_url(cls, v: Any) -> str | None:
        return ensure_url(v)

    @field_validator("secret")
    @classmethod
    def validate_secret(cls, v: str) -> str:
        if not v or len(v.encode("utf-8")) > 32768:
            raise ValueError("密钥长度不合法")
        return v

    @field_validator("tag_ids", mode="before")
    @classmethod
    def validate_tags(cls, v: Any) -> list[UUID] | None:
        return ensure_tags(v)


class VaultItemUpdate(UpdateModel):
    NON_NULL_FIELDS: ClassVar[frozenset[str]] = frozenset({'item_type', 'name', 'secret'})
    name: str | None = Field(default=None, min_length=1, max_length=120)
    item_type: str | None = None
    account_label: str | None = Field(default=None, max_length=200)
    url: str | None = None
    secret: str | None = None
    note: str | None = Field(default=None, max_length=5000)
    tag_ids: list[UUID] | None = None

    @field_validator("item_type")
    @classmethod
    def validate_type(cls, v: str | None) -> str | None:
        if v is not None and v not in ITEM_TYPES:
            raise ValueError("类型取值不合法")
        return v

    @field_validator("url", mode="before")
    @classmethod
    def validate_url(cls, v: Any) -> str | None:
        return ensure_url(v)

    @field_validator("secret")
    @classmethod
    def validate_secret(cls, v: str | None) -> str | None:
        if v is not None and (not v or len(v.encode("utf-8")) > 32768):
            raise ValueError("密钥长度不合法")
        return v

    @field_validator("tag_ids", mode="before")
    @classmethod
    def validate_tags(cls, v: Any) -> list[UUID] | None:
        return ensure_tags(v)


class TodoCreate(StrictModel):
    title: str = Field(min_length=1, max_length=120)
    note: str | None = Field(default=None, max_length=5000)
    due_at: datetime | None = None
    remind_at: datetime | None = None
    priority: int = Field(default=3, ge=1, le=5)
    status: str = "open"

    @field_validator("title")
    @classmethod
    def strip_title(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("标题不能为空")
        return v

    @field_validator("due_at", "remind_at", mode="before")
    @classmethod
    def validate_dt(cls, v: Any) -> datetime | None:
        return ensure_dt(v)

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        if v not in TODO_STATUSES:
            raise ValueError("状态取值不合法")
        return v


class TodoUpdate(UpdateModel):
    NON_NULL_FIELDS: ClassVar[frozenset[str]] = frozenset({'priority', 'status', 'title'})
    title: str | None = Field(default=None, min_length=1, max_length=120)
    note: str | None = Field(default=None, max_length=5000)
    due_at: datetime | None = None
    remind_at: datetime | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    status: str | None = None

    @field_validator("due_at", "remind_at", mode="before")
    @classmethod
    def validate_dt(cls, v: Any) -> datetime | None:
        return ensure_dt(v)

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str | None) -> str | None:
        if v is not None and v not in TODO_STATUSES:
            raise ValueError("状态取值不合法")
        return v


class TagCreate(StrictModel):
    name: str = Field(min_length=1, max_length=40)
    color: str = "#409EFF"

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("名称不能为空")
        return v

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: str) -> str:
        if not COLOR_RE.match(v):
            raise ValueError("颜色须形如 #RRGGBB")
        return v.upper()


class TagUpdate(UpdateModel):
    NON_NULL_FIELDS: ClassVar[frozenset[str]] = frozenset({'color', 'name'})
    name: str | None = Field(default=None, min_length=1, max_length=40)
    color: str | None = None

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: str | None) -> str | None:
        if v is not None and not COLOR_RE.match(v):
            raise ValueError("颜色须形如 #RRGGBB")
        return v.upper() if v else v


class TagLinksRequest(StrictModel):
    entity_type: str
    entity_id: UUID
    tag_ids: list[UUID] = Field(default_factory=list, max_length=50)

    @field_validator("tag_ids", mode="before")
    @classmethod
    def validate_tags(cls, v: Any) -> list[UUID]:
        return ensure_tags(v) or []


class ReminderTestRequest(StrictModel):
    channel: str

    @field_validator("channel")
    @classmethod
    def validate_channel(cls, v: str) -> str:
        if v not in ("email", "feishu", "webhook"):
            raise ValueError("仅支持测试 email/feishu/webhook 渠道")
        return v


class SettingsUpdate(UpdateModel):
    NON_NULL_FIELDS: ClassVar[frozenset[str]] = frozenset({'default_remind_days', 'email_enabled', 'feishu_enabled', 'timezone', 'webhook_enabled'})
    timezone: str | None = Field(default=None, max_length=64)
    notification_email: str | None = Field(default=None, max_length=320)
    email_enabled: bool | None = None
    feishu_enabled: bool | None = None
    webhook_enabled: bool | None = None
    default_remind_days: list[int] | None = None

    @field_validator("default_remind_days", mode="before")
    @classmethod
    def validate_days(cls, v: Any) -> list[int] | None:
        if v is None:
            return None
        return ensure_days(v)

    @field_validator("notification_email")
    @classmethod
    def validate_email(cls, v: str | None) -> str | None:
        if v is None:
            return None
        value = v.strip().lower()
        if not EMAIL_RE.match(value):
            raise ValueError("邮箱格式不合法")
        return value


class ExportRequest(StrictModel):
    include_vault_metadata: bool = False
