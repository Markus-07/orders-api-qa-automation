"""Сценарии атомарности мультизаказа.

Ключевое требование: если хотя бы одна позиция не может быть выполнена,
не меняется НИЧЕГО — ни баланс, ни остатки доступных товаров.

Отдельный тест с внедрённой ошибкой доказывает, что транзакция реально
откатывается уже после начала записи, а не только что проверки идут до неё.
"""

import allure
import pytest

from app.service import OrderService
from config.contract import (
    DETAIL_INSUFFICIENT_STOCK,
    DETAIL_PRODUCTS_NOT_FOUND_PREFIX,
    STATUS_CONFLICT,
    STATUS_INTERNAL_ERROR,
    STATUS_NOT_FOUND,
    TABLE_ORDER_ITEMS,
    TABLE_ORDERS,
)
from data import orders_data as data
from utils.assertions import assert_db_state_unchanged, assert_error_response
from utils.seeding import seed_product, seed_user

FEATURE_NAME = "Создание заказа"

# Маркеры модуля: отказные сценарии и проверки целостности данных.
pytestmark = [pytest.mark.negative, pytest.mark.db]


@allure.feature(FEATURE_NAME)
@allure.story("Атомарность заказа")
class TestOrderAtomicity:
    """Ни одна позиция не должна списываться, если заказ невыполним целиком."""

    @allure.title("Второй товар отсутствует на складе — первый не списывается")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_second_product_out_of_stock_rolls_back_first(self, orders_api, db) -> None:
        """Проверяет отсутствие частичного списания по доступной позиции."""
        # Товар A доступен (5 шт.), товар B отсутствует (0 шт.).
        seed_user(db, balance=data.DEFAULT_USER_BALANCE)
        seed_product(
            db, data.PRODUCT_A_ID, price=data.DEFAULT_TEST_PRICE, stock=data.DEFAULT_TEST_STOCK
        )
        seed_product(db, data.PRODUCT_B_ID, price=data.SECOND_ITEM_PRICE, stock=0)

        before = db.snapshot(
            user_ids=[data.USER_ID],
            product_ids=[data.PRODUCT_A_ID, data.PRODUCT_B_ID],
        )

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, 2), (data.PRODUCT_B_ID, 1)]),
        )

        with allure.step("Проверить отказ по отсутствующему товару"):
            assert_error_response(
                response,
                STATUS_CONFLICT,
                expected_detail=DETAIL_INSUFFICIENT_STOCK,
            )

        with allure.step("Проверить, что доступный товар не был списан"):
            after = db.snapshot(
                user_ids=[data.USER_ID],
                product_ids=[data.PRODUCT_A_ID, data.PRODUCT_B_ID],
            )
            assert_db_state_unchanged(before, after)

        with allure.step("Проверить, что заказ и позиции не созданы"):
            assert db.count_rows(TABLE_ORDERS) == 0, (
                "Заказ не должен создаваться при отказе"
            )
            assert db.count_rows(TABLE_ORDER_ITEMS) == 0, (
                "Позиции заказа не должны создаваться"
            )

    @allure.title("Второго товара не хватает частично — первый не списывается")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_second_product_partially_insufficient_rolls_back(self, orders_api, db) -> None:
        """Остаток товара B (1) меньше запрошенного (2) — откат всего заказа."""
        seed_user(db, balance=data.DEFAULT_USER_BALANCE)
        seed_product(
            db, data.PRODUCT_A_ID, price=data.DEFAULT_TEST_PRICE, stock=data.DEFAULT_TEST_STOCK
        )
        seed_product(
            db, data.PRODUCT_B_ID, price=data.SECOND_ITEM_PRICE, stock=data.SECOND_ITEM_STOCK
        )

        before = db.snapshot(
            user_ids=[data.USER_ID],
            product_ids=[data.PRODUCT_A_ID, data.PRODUCT_B_ID],
        )

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, 2), (data.PRODUCT_B_ID, 2)]),
        )

        with allure.step("Проверить отказ при частичной нехватке второго товара"):
            assert_error_response(
                response,
                STATUS_CONFLICT,
                expected_detail=DETAIL_INSUFFICIENT_STOCK,
            )

        with allure.step("Проверить полную неизменность остатков и баланса"):
            after = db.snapshot(
                user_ids=[data.USER_ID],
                product_ids=[data.PRODUCT_A_ID, data.PRODUCT_B_ID],
            )
            assert_db_state_unchanged(before, after)

    @allure.title("Неизвестный товар в мультизаказе — доступные товары не списываются")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_unknown_product_in_multi_order_rolls_back(self, orders_api, db) -> None:
        """Проверяет, что 404 по товару не оставляет частичных изменений."""
        seed_user(db, balance=data.DEFAULT_USER_BALANCE)
        seed_product(
            db, data.PRODUCT_A_ID, price=data.DEFAULT_TEST_PRICE, stock=data.DEFAULT_TEST_STOCK
        )

        before = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_A_ID])

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, 1), (data.UNKNOWN_PRODUCT_ID, 1)]),
        )

        with allure.step("Проверить статус 404 и текст об отсутствующих товарах"):
            detail = assert_error_response(
                response,
                STATUS_NOT_FOUND,
                detail_prefix=DETAIL_PRODUCTS_NOT_FOUND_PREFIX,
            )
            assert str(data.UNKNOWN_PRODUCT_ID) in detail, (
                "В сообщении должен быть указан отсутствующий товар"
            )

        with allure.step("Проверить, что существующий товар не был списан"):
            after = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_A_ID])
            assert_db_state_unchanged(before, after)
            assert db.count_rows(TABLE_ORDERS) == 0, (
                "Заказ не должен создаваться при 404"
            )

    @allure.title("Сбой после начала записи: транзакция откатывается полностью")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_failure_after_mutations_rolls_back_transaction(
        self,
        lenient_orders_api,
        db,
        seeded_catalog,
        monkeypatch,
    ) -> None:
        """Внедряет ошибку уже после списания денег, остатков и записи заказа.

        Доказывает, что откат выполняет именно транзакция, а не только
        предварительные проверки сервиса.
        """
        original_create_record = OrderService._create_order_record

        # Обёртка повторяет реальную работу (списание уже произошло) и затем падает.
        def failing_create_record(self, *args, **kwargs):
            original_create_record(self, *args, **kwargs)
            raise RuntimeError("fault injection: сбой после начала записи заказа")

        monkeypatch.setattr(OrderService, "_create_order_record", failing_create_record)

        before = db.snapshot(
            user_ids=[data.USER_ID],
            product_ids=[data.PRODUCT_A_ID],
        )

        response = lenient_orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, 2)]),
        )

        with allure.step("Проверить, что сервис вернул 500 на непредвиденный сбой"):
            assert response.status_code == STATUS_INTERNAL_ERROR, (
                f"Ожидался статус 500, получен {response.status_code}: {response.text}"
            )

        with allure.step("Проверить полный откат изменений в БД"):
            after = db.snapshot(
                user_ids=[data.USER_ID],
                product_ids=[data.PRODUCT_A_ID],
            )
            assert_db_state_unchanged(before, after)
            assert db.count_rows(TABLE_ORDERS) == 0, (
                "Незавершённый заказ не должен оставаться в БД"
            )
            assert db.count_rows(TABLE_ORDER_ITEMS) == 0, (
                "Позиции незавершённого заказа не должны оставаться в БД"
            )
