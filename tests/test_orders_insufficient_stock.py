"""Негативные сценарии: недостаточно товара на складе.

Проверяем 409 Conflict, точный текст ошибки и то, что деньги и остатки
не меняются ни по одной позиции.
"""

import allure
import pytest

from config.contract import (
    DETAIL_INSUFFICIENT_STOCK,
    STATUS_CONFLICT,
    TABLE_ORDERS,
)
from data import orders_data as data
from utils.assertions import assert_db_state_unchanged, assert_error_response
from utils.seeding import seed_product, seed_user

FEATURE_NAME = "Создание заказа"

# Маркеры модуля: отказные сценарии.
pytestmark = [pytest.mark.negative]


@allure.feature(FEATURE_NAME)
@allure.story("Недостаточно товара")
class TestInsufficientStock:
    """Сервис обязан отказать, если складских остатков не хватает."""

    @allure.title("Остаток меньше количества: 409 Conflict и БД не изменилась")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_insufficient_stock_returns_conflict(self, orders_api, db) -> None:
        """Остаток 2 при заказе на 3 единицы — отказ без списаний."""
        seed_user(db, balance=data.DEFAULT_USER_BALANCE)
        seed_product(
            db,
            data.PRODUCT_A_ID,
            price=data.DEFAULT_TEST_PRICE,
            stock=data.SHORTAGE_AVAILABLE_STOCK,
        )

        before = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_A_ID])

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items(
                [(data.PRODUCT_A_ID, data.SHORTAGE_REQUESTED_QUANTITY)]
            ),
        )

        with allure.step("Проверить статус 409 и точный текст ошибки про остаток"):
            assert_error_response(
                response,
                STATUS_CONFLICT,
                expected_detail=DETAIL_INSUFFICIENT_STOCK,
            )

        with allure.step("Проверить, что остаток и баланс не изменились"):
            after = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_A_ID])
            assert_db_state_unchanged(before, after)
            assert db.count_rows(TABLE_ORDERS) == 0, (
                "При отказе заказ не должен создаваться"
            )

    @allure.title("Остаток равен нулю: 409 Conflict и БД не изменилась")
    @allure.severity(allure.severity_level.NORMAL)
    def test_out_of_stock_returns_conflict(self, orders_api, db) -> None:
        """Товар с нулевым остатком нельзя заказать даже в количестве 1."""
        seed_user(db, balance=data.DEFAULT_USER_BALANCE)
        seed_product(db, data.PRODUCT_B_ID, price=data.ZERO_STOCK_PRODUCT_PRICE, stock=0)

        before = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_B_ID])

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_B_ID, 1)]),
        )

        with allure.step("Проверить отказ при нулевом остатке"):
            assert_error_response(
                response,
                STATUS_CONFLICT,
                expected_detail=DETAIL_INSUFFICIENT_STOCK,
            )

        with allure.step("Проверить, что остаток не ушёл в минус"):
            after = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_B_ID])
            assert_db_state_unchanged(before, after)
            assert db.get_stock(data.PRODUCT_B_ID) == 0, (
                "Остаток не должен стать отрицательным"
            )

    @allure.title("Нехватка одной единицы товара: 409 Conflict и БД не изменилась")
    @allure.severity(allure.severity_level.CRITICAL)
    @pytest.mark.boundary
    def test_stock_short_by_one_unit(self, orders_api, db) -> None:
        """Граница: остаток 4 при заказе на 5 — отказ, а не частичная продажа."""
        seed_user(db, balance=data.DEFAULT_USER_BALANCE)
        seed_product(
            db,
            data.PRODUCT_C_ID,
            price=data.BOUNDARY_STOCK_PRICE,
            stock=data.BOUNDARY_STOCK_AVAILABLE,
        )

        before = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_C_ID])

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_C_ID, data.BOUNDARY_STOCK_REQUESTED)]),
        )

        with allure.step("Проверить отказ при нехватке одной единицы"):
            assert_error_response(
                response,
                STATUS_CONFLICT,
                expected_detail=DETAIL_INSUFFICIENT_STOCK,
            )

        with allure.step("Проверить неизменность остатка и баланса"):
            after = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_C_ID])
            assert_db_state_unchanged(before, after)
            assert db.count_rows(TABLE_ORDERS) == 0, "Заказ не должен создаваться при отказе"
