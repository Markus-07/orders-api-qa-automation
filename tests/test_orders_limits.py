"""Границы лимитов заказа и попытка обойти их дублями позиций.

Проверяются три предела контракта: число позиций (MAX_ORDER_ITEMS),
количество единиц одного товара (MAX_ITEM_QUANTITY) и вместимость суммы
заказа в 64-битное целое SQLite. Для каждого предела — успешная граница
и отказ на один шаг за ней, с проверкой неизменности БД.
"""

import allure
import pytest

from app.schemas import MAX_ITEM_QUANTITY, MAX_ORDER_ITEMS, SQLITE_MAX_INT
from config.contract import (
    DETAIL_ITEM_QUANTITY_LIMIT_PREFIX,
    DETAIL_ORDER_TOTAL_TOO_LARGE,
    STATUS_CREATED,
    STATUS_VALIDATION_ERROR,
    TABLE_ORDER_ITEMS,
    TABLE_ORDERS,
)
from data import orders_data as data
from utils.assertions import (
    assert_db_state_unchanged,
    assert_error_response,
    assert_validation_error,
)
from utils.seeding import seed_product, seed_user

FEATURE_NAME = "Создание заказа"

# Маркеры модуля: границы лимитов, отказы и прямые проверки БД.
pytestmark = [
    pytest.mark.boundary,
    pytest.mark.negative,
    pytest.mark.contract,
    pytest.mark.db,
]

# Цена одной единицы в сценариях лимитов (копейки).
UNIT_PRICE = 1

# Баланса хватает на 100 позиций по 1 копейке с большим запасом.
ITEMS_LIMIT_BALANCE = 100_000

# Стартовый id уникальных товаров: не пересекается с опорными PRODUCT_*_ID.
UNIQUE_PRODUCTS_START_ID = 1000

# Количество единиц для сценария переполнения суммы: 2 * SQLITE_MAX_INT.
OVERFLOW_QUANTITY = 2


def _unique_product_ids(count: int) -> list[int]:
    """Возвращает count уникальных идентификаторов товаров подряд."""
    return [UNIQUE_PRODUCTS_START_ID + offset for offset in range(count)]


