"""API-клиент эндпоинта заказов — аналог Page Object для HTTP-интерфейса.

Клиент инкапсулирует путь, способ отправки и диагностику (вложения Allure).
Проверок внутри клиента нет: он только доставляет запрос и возвращает ответ,
поэтому падения не маскируются.
"""

from dataclasses import dataclass
from typing import Any

import allure
from fastapi.testclient import TestClient

from config.contract import ORDERS_PATH
from utils.allure_attach import attach_request, attach_response


@dataclass(frozen=True)
class ApiResponse:
    """Нормализованный ответ API: статус, распарсенное тело и сырой текст."""

    status_code: int
    payload: Any
    text: str


class OrdersApiClient:
    """Клиент для работы с `POST /orders` в тестах."""

    def __init__(self, http_client: TestClient) -> None:
        self._http = http_client

    @allure.step("Отправить POST /orders")
    def create_order(self, body: dict[str, Any]) -> ApiResponse:
        """Отправляет тело заказа, прикладывает запрос и ответ к Allure.

        Тело может быть невалидным: клиент не валидирует данные, это задача сервиса.
        """
        attach_request("POST", ORDERS_PATH, body)
        response = self._http.post(ORDERS_PATH, json=body)

        # Тело ошибки может быть не JSON (например, при внутреннем сбое),
        # поэтому парсинг мягкий: отсутствие JSON фиксируется как None.
        try:
            payload: Any = response.json()
        except ValueError:
            payload = None

        attach_response(response.status_code, payload, response.text)
        return ApiResponse(status_code=response.status_code, payload=payload, text=response.text)

    @allure.step("Отправить POST /orders за пользователя {user_id}")
    def create_order_for(self, user_id: int, items: list[dict[str, int]]) -> ApiResponse:
        """Удобная обёртка: собирает тело из пользователя и позиций."""
        return self.create_order({"user_id": user_id, "items": items})
