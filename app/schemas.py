"""Pydantic-схемы запроса и ответа эндпоинта создания заказа.

Схемы описывают публичный контракт API: невалидные типы, пустой список
позиций и количества вне допустимого диапазона отклоняются с 422.
Типы объявлены строгими (StrictInt), поэтому строки "1" и дробные 2.0
не коэрцятся в int, а считаются невалидными данными.

Отдельно проверяется суммарное количество по каждому товару: строки с
одинаковым product_id складываются. Иначе лимит на количество можно было
бы обойти, разбив один и тот же товар на сто строк по MAX_ITEM_QUANTITY.
"""

from pydantic import BaseModel, Field, StrictInt, model_validator

from app.messages import ITEM_QUANTITY_LIMIT_TEMPLATE

# Максимальное значение, безопасно помещающееся в SQLite INTEGER (64 бита со знаком).
SQLITE_MAX_INT = 2**63 - 1

# Ограничение на количество позиций в одном заказе: защищает от тяжёлых запросов
# и тысяч вставок в одной транзакции.
MAX_ORDER_ITEMS = 100

# Ограничение на количество единиц одного товара в заказе.
MAX_ITEM_QUANTITY = 1_000_000


class OrderItemRequest(BaseModel):
    """Одна позиция заказа: идентификатор товара и количество единиц."""

    # Строгий int: строки и дробные числа отклоняются валидацией.
    product_id: StrictInt = Field(
        ge=1,
        le=SQLITE_MAX_INT,
        description="Идентификатор товара в каталоге",
    )

    # Количество строго положительное и ограничено сверху.
    quantity: StrictInt = Field(
        gt=0,
        le=MAX_ITEM_QUANTITY,
        description="Количество единиц товара, больше нуля",
    )


class OrderCreateRequest(BaseModel):
    """Тело запроса POST /orders."""

    # Строгий int: значение "1" или 1.5 не принимается.
    user_id: StrictInt = Field(
        ge=1,
        le=SQLITE_MAX_INT,
        description="Идентификатор пользователя-покупателя",
    )

    # Заказ без позиций и слишком длинные заказы отклоняются валидацией.
    items: list[OrderItemRequest] = Field(
        min_length=1,
        max_length=MAX_ORDER_ITEMS,
        description="Непустой список позиций заказа",
    )

    @model_validator(mode="after")
    def _validate_aggregated_item_quantity(self) -> "OrderCreateRequest":
        """Не даёт обойти лимит количества, разбив товар на несколько строк.

        Сервис складывает дубли product_id в одно требование, поэтому проверка
        должна смотреть на суммарное количество, а не на каждую строку отдельно.
        """
        # Суммируем количество по каждому товару ровно так же, как это делает сервис.
        totals: dict[int, int] = {}
        for item in self.items:
            totals[item.product_id] = totals.get(item.product_id, 0) + item.quantity

        # Отклоняем запрос при первом же превышении: клиенту важен сам факт отказа.
        for product_id, quantity in totals.items():
            if quantity > MAX_ITEM_QUANTITY:
                raise ValueError(
                    ITEM_QUANTITY_LIMIT_TEMPLATE.format(
                        product_id=product_id,
                        limit=MAX_ITEM_QUANTITY,
                    )
                )

        return self


class OrderCreateResponse(BaseModel):
    """Тело успешного ответа 201 Created."""

    order_id: int = Field(description="Идентификатор созданного заказа")
    user_id: int = Field(description="Идентификатор пользователя-покупателя")
    total_price: int = Field(description="Итоговая сумма заказа в копейках")
    status: str = Field(description="Статус заказа, при создании всегда 'created'")
