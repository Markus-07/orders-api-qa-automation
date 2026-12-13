"""Сценарии с несуществующими сущностями: 404 Not Found.

Проверяем коды, точные тексты ошибок и то, что БД остаётся нетронутой.
"""

import allure
import pytest

from config.contract import (
    DETAIL_PRODUCTS_NOT_FOUND_PREFIX,
    DETAIL_USER_NOT_FOUND_TEMPLATE,
    STATUS_NOT_FOUND,
    TABLE_ORDERS,
)
from data import orders_data as data
from utils.assertions import assert_db_state_unchanged, assert_error_response
from utils.seeding import seed_product, seed_user

FEATURE_NAME = "Создание заказа"

# Маркеры модуля: отказные сценарии.
pytestmark = [pytest.mark.negative]


@allure.feature(FEATURE_NAME)
@allure.story("Несуществующие сущности")
class TestOrderNotFound:
    """Заказ невозможен, если пользователя или товара нет в базе."""

    @allure.title("Неизвестный пользователь: 404 и БД не изменилась")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_unknown_user_returns_not_found(self, orders_api, db) -> None:
        """Товар существует, но покупателя с таким id нет."""
        seed_product(
            db, data.PRODUCT_A_ID, price=data.DEFAULT_TEST_PRICE, stock=data.DEFAULT_TEST_STOCK
        )

        before = db.snapshot(
            user_ids=[data.UNKNOWN_USER_ID],
            product_ids=[data.PRODUCT_A_ID],
        )

        response = orders_api.create_order_for(
            data.UNKNOWN_USER_ID,
            data.build_items([(data.PRODUCT_A_ID, 1)]),
        )

        with allure.step("Проверить 404 и точный текст об отсутствии пользователя"):
            assert_error_response(
                response,
                STATUS_NOT_FOUND,
                expected_detail=DETAIL_USER_NOT_FOUND_TEMPLATE.format(
                    user_id=data.UNKNOWN_USER_ID
                ),
            )

        with allure.step("Проверить, что остаток товара не изменился"):
            after = db.snapshot(
                user_ids=[data.UNKNOWN_USER_ID],
                product_ids=[data.PRODUCT_A_ID],
            )
            assert_db_state_unchanged(before, after)
            assert db.count_rows(TABLE_ORDERS) == 0, "При 404 заказ не должен создаваться"

    @allure.title("Неизвестный товар: 404 и БД не изменилась")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_unknown_product_returns_not_found(self, orders_api, db) -> None:
        """Пользователь существует, но товара с таким id нет в каталоге."""
        seed_user(db, balance=data.DEFAULT_USER_BALANCE)
        seed_product(
            db, data.PRODUCT_A_ID, price=data.DEFAULT_TEST_PRICE, stock=data.DEFAULT_TEST_STOCK
        )

        before = db.snapshot(
            user_ids=[data.USER_ID],
            product_ids=[data.PRODUCT_A_ID],
        )

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.UNKNOWN_PRODUCT_ID, 1)]),
        )

        with allure.step("Проверить 404 и текст об отсутствии товара"):
            detail = assert_error_response(
                response,
                STATUS_NOT_FOUND,
                detail_prefix=DETAIL_PRODUCTS_NOT_FOUND_PREFIX,
            )
            assert str(data.UNKNOWN_PRODUCT_ID) in detail, (
                "В сообщении должен быть указан отсутствующий товар"
            )

        with allure.step("Проверить, что баланс не изменился"):
            after = db.snapshot(
                user_ids=[data.USER_ID],
                product_ids=[data.PRODUCT_A_ID],
            )
            assert_db_state_unchanged(before, after)

    @allure.title("Порядок проверок: отсутствие пользователя важнее отсутствия товара")
    @allure.severity(allure.severity_level.NORMAL)
    def test_user_not_found_checked_before_products(self, orders_api, db) -> None:
        """Фиксирует документированный порядок проверок: пользователь, затем каталог.

        Это защищает от случайного изменения порядка валидации: при отсутствии
        обеих сущностей клиент получает ошибку про пользователя.
        """
        response = orders_api.create_order_for(
            data.UNKNOWN_USER_ID,
            data.build_items([(data.UNKNOWN_PRODUCT_ID, 1)]),
        )

        with allure.step("Проверить, что ошибка относится к пользователю"):
            assert_error_response(
                response,
                STATUS_NOT_FOUND,
                expected_detail=DETAIL_USER_NOT_FOUND_TEMPLATE.format(
                    user_id=data.UNKNOWN_USER_ID
                ),
            )

        with allure.step("Проверить, что заказы не создавались"):
            assert db.count_rows(TABLE_ORDERS) == 0, (
                "При 404 заказы создаваться не должны"
            )
