"""HTTP-роутеры сервиса заказов."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.dependencies import get_session
from app.schemas import OrderCreateRequest, OrderCreateResponse
from app.service import OrderService

# Роутер без префикса: путь объявляется явно и совпадает с контрактом `/orders`.
router = APIRouter(tags=["orders"])


@router.post(
    "/orders",
    status_code=status.HTTP_201_CREATED,
    response_model=OrderCreateResponse,
    summary="Создать заказ",
)
def create_order(
    payload: OrderCreateRequest,
    session: Session = Depends(get_session),
) -> OrderCreateResponse:
    """Создаёт заказ, списывает деньги и остатки, возвращает 201 Created.

    Ошибки предметной области преобразуются в 404/409 обработчиками приложения.
    """
    order = OrderService(session).create_order(payload)

    # Возвращаем строго те поля, которые зафиксированы в контракте ответа.
    return OrderCreateResponse(
        order_id=order.id,
        user_id=order.user_id,
        total_price=order.total_price,
        status=order.status,
    )


@router.get("/health", summary="Проверка доступности сервиса")
def health() -> dict[str, str]:
    """Отдаёт простой признак живости — удобно для readiness-проверок."""
    return {"status": "ok"}
