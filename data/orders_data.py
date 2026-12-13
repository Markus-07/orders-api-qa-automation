"""Фабрики тестовых данных и опорные значения для сценариев заказа.

Все суммы — целые копейки, все идентификаторы — синтетические. Реальные
пользователи, карты и персональные данные не используются.
"""

from collections.abc import Sequence
from typing import Any

# --- Опорные идентификаторы сценариев ---
USER_ID = 1
UNKNOWN_USER_ID = 999
PRODUCT_A_ID = 101
PRODUCT_B_ID = 102
PRODUCT_C_ID = 103
UNKNOWN_PRODUCT_ID = 999

# --- Опорные значения по умолчанию (копейки / штуки) ---
DEFAULT_USER_BALANCE = 100_000
PRODUCT_A_PRICE = 30_000
PRODUCT_A_STOCK = 10
PRODUCT_B_PRICE = 15_000
PRODUCT_B_STOCK = 5
PRODUCT_C_PRICE = 5_000
PRODUCT_C_STOCK = 3

# --- Ожидаемые значения граничных сценариев ---
# Мультизаказ: 2 * A + 1 * B + 3 * C = 60 000 + 15 000 + 15 000.
MULTI_ORDER_TOTAL = 90_000
MULTI_ORDER_REMAINING_BALANCE = DEFAULT_USER_BALANCE - MULTI_ORDER_TOTAL

# Сценарий «баланс ровно равен сумме заказа».
EXACT_BALANCE = 50_000
EXACT_BALANCE_PRICE = 25_000
EXACT_BALANCE_QUANTITY = 2
EXACT_BALANCE_REMAINING_STOCK = 3

# Сценарий «остаток ровно равен количеству в заказе».
EXACT_STOCK_QUANTITY = 3
EXACT_STOCK_TOTAL = EXACT_STOCK_QUANTITY * PRODUCT_B_PRICE

# Сценарий «не хватает денег»: нехватка ровно одной копейки.
FUNDS_PRICE = 50_000
FUNDS_BALANCE_SHORT_BY_ONE = FUNDS_PRICE - 1

# Сценарий «не хватает денег» при мультизаказе: каждая позиция по карману,
# а сумма — нет.
PARTIAL_FUNDS_BALANCE = 40_000
PARTIAL_FUNDS_TOTAL = PRODUCT_A_PRICE + PRODUCT_B_PRICE

# Сценарий конкурентности: две попытки купить последнюю единицу.
CONCURRENCY_PRICE = 10_000
CONCURRENCY_STOCK = 1

# --- Вспомогательные цены и остатки сценариев (значения не менялись) ---
# Обычный товар в отказных и атомарных сценариях.
DEFAULT_TEST_PRICE = 10_000
DEFAULT_TEST_STOCK = 5

# Нехватка товара: остаток 2 при заказе на 3 единицы.
SHORTAGE_AVAILABLE_STOCK = 2
SHORTAGE_REQUESTED_QUANTITY = 3

# Нулевой остаток у товара другой цены.
ZERO_STOCK_PRODUCT_PRICE = 5_000

# Нехватка ровно одной единицы: остаток 4 при заказе на 5.
BOUNDARY_STOCK_PRICE = 7_000
BOUNDARY_STOCK_AVAILABLE = 4
BOUNDARY_STOCK_REQUESTED = 5

# Нулевой баланс: заказ на 10 000 при балансе 0.
ZERO_BALANCE_ORDER_PRICE = 10_000

# Порядок проверок: денег не хватает (5 000 против 10 000) и товара нет.
FUNDS_BEFORE_STOCK_BALANCE = 5_000
FUNDS_BEFORE_STOCK_PRICE = 10_000

# Второй товар в сценариях атомарности.
SECOND_ITEM_PRICE = 20_000
SECOND_ITEM_STOCK = 1

# Ровно хватает остатка: остаток равен количеству в заказе.
EXACT_STOCK_AVAILABLE = 3

# Баланса хватает ровно на один заказ (10 000 при цене 10 000).
SINGLE_ORDER_PRICE = 10_000
SINGLE_ORDER_BALANCE = 10_000
SINGLE_ORDER_STOCK = 10


def build_user(
    user_id: int = USER_ID,
    balance: int = DEFAULT_USER_BALANCE,
    name: str | None = None,
) -> dict[str, Any]:
    """Возвращает описание пользователя для сидирования тестовой БД."""
    return {
        "id": user_id,
        "name": name or f"test_user_{user_id}",
        "balance": balance,
    }


def build_product(
    product_id: int,
    price: int,
    stock: int,
    name: str | None = None,
) -> dict[str, Any]:
    """Возвращает описание товара для сидирования тестовой БД."""
    return {
        "id": product_id,
        "name": name or f"test_product_{product_id}",
        "price": price,
        "stock": stock,
    }


def build_items(pairs: Sequence[tuple[int, int]]) -> list[dict[str, int]]:
    """Преобразует пары (product_id, quantity) в список позиций запроса."""
    return [
        {"product_id": product_id, "quantity": quantity}
        for product_id, quantity in pairs
    ]
