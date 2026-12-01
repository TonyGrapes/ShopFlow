# tests/test_migration_payment_events.py
"""ПЗ-1.3: миграция provider/confirmation_url, payment_events, partial unique."""
import asyncio
import os
from pathlib import Path

import asyncpg
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError

from app.db.enum import PaymentMethod, PaymentStatus
from app.models.payment import Payment

MIGRATION_DB_NAME = "shopflow_payment_events_test"
PREVIOUS_REVISION = "707b2e32f1a4"
BACKEND_DIR = Path(__file__).parent.parent
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"


def _sync_db_url(db_name: str) -> str:
    return (
        f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
        f"@{os.getenv('POSTGRES_HOST')}:{os.getenv('POSTGRES_PORT')}/{db_name}"
    )


async def _admin_conn():
    return await asyncpg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        user=os.getenv("POSTGRES_USER"),
        password=os.getenv("POSTGRES_PASSWORD"),
        database="postgres",
    )


async def _create_db(db_name: str) -> None:
    conn = await _admin_conn()
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
        await conn.execute(f'CREATE DATABASE "{db_name}"')
    finally:
        await conn.close()


async def _drop_db(db_name: str) -> None:
    conn = await _admin_conn()
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
    finally:
        await conn.close()


def _run_migrations(db_url: str, revision: str) -> None:
    cfg = Config(str(ALEMBIC_INI))
    os.environ["SHOPFLOW_MIGRATIONS_DB_URL"] = db_url
    try:
        command.upgrade(cfg, revision)
    finally:
        os.environ.pop("SHOPFLOW_MIGRATIONS_DB_URL", None)


def _run_downgrade(db_url: str, revision: str) -> None:
    cfg = Config(str(ALEMBIC_INI))
    os.environ["SHOPFLOW_MIGRATIONS_DB_URL"] = db_url
    try:
        command.downgrade(cfg, revision)
    finally:
        os.environ.pop("SHOPFLOW_MIGRATIONS_DB_URL", None)


async def _insert_pre_migration_rows(conn: asyncpg.Connection) -> None:
    """Минимальные связанные строки на ревизии до ПЗ-1.3."""
    await conn.execute(
        """
        INSERT INTO users
            (id, password_hash, first_name, last_name, phone_number, email)
        VALUES
            (900001, 'x', 'Migration', 'Test', '+70000009001',
             'migration-payment@example.com')
        """
    )
    await conn.execute(
        """
        INSERT INTO addresses
            (id, user_id, address_line1, city, postal_code, country)
        VALUES
            (900001, 900001, 'Test line', 'Test city', '000000', 'RU')
        """
    )
    await conn.execute(
        """
        INSERT INTO orders (id, user_id, total, shipping_address_id)
        VALUES (900001, 900001, 100.00, 900001)
        """
    )
    await conn.execute(
        """
        INSERT INTO payments (id, order_id, amount, payment_method)
        VALUES (900001, 900001, 100.00, 'card')
        """
    )


@pytest_asyncio.fixture
async def migration_db_url():
    await _create_db(MIGRATION_DB_NAME)
    try:
        yield _sync_db_url(MIGRATION_DB_NAME)
    finally:
        await _drop_db(MIGRATION_DB_NAME)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_provider_column_added_and_existing_rows_backfilled(
    migration_db_url: str,
):
    await asyncio.to_thread(_run_migrations, migration_db_url, PREVIOUS_REVISION)

    conn = await asyncpg.connect(dsn=migration_db_url)
    try:
        await _insert_pre_migration_rows(conn)
        await asyncio.to_thread(_run_migrations, migration_db_url, "head")

        row = await conn.fetchrow(
            "SELECT provider, confirmation_url FROM payments WHERE id = 900001"
        )
        assert row["provider"] == "emulator"
        assert row["confirmation_url"] is None

        columns = {
            r["column_name"]: r["is_nullable"]
            for r in await conn.fetch(
                """
                SELECT column_name, is_nullable
                FROM information_schema.columns
                WHERE table_name = 'payments'
                  AND column_name IN ('provider', 'confirmation_url')
                """
            )
        }
        assert columns == {"provider": "NO", "confirmation_url": "YES"}

        # Новый INSERT без provider получает server_default 'emulator'.
        await conn.execute(
            """
            INSERT INTO payments (id, order_id, amount, payment_method)
            VALUES (900002, 900001, 50.00, 'card')
            """
        )
        new_provider = await conn.fetchval(
            "SELECT provider FROM payments WHERE id = 900002"
        )
        assert new_provider == "emulator"
    finally:
        await conn.close()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_payment_events_table_and_unique_index(migration_db_url: str):
    await asyncio.to_thread(_run_migrations, migration_db_url, "head")

    conn = await asyncpg.connect(dsn=migration_db_url)
    try:
        assert await conn.fetchval("SELECT to_regclass('public.payment_events')")

        indexdef = await conn.fetchval(
            """
            SELECT indexdef FROM pg_indexes
            WHERE tablename = 'payment_events'
              AND indexname = 'uq_payment_events_provider_event_key'
            """
        )
        assert indexdef is not None
        assert "UNIQUE" in indexdef
        assert "provider" in indexdef
        assert "event_key" in indexdef

        await conn.execute(
            """
            INSERT INTO payment_events (provider, event_key, raw_payload)
            VALUES ('emulator', 'evt-1', '{}'::jsonb)
            """
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            await conn.execute(
                """
                INSERT INTO payment_events (provider, event_key, raw_payload)
                VALUES ('emulator', 'evt-1', '{}'::jsonb)
                """
            )
    finally:
        await conn.close()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_migration_downgrade_removes_new_schema(migration_db_url: str):
    await asyncio.to_thread(_run_migrations, migration_db_url, "head")
    await asyncio.to_thread(_run_downgrade, migration_db_url, PREVIOUS_REVISION)

    conn = await asyncpg.connect(dsn=migration_db_url)
    try:
        columns = {
            row["column_name"]
            for row in await conn.fetch(
                """
                SELECT column_name FROM information_schema.columns
                WHERE table_name = 'payments'
                """
            )
        }
        assert "provider" not in columns
        assert "confirmation_url" not in columns
        assert await conn.fetchval("SELECT to_regclass('public.payment_events')") is None
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_two_completed_payments_for_one_order_forbidden(db_session, order):
    first = Payment(
        order_id=order.id,
        amount=order.total,
        currency="RUB",
        provider="emulator",
        payment_method=PaymentMethod.CARD,
        status=PaymentStatus.COMPLETED,
    )
    db_session.add(first)
    await db_session.flush()

    second = Payment(
        order_id=order.id,
        amount=order.total,
        currency="RUB",
        provider="emulator",
        payment_method=PaymentMethod.CARD,
        status=PaymentStatus.COMPLETED,
    )
    db_session.add(second)
    with pytest.raises(IntegrityError):
        await db_session.flush()
