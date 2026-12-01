# tests/test_worker.py
"""ПЗ-1.6: arq-воркер — сверка зависших платежей и ретрай ранних событий."""
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app import worker
from app.db.enum import OrderStatus, PaymentMethod, PaymentStatus
from app.models.payment import Payment
from app.models.payment_event import PaymentEvent
from app.services import webhook_service
from app.services.payment_gateway import (
    GatewayPayment,
    GatewayStatus,
    PaymentGateway,
)


class _StubGateway(PaymentGateway):
    provider = "yookassa"

    def __init__(
        self,
        *,
        status: GatewayStatus = GatewayStatus.SUCCEEDED,
        amount: Decimal = Decimal("2000.00"),
        error: Exception | None = None,
    ) -> None:
        self.status = status
        self.amount = amount
        self.error = error
        self.calls: list[str] = []

    async def create_payment(self, **kwargs) -> GatewayPayment:
        raise NotImplementedError

    async def get_payment(self, external_id: str) -> GatewayPayment:
        self.calls.append(external_id)
        if self.error is not None:
            raise self.error
        return GatewayPayment(
            external_id=external_id,
            status=self.status,
            amount=self.amount,
            currency="RUB",
            provider="yookassa",
            confirmation_url=None,
            paid_at=datetime.now(UTC),
        )


async def _make_payment(
    db_session,
    order,
    *,
    external_id: str = "yk-stale-1",
    status: PaymentStatus = PaymentStatus.PENDING,
    age_minutes: int = 30,
) -> Payment:
    created_at = datetime.now(UTC) - timedelta(minutes=age_minutes)
    payment = Payment(
        order_id=order.id,
        amount=order.total,
        currency="RUB",
        provider="yookassa",
        payment_method=PaymentMethod.CARD,
        status=status,
        external_id=external_id,
        created_at=created_at,
        updated_at=created_at,
    )
    db_session.add(payment)
    await db_session.flush()
    return payment


async def _make_event(
    db_session,
    *,
    external_id: str = "yk-stale-1",
    age_minutes: int = 2,
    status: str = "received",
    payment_id: int | None = None,
) -> PaymentEvent:
    created_at = datetime.now(UTC) - timedelta(minutes=age_minutes)
    event = PaymentEvent(
        provider="yookassa",
        event_key=f"payment.succeeded:{external_id}:succeeded",
        payment_id=payment_id,
        raw_payload={
            "event": "payment.succeeded",
            "object": {"id": external_id, "status": "succeeded"},
        },
        status=status,
        created_at=created_at,
    )
    db_session.add(event)
    await db_session.flush()
    return event


class TestReconcileStalePendingPayments:
    @pytest.mark.asyncio
    async def test_succeeded_marks_payment_and_order_paid(
        self, db_session, order, monkeypatch
    ):
        payment = await _make_payment(db_session, order, age_minutes=30)
        gateway = _StubGateway(amount=order.total)
        monkeypatch.setattr(worker, "get_payment_gateway", lambda: gateway)
        monkeypatch.setattr(
            webhook_service, "get_payment_gateway", lambda: gateway
        )

        await worker.reconcile_stale_pending_payments(
            None, db=db_session
        )

        await db_session.refresh(payment)
        await db_session.refresh(order)
        assert payment.status == PaymentStatus.COMPLETED
        assert payment.paid_at is not None
        assert order.status == OrderStatus.PAID

    @pytest.mark.asyncio
    async def test_canceled_marks_payment_failed_order_stays_pending(
        self, db_session, order, monkeypatch
    ):
        payment = await _make_payment(db_session, order, age_minutes=30)
        gateway = _StubGateway(status=GatewayStatus.CANCELED)
        monkeypatch.setattr(worker, "get_payment_gateway", lambda: gateway)

        await worker.reconcile_stale_pending_payments(
            None, db=db_session
        )

        await db_session.refresh(payment)
        await db_session.refresh(order)
        assert payment.status == PaymentStatus.FAILED
        assert order.status == OrderStatus.PENDING

    @pytest.mark.asyncio
    async def test_young_payment_is_skipped(
        self, db_session, order, monkeypatch
    ):
        payment = await _make_payment(db_session, order, age_minutes=5)
        gateway = _StubGateway(amount=order.total)
        monkeypatch.setattr(worker, "get_payment_gateway", lambda: gateway)

        await worker.reconcile_stale_pending_payments(
            None, db=db_session
        )

        await db_session.refresh(payment)
        assert payment.status == PaymentStatus.PENDING
        assert gateway.calls == []

    @pytest.mark.asyncio
    async def test_gateway_error_keeps_payment_pending_and_logs(
        self, db_session, order, monkeypatch, caplog
    ):
        payment = await _make_payment(db_session, order, age_minutes=30)
        gateway = _StubGateway(error=RuntimeError("gateway down"))
        monkeypatch.setattr(worker, "get_payment_gateway", lambda: gateway)

        with caplog.at_level(
            logging.ERROR, logger="app.worker"
        ):
            await worker.reconcile_stale_pending_payments(
                None, db=db_session
            )

        await db_session.refresh(payment)
        assert payment.status == PaymentStatus.PENDING
        assert "Stale payment reconcile failed" in caplog.text


class TestRetryUnprocessedPaymentEvents:
    @pytest.mark.asyncio
    async def test_early_event_is_processed_once_payment_exists(
        self, db_session, order, monkeypatch
    ):
        await _make_payment(db_session, order, age_minutes=30)
        event = await _make_event(
            db_session, external_id="yk-stale-1", age_minutes=2
        )
        gateway = _StubGateway(amount=order.total)
        monkeypatch.setattr(worker, "get_payment_gateway", lambda: gateway)
        monkeypatch.setattr(
            webhook_service, "get_payment_gateway", lambda: gateway
        )

        await worker.retry_unprocessed_payment_events(
            None, db=db_session
        )

        await db_session.refresh(order)
        assert order.status == OrderStatus.PAID

        processed = (
            await db_session.execute(
                select(PaymentEvent).where(
                    PaymentEvent.event_key == event.event_key
                )
            )
        ).scalar_one()
        assert processed.status == "processed"
        assert processed.payment_id is not None
        assert processed.processed_at is not None

    @pytest.mark.asyncio
    async def test_event_without_payment_older_than_hour_errors(
        self, db_session
    ):
        event = await _make_event(
            db_session,
            external_id="missing-ext",
            age_minutes=120,
        )

        await worker.retry_unprocessed_payment_events(
            None, db=db_session
        )

        await db_session.refresh(event)
        assert event.status == "error"
        assert event.processed_at is not None

    @pytest.mark.asyncio
    async def test_event_without_payment_younger_than_hour_stays_received(
        self, db_session
    ):
        event = await _make_event(
            db_session,
            external_id="missing-ext",
            age_minutes=30,
        )

        await worker.retry_unprocessed_payment_events(
            None, db=db_session
        )

        await db_session.refresh(event)
        assert event.status == "received"
        assert event.processed_at is None
