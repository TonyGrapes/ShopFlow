# app/services/payment_gateway.py
"""
Абстракция платёжного шлюза.

Здесь живёт провайдерский `GatewayStatus`, а не доменный `PaymentStatus`.
Конкретная реализация (эмулятор, ЮKassa) сама решает, как её статусы
маппятся на домен — сервис платежей получает уже нормализованный результат.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum


class GatewayStatus(StrEnum):
    """Статус платежа на стороне провайдера (не доменный PaymentStatus)."""

    PENDING = "pending"
    SUCCEEDED = "succeeded"
    CANCELED = "canceled"


@dataclass(slots=True)
class GatewayPayment:
    """Нормализованный ответ шлюза, не зависящий от конкретного провайдера."""

    external_id: str
    status: GatewayStatus
    amount: Decimal
    currency: str
    provider: str
    confirmation_url: str | None = None
    paid_at: datetime | None = None


class PaymentGateway(ABC):
    """Контракт платёжного шлюза."""

    # Имя провайдера для сохранения в Payment.provider.
    provider: str = "emulator"

    @abstractmethod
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
        """Создать платёж. Реализация обязана быть идемпотентной по ключу."""

    @abstractmethod
    async def get_payment(self, external_id: str) -> GatewayPayment:
        """Получить актуальный статус платежа по внешнему id."""