@allure.feature(FEATURE_NAME)
@allure.story("Лимиты заказа")
class TestOrderLimits:
    """Лимиты должны отсекаться валидацией, а не ломать транзакцию."""

    @allure.title("100 уникальных позиций: заказ создаётся полностью")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_max_items_order_is_created(self, orders_api, db) -> None:
        """Ровно MAX_ORDER_ITEMS позиций — допустимый заказ, а не ошибка."""
        product_ids = _unique_product_ids(MAX_ORDER_ITEMS)
        seed_user(db, balance=ITEMS_LIMIT_BALANCE)

        # Каждый товар есть ровно в одном экземпляре, чтобы проверить обнуление.
        for product_id in product_ids:
            seed_product(db, product_id, price=UNIT_PRICE, stock=1)

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(product_id, 1) for product_id in product_ids]),
        )

        with allure.step("Проверить 201 и сумму по всем позициям"):
            assert response.status_code == STATUS_CREATED, (
                f"Заказ на {MAX_ORDER_ITEMS} позиций должен создаваться, "
                f"получен статус {response.status_code}: {response.text}"
            )
            assert response.payload["total_price"] == MAX_ORDER_ITEMS * UNIT_PRICE, (
                f"Ожидалась сумма {MAX_ORDER_ITEMS * UNIT_PRICE}, "
                f"получено {response.payload['total_price']}"
            )

        with allure.step("Проверить, что в БД сохранены заказ и 100 позиций"):
            assert db.count_rows(TABLE_ORDERS) == 1, "Должен быть создан ровно один заказ"
            assert db.count_rows(TABLE_ORDER_ITEMS) == MAX_ORDER_ITEMS, (
                f"Ожидалось {MAX_ORDER_ITEMS} позиций в БД, "
                f"фактически {db.count_rows(TABLE_ORDER_ITEMS)}"
            )

        with allure.step("Проверить, что остатки всех товаров обнулились"):
            leftover_stocks = {
                product_id: db.get_stock(product_id)
                for product_id in product_ids
                if db.get_stock(product_id) != 0
            }
            assert not leftover_stocks, (
                f"Все остатки должны стать нулевыми, остались: {leftover_stocks}"
            )

        with allure.step("Проверить списание ровно по сумме заказа"):
            expected_balance = ITEMS_LIMIT_BALANCE - MAX_ORDER_ITEMS * UNIT_PRICE
            assert db.get_balance(data.USER_ID) == expected_balance, (
                f"Ожидался баланс {expected_balance}, "
                f"фактически {db.get_balance(data.USER_ID)}"
            )

    @allure.title("101 позиция: 422 по полю items и БД не изменилась")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_above_items_limit_is_rejected(self, orders_api, db) -> None:
        """На одну позицию больше лимита — отказ до бизнес-логики."""
        seed_user(db, balance=ITEMS_LIMIT_BALANCE)
        seed_product(db, UNIQUE_PRODUCTS_START_ID, price=UNIT_PRICE, stock=1)

        before = db.snapshot([data.USER_ID], [UNIQUE_PRODUCTS_START_ID])

        product_ids = _unique_product_ids(MAX_ORDER_ITEMS + 1)
        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(product_id, 1) for product_id in product_ids]),
        )

        with allure.step("Проверить 422 именно по полю items"):
            assert response.status_code == STATUS_VALIDATION_ERROR, (
                f"Ожидался статус 422, получен {response.status_code}: {response.text}"
            )
            assert_validation_error(response, "items")

        with allure.step("Проверить, что БД не изменилась"):
            after = db.snapshot([data.USER_ID], [UNIQUE_PRODUCTS_START_ID])
            assert_db_state_unchanged(before, after)

    @allure.title("Количество ровно MAX_ITEM_QUANTITY: заказ создаётся")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_max_item_quantity_is_created(self, orders_api, db) -> None:
        """Максимально допустимое количество одного товара — не ошибка."""
        seed_user(db, balance=MAX_ITEM_QUANTITY)
        seed_product(db, data.PRODUCT_A_ID, price=UNIT_PRICE, stock=MAX_ITEM_QUANTITY)

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, MAX_ITEM_QUANTITY)]),
        )

        with allure.step("Проверить 201 и сумму по максимальному количеству"):
            assert response.status_code == STATUS_CREATED, (
                f"Заказ на {MAX_ITEM_QUANTITY} единиц должен создаваться, "
                f"получен статус {response.status_code}: {response.text}"
            )
            assert response.payload["total_price"] == MAX_ITEM_QUANTITY * UNIT_PRICE, (
                f"Ожидалась сумма {MAX_ITEM_QUANTITY * UNIT_PRICE}, "
                f"получено {response.payload['total_price']}"
            )

        with allure.step("Проверить, что склад и баланс обнулились"):
            assert db.get_stock(data.PRODUCT_A_ID) == 0, (
                f"Остаток должен стать нулевым, фактически {db.get_stock(data.PRODUCT_A_ID)}"
            )
            assert db.get_balance(data.USER_ID) == 0, (
                f"Баланс должен стать нулевым, фактически {db.get_balance(data.USER_ID)}"
            )

    @allure.title("Количество MAX_ITEM_QUANTITY + 1: 422 по полю quantity")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_above_max_item_quantity_is_rejected(self, orders_api, db) -> None:
        """Одна единица сверх лимита отклоняется валидацией схемы."""
        seed_user(db, balance=MAX_ITEM_QUANTITY)
        seed_product(db, data.PRODUCT_A_ID, price=UNIT_PRICE, stock=MAX_ITEM_QUANTITY)

        before = db.snapshot([data.USER_ID], [data.PRODUCT_A_ID])

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, MAX_ITEM_QUANTITY + 1)]),
        )

        with allure.step("Проверить 422 именно по полю quantity"):
            assert response.status_code == STATUS_VALIDATION_ERROR, (
                f"Ожидался статус 422, получен {response.status_code}: {response.text}"
            )
            assert_validation_error(response, "quantity")

        with allure.step("Проверить, что БД не изменилась"):
            after = db.snapshot([data.USER_ID], [data.PRODUCT_A_ID])
            assert_db_state_unchanged(before, after)

    @allure.title("Обход лимита дублями: 100 строк по MAX_ITEM_QUANTITY отклоняются")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_duplicate_lines_cannot_bypass_quantity_limit(self, orders_api, db) -> None:
        """Суммарное количество по товару проверяется с учётом дублей строк."""
        seed_user(db, balance=MAX_ITEM_QUANTITY)
        seed_product(db, data.PRODUCT_A_ID, price=UNIT_PRICE, stock=MAX_ITEM_QUANTITY)

        before = db.snapshot([data.USER_ID], [data.PRODUCT_A_ID])

        # Каждая строка проходит лимит по отдельности, но суммарно — 100 миллионов.
        items = [
            {"product_id": data.PRODUCT_A_ID, "quantity": MAX_ITEM_QUANTITY}
            for _ in range(MAX_ORDER_ITEMS)
        ]
        response = orders_api.create_order({"user_id": data.USER_ID, "items": items})

        with allure.step("Проверить 422 уровня тела и стабильный текст про лимит"):
            assert response.status_code == STATUS_VALIDATION_ERROR, (
                f"Ожидался статус 422, получен {response.status_code}: {response.text}"
            )
            assert_validation_error(
                response,
                "body",
                message_prefix=DETAIL_ITEM_QUANTITY_LIMIT_PREFIX,
            )

        with allure.step("Проверить, что БД не изменилась"):
            after = db.snapshot([data.USER_ID], [data.PRODUCT_A_ID])
            assert_db_state_unchanged(before, after)

    @allure.title("Переполнение суммы заказа: 422 и БД не изменилась")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_total_price_overflow_is_rejected(self, orders_api, db) -> None:
        """Сумма больше SQLITE_MAX_INT не должна доходить до записи в БД."""
        seed_user(db, balance=SQLITE_MAX_INT)
        seed_product(db, data.PRODUCT_A_ID, price=SQLITE_MAX_INT, stock=OVERFLOW_QUANTITY)

        before = db.snapshot([data.USER_ID], [data.PRODUCT_A_ID])

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, OVERFLOW_QUANTITY)]),
        )

        with allure.step("Проверить 422 и точный текст про предел суммы"):
            assert_error_response(
                response,
                STATUS_VALIDATION_ERROR,
                expected_detail=DETAIL_ORDER_TOTAL_TOO_LARGE,
            )

        with allure.step("Проверить, что переполнение не изменило БД"):
            after = db.snapshot([data.USER_ID], [data.PRODUCT_A_ID])
            assert_db_state_unchanged(before, after)
