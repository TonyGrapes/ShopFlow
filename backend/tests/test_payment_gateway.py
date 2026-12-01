# tests/test_payment_gateway.py
"""Тесты абстракции платёжного шлюза: фабрика, эмулятор, интеграция сервиса."""
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.db.enum import OrderStatus, PaymentMethod, PaymentStatus
from app.services import payment_service
from app.services.emulator_gateway import EmulatorGateway
from app.services.payment_factory import build_payment_gateway
from app.services.payment_gateway import GatewayPayment, GatewayStatus, PaymentGateway
from app.services.yookassa_gateway import YooKassaGateway


def _settings(**overrides):
    base = {
        "PAYMENT_GATEWAY": "",
        "YOOKASSA_SHOP_ID": "",
        "YOOKASSA_SECRET_KEY": SecretStr(""),
        "YOOKASSA_RETURN_URL": "https://shop.example/return",
        "YOOKASSA_API_URL": "https://api.yookassa.ru/v3",
    }
    base.update(overrides)
    return SimpleNamespace(**base)


async def _create(
    gateway: PaymentGateway,
    *,
    amount: Decimal = Decimal("100.00"),
    key: str = "key-1",
) -> GatewayPayment:
    return await gateway.create_payment(
        amount=amount,
        currency="RUB",
        description="Order test",
        order_public_id="order-public-id",
        idempotence_key=key,
    )


class TestPaymentFactory:
    def test_empty_uses_emulator(self):
        assert isinstance(build_payment_gateway(_settings()), EmulatorGateway)

    def test_explicit_emulator(self):
        gateway = build_payment_gateway(_settings(PAYMENT_GATEWAY="emulator"))
        assert isinstance(gateway, EmulatorGateway)

    def test_yookassa_without_keys_fails(self):
        with pytest.raises(RuntimeError, match="requires YOOKASSA_SHOP_ID"):
            build_payment_gateway(_settings(PAYMENT_GATEWAY="yookassa"))

    @pytest.mark.asyncio
    async def test_yookassa_with_keys_returns_gateway(self):
        settings = _settings(
            PAYMENT_GATEWAY="yookassa",
            YOOKASSA_SHOP_ID="shop",
            YOOKASSA_SECRET_KEY=SecretStr("secret"),
        )
        gateway = build_payment_gateway(settings)
        try:
            assert isinstance(gateway, YooKassaGateway)
        finally:
            await gateway.aclose()

    def test_unknown_gateway_fails(self):
        with pytest.raises(RuntimeError, match="Unknown PAYMENT_GATEWAY"):
            build_payment_gateway(_settings(PAYMENT_GATEWAY="stripe"))


class TestEmulatorGateway:
    @pytest.mark.asyncio
    async def test_create_payment_succeeded(self):
        payment = await _create(EmulatorGateway())
        assert payment.status == GatewayStatus.SUCCEEDED
        assert payment.external_id
        assert payment.amount == Decimal("100.00")
        assert payment.currency == "RUB"
        assert payment.paid_at is not None

    @pytest.mark.asyncio
    async def test_idempotent_by_key(self):
        gateway = EmulatorGateway()
        p1 = await _create(gateway, key="same-key")
        p2 = await _create(gateway, key="same-key")
        assert p1.external_id == p2.external_id

    @pytest.mark.asyncio
    async def test_get_payment_known(self):
        gateway = EmulatorGateway()
        created = await _create(gateway, key="known-key")
        fetched = await gateway.get_payment(created.external_id)
        assert fetched.external_id == created.external_id
        assert fetched.status == GatewayStatus.SUCCEEDED

    @pytest.mark.asyncio
    async def test_get_payment_unknown_is_succeeded(self):
        fetched = await EmulatorGateway().get_payment("unknown-id")
        assert fetched.external_id == "unknown-id"
        assert fetched.status == GatewayStatus.SUCCEEDED


class _FailingGateway(PaymentGateway):
    async def create_payment(self, **kwargs) -> GatewayPayment:
        raise RuntimeError("gateway down")

    async def get_payment(self, external_id: str) -> GatewayPayment:
        raise RuntimeError("gateway down")


class _StaticGateway(PaymentGateway):
    """Возвращает заранее заданный статус — для проверки маппинга."""

    def __init__(self, status: GatewayStatus) -> None:
        self.status = status

    async def create_payment(self, **kwargs) -> GatewayPayment:
        return GatewayPayment(
            external_id=f"static-{self.status.value}",
            status=self.status,
            amount=kwargs["amount"],
            currency=kwargs["currency"],
            provider="emulator",
            paid_at=None,
        )

    async def get_payment(self, external_id: str) -> GatewayPayment:
        raise NotImplementedError


class TestProcessPaymentWithGateway:
    @pytest.mark.asyncio
    async def test_emulator_completes_order(self, db_session, order):
        payment = await payment_service.process_payment(
            db=db_session,
            order=order,
            external_id="gateway-ext-1",
            method=PaymentMethod.CARD,
            gateway=EmulatorGateway(),
        )
        assert payment.status == PaymentStatus.COMPLETED
        assert payment.external_id is not None
        assert order.status == OrderStatus.PAID

    @pytest.mark.asyncio
    async def test_pending_gateway_keeps_order_pending(self, db_session, order):
        payment = await payment_service.process_payment(
            db=db_session,
            order=order,
            external_id="gateway-pending-1",
            method=PaymentMethod.CARD,
            gateway=_StaticGateway(GatewayStatus.PENDING),
        )
        assert payment.status == PaymentStatus.PENDING
        assert payment.paid_at is None
        assert order.status == OrderStatus.PENDING

    @pytest.mark.asyncio
    async def test_canceled_gateway_marks_payment_failed(self, db_session, order):
        payment = await payment_service.process_payment(
            db=db_session,
            order=order,
            external_id="gateway-canceled-1",
            method=PaymentMethod.CARD,
            gateway=_StaticGateway(GatewayStatus.CANCELED),
        )
        assert payment.status == PaymentStatus.FAILED
        assert order.status == OrderStatus.PENDING

    @pytest.mark.asyncio
    async def test_gateway_failure_marks_payment_failed(self, db_session, order):
        payment = await payment_service.process_payment(
            db=db_session,
            order=order,
            external_id="gateway-fail-1",
            method=PaymentMethod.CARD,
            gateway=_FailingGateway(),
        )
        assert payment.status == PaymentStatus.FAILED
        assert payment.external_id is None
        assert order.status == OrderStatus.PENDING
