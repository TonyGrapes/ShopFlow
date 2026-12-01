# tests/test_webhook.py
"""ПЗ-1.5: вебхук ЮKassa — идемпотентность, сверка, атомарный переход."""
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.api.v1.endpoints import dev_payments, webhooks
from app.db.enum import OrderStatus, PaymentMethod, PaymentStatus
from app.models.payment import Payment
from app.models.payment_event import PaymentEvent
from app.services import emulator_gateway, payment_service, webhook_service
from app.services.payment_gateway import (
    GatewayPayment,
    GatewayStatus,
    PaymentGateway,
)


def _event(
    external_id: str = "yk-ext-1",
    *,
    event_type: str = "payment.succeeded",
    status: str = "succeeded",
) -> dict:
    return {
        "event": event_type,
        "object": {"id": external_id, "status": status},
    }


async def _pending_payment(
    db_session,
    order,
    *,
    external_id: str = "yk-ext-1",
    amount: Decimal | None = None,
) -> Payment:
    payment = Payment(
        order_id=order.id,
        amount=amount if amount is not None else order.total,
        currency="RUB",
        provider="yookassa",
        payment_method=PaymentMethod.CARD,
        status=PaymentStatus.PENDING,
        external_id=external_id,
    )
    db_session.add(payment)
    await db_session.flush()
    return payment


async def _get_event(db_session, event_key: str) -> PaymentEvent:
    return (
        await db_session.execute(
            select(PaymentEvent).where(PaymentEvent.event_key == event_key)
        )
    ).scalar_one()


class _StubGateway(PaymentGateway):
    """Управляемый ответ авторитетной сверки."""

    provider = "yookassa"

    def __init__(
        self,
        *,
        status: GatewayStatus = GatewayStatus.SUCCEEDED,
        amount: Decimal | None = None,
        currency: str = "RUB",
        paid_at: datetime | None = None,
    ) -> None:
        self.status = status
        self.amount = amount
        self.currency = currency
        self.paid_at = paid_at

    async def create_payment(self, **kwargs) -> GatewayPayment:
        raise NotImplementedError

    async def get_payment(self, external_id: str) -> GatewayPayment:
        return GatewayPayment(
            external_id=external_id,
            status=self.status,
            amount=(
                self.amount if self.amount is not None else Decimal("2000.00")
            ),
            currency=self.currency,
            provider="yookassa",
            confirmation_url=None,
            paid_at=self.paid_at,
        )


class TestHandlePaymentEvent:
    @pytest.mark.asyncio
    async def test_successful_webhook_completes_payment_and_order(
        self, db_session, order, monkeypatch
    ):
        payment = await _pending_payment(db_session, order)
        gateway = _StubGateway(
            amount=order.total,
            paid_at=datetime.now(UTC),
        )
        monkeypatch.setattr(
            webhook_service, "get_payment_gateway", lambda: gateway
        )

        status, returned = await webhook_service.handle_payment_event(
            db_session, _event()
        )

        assert status == "processed"
        assert returned is not None
        await db_session.refresh(payment)
        await db_session.refresh(order)

        assert payment.status == PaymentStatus.COMPLETED
        assert payment.paid_at is not None
        assert order.status == OrderStatus.PAID

        event_row = await _get_event(
            db_session, "payment.succeeded:yk-ext-1:succeeded"
        )
        assert event_row.status == "processed"
        assert event_row.processed_at is not None
        assert event_row.payment_id == payment.id

    @pytest.mark.asyncio
    async def test_duplicate_event_is_noop(
        self, db_session, order, monkeypatch
    ):
        payment = await _pending_payment(db_session, order)
        gateway = _StubGateway(amount=order.total)
        monkeypatch.setattr(
            webhook_service, "get_payment_gateway", lambda: gateway
        )

        first_status, _ = await webhook_service.handle_payment_event(
            db_session, _event()
        )
        second_status, second_payment = (
            await webhook_service.handle_payment_event(db_session, _event())
        )

        assert first_status == "processed"
        assert second_status == "duplicate"
        assert second_payment is None

        events = (
            await db_session.execute(select(PaymentEvent))
        ).scalars().all()
        assert len(events) == 1

        await db_session.refresh(payment)
        assert payment.status == PaymentStatus.COMPLETED
        assert order.status == OrderStatus.PAID

    @pytest.mark.asyncio
    async def test_payment_not_found(self, db_session, monkeypatch):
        gateway = _StubGateway(amount=Decimal("2000.00"))
        monkeypatch.setattr(
            webhook_service, "get_payment_gateway", lambda: gateway
        )

        status, payment = await webhook_service.handle_payment_event(
            db_session, _event("missing-ext")
        )

        assert status == "payment_not_found"
        assert payment is None

        event_row = await _get_event(
            db_session, "payment.succeeded:missing-ext:succeeded"
        )
        assert event_row.status == "received"
        assert event_row.payment_id is None

    @pytest.mark.asyncio
    async def test_amount_mismatch_keeps_payment_pending(
        self, db_session, order, monkeypatch
    ):
        payment = await _pending_payment(db_session, order)
        gateway = _StubGateway(amount=Decimal("1.00"))
        monkeypatch.setattr(
            webhook_service, "get_payment_gateway", lambda: gateway
        )

        status, returned = await webhook_service.handle_payment_event(
            db_session, _event()
        )

        assert status == "mismatch"
        assert returned is not None and returned.id == payment.id
        await db_session.refresh(payment)
        await db_session.refresh(order)
        assert payment.status == PaymentStatus.PENDING
        assert order.status == OrderStatus.PENDING

        event_row = await _get_event(
            db_session, "payment.succeeded:yk-ext-1:succeeded"
        )
        assert event_row.status == "error"

    @pytest.mark.asyncio
    async def test_gateway_status_mismatch(
        self, db_session, order, monkeypatch
    ):
        await _pending_payment(db_session, order)
        gateway = _StubGateway(
            status=GatewayStatus.CANCELED,
            amount=order.total,
        )
        monkeypatch.setattr(
            webhook_service, "get_payment_gateway", lambda: gateway
        )

        status, _ = await webhook_service.handle_payment_event(
            db_session, _event()
        )
        assert status == "mismatch"

    @pytest.mark.asyncio
    async def test_already_completed_is_skipped(
        self, db_session, order, monkeypatch
    ):
        payment = Payment(
            order_id=order.id,
            amount=order.total,
            currency="RUB",
            provider="yookassa",
            payment_method=PaymentMethod.CARD,
            status=PaymentStatus.COMPLETED,
            external_id="yk-done",
            paid_at=datetime.now(UTC),
        )
        db_session.add(payment)
        await db_session.flush()

        gateway = _StubGateway(amount=order.total)
        monkeypatch.setattr(
            webhook_service, "get_payment_gateway", lambda: gateway
        )

        status, returned = await webhook_service.handle_payment_event(
            db_session, _event("yk-done")
        )

        assert status == "already_completed"
        assert returned is not None and returned.id == payment.id

        event_row = await _get_event(
            db_session, "payment.succeeded:yk-done:succeeded"
        )
        assert event_row.status == "skipped"


