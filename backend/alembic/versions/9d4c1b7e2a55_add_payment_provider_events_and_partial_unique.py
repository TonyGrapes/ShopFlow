"""add payment provider, confirmation_url, payment_events and partial unique

Revision ID: 9d4c1b7e2a55
Revises: 707b2e32f1a4
Create Date: 2026-12-01 18:50:00.000000

Подготовка схемы под реальный платёжный шлюз и безопасный вебхук:
- payments.provider (emulator/yookassa), существующие платежи → 'emulator';
- payments.confirmation_url для редиректа на оплату;
- payment_events — журнал вебхуков с идемпотентностью (provider, event_key);
- partial unique index: один completed-платёж на заказ.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "9d4c1b7e2a55"
down_revision: Union[str, Sequence[str], None] = "707b2e32f1a4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. payments.provider — существующие строки получают 'emulator'
    #    через server_default, поэтому отдельный UPDATE не нужен.
    op.add_column(
        "payments",
        sa.Column(
            "provider",
            sa.Text(),
            nullable=False,
            server_default="emulator",
        ),
    )
    op.add_column(
        "payments",
        sa.Column("confirmation_url", sa.Text(), nullable=True),
    )

    # 2. Журнал вебхуков.
    op.create_table(
        "payment_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("event_key", sa.Text(), nullable=False),
        sa.Column("payment_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "raw_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default="received",
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["payment_id"], ["payments.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider",
            "event_key",
            name="uq_payment_events_provider_event_key",
        ),
    )

    # 3. Один completed-платёж на заказ.
    op.create_index(
        "uq_payments_order_completed",
        "payments",
        ["order_id"],
        unique=True,
        postgresql_where=sa.text("status = 'completed'"),
    )


def downgrade() -> None:
    op.drop_index("uq_payments_order_completed", table_name="payments")
    op.drop_table("payment_events")
    op.drop_column("payments", "confirmation_url")
    op.drop_column("payments", "provider")
