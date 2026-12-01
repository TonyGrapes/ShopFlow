# app/services/yookassa_gateway.py
"""
Реальный клиент ЮKassa API v3 за интерфейсом PaymentGateway.

Сеть ходит только этот класс; доменная логика и `process_payment` от
провайдера не зависят. Basic auth и Idempotence-Key обязательны.
"""
import logging
from datetime import datetime
from decimal import Decimal

import httpx

from app.services.payment_gateway import GatewayPayment, GatewayStatus, PaymentGateway

logger = logging.getLogger(__name__)

_STATUS_MAP: dict[str, GatewayStatus] = {
    "pending": GatewayStatus.PENDING,
    "waiting_for_capture": GatewayStatus.PENDING,
    "succeeded": GatewayStatus.SUCCEEDED,
    "canceled": GatewayStatus.CANCELED,
}


def map_yookassa_status(status: str) -> GatewayStatus:
    """
    Маппинг статуса ЮKassa на провайдерский GatewayStatus.

    Неизвестный статус → PENDING (безопасный дефолт: не завершаем платёж
    ошибочно) + warning в лог.
    """
    mapped = _STATUS_MAP.get(status)
    if mapped is None:
        logger.warning("Unknown YooKassa status %r, defaulting to PENDING", status)
        return GatewayStatus.PENDING
    return mapped


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class YooKassaGateway(PaymentGateway):
    """Клиент ЮKassa API v3 (create/get payment)."""

    provider = "yookassa"

    def __init__(
        self,
        shop_id: str,
        secret_key: str,
        return_url: str,
        api_url: str = "https://api.yookassa.ru/v3",
        timeout: float = 10.0,
    ) -> None:
        self._return_url = return_url
        self._client = httpx.AsyncClient(
            auth=(shop_id, secret_key),
            base_url=api_url,
            timeout=httpx.Timeout(timeout, connect=5.0),
        )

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
        payload = {
            "amount": {"value": str(amount), "currency": currency},
            "description": description,
            "confirmation": {
                "type": "redirect",
                "return_url": return_url or self._return_url,
            },
            "metadata": {"order_public_id": order_public_id},
        }
        response = await self._request(
            "POST",
            "/payments",
            json=payload,
            headers={"Idempotence-Key": idempotence_key},
        )
        return self._parse_payment(response.json())

    async def get_payment(self, external_id: str) -> GatewayPayment:
        response = await self._request("GET", f"/payments/{external_id}")
        return self._parse_payment(response.json())

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _request(
        self,
        method: str,
        url: str,
        **kwargs,
    ) -> httpx.Response:
        try:
            response = await self._client.request(method, url, **kwargs)
        except httpx.HTTPError:
            # Без заголовков/тела: там может быть Basic auth.
            logger.exception("YooKassa request failed: %s %s", method, url)
            raise

        if response.is_error:
            logger.error(
                "YooKassa API error: %s %s -> HTTP %s",
                method,
                url,
                response.status_code,
            )
            response.raise_for_status()

        return response

    @staticmethod
    def _parse_payment(body: dict) -> GatewayPayment:
        amount = body["amount"]
        return GatewayPayment(
            external_id=body["id"],
            status=map_yookassa_status(body["status"]),
            amount=Decimal(str(amount["value"])),
            currency=amount["currency"],
            provider="yookassa",
            confirmation_url=(body.get("confirmation") or {}).get(
                "confirmation_url"
            ),
            paid_at=_parse_datetime(body.get("paid_at")),
        )
