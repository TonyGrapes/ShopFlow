# app/api/v1/endpoints/dev_payments.py
"""
Дев-симулятор оплаты: локальная замена страницы ЮKassa.

Доступен только при ENVIRONMENT=dev и ENABLE_DEV_PAYMENTS=true.
"""
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.enum import PaymentStatus
from app.db.session import get_db
from app.models.order import Order
from app.models.payment import Payment
from app.services import webhook_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/dev", tags=["dev-payments"])


@router.post("/orders/{order_public_id}/simulate-payment")
async def simulate_payment(
    order_public_id: str,
    db: AsyncSession = Depends(get_db),
):
    """
    Сформировать payment.succeeded для последнего PENDING-платежа заказа.

    Это ровно тот же путь, что и реальный вебхук: авторитетная сверка +
    атомарный переход Payment/Order.
    """
    settings = get_settings()
    if not (
        settings.ENVIRONMENT == "dev" and settings.ENABLE_DEV_PAYMENTS
    ):
        raise HTTPException(status_code=404, detail="Not found")

    order = (
        await db.execute(
            select(Order).where(Order.public_id == order_public_id)
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    payment = (
        await db.execute(
            select(Payment)
            .where(
                Payment.order_id == order.id,
                Payment.status == PaymentStatus.PENDING,
                Payment.external_id.isnot(None),
            )
            .order_by(Payment.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if payment is None:
        raise HTTPException(
            status_code=404, detail="Pending payment not found"
        )

    event = {
        "event": "payment.succeeded",
        "object": {
            "id": payment.external_id,
            "status": "succeeded",
        },
    }
    await webhook_service.handle_payment_event(db, event)

    logger.info(
        "Dev payment simulated: order=%s external_id=%s",
        order.public_id,
        payment.external_id,
    )
    return RedirectResponse(
        url=f"/orders/{order_public_id}",
        status_code=303,
    )
