"""remove TOTP columns and mfa_challenges table

Revision ID: 0003_remove_totp
Revises: 0002_multi_user
Create Date: 2026-12-27
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_remove_totp"
down_revision: Union[str, None] = "0002_multi_user"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TOTP_COLUMNS = (
    "totp_last_used_step",
    "totp_enabled",
    "totp_key_version",
    "totp_nonce",
    "totp_ciphertext",
)


def upgrade() -> None:
    # Delete the MFA challenge table first: it owns indexes and the FK to users.
    op.drop_table("mfa_challenges")
    for column in TOTP_COLUMNS:
        op.drop_column("users", column)


def downgrade() -> None:
    # Rebuild empty TOTP columns/table for development and tests only.
    # Deleted TOTP seed data cannot be recovered.
    op.add_column("users", sa.Column("totp_ciphertext", sa.LargeBinary(), nullable=True))
    op.add_column("users", sa.Column("totp_nonce", sa.LargeBinary(), nullable=True))
    op.add_column("users", sa.Column("totp_key_version", sa.Integer(), nullable=True))
    op.add_column(
        "users",
        sa.Column("totp_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("users", sa.Column("totp_last_used_step", sa.BigInteger(), nullable=True))
    op.create_table(
        "mfa_challenges",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=128), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default=sa.text("5")),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ip", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "ix_mfa_challenges_user_expires",
        "mfa_challenges",
        ["user_id", "expires_at"],
    )
