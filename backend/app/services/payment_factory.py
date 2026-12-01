# app/services/payment_factory.py
"""Фабрика платёжного шлюза по конфигурации."""
from functools import lru_cache

from app.core.config import Settings, get_settings
from app.services.emulator_gateway import EmulatorGateway
from app.services.payment_gateway import PaymentGateway
from app.services.yookassa_gateway import YooKassaGateway

_EMULATOR_MODES = frozenset({"", "emulator"})


def build_payment_gateway(settings: Settings) -> PaymentGateway:
    """
    Собрать шлюз по значению `PAYMENT_GATEWAY`.

    - пусто / "emulator" → EmulatorGateway (работает без ключей);
    - "yookassa" + ключи → YooKassaGateway (появится в ПЗ-1.2);
    - "yookassa" без ключей → RuntimeError (fail-fast);
    - неизвестное значение → RuntimeError.
    """
    mode = (settings.PAYMENT_GATEWAY or "").strip().lower()

    if mode in _EMULATOR_MODES:
        return EmulatorGateway()

    if mode == "yookassa":
        if (
            not settings.YOOKASSA_SHOP_ID
            or not settings.YOOKASSA_SECRET_KEY.get_secret_value()
        ):
            raise RuntimeError(
                "PAYMENT_GATEWAY=yookassa requires "
                "YOOKASSA_SHOP_ID and YOOKASSA_SECRET_KEY"
            )
        return YooKassaGateway(
            shop_id=settings.YOOKASSA_SHOP_ID,
            secret_key=settings.YOOKASSA_SECRET_KEY.get_secret_value(),
            return_url=settings.YOOKASSA_RETURN_URL,
            api_url=settings.YOOKASSA_API_URL,
        )

    raise RuntimeError(f"Unknown PAYMENT_GATEWAY value: {settings.PAYMENT_GATEWAY!r}")


@lru_cache
def get_payment_gateway() -> PaymentGateway:
    """Кэшированный шлюз приложения (один экземпляр на процесс)."""
    return build_payment_gateway(get_settings())
