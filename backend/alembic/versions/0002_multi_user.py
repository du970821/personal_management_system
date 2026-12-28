"""multi-user ownership, per-user constraints, registration rate limit

Revision ID: 0002_multi_user
Revises: 0001_initial
Create Date: 2026-12-27
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_multi_user"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OWNED_TABLES = (
    "brands",
    "purchases",
    "wishlist_items",
    "subscriptions",
    "assets",
    "documents",
    "insurance_policies",
    "todos",
    "tags",
    "taggings",
    "favorites",
)

INDEXES = {
    "brands": "ix_brands_user",
    "purchases": "ix_purchases_user",
    "wishlist_items": "ix_wishlist_user",
    "subscriptions": "ix_subscriptions_user",
    "assets": "ix_assets_user",
    "documents": "ix_documents_user",
    "insurance_policies": "ix_insurance_user",
    "todos": "ix_todos_user",
    "tags": "ix_tags_user",
}


def _fk_name(table: str) -> str:
    return f"fk_{table}_user_id_users"


def upgrade() -> None:
    bind = op.get_bind()

    for table in OWNED_TABLES:
        op.add_column(table, sa.Column("user_id", sa.UUID(as_uuid=True), nullable=True))

    op.create_table(
        "registration_attempts",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("email_lower", sa.String(length=320), nullable=False),
        sa.Column("ip", sa.String(length=64), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index(
        "ix_registration_attempts_email_time",
        "registration_attempts",
        ["email_lower", "created_at"],
    )
    op.create_index(
        "ix_registration_attempts_ip_time",
        "registration_attempts",
        ["ip", "created_at"],
    )
    op.create_index("ix_registration_attempts_time", "registration_attempts", ["created_at"])

    user_ids = bind.execute(sa.text("SELECT id FROM users")).scalars().all()
    if len(user_ids) == 1:
        uid = user_ids[0]
        for table in OWNED_TABLES:
            bind.execute(sa.text(f'UPDATE "{table}" SET user_id = :uid WHERE user_id IS NULL'), {"uid": uid})
    elif len(user_ids) == 0:
        for table in OWNED_TABLES:
            has_rows = bind.execute(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{table}")')).scalar()
            if has_rows:
                raise RuntimeError(
                    f"migration aborted: table {table} has rows but users table is empty"
                )
    else:
        raise RuntimeError(
            "migration aborted: legacy schema contains multiple users; expected exactly one"
        )

    for table in OWNED_TABLES:
        op.alter_column(table, "user_id", existing_type=sa.UUID(as_uuid=True), nullable=False)
        op.create_foreign_key(_fk_name(table), table, "users", ["user_id"], ["id"], ondelete="CASCADE")

    for table, index_name in INDEXES.items():
        op.create_index(index_name, table, ["user_id"])
    op.create_index(
        "ix_taggings_user_entity",
        "taggings",
        ["user_id", "entity_type", "entity_id"],
    )
    op.create_index(
        "ix_favorites_user_type_time",
        "favorites",
        ["user_id", "entity_type", "created_at"],
    )

    op.execute('DROP INDEX IF EXISTS "uq_brands_lower_name"')
    op.execute('CREATE UNIQUE INDEX "uq_brands_user_lower_name" ON "brands" ("user_id", lower("name"))')
    op.execute('DROP INDEX IF EXISTS "uq_tags_lower_name"')
    op.execute('CREATE UNIQUE INDEX "uq_tags_user_lower_name" ON "tags" ("user_id", lower("name"))')

    op.drop_constraint("favorites_pkey", "favorites", type_="primary")
    op.create_primary_key("favorites_pkey", "favorites", ["user_id", "entity_type", "entity_id"])
    op.drop_index("ix_favorites_type_time", table_name="favorites")

    # Replace the legacy global unique constraint on reminder_jobs.dedupe_key.
    conname = bind.execute(
        sa.text(
            """
            SELECT conname FROM pg_constraint
            WHERE conrelid = 'reminder_jobs'::regclass
              AND contype = 'u'
              AND array_length(conkey, 1) = 1
              AND (
                SELECT attname FROM pg_attribute
                WHERE attrelid = conrelid AND attnum = conkey[1]
              ) = 'dedupe_key'
            LIMIT 1
            """
        )
    ).scalar()
    if conname:
        op.drop_constraint(conname, "reminder_jobs", type_="unique")
    else:
        bind.execute(sa.text('DROP INDEX IF EXISTS "ix_reminder_jobs_dedupe_key"'))
    op.create_unique_constraint(
        "uq_reminder_jobs_user_dedupe", "reminder_jobs", ["user_id", "dedupe_key"]
    )


def downgrade() -> None:
    bind = op.get_bind()

    op.drop_constraint("uq_reminder_jobs_user_dedupe", "reminder_jobs", type_="unique")
    op.create_unique_constraint(
        "reminder_jobs_dedupe_key_key", "reminder_jobs", ["dedupe_key"]
    )

    op.drop_index("ix_favorites_user_type_time", table_name="favorites")
    op.drop_constraint("favorites_pkey", "favorites", type_="primary")
    op.create_primary_key("favorites_pkey", "favorites", ["entity_type", "entity_id"])
    op.create_index("ix_favorites_type_time", "favorites", ["entity_type", "created_at"])

    op.execute('DROP INDEX IF EXISTS "uq_brands_user_lower_name"')
    op.execute('DROP INDEX IF EXISTS "uq_tags_user_lower_name"')

    op.drop_index("ix_taggings_user_entity", table_name="taggings")
    for table, index_name in INDEXES.items():
        op.drop_index(index_name, table_name=table)

    for table in OWNED_TABLES:
        op.drop_constraint(_fk_name(table), table, type_="foreignkey")

    for table in OWNED_TABLES:
        op.drop_column(table, "user_id")

    op.execute('CREATE UNIQUE INDEX "uq_brands_lower_name" ON "brands" (lower("name"))')
    op.execute('CREATE UNIQUE INDEX "uq_tags_lower_name" ON "tags" (lower("name"))')

    op.drop_index("ix_registration_attempts_time", table_name="registration_attempts")
    op.drop_index("ix_registration_attempts_ip_time", table_name="registration_attempts")
    op.drop_index("ix_registration_attempts_email_time", table_name="registration_attempts")
    op.drop_table("registration_attempts")
