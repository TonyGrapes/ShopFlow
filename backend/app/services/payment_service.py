# app/services/payment_service.py
"""
Сервис платежей.

Контракт:
- Идемпотентность по ключу клиента: `external_id` из запроса — это
  `idempotence_key` для шлюза; сам `Payment.external_id` берётся из ответа
  шлюза.
- Семантика webhook: если платёжный шлюз повторит webhook — мы
  не спишем дважды.
- Статус шлюза маппится на доменный PaymentStatus:
  SUCCEEDED → COMPLETED (order → PAID), PENDING → PENDING,
  CANCELED → FAILED (order остаётся PENDING).
- Если шлюз упал — создаётся Payment(FAILED), order остаётся PENDING,
  клиент может повторить.

Согласовано на ревью Эпика 5:
- external_id шлюза занят другим order → 409
- external_id шлюза занят этим order → 200 (idempotent replay)
- order уже paid → 409
- order canceled/shipped/delivered → 422
"""
import logging
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ValidationError
from app.db.enum import OrderStatus, PaymentMethod, PaymentStatus
from app.db.errors import is_unique_violation
from app.models.order import Order
from app.models.payment import Payment
from app.schemas.payment import PaymentResponse
from app.services.payment_factory import get_payment_gateway
from app.services.payment_gateway import GatewayStatus, PaymentGateway

logger = logging.getLogger(__name__)

_PAYMENT_EXTERNAL_ID_CONSTRAINT = "idx_payments_external_id"


async def process_payment(
    db: AsyncSession,
    order: Order,
    external_id: str | None,
    method: PaymentMethod,
    gateway: PaymentGateway | None = None,
) -> Payment:
    """
    Обрабатывает платёж через шлюз и синхронизирует Payment/Order.

    Порядок:
    1. Проверки статуса order (canceled/shipped/delivered → 422).
    2. Вызов шлюза (вне блокировки строки): idempotence_key = external_id
       клиента или новый uuid4.
    3. Idempotency по external_id шлюза: тот же order → replay, другой → 409.
    4. Маппинг GatewayStatus → PaymentStatus и (для SUCCEEDED) атомарный
       UPDATE order.status=PAID WHERE status=PENDING RETURNING.
    5. Payment INSERT + flush.
    6. refresh(order).

    RACE-02: атомарный UPDATE до INSERT гарантирует, что только один
    параллельный запрос создаст Payment. Второй получит ConflictError.
    """
    if gateway is None:
        gateway = get_payment_gateway()

    idempotence_key = external_id or uuid4().hex

    # 1. Проверки статуса заказа до похода в шлюз.
    if order.status == OrderStatus.CANCELED:
        raise ValidationError(
            "Cannot pay for a canceled order",
            code="order_canceled",
        )

    if order.status not in (OrderStatus.PENDING, OrderStatus.PAID):
        raise ValidationError(
            f"Order in status '{order.status.value}' cannot be paid",
            code="order_not_payable",
            extra={"status": order.status.value},
        )

    # 2. Вызов шлюза. Идемпотентность обеспечивает сам шлюз по ключу.
    try:
        gateway_payment = await gateway.create_payment(
            amount=order.total,
            currency="RUB",
            description=f"Order {order.public_id}",
            order_public_id=str(order.public_id),
            idempotence_key=idempotence_key,
        )
    except Exception:
        logger.exception(
            "Payment gateway failed: order=%s idempotence_key=%s",
            order.public_id,
            idempotence_key,
        )
        payment = Payment(
            order_id=order.id,
            amount=order.total,
            currency="RUB",
            provider=gateway.provider,
            confirmation_url=None,
            payment_method=method,
            status=PaymentStatus.FAILED,
            external_id=None,
            paid_at=None,
        )
        db.add(payment)
        await db.flush()
        await db.refresh(order)
        return payment

    # 3. Idempotency по external_id, который вернул шлюз.
    existing = (
        await db.execute(
            select(Payment).where(Payment.external_id == gateway_payment.external_id)
        )
    ).scalar_one_or_none()

    if existing is not None:
        if existing.order_id == order.id:
            logger.info(
                "Idempotent replay: external_id=%s order=%s payment=%s",
                gateway_payment.external_id,
                order.public_id,
                existing.public_id,
            )
            return existing
        raise ConflictError(
            "external_id already used by another order",
            code="external_id_taken",
            extra={"external_id": gateway_payment.external_id},
        )

    # 4. Маппинг статуса шлюза на доменный статус.
    now = datetime.now(UTC)

    if gateway_payment.status == GatewayStatus.SUCCEEDED:
        # Атомарный захват заказа: только один параллельный платёж выиграет.
        update_result = await db.execute(
            update(Order)
            .where(
                Order.id == order.id,
                Order.status == OrderStatus.PENDING,
            )
            .values(status=OrderStatus.PAID)
            .returning(Order.id)
        )
        if update_result.first() is None:
            raise ConflictError(
                "Order is not pending",
                code="order_not_payable",
                extra={"status": order.status.value},
            )
        payment_status = PaymentStatus.COMPLETED
        paid_at = gateway_payment.paid_at or now
    elif gateway_payment.status == GatewayStatus.PENDING:
        payment_status = PaymentStatus.PENDING
        paid_at = None
    else:  # GatewayStatus.CANCELED
        payment_status = PaymentStatus.FAILED
        paid_at = None

    # 5. Payment INSERT.
    payment = Payment(
        order_id=order.id,
        amount=gateway_payment.amount,
        currency=gateway_payment.currency,
        provider=gateway_payment.provider,
        confirmation_url=gateway_payment.confirmation_url,
        payment_method=method,
        status=payment_status,
        external_id=gateway_payment.external_id,
        paid_at=paid_at,
    )
    db.add(payment)

    try:
        await db.flush()
    except IntegrityError as exc:
        if is_unique_violation(exc, _PAYMENT_EXTERNAL_ID_CONSTRAINT):
            existing = (
                await db.execute(
                    select(Payment).where(
                        Payment.external_id == gateway_payment.external_id
                    )
                )
            ).scalar_one_or_none()
            if existing is not None and existing.order_id == order.id:
                return existing
            raise ConflictError(
                "external_id already used",
                code="external_id_taken",
                extra={"external_id": gateway_payment.external_id},
            ) from exc
        logger.exception("Unexpected IntegrityError on process_payment")
        raise

    # 6. Refresh order — статус изменён через UPDATE, не через ORM.
    await db.refresh(order)

    logger.info(
        "Payment processed: order=%s payment=%s external_id=%s status=%s",
        order.public_id,
        payment.public_id,
        gateway_payment.external_id,
        payment_status.value,
    )
    return payment


def serialize_payment(payment: Payment) -> PaymentResponse:
    """Единая сериализация PaymentResponse — используется в orders и payments."""
    return PaymentResponse(
        public_id=payment.public_id,
        status=payment.status,
        amount=payment.amount,
        currency=payment.currency,
        provider=payment.provider,
        confirmation_url=payment.confirmation_url,
        method=payment.payment_method,
        external_id=payment.external_id,
        paid_at=payment.paid_at,
        created_at=payment.created_at,
    )
