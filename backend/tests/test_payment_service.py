# tests/test_payment_service.py
"""
Тесты payment_service: идемпотентность, проверки статуса order.
"""
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.exceptions import ConflictError, ValidationError
from app.db.enum import OrderStatus, PaymentMethod, PaymentStatus
from app.models.payment import Payment
from app.services import payment_service
from app.services.emulator_gateway import EmulatorGateway
from app.services.payment_gateway import (
    GatewayPayment,
    GatewayStatus,
    PaymentGateway,
)


class TestProcessPaymentHappy:
    """Успешная оплата."""

    @pytest.mark.asyncio
    async def test_pay_pending_order(self, db_session, order):
        payment = await payment_service.process_payment(
            db=db_session,
            order=order,
            external_id="ext-1",
            method=PaymentMethod.CARD,
        )
        assert payment.id is not None
        # external_id теперь генерирует шлюз, а клиентский ключ — лишь
        # idempotence_key для вызова шлюза.
        assert payment.external_id is not None
        assert payment.external_id != "ext-1"
        assert payment.status == PaymentStatus.COMPLETED
        assert payment.amount == order.total
        assert payment.paid_at is not None
        assert payment.provider == "emulator"
        assert payment.confirmation_url is None

        # order перешёл в paid
        assert order.status == OrderStatus.PAID


class TestProcessPaymentIdempotency:
    """Replay того же external_id."""

    @pytest.mark.asyncio
    async def test_same_external_id_same_order_returns_existing(
        self, db_session, order
    ):
        """Повторный вызов с тем же external_id возвращает тот же Payment."""
        p1 = await payment_service.process_payment(
            db=db_session, order=order,
            external_id="ext-2", method=PaymentMethod.CARD,
        )
        p2 = await payment_service.process_payment(
            db=db_session, order=order,
            external_id="ext-2", method=PaymentMethod.CARD,
        )
        assert p1.id == p2.id
        assert p1.public_id == p2.public_id

        # Только один Payment в БД
        payments = (await db_session.execute(
            select(Payment).where(Payment.order_id == order.id)
        )).scalars().all()
        assert len(payments) == 1
        assert p1.external_id == p2.external_id

    @pytest.mark.asyncio
    async def test_same_external_id_different_order_409(
        self, db_session, order, address, admin_user, product
    ):
        """external_id занят другим заказом → 409."""
        from app.models.order import Order as OrderModel

        # Создаём второй заказ (принадлежит admin_user)
        other_order = OrderModel(
            user_id=admin_user.id,
            total=Decimal("500.00"),
            status=OrderStatus.PENDING,
            shipping_address_id=address.id,   # address verified_user — не важно для теста
        )
        db_session.add(other_order)
        await db_session.flush()

        # Платим первый заказ с external_id
        await payment_service.process_payment(
            db=db_session, order=order,
            external_id="ext-shared", method=PaymentMethod.CARD,
        )

        # Платим второй заказ с тем же external_id → 409
        with pytest.raises(ConflictError) as exc:
            await payment_service.process_payment(
                db=db_session, order=other_order,
                external_id="ext-shared", method=PaymentMethod.CARD,
            )
        assert exc.value.status_code == 409
        assert exc.value.code == "external_id_taken"


class TestProcessPaymentStateChecks:
    """Проверки статуса order."""

    @pytest.mark.asyncio
    async def test_canceled_order_422(self, db_session, order):
        order.status = OrderStatus.CANCELED
        await db_session.flush()

        with pytest.raises(ValidationError) as exc:
            await payment_service.process_payment(
                db=db_session, order=order,
                external_id="ext-canceled", method=PaymentMethod.CARD,
            )
        assert exc.value.status_code == 422
        assert exc.value.code == "order_canceled"

    @pytest.mark.asyncio
    async def test_delivered_order_422(self, db_session, order):
        order.status = OrderStatus.DELIVERED
        await db_session.flush()

        with pytest.raises(ValidationError) as exc:
            await payment_service.process_payment(
                db=db_session, order=order,
                external_id="ext-delivered", method=PaymentMethod.CARD,
            )
        assert exc.value.status_code == 422
        assert exc.value.code == "order_not_payable"

    @pytest.mark.asyncio
    async def test_no_external_id_creates_new_payment(
        self, db_session, order
    ):
        """Без external_id — шлюзу уходит сгенерированный idempotence_key."""
        p1 = await payment_service.process_payment(
            db=db_session, order=order,
            external_id=None, method=PaymentMethod.CARD,
        )
        assert p1.external_id is not None
        assert p1.status == PaymentStatus.COMPLETED


class _PendingYooKassaGateway(PaymentGateway):
    """YooKassa-подобный шлюз: платёж создан и ждёт подтверждения."""

    provider = "yookassa"

    async def create_payment(self, **kwargs) -> GatewayPayment:
        return GatewayPayment(
            external_id="yk-pending-1",
            status=GatewayStatus.PENDING,
            amount=kwargs["amount"],
            currency=kwargs["currency"],
            provider="yookassa",
            confirmation_url="https://yookassa.ru/checkout/yk-pending-1",
            paid_at=None,
        )

    async def get_payment(self, external_id: str) -> GatewayPayment:
        raise NotImplementedError


class TestProcessPaymentGatewayFields:
    """ПЗ-1.4: поля из ответа шлюза и редирект/эмулятор."""

    @pytest.mark.asyncio
    async def test_emulator_succeeds_without_confirmation_url(
        self, db_session, order
    ):
        payment = await payment_service.process_payment(
            db=db_session,
            order=order,
            external_id="emulator-key",
            method=PaymentMethod.CARD,
            gateway=EmulatorGateway(),
        )

        assert payment.status == PaymentStatus.COMPLETED
        assert payment.provider == "emulator"
        assert payment.confirmation_url is None
        assert payment.paid_at is not None
        assert order.status == OrderStatus.PAID

    @pytest.mark.asyncio
    async def test_pending_yookassa_saves_confirmation_url(
        self, db_session, order
    ):
        gateway = _PendingYooKassaGateway()
        payment = await payment_service.process_payment(
            db=db_session,
            order=order,
            external_id="yookassa-key",
            method=PaymentMethod.CARD,
            gateway=gateway,
        )

        assert payment.status == PaymentStatus.PENDING
        assert payment.provider == "yookassa"
        assert payment.external_id == "yk-pending-1"
        assert (
            payment.confirmation_url
            == "https://yookassa.ru/checkout/yk-pending-1"
        )
        assert payment.paid_at is None
        # Заказ остаётся pending до подтверждения через вебхук.
        assert order.status == OrderStatus.PENDING

        response = payment_service.serialize_payment(payment)
        assert (
            response.confirmation_url
            == "https://yookassa.ru/checkout/yk-pending-1"
        )
        assert response.provider == "yookassa"