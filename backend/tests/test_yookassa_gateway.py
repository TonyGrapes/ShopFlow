# tests/test_yookassa_gateway.py
"""ПЗ-1.2: YooKassaGateway — запросы, парсинг, маппинг статусов, фабрика."""
import json
import logging
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio
from pydantic import SecretStr

from app.services.emulator_gateway import EmulatorGateway
from app.services.payment_factory import build_payment_gateway
from app.services.payment_gateway import GatewayStatus
from app.services.yookassa_gateway import YooKassaGateway, map_yookassa_status

API_URL = "https://api.yookassa.ru/v3"


def _settings(**overrides):
    base = {
        "PAYMENT_GATEWAY": "",
        "YOOKASSA_SHOP_ID": "",
        "YOOKASSA_SECRET_KEY": SecretStr(""),
        "YOOKASSA_RETURN_URL": "https://shop.example/return",
        "YOOKASSA_API_URL": API_URL,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _payment_body(**overrides) -> dict:
    body = {
        "id": "yk-123",
        "status": "pending",
        "amount": {"value": "100.00", "currency": "RUB"},
        "confirmation": {
            "type": "redirect",
            "confirmation_url": "https://yookassa.example/confirm/yk-123",
        },
        "paid_at": None,
    }
    body.update(overrides)
    return body


@pytest_asyncio.fixture
async def gateway_factory():
    """Создаёт шлюз с подменённым транспортом и закрывает клиентов после теста."""
    gateways: list[YooKassaGateway] = []

    def make(handler) -> YooKassaGateway:
        gateway = YooKassaGateway(
            shop_id="shop",
            secret_key="secret",
            return_url="https://shop.example/return",
            api_url=API_URL,
        )
        # Подменяем клиента на httpx.MockTransport: сеть не используется.
        # Приватный атрибут намеренно: конструктор не принимает transport,
        # а менять публичный контракт ради теста не нужно.
        gateway._client = httpx.AsyncClient(
            auth=("shop", "secret"),
            base_url=API_URL,
            transport=httpx.MockTransport(handler),
        )
        gateways.append(gateway)
        return gateway

    try:
        yield make
    finally:
        for gateway in gateways:
            await gateway._client.aclose()


class TestCreatePayment:
    @pytest.mark.asyncio
    async def test_sends_expected_request(self, gateway_factory):
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["request"] = request
            return httpx.Response(200, json=_payment_body())

        gateway = gateway_factory(handler)
        await gateway.create_payment(
            amount=Decimal("100.00"),
            currency="RUB",
            description="Order abc",
            order_public_id="order-public-id",
            idempotence_key="idem-key-1",
        )

        request = captured["request"]
        assert request.method == "POST"
        assert request.url.path == "/v3/payments"
        assert request.headers["Idempotence-Key"] == "idem-key-1"
        assert request.headers["Authorization"].startswith("Basic ")

        data = json.loads(request.read().decode())
        assert data["amount"] == {"value": "100.00", "currency": "RUB"}
        assert data["description"] == "Order abc"
        assert data["confirmation"] == {
            "type": "redirect",
            "return_url": "https://shop.example/return",
        }
        assert data["metadata"] == {"order_public_id": "order-public-id"}

    @pytest.mark.asyncio
    async def test_parses_response(self, gateway_factory):
        body = _payment_body(
            status="succeeded",
            paid_at="2026-12-01T10:05:00Z",
        )

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(201, json=body)

        gateway = gateway_factory(handler)
        payment = await gateway.create_payment(
            amount=Decimal("100.00"),
            currency="RUB",
            description="Order abc",
            order_public_id="order-public-id",
            idempotence_key="idem-key-1",
        )

        assert payment.external_id == "yk-123"
        assert payment.status == GatewayStatus.SUCCEEDED
        assert payment.amount == Decimal("100.00")
        assert payment.currency == "RUB"
        assert payment.provider == "yookassa"
        assert (
            payment.confirmation_url
            == "https://yookassa.example/confirm/yk-123"
        )
        assert payment.paid_at is not None
        assert payment.paid_at.tzinfo is not None

    @pytest.mark.asyncio
    async def test_missing_confirmation_gives_none(self, gateway_factory):
        body = _payment_body()
        body.pop("confirmation")

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=body)

        gateway = gateway_factory(handler)
        payment = await gateway.create_payment(
            amount=Decimal("100.00"),
            currency="RUB",
            description="Order abc",
            order_public_id="order-public-id",
            idempotence_key="idem-key-1",
        )
        assert payment.confirmation_url is None


class TestGetPayment:
    @pytest.mark.asyncio
    async def test_requests_payment_url_and_parses(self, gateway_factory):
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["request"] = request
            return httpx.Response(
                200,
                json=_payment_body(status="canceled"),
            )

        gateway = gateway_factory(handler)
        payment = await gateway.get_payment("yk-123")

        request = captured["request"]
        assert request.method == "GET"
        assert request.url.path == "/v3/payments/yk-123"
        assert payment.external_id == "yk-123"
        assert payment.status == GatewayStatus.CANCELED
        assert payment.provider == "yookassa"


class TestStatusMapping:
    @pytest.mark.parametrize(
        ("external", "expected"),
        [
            ("pending", GatewayStatus.PENDING),
            ("waiting_for_capture", GatewayStatus.PENDING),
            ("succeeded", GatewayStatus.SUCCEEDED),
            ("canceled", GatewayStatus.CANCELED),
        ],
    )
    def test_known_statuses(self, external, expected):
        assert map_yookassa_status(external) == expected

    def test_unknown_status_defaults_to_pending_and_warns(self, caplog):
        with caplog.at_level(
            logging.WARNING, logger="app.services.yookassa_gateway"
        ):
            assert map_yookassa_status("mystery") == GatewayStatus.PENDING
        assert any("mystery" in record.message for record in caplog.records)


class TestHttpErrors:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("status_code", [401, 500])
    async def test_error_status_raises(self, gateway_factory, status_code):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(status_code, json={"type": "error"})

        gateway = gateway_factory(handler)
        with pytest.raises(httpx.HTTPStatusError):
            await gateway.create_payment(
                amount=Decimal("100.00"),
                currency="RUB",
                description="Order abc",
                order_public_id="order-public-id",
                idempotence_key="idem-key-1",
            )


class TestFactory:
    @pytest.mark.asyncio
    async def test_yookassa_with_keys_returns_gateway(self):
        gateway = build_payment_gateway(
            _settings(
                PAYMENT_GATEWAY="yookassa",
                YOOKASSA_SHOP_ID="shop",
                YOOKASSA_SECRET_KEY=SecretStr("secret"),
            )
        )
        try:
            assert isinstance(gateway, YooKassaGateway)
            assert gateway.provider == "yookassa"
        finally:
            await gateway.aclose()

    def test_yookassa_without_keys_raises(self):
        with pytest.raises(RuntimeError, match="requires YOOKASSA_SHOP_ID"):
            build_payment_gateway(_settings(PAYMENT_GATEWAY="yookassa"))

    @pytest.mark.parametrize("mode", ["", "emulator"])
    def test_emulator_modes(self, mode):
        assert isinstance(
            build_payment_gateway(_settings(PAYMENT_GATEWAY=mode)),
            EmulatorGateway,
        )
