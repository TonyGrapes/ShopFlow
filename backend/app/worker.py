# app/worker.py
"""
arq-воркер ShopFlow.

Компенсирует «вебхук всегда отвечает 200» из ПЗ-1.5:
- `reconcile_stale_pending_payments` — сверяет зависшие PENDING-платежи
  с авторитетным статусом шлюза;
- `retry_unprocessed_payment_events` — подхватывает события, пришедшие
  раньше создания платежа.

Обе задачи используют `handle_payment_event` (идемпотентность и атомарность)
и работают в собственной сессии БД: воркер — отдельный процесс без FastAPI
`get_db`.
"""
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.enum import PaymentStatus
from app.db.session import get_async_session_factory
from app.models.payment import Payment
from app.models.payment_event import PaymentEvent
from app.services.payment_factory import get_payment_gateway
from app.services.payment_gateway import GatewayStatus
from app.services.webhook_service import handle_payment_event

logger = logging.getLogger(__name__)

RECEIVED = "received"
ERROR = "error"


@asynccontextmanager
async def _session_scope():
    """Сессия воркера: commit при успехе, rollback при ошибке, close всегда."""
    session = get_async_session_factory()()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def _fail_payment(db: AsyncSession, payment_id: int) -> None:
    """Payment PENDING -> FAILED под FOR UPDATE. Заказ остаётся PENDING."""
    payment = (
        await db.execute(
            select(Payment)
            .where(Payment.id == payment_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if payment is None or payment.status != PaymentStatus.PENDING:
        return
    payment.status = PaymentStatus.FAILED
    await db.flush()


async def _reconcile_stale_pending_payments(db: AsyncSession) -> None:
    settings = get_settings()
    cutoff = datetime.now(UTC) - timedelta(
        minutes=settings.STALE_PAYMENT_THRESHOLD_MINUTES
    )

    payment_ids = (
        await db.execute(
            select(Payment.id).where(
                Payment.status == PaymentStatus.PENDING,
                Payment.external_id.isnot(None),
                Payment.created_at < cutoff,
            )
        )
    ).scalars().all()

    gateway = get_payment_gateway()

    for payment_id in payment_ids:
        try:
            # Savepoint: сбой одного платежа не ломает остальные.
            async with db.begin_nested():
                payment = await db.get(Payment, payment_id)
                if payment is None:
                    continue

                gw = await gateway.get_payment(payment.external_id)

                if gw.status == GatewayStatus.SUCCEEDED:
                    event = {
                        "event": "payment.succeeded",
                        "object": {
                            "id": payment.external_id,
                            "status": "succeeded",
                        },
                    }
                    await handle_payment_event(db, event)
                elif gw.status == GatewayStatus.CANCELED:
                    await _fail_payment(db, payment_id)
                # PENDING — оставляем до следующего цикла.
        except Exception:
            logger.exception(
                "Stale payment reconcile failed: payment_id=%s",
                payment_id,
            )


async def _retry_unprocessed_payment_events(db: AsyncSession) -> None:
    settings = get_settings()
    now = datetime.now(UTC)
    retry_cutoff = now - timedelta(
        minutes=settings.EARLY_EVENT_RETRY_DELAY_MINUTES
    )
    expire_cutoff = now - timedelta(
        hours=settings.EARLY_EVENT_EXPIRE_HOURS
    )

    events = (
        await db.execute(
            select(PaymentEvent).where(
                PaymentEvent.status == RECEIVED,
                PaymentEvent.payment_id.is_(None),
                PaymentEvent.created_at < retry_cutoff,
            )
        )
    ).scalars().all()

    for event in events:
        try:
            raw_payload = event.raw_payload or {}
            external_id = (raw_payload.get("object") or {}).get("id")
            payment = None
            if external_id is not None:
                payment = (
                    await db.execute(
                        select(Payment).where(
                            Payment.external_id == external_id
                        )
                    )
                ).scalar_one_or_none()

            if payment is not None:
                async with db.begin_nested():
                    # `handle_payment_event` идемпотентен по
                    # (provider, event_key): пока «ранняя» строка
                    # существует, повтор был бы классифицирован как
                    # duplicate и не обработал платёж. Удаляем плейсхолдер
                    # и отдаём событие обычному пути.
                    await db.execute(
                        delete(PaymentEvent).where(
                            PaymentEvent.id == event.id
                        )
                    )
                    await db.flush()
                    await handle_payment_event(db, raw_payload)
            elif event.created_at < expire_cutoff:
                event.status = ERROR
                event.processed_at = now
                await db.flush()
        except Exception:
            logger.exception(
                "Unprocessed payment event retry failed: event_id=%s",
                event.id,
            )


async def reconcile_stale_pending_payments(
    ctx,
    db: AsyncSession | None = None,
) -> None:
    """Cron: сверить PENDING-платежи старше порога."""
    if db is not None:
        await _reconcile_stale_pending_payments(db)
        return
    async with _session_scope() as session:
        await _reconcile_stale_pending_payments(session)


async def retry_unprocessed_payment_events(
    ctx,
    db: AsyncSession | None = None,
) -> None:
    """Cron: повторить ранние события вебхука."""
    if db is not None:
        await _retry_unprocessed_payment_events(db)
        return
    async with _session_scope() as session:
        await _retry_unprocessed_payment_events(session)


class WorkerSettings:
    """Конфигурация arq-воркера."""

    functions = [
        reconcile_stale_pending_payments,
        retry_unprocessed_payment_events,
    ]
    cron_jobs = [
        # Каждые 5 минут.
        cron(
            reconcile_stale_pending_payments,
            minute=set(range(0, 60, 5)),
            run_at_startup=True,
        ),
        # Каждую минуту: порог раннего события — 1 минута.
        cron(retry_unprocessed_payment_events, run_at_startup=True),
    ]
    redis_settings = RedisSettings.from_dsn(
        get_settings().redis_url_with_password
    )
