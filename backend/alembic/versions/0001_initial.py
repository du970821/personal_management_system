"""initial schema (23 tables, pg_trgm, indexes and constraints)

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-27
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

from app.db import Base
import app.models  # noqa: F401

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TRGM_INDEXES = [
    ("brands", "name"),
    ("brands", "notes"),
    ("purchases", "item_name"),
    ("purchases", "note"),
    ("purchases", "fit_note"),
    ("wishlist_items", "name"),
    ("wishlist_items", "note"),
    ("subscriptions", "service_name"),
    ("subscriptions", "plan"),
    ("subscriptions", "account_label"),
    ("subscriptions", "note"),
    ("assets", "name"),
    ("assets", "manufacturer"),
    ("assets", "model"),
    ("assets", "location"),
    ("documents", "name"),
    ("documents", "location"),
    ("insurance_policies", "name"),
    ("insurance_policies", "insurer"),
    ("insurance_policies", "note"),
    ("todos", "title"),
    ("todos", "note"),
    ("tags", "name"),
    ("vault_items", "name"),
    ("vault_items", "account_label"),
    ("vault_items", "url"),
]


def upgrade() -> None:
    bind = op.get_bind()
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    Base.metadata.create_all(bind=bind)
    for table, column in TRGM_INDEXES:
        op.execute(
            f'CREATE INDEX IF NOT EXISTS "ix_trgm_{table}_{column}" '
            f'ON "{table}" USING gin ("{column}" gin_trgm_ops)'
        )


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
