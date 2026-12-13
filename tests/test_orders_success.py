"""Позитивные сценарии создания заказа.

Проверяем не только ответ API, но и фактическое состояние таблиц
`users`, `products`, `orders`, `order_items` после запроса.
"""

import allure
import pytest

from config.contract import (
    ORDER_STATUS_CREATED,
    STATUS_CREATED,
    SUCCESS_RESPONSE_KEYS,
    TABLE_ORDERS,
)
from data import orders_data as data
from utils.seeding import seed_product, seed_user

# Общее имя функциональности для отчёта Allure.
FEATURE_NAME = "Создание заказа"

# Маркеры модуля: быстрые бизнес-сценарии с проверками состояния БД.
pytestmark = [pytest.mark.smoke, pytest.mark.db]


@allure.feature(FEATURE_NAME)
@allure.story("Успешное создание заказа")
class TestCreateOrderSuccess:
    """Заказ создаётся, деньги и остатки списываются корректно."""

    @allure.title("Заказ из одной позиции: 201 Created, списание денег и остатка")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_single_item_order_created(self, orders_api, db, seeded_catalog) -> None:
        """Проверяет базовый сценарий: одна позиция, достаточно денег и товара."""
        # Отправляем заказ на 2 единицы товара A.
        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, 2)]),
        )

        expected_total = 2 * data.PRODUCT_A_PRICE

        # Проверяем контракт успешного ответа.
        with allure.step("Проверить статус 201 и тело ответа по контракту"):
            assert response.status_code == STATUS_CREATED, (
                f"Ожидался статус 201, получен {response.status_code}: {response.text}"
            )
            assert set(response.payload) == SUCCESS_RESPONSE_KEYS, (
                f"Тело ответа не соответствует контракту: {response.payload}"
            )
            assert response.payload["user_id"] == data.USER_ID, "В ответе неверный user_id"
            assert response.payload["total_price"] == expected_total, (
                f"Неверная сумма заказа: ожидалось {expected_total}, "
                f"получено {response.payload['total_price']}"
            )
            assert response.payload["status"] == ORDER_STATUS_CREATED, (
                "Статус нового заказа должен быть 'created'"
            )

        # Проверяем списание денег и остатка в БД напрямую через SQL.
        with allure.step("Проверить списание денег и остатка в БД"):
            assert db.get_balance(data.USER_ID) == data.DEFAULT_USER_BALANCE - expected_total, (
                "Баланс пользователя не уменьшился на сумму заказа"
            )
            assert db.get_stock(data.PRODUCT_A_ID) == data.PRODUCT_A_STOCK - 2, (
                "Остаток товара не уменьшился на количество из заказа"
            )

        # Проверяем, что заказ и его позиция сохранены и связаны между собой.
        with allure.step("Проверить сохранение заказа и позиции в БД"):
            orders = db.fetch_orders()
            assert len(orders) == 1, f"Ожидался ровно один заказ, найдено {len(orders)}"
            assert response.payload["order_id"] == orders[0]["id"], (
                "order_id из ответа не совпадает с идентификатором заказа в БД"
            )
            assert orders[0]["user_id"] == data.USER_ID, "Заказ сохранён за другим пользователем"
            assert orders[0]["total_price"] == expected_total, "В БД сохранена неверная сумма заказа"
            assert orders[0]["status"] == ORDER_STATUS_CREATED, "В БД сохранён неверный статус"

            items = db.fetch_order_items()
            assert len(items) == 1, f"Ожидалась одна позиция заказа, найдено {len(items)}"
            assert items[0]["order_id"] == response.payload["order_id"], (
                "Позиция заказа не привязана к созданному заказу"
            )
            assert items[0]["product_id"] == data.PRODUCT_A_ID, "Позиция ссылается на другой товар"
            assert items[0]["quantity"] == 2, "В позиции заказа неверное количество"
            assert items[0]["price"] == data.PRODUCT_A_PRICE, "В позиции зафиксирована неверная цена"

    @allure.title("Заказ из трёх позиций: 201 Created и списание по всем товарам")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_multi_item_order_created(self, orders_api, db, seeded_catalog) -> None:
        """Проверяет мультизаказ: сумма и остатки считаются по каждой позиции."""
        # Заказ: 2 товара A, 1 товар B, 3 товара C.
        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items(
                [
                    (data.PRODUCT_A_ID, 2),
                    (data.PRODUCT_B_ID, 1),
                    (data.PRODUCT_C_ID, 3),
                ]
            ),
        )

        with allure.step("Проверить ответ 201 и заранее известную итоговую сумму"):
            assert response.status_code == STATUS_CREATED, (
                f"Ожидался статус 201, получен {response.status_code}: {response.text}"
            )
            # Ожидаемая сумма задана константой, а не пересчитывается формулой сервиса.
            assert response.payload["total_price"] == data.MULTI_ORDER_TOTAL, (
                f"Неверная сумма мультизаказа: ожидалось {data.MULTI_ORDER_TOTAL}, "
                f"получено {response.payload['total_price']}"
            )

        with allure.step("Проверить остатки всех товаров и баланс в БД"):
            assert db.get_stock(data.PRODUCT_A_ID) == data.PRODUCT_A_STOCK - 2, (
                "Неверный остаток товара A"
            )
            assert db.get_stock(data.PRODUCT_B_ID) == data.PRODUCT_B_STOCK - 1, (
                "Неверный остаток товара B"
            )
            assert db.get_stock(data.PRODUCT_C_ID) == data.PRODUCT_C_STOCK - 3, (
                "Неверный остаток товара C"
            )
            assert db.get_balance(data.USER_ID) == data.MULTI_ORDER_REMAINING_BALANCE, (
                "Баланс не уменьшился на сумму мультизаказа"
            )

        with allure.step("Проверить состав позиций заказа: товар, количество и цена"):
            items = db.fetch_order_items()
            actual_items = {
                (item["product_id"], item["quantity"], item["price"]) for item in items
            }
            expected_items = {
                (data.PRODUCT_A_ID, 2, data.PRODUCT_A_PRICE),
                (data.PRODUCT_B_ID, 1, data.PRODUCT_B_PRICE),
                (data.PRODUCT_C_ID, 3, data.PRODUCT_C_PRICE),
            }
            assert actual_items == expected_items, (
                f"Состав позиций заказа не совпадает. "
                f"Ожидалось: {expected_items}. Фактически: {actual_items}"
            )

    @allure.title("Граница: баланс ровно равен сумме заказа — заказ создаётся")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_exact_balance_is_enough(self, orders_api, db) -> None:
        """Проверяет, что баланса, равного сумме, достаточно и он становится нулевым."""
        seed_user(db, balance=data.EXACT_BALANCE)
        seed_product(
            db,
            data.PRODUCT_A_ID,
            price=data.EXACT_BALANCE_PRICE,
            stock=data.DEFAULT_TEST_STOCK,
        )

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, data.EXACT_BALANCE_QUANTITY)]),
        )

        with allure.step("Проверить успешное создание заказа на весь баланс"):
            assert response.status_code == STATUS_CREATED, (
                "Заказ на сумму, равную балансу, должен создаваться; "
                f"получен статус {response.status_code}: {response.text}"
            )
            assert response.payload["total_price"] == data.EXACT_BALANCE, (
                "Сумма заказа должна равняться балансу"
            )

        with allure.step("Проверить, что баланс стал нулевым, а остаток уменьшился"):
            assert db.get_balance(data.USER_ID) == 0, (
                "После оплаты всего баланса остаток должен быть 0"
            )
            assert db.get_stock(data.PRODUCT_A_ID) == data.EXACT_BALANCE_REMAINING_STOCK, (
                "Остаток товара должен уменьшиться на количество из заказа"
            )

    @allure.title("Граница: остаток ровно равен количеству в заказе — заказ создаётся")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_exact_stock_is_enough(self, orders_api, db) -> None:
        """Проверяет покупку всего остатка товара: склад обнуляется, но не уходит в минус."""
        seed_user(db, balance=data.DEFAULT_USER_BALANCE)
        seed_product(
            db,
            data.PRODUCT_B_ID,
            price=data.PRODUCT_B_PRICE,
            stock=data.EXACT_STOCK_AVAILABLE,
        )

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_B_ID, data.EXACT_STOCK_QUANTITY)]),
        )

        with allure.step("Проверить успешное создание заказа на весь остаток"):
            assert response.status_code == STATUS_CREATED, (
                "Заказ на количество, равное остатку, должен создаваться; "
                f"получен статус {response.status_code}: {response.text}"
            )
            assert response.payload["total_price"] == data.EXACT_STOCK_TOTAL, (
                "Неверная сумма заказа"
            )

        with allure.step("Проверить нулевой остаток и списанные деньги"):
            assert db.get_stock(data.PRODUCT_B_ID) == 0, (
                "Остаток должен стать нулевым, но не отрицательным"
            )
            assert (
                db.get_balance(data.USER_ID)
                == data.DEFAULT_USER_BALANCE - data.EXACT_STOCK_TOTAL
            ), "Баланс не уменьшился на сумму заказа"

    @allure.title("Повторяющиеся позиции одного товара: списывается суммарное количество")
    @allure.severity(allure.severity_level.MINOR)
    def test_duplicate_product_lines_are_aggregated(self, orders_api, db) -> None:
        """Фиксирует принятое допущение: дубли product_id складываются в одно требование.

        Требование не описывает дубли позиций (открытый вопрос к менеджеру),
        поэтому проверяется бизнес-результат — сумма заказа и списанный остаток,
        а не внутренняя форма записи позиций.
        """
        seed_user(db, balance=data.DEFAULT_USER_BALANCE)
        seed_product(
            db,
            data.PRODUCT_A_ID,
            price=data.PRODUCT_A_PRICE,
            stock=data.DEFAULT_TEST_STOCK,
        )

        # Две строки одного товара: 1 + 2 = 3 единицы.
        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, 1), (data.PRODUCT_A_ID, 2)]),
        )

        expected_total = 3 * data.PRODUCT_A_PRICE

        with allure.step("Проверить сумму по суммарному количеству"):
            assert response.status_code == STATUS_CREATED, (
                f"Ожидался статус 201, получен {response.status_code}: {response.text}"
            )
            assert response.payload["total_price"] == expected_total, (
                f"Ожидалась сумма {expected_total} по трём единицам товара"
            )

        with allure.step("Проверить, что списан суммарный остаток"):
            assert db.get_stock(data.PRODUCT_A_ID) == 2, (
                "Остаток должен уменьшиться на суммарные 3 единицы"
            )

        with allure.step("Проверить, что все единицы товара учтены в позициях заказа"):
            total_quantity = sum(item["quantity"] for item in db.fetch_order_items())
            assert total_quantity == 3, (
                f"Суммарное количество в позициях должно быть 3, получено {total_quantity}"
            )

    @allure.title("Два заказа подряд: накопление списаний и рост идентификатора")
    @allure.severity(allure.severity_level.NORMAL)
    def test_second_order_accumulates_deductions(self, orders_api, db) -> None:
        """Проверяет, что повторный заказ списывает деньги и остаток повторно."""
        seed_user(db, balance=data.DEFAULT_USER_BALANCE)
        seed_product(
            db,
            data.PRODUCT_A_ID,
            price=data.PRODUCT_A_PRICE,
            stock=data.DEFAULT_TEST_STOCK,
        )

        items = data.build_items([(data.PRODUCT_A_ID, 1)])

        with allure.step("Создать первый заказ"):
            first_response = orders_api.create_order_for(data.USER_ID, items)
            assert first_response.status_code == STATUS_CREATED, (
                f"Первый заказ не создан: {first_response.status_code} {first_response.text}"
            )

        with allure.step("Создать второй заказ на тот же товар"):
            second_response = orders_api.create_order_for(data.USER_ID, items)
            assert second_response.status_code == STATUS_CREATED, (
                f"Второй заказ не создан: {second_response.status_code} {second_response.text}"
            )

        with allure.step("Проверить два заказа и накопленные списания"):
            assert second_response.payload["order_id"] > first_response.payload["order_id"], (
                "Идентификатор второго заказа должен быть больше первого"
            )
            assert db.count_rows(TABLE_ORDERS) == 2, "Ожидались два заказа в БД"
            assert db.get_balance(data.USER_ID) == (
                data.DEFAULT_USER_BALANCE - 2 * data.PRODUCT_A_PRICE
            ), "Баланс должен уменьшиться на сумму двух заказов"
            assert db.get_stock(data.PRODUCT_A_ID) == 3, "Остаток должен уменьшиться на 2 единицы"