class TestWebhookEndpoint:
    @pytest.mark.asyncio
    async def test_processed_event_returns_200(
        self, client, db_session, order, monkeypatch
    ):
        await _pending_payment(db_session, order)
        gateway = _StubGateway(amount=order.total)
        monkeypatch.setattr(
            webhook_service, "get_payment_gateway", lambda: gateway
        )

        response = await client.post(
            "/api/v1/webhooks/payment", json=_event()
        )

        assert response.status_code == 200
        assert response.json() == {"status": "processed"}

    @pytest.mark.asyncio
    async def test_yookassa_rejects_unknown_ip(self, client, monkeypatch):
        fake_settings = SimpleNamespace(
            PAYMENT_GATEWAY="yookassa",
            YOOKASSA_WEBHOOK_IPS=["203.0.113.10"],
            ENVIRONMENT="prod",
            WEBHOOK_SECRET="",
        )
        monkeypatch.setattr(
            webhooks, "get_settings", lambda: fake_settings
        )

        response = await client.post(
            "/api/v1/webhooks/payment", json=_event()
        )

        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_yookassa_accepts_allowed_ip(self, client, monkeypatch):
        fake_settings = SimpleNamespace(
            PAYMENT_GATEWAY="yookassa",
            YOOKASSA_WEBHOOK_IPS=["127.0.0.1"],
            ENVIRONMENT="prod",
            WEBHOOK_SECRET="",
        )
        monkeypatch.setattr(
            webhooks, "get_settings", lambda: fake_settings
        )

        response = await client.post(
            "/api/v1/webhooks/payment",
            json=_event("unknown-for-allowlist"),
        )

        assert response.status_code == 200
        assert response.json() == {"status": "payment_not_found"}


class TestDevSimulator:
    @pytest.mark.asyncio
    async def test_full_path_pending_to_completed(
        self, client, db_session, order, monkeypatch
    ):
        gateway = emulator_gateway.EmulatorGateway()
        monkeypatch.setattr(
            emulator_gateway,
            "get_settings",
            lambda: SimpleNamespace(ENABLE_DEV_PAYMENTS=True),
        )
        monkeypatch.setattr(
            webhook_service, "get_payment_gateway", lambda: gateway
        )
        monkeypatch.setattr(
            dev_payments,
            "get_settings",
            lambda: SimpleNamespace(
                ENVIRONMENT="dev", ENABLE_DEV_PAYMENTS=True
            ),
        )

        payment = await payment_service.process_payment(
            db=db_session,
            order=order,
            external_id=None,
            method=PaymentMethod.CARD,
            gateway=gateway,
        )
        assert payment.status == PaymentStatus.PENDING
        assert payment.confirmation_url == (
            f"/api/v1/dev/orders/{order.public_id}/simulate-payment"
        )

        response = await client.post(
            f"/api/v1/dev/orders/{order.public_id}/simulate-payment"
        )

        assert response.status_code == 303
        assert response.headers["location"] == f"/orders/{order.public_id}"

        await db_session.refresh(payment)
        await db_session.refresh(order)
        assert payment.status == PaymentStatus.COMPLETED
        assert order.status == OrderStatus.PAID

    @pytest.mark.asyncio
    async def test_disabled_simulator_returns_404(
        self, client, monkeypatch
    ):
        monkeypatch.setattr(
            dev_payments,
            "get_settings",
            lambda: SimpleNamespace(
                ENVIRONMENT="dev", ENABLE_DEV_PAYMENTS=False
            ),
        )

        response = await client.post(
            "/api/v1/dev/orders/00000000-0000-0000-0000-000000000000/"
            "simulate-payment"
        )

        assert response.status_code == 404
