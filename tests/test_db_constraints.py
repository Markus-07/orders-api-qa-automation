"""Проверки ограничений уровня БД (последняя линия обороны).

Эти тесты не ходят через API: они убеждаются, что CHECK-ограничения и
внешние ключи реально работают, даже если бизнес-логика когда-нибудь
пропустит некорректные данные.
"""

import sqlite3
from datetime import datetime, timezone

import allure
import pytest

from config.contract import TABLE_ORDER_ITEMS, TABLE_ORDERS
from data import orders_data as data

FEATURE_NAME = "Ограничения БД"

# Маркеры модуля: проверки уровня базы данных.
pytestmark = [pytest.mark.db]

# Идентификаторы, которых гарантированно нет в тестовой БД.
MISSING_ORDER_ID = 999
MISSING_PRODUCT_ID = 998
MISSING_USER_ID = 997

# Сумма и цена для тестовых вставок (копейки).
DUMMY_PRICE = 100

# Значение времени в формате, который ожидает SQLite для DATETIME.
CURRENT_TIMESTAMP = datetime.now(timezone.utc).replace(tzinfo=None).isoformat(" ")


@allure.feature(FEATURE_NAME)
@allure.story("Ограничения целостности")
class TestDatabaseConstraints:
    """Некорректные данные не должны попадать в таблицы даже прямым SQL."""

    @allure.title("Отрицательный остаток товара отклоняется CHECK-ограничением")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_negative_stock_is_rejected(self, db, seeded_catalog) -> None:
        """Проверяет, что скидка остатка ниже нуля невозможна на уровне схемы."""
        with allure.step("Попытаться записать отрицательный остаток"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute_statement(
                    "UPDATE products SET stock = -1 WHERE id = ?",
                    (data.PRODUCT_A_ID,),
                )

        with allure.step("Проверить, что остаток остался прежним"):
            assert db.get_stock(data.PRODUCT_A_ID) == data.PRODUCT_A_STOCK, (
                "Неудачная запись не должна менять остаток"
            )

    @allure.title("Отрицательный баланс пользователя отклоняется CHECK-ограничением")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_negative_balance_is_rejected(self, db, seeded_catalog) -> None:
        """Проверяет, что баланс не может стать отрицательным через прямой SQL."""
        with allure.step("Попытаться записать отрицательный баланс"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute_statement(
                    "UPDATE users SET balance = -1 WHERE id = ?",
                    (data.USER_ID,),
                )

        with allure.step("Проверить, что баланс остался прежним"):
            assert db.get_balance(data.USER_ID) == data.DEFAULT_USER_BALANCE, (
                "Неудачная запись не должна менять баланс"
            )

    @allure.title("Позиция заказа без заказа отклоняется внешним ключом")
    @allure.severity(allure.severity_level.NORMAL)
    def test_order_item_requires_existing_order(self, db, seeded_catalog) -> None:
        """Проверяет, что PRAGMA foreign_keys действительно включён."""
        with allure.step("Попытаться вставить позицию для несуществующего заказа"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute_statement(
                    "INSERT INTO order_items (order_id, product_id, quantity, price) "
                    "VALUES (?, ?, ?, ?)",
                    (MISSING_ORDER_ID, data.PRODUCT_A_ID, 1, DUMMY_PRICE),
                )

        with allure.step("Проверить, что позиция не появилась в БД"):
            assert db.count_rows(TABLE_ORDER_ITEMS) == 0, (
                "Позиция с несуществующим заказом не должна сохраняться"
            )

    @allure.title("Нулевое количество в позиции заказа отклоняется CHECK-ограничением")
    @allure.severity(allure.severity_level.NORMAL)
    def test_order_item_requires_positive_quantity(self, db, seeded_catalog) -> None:
        """Проверяет, что позиция с quantity = 0 невозможна на уровне схемы."""
        # Создаём корректный заказ напрямую, чтобы проверять именно ограничение позиции.
        db.execute_statement(
            "INSERT INTO orders (id, user_id, total_price, status, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (MISSING_ORDER_ID, data.USER_ID, 0, "created", CURRENT_TIMESTAMP),
        )

        with allure.step("Попытаться вставить позицию с нулевым количеством"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute_statement(
                    "INSERT INTO order_items (order_id, product_id, quantity, price) "
                    "VALUES (?, ?, ?, ?)",
                    (MISSING_ORDER_ID, data.PRODUCT_A_ID, 0, DUMMY_PRICE),
                )

        with allure.step("Проверить, что позиция не появилась в БД"):
            assert db.count_rows(TABLE_ORDER_ITEMS) == 0, (
                "Позиция с нулевым количеством не должна сохраняться"
            )

    @allure.title("Отрицательная цена товара отклоняется CHECK-ограничением")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_negative_product_price_is_rejected(self, db, seeded_catalog) -> None:
        """Цена товара не может быть отрицательной даже прямым SQL."""
        with allure.step("Попытаться записать отрицательную цену товара"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute_statement(
                    "UPDATE products SET price = -1 WHERE id = ?",
                    (data.PRODUCT_A_ID,),
                )

        with allure.step("Проверить, что цена осталась прежней"):
            product = db.get_product(data.PRODUCT_A_ID)
            assert product is not None, "Товар должен существовать после неудачного UPDATE"
            assert product["price"] == data.PRODUCT_A_PRICE, (
                f"Ожидалась цена {data.PRODUCT_A_PRICE}, "
                f"фактически {product['price']}"
            )

    @allure.title("Отрицательная итоговая сумма заказа отклоняется CHECK-ограничением")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_negative_order_total_price_is_rejected(self, db, seeded_catalog) -> None:
        """Сумма заказа не может быть отрицательной даже прямым SQL."""
        with allure.step("Попытаться вставить заказ с отрицательной суммой"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute_statement(
                    "INSERT INTO orders (id, user_id, total_price, status, created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (MISSING_ORDER_ID, data.USER_ID, -1, "created", CURRENT_TIMESTAMP),
                )

        with allure.step("Проверить, что заказ не сохранился"):
            assert db.count_rows(TABLE_ORDERS) == 0, (
                "Заказ с отрицательной суммой не должен сохраняться"
            )

    @allure.title("Отрицательная цена позиции заказа отклоняется CHECK-ограничением")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_negative_order_item_price_is_rejected(self, db, seeded_catalog) -> None:
        """Зафиксированная цена покупки не может быть отрицательной."""
        # Создаём корректный заказ, чтобы проверять именно ограничение позиции.
        db.execute_statement(
            "INSERT INTO orders (id, user_id, total_price, status, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (MISSING_ORDER_ID, data.USER_ID, 0, "created", CURRENT_TIMESTAMP),
        )

        with allure.step("Попытаться вставить позицию с отрицательной ценой"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute_statement(
                    "INSERT INTO order_items (order_id, product_id, quantity, price) "
                    "VALUES (?, ?, ?, ?)",
                    (MISSING_ORDER_ID, data.PRODUCT_A_ID, 1, -1),
                )

        with allure.step("Проверить, что позиция не сохранилась"):
            assert db.count_rows(TABLE_ORDER_ITEMS) == 0, (
                "Позиция с отрицательной ценой не должна сохраняться"
            )

    @allure.title("Позиция заказа требует существующего товара")
    @allure.severity(allure.severity_level.NORMAL)
    def test_order_item_requires_existing_product(self, db, seeded_catalog) -> None:
        """Внешний ключ не даёт сослаться на несуществующий товар."""
        db.execute_statement(
            "INSERT INTO orders (id, user_id, total_price, status, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (MISSING_ORDER_ID, data.USER_ID, 0, "created", CURRENT_TIMESTAMP),
        )

        with allure.step("Попытаться вставить позицию для несуществующего товара"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute_statement(
                    "INSERT INTO order_items (order_id, product_id, quantity, price) "
                    "VALUES (?, ?, ?, ?)",
                    (MISSING_ORDER_ID, MISSING_PRODUCT_ID, 1, DUMMY_PRICE),
                )

        with allure.step("Проверить, что позиция не сохранилась"):
            assert db.count_rows(TABLE_ORDER_ITEMS) == 0, (
                "Позиция с несуществующим товаром не должна сохраняться"
            )

    @allure.title("Заказ требует существующего пользователя")
    @allure.severity(allure.severity_level.NORMAL)
    def test_order_requires_existing_user(self, db, seeded_catalog) -> None:
        """Внешний ключ не даёт создать заказ для несуществующего покупателя."""
        with allure.step("Попытаться вставить заказ для несуществующего пользователя"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute_statement(
                    "INSERT INTO orders (id, user_id, total_price, status, created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (MISSING_ORDER_ID, MISSING_USER_ID, DUMMY_PRICE, "created", CURRENT_TIMESTAMP),
                )

        with allure.step("Проверить, что заказ не сохранился"):
            assert db.count_rows(TABLE_ORDERS) == 0, (
                "Заказ с несуществующим пользователем не должен сохраняться"
            )
