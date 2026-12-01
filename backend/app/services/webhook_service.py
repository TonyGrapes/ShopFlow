# app/services/webhook_service.py
"""
Обработка уведомлений платёжного шлюза.

Телу вебхука не доверяем: статус подтверждается авторитетным запросом
`gateway.get_payment(external_id)`, а переход Payment/Order выполняется
под `SELECT ... FOR UPDATE` в одной транзакции.

Идемпотентность — уникальный ключ `(provider, event_key)` в `payment_events`.
Коммит выполняет `get_db`; сервис делает только `flush()`.
"""
import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.enum import OrderStatus, PaymentStatus
from app.models.order import Order
from app.models.payment import Payment
from app.models.payment_event import PaymentEvent
from app.services.payment_factory import get_payment_gateway
from app.services.payment_gateway import GatewayStatus

logger = logging.getLogger(__name__)

PROVIDER = "yookassa"
SUCCEEDED_EVENT = "payment.succeeded"


async def handle_payment_event(
    db: AsyncSession,
    event: dict,
) -> tuple[str, Payment | None]:
    """
    Обработать событие шлюза.

    Возвращает `(status, payment)`:
    - "processed" — платёж переведён в COMPLETED, заказ — в PAID;
    - "duplicate" — событие уже обрабатывалось;
    - "payment_not_found" — платёж с таким external_id не найден;
    - "mismatch" — авторитетная сверка не прошла;
    - "already_completed" — платёж уже был COMPLETED.
    """
    event_type = event.get("event")
    obj = event.get("object") or {}
    object_id = obj.get("id")
    object_status = obj.get("status")
    provider = obj.get("provider") or PROVIDER

    event_key = f"{event_type}:{object_id}:{object_status}"

    # 1. Идемпотентность: вставка события с ON CONFLICT DO NOTHING.
    insert_stmt = (
        pg_insert(PaymentEvent)
        .values(
            provider=provider,
            event_key=event_key,
            raw_payload=event,
            status="received",
        )
        .on_conflict_do_nothing(index_elements=["provider", "event_key"])
        .returning(PaymentEvent.id)
    )
    event_id = (await db.execute(insert_stmt)).scalar_one_or_none()
    if event_id is None:
        logger.info("Duplicate webhook event: %s", event_key)
        return "duplicate", None

    payment_event = await db.get(PaymentEvent, event_id)

    # 2. Ищем платёж по внешнему id шлюза.
    payment = (
        await db.execute(
            select(Payment).where(Payment.external_id == object_id)
        )
    ).scalar_one_or_none()

    if payment is None:
        logger.warning(
            "Webhook payment not found: event=%s external_id=%s",
            event_type,
            object_id,
        )
        # Событие остаётся в статусе "received" — платёж может появиться позже.
        await db.flush()
        return "payment_not_found", None

    payment_event.payment_id = payment.id

    # 3. Авторитетная сверка через шлюз (телу события не доверяем).
    gateway = get_payment_gateway()
    gw = await gateway.get_payment(object_id)

    mismatch = event_type != SUCCEEDED_EVENT or (
        gw.status != GatewayStatus.SUCCEEDED
        or gw.amount != payment.amount
        or gw.currency != payment.currency
    )
    if mismatch:
        logger.warning(
            "Webhook verification mismatch: event=%s external_id=%s "
            "gateway_status=%s gateway_amount=%s payment_amount=%s "
            "gateway_currency=%s payment_currency=%s",
            event_type,
            object_id,
            gw.status,
            gw.amount,
            payment.amount,
            gw.currency,
            payment.currency,
        )
        payment_event.status = "error"
        await db.flush()
        return "mismatch", payment

    # 4. Атомарный переход: блокируем платёж и связанный заказ.
    locked_payment = (
        await db.execute(
            select(Payment)
            .where(Payment.id == payment.id)
            .with_for_update()
        )
    ).scalar_one()

    if locked_payment.status == PaymentStatus.COMPLETED:
        logger.info(
            "Webhook payment already completed: external_id=%s",
            object_id,
        )
        payment_event.status = "skipped"
        await db.flush()
        return "already_completed", locked_payment

    locked_order = (
        await db.execute(
            select(Order)
            .where(Order.id == locked_payment.order_id)
            .with_for_update()
        )
    ).scalar_one()

    now = datetime.now(UTC)
    locked_payment.status = PaymentStatus.COMPLETED
    locked_payment.paid_at = gw.paid_at or now
    if locked_order.status == OrderStatus.PENDING:
        locked_order.status = OrderStatus.PAID

    payment_event.status = "processed"
    payment_event.processed_at = now

    await db.flush()

    logger.info(
        "Webhook processed: payment=%s order=%s external_id=%s",
        locked_payment.public_id,
        locked_order.public_id,
        object_id,
    )
    return "processed", locked_payment
