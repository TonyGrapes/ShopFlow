# app/services/emulator_gateway.py
"""
Эмулятор платёжного шлюза — работает без ключей и без сети.

Нужен для dev/test: при пустом `PAYMENT_GATEWAY` сервис платежей обязан
работать так же, как раньше (mock-оплата), но уже через общий интерфейс.
"""
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from app.core.config import get_settings
from app.services.payment_gateway import GatewayPayment, GatewayStatus, PaymentGateway


class EmulatorGateway(PaymentGateway):
    """
    In-memory эмулятор.

    Идемпотентность: повторный `create_payment` с тем же `idempotence_key`
    возвращает тот же `GatewayPayment` (тот же `external_id`).
    """

    def __init__(self) -> None:
        self._by_idempotence_key: dict[str, GatewayPayment] = {}
        self._by_external_id: dict[str, GatewayPayment] = {}

    async def create_payment(
        self,
        *,
        amount: Decimal,
        currency: str,
        description: str,
        order_public_id: str,
        idempotence_key: str,
        return_url: str | None = None,
    ) -> GatewayPayment:
        cached = self._by_idempotence_key.get(idempotence_key)
        if cached is not None:
            return cached

        if get_settings().ENABLE_DEV_PAYMENTS:
            # Дев-симулятор: платёж ждёт подтверждения, а «страница оплаты» —
            # локальный endpoint, который пришлёт вебхук-событие.
            payment = GatewayPayment(
                external_id=uuid4().hex,
                status=GatewayStatus.PENDING,
                amount=amount,
                currency=currency,
                provider="emulator",
                confirmation_url=(
                    f"/api/v1/dev/orders/{order_public_id}/simulate-payment"
                ),
                paid_at=None,
            )
        else:
            payment = GatewayPayment(
                external_id=uuid4().hex,
                status=GatewayStatus.SUCCEEDED,
                amount=amount,
                currency=currency,
                provider="emulator",
                confirmation_url=None,
                paid_at=datetime.now(UTC),
            )
        self._by_idempotence_key[idempotence_key] = payment
        self._by_external_id[payment.external_id] = payment
        return payment

    async def get_payment(self, external_id: str) -> GatewayPayment:
        if get_settings().ENABLE_DEV_PAYMENTS:
            # В деве сверка должна проходить для только что созданного
            # PENDING-платежа. Сумма/валюта берутся из кэша создания.
            known = self._by_external_id.get(external_id)
            return GatewayPayment(
                external_id=external_id,
                status=GatewayStatus.SUCCEEDED,
                amount=known.amount if known is not None else Decimal("0.00"),
                currency=known.currency if known is not None else "RUB",
                provider="emulator",
                confirmation_url=None,
                paid_at=datetime.now(UTC),
            )

        known = self._by_external_id.get(external_id)
        if known is not None:
            return known

        # Неизвестный id для эмулятора всё равно считается успешным.
        return GatewayPayment(
            external_id=external_id,
            status=GatewayStatus.SUCCEEDED,
            amount=Decimal("0.00"),
            currency="RUB",
            provider="emulator",
            confirmation_url=None,
            paid_at=datetime.now(UTC),
        )
