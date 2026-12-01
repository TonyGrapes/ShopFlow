# app/api/v1/endpoints/webhooks.py
"""
Публичные вебхуки платёжного шлюза.

Авторизации нет: запрос приходит от ЮKassa. Источник проверяется по
IP allowlist, а тело — через авторитетный `gateway.get_payment()` в
`webhook_service`. Ответ всегда 200 для известных исходов, чтобы шлюз
не делал лишних ретраев.
"""
import hashlib
import hmac
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_db
from app.services import webhook_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def _check_hmac_signature(request: Request, raw_body: bytes, secret: str) -> bool:
    """Проверить необязательную dev-подпись X-ShopFlow-Signature."""
    signature = request.headers.get("X-ShopFlow-Signature", "")
    if signature.startswith("sha256="):
        signature = signature.removeprefix("sha256=")
    expected = hmac.new(
        secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(signature, expected)


@router.post("/payment")
async def receive_payment_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    raw_body = await request.body()

    # 1. IP allowlist — только для реального ЮKassa.
    #    X-Forwarded-For намеренно не доверяем: за прокси нужна отдельная
    #    настройка доверенных прокси, иначе allowlist обходится заголовком.
    client_host = request.client.host if request.client else None
    if (
        settings.PAYMENT_GATEWAY == "yookassa"
        and settings.YOOKASSA_WEBHOOK_IPS
        and client_host not in settings.YOOKASSA_WEBHOOK_IPS
    ):
        logger.warning(
            "Payment webhook rejected by IP allowlist: ip=%s", client_host
        )
        raise HTTPException(status_code=403, detail="Forbidden")

    # 2. Необязательная HMAC-подпись для dev/эмулятора.
    if settings.ENVIRONMENT == "dev" or settings.PAYMENT_GATEWAY in (
        "",
        "emulator",
    ):
        secret = settings.WEBHOOK_SECRET
        if secret and not _check_hmac_signature(request, raw_body, secret):
            logger.warning("Payment webhook rejected: invalid signature")
            raise HTTPException(status_code=403, detail="Invalid signature")

    # 3. Сырой JSON → dict. Битое тело не должно вызывать ретраи.
    try:
        event = json.loads(raw_body)
        if not isinstance(event, dict):
            raise ValueError("event body must be a JSON object")
    except (ValueError, TypeError):
        logger.warning("Payment webhook: invalid JSON body")
        return {"status": "ignored"}

    # 4. Обработка. Любой известный исход → 200.
    try:
        result, _payment = await webhook_service.handle_payment_event(db, event)
    except Exception:
        logger.exception("Payment webhook processing failed")
        return {"status": "error"}

    return {"status": result}
