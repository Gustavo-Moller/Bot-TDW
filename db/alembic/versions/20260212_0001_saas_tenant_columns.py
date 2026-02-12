"""saas tenant columns baseline

Revision ID: 20260212_0001
Revises:
Create Date: 2026-02-12 00:00:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

# revision identifiers, used by Alembic.
revision = "20260212_0001"
down_revision = None
branch_labels = None
depends_on = None


def _table_exists(table_name: str) -> bool:
    bind = op.get_bind()
    inspector = inspect(bind)
    return table_name in inspector.get_table_names()


def _column_exists(table_name: str, column_name: str) -> bool:
    bind = op.get_bind()
    inspector = inspect(bind)
    if table_name not in inspector.get_table_names():
        return False
    return any(col.get("name") == column_name for col in inspector.get_columns(table_name))


def _index_exists(table_name: str, index_name: str) -> bool:
    bind = op.get_bind()
    inspector = inspect(bind)
    if table_name not in inspector.get_table_names():
        return False
    return any(idx.get("name") == index_name for idx in inspector.get_indexes(table_name))


def _ensure_column(table_name: str, column: sa.Column) -> None:
    if not _table_exists(table_name):
        return
    if _column_exists(table_name, str(column.name)):
        return
    with op.batch_alter_table(table_name) as batch_op:
        batch_op.add_column(column)


def _ensure_index(
    table_name: str,
    index_name: str,
    columns: list[str],
) -> None:
    if not _table_exists(table_name):
        return
    if _index_exists(table_name, index_name):
        return
    op.create_index(index_name, table_name, columns)


def upgrade() -> None:
    _ensure_column(
        "vip_members",
        sa.Column("tenant_owner_id", sa.Integer(), nullable=False, server_default="0"),
    )
    _ensure_column(
        "vip_payments",
        sa.Column("tenant_owner_id", sa.Integer(), nullable=False, server_default="0"),
    )
    _ensure_column(
        "custom_embeds",
        sa.Column("tenant_owner_id", sa.Integer(), nullable=False, server_default="0"),
    )
    _ensure_column(
        "xp_totals",
        sa.Column("tenant_owner_id", sa.Integer(), nullable=False, server_default="0"),
    )

    _ensure_index(
        "vip_members",
        "idx_vip_members_tenant_guild_active",
        ["tenant_owner_id", "guild_id", "active"],
    )
    _ensure_index(
        "vip_payments",
        "idx_vip_payments_tenant_guild_status",
        ["tenant_owner_id", "guild_id", "status"],
    )
    _ensure_index(
        "custom_embeds",
        "idx_custom_embeds_tenant_guild",
        ["tenant_owner_id", "guild_id"],
    )
    _ensure_index(
        "xp_totals",
        "idx_xp_totals_tenant_guild_user",
        ["tenant_owner_id", "guild_id", "user_id"],
    )


def downgrade() -> None:
    for table_name, index_name in [
        ("vip_members", "idx_vip_members_tenant_guild_active"),
        ("vip_payments", "idx_vip_payments_tenant_guild_status"),
        ("custom_embeds", "idx_custom_embeds_tenant_guild"),
        ("xp_totals", "idx_xp_totals_tenant_guild_user"),
    ]:
        if _table_exists(table_name) and _index_exists(table_name, index_name):
            op.drop_index(index_name, table_name=table_name)

    for table_name in ["vip_members", "vip_payments", "custom_embeds", "xp_totals"]:
        if not _table_exists(table_name):
            continue
        if not _column_exists(table_name, "tenant_owner_id"):
            continue
        with op.batch_alter_table(table_name) as batch_op:
            batch_op.drop_column("tenant_owner_id")
