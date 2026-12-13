"""Негативные сценарии: недостаточно средств.

Проверяем статус 409, точный текст ошибки и полную неизменность БД:
баланс, остатки и отсутствие новых заказов. Отдельные тесты с fault
injection доказывают, что защита работает и в ветке `rowcount != 1`
условного UPDATE списания, а не только на предварительной проверке.
"""

import allure
import pytest

from app.service import OrderService
from config.contract import (
    DETAIL_INSUFFICIENT_FUNDS,
    STATUS_CONFLICT,
    STATUS_CREATED,
    TABLE_ORDERS,
)
from data import orders_data as data
from utils.assertions import assert_db_state_unchanged, assert_error_response
from utils.seeding import seed_product, seed_user

FEATURE_NAME = "Создание заказа"

# Маркеры модуля: отказные сценарии.
pytestmark = [pytest.mark.negative]


@allure.feature(FEATURE_NAME)
@allure.story("Недостаточно средств")
class TestInsufficientFunds:
    """Сервис обязан отказать и ничего не списать, если денег не хватает."""

    @allure.title("Не хватает ровно одной копейки: 409 Conflict и БД не изменилась")
    @allure.severity(allure.severity_level.CRITICAL)
    @pytest.mark.boundary
    def test_insufficient_funds_returns_conflict(self, orders_api, db) -> None:
        """Баланс 49 999 при заказе на 50 000 — отказ без списаний."""
        seed_user(db, balance=data.FUNDS_BALANCE_SHORT_BY_ONE)
        seed_product(
            db,
            data.PRODUCT_A_ID,
            price=data.FUNDS_PRICE,
            stock=data.DEFAULT_TEST_STOCK,
        )

        # Фиксируем состояние БД до запроса, чтобы сравнить его после.
        before = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_A_ID])

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, 1)]),
        )

        with allure.step("Проверить статус 409 и точный текст ошибки про средства"):
            assert_error_response(
                response,
                STATUS_CONFLICT,
                expected_detail=DETAIL_INSUFFICIENT_FUNDS,
            )

        with allure.step("Проверить, что БД не изменилась"):
            after = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_A_ID])
            assert_db_state_unchanged(before, after)

    @allure.title("Нулевой баланс: 409 Conflict и БД не изменилась")
    @allure.severity(allure.severity_level.NORMAL)
    def test_zero_balance_returns_conflict(self, orders_api, db) -> None:
        """Пользователь с нулевым балансом не может купить даже одну единицу."""
        seed_user(db, balance=0)
        seed_product(
            db,
            data.PRODUCT_A_ID,
            price=data.ZERO_BALANCE_ORDER_PRICE,
            stock=data.DEFAULT_TEST_STOCK,
        )

        before = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_A_ID])

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, 1)]),
        )

        with allure.step("Проверить отказ при нулевом балансе"):
            assert_error_response(
                response,
                STATUS_CONFLICT,
                expected_detail=DETAIL_INSUFFICIENT_FUNDS,
            )

        with allure.step("Проверить неизменность состояния БД"):
            after = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_A_ID])
            assert_db_state_unchanged(before, after)

    @allure.title("Мультизаказ дороже баланса: откат без частичных списаний")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_multi_item_order_exceeding_balance_is_rejected(self, orders_api, db) -> None:
        """Каждая позиция по отдельности по карману, но вместе — нет.

        Проверяет, что сервис не списывает деньги за доступные позиции частично.
        """
        seed_user(db, balance=data.PARTIAL_FUNDS_BALANCE)
        seed_product(
            db, data.PRODUCT_A_ID, price=data.PRODUCT_A_PRICE, stock=data.DEFAULT_TEST_STOCK
        )
        seed_product(
            db, data.PRODUCT_B_ID, price=data.PRODUCT_B_PRICE, stock=data.DEFAULT_TEST_STOCK
        )

        before = db.snapshot(
            user_ids=[data.USER_ID],
            product_ids=[data.PRODUCT_A_ID, data.PRODUCT_B_ID],
        )

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, 1), (data.PRODUCT_B_ID, 1)]),
        )

        with allure.step("Проверить отказ по нехватке средств на мультизаказ"):
            assert_error_response(
                response,
                STATUS_CONFLICT,
                expected_detail=DETAIL_INSUFFICIENT_FUNDS,
            )

        with allure.step("Проверить отсутствие частичных списаний по позициям"):
            after = db.snapshot(
                user_ids=[data.USER_ID],
                product_ids=[data.PRODUCT_A_ID, data.PRODUCT_B_ID],
            )
            assert_db_state_unchanged(before, after)
            assert db.count_rows(TABLE_ORDERS) == 0, (
                "Заказ не должен создаваться при отказе"
            )

    @allure.title("Порядок проверок: нехватка денег важнее нехватки товара")
    @allure.severity(allure.severity_level.NORMAL)
    def test_funds_are_checked_before_stock(self, orders_api, db) -> None:
        """Фиксирует документированный порядок проверок при двойном дефиците."""
        # Одновременно не хватает и денег (5 000 против 10 000), и товара (0).
        seed_user(db, balance=data.FUNDS_BEFORE_STOCK_BALANCE)
        seed_product(
            db,
            data.PRODUCT_A_ID,
            price=data.FUNDS_BEFORE_STOCK_PRICE,
            stock=0,
        )

        before = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_A_ID])

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, 1)]),
        )

        with allure.step("Проверить, что возвращается ошибка именно про средства"):
            assert_error_response(
                response,
                STATUS_CONFLICT,
                expected_detail=DETAIL_INSUFFICIENT_FUNDS,
            )

        with allure.step("Проверить, что БД не изменилась"):
            after = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_A_ID])
            assert_db_state_unchanged(before, after)

    @allure.title("Защита rowcount: нехватка средств обнаружена при списании")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_deduct_balance_rowcount_guard_returns_conflict(
        self,
        orders_api,
        db,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Проверяет ветку `rowcount != 1` в списании баланса.

        Предварительная проверка отключена, поэтому запрос доходит до условного
        UPDATE; баланс 49 999 < 50 000, строка не обновляется, и сервис обязан
        поднять ту же доменную ошибку. Так тест детерминированно попадает в
        защитную ветку, не полагаясь на гонку потоков.
        """
        monkeypatch.setattr(
            OrderService,
            "_ensure_sufficient_funds",
            staticmethod(lambda user, total_price: None),
        )

        seed_user(db, balance=data.FUNDS_BALANCE_SHORT_BY_ONE)
        seed_product(
            db,
            data.PRODUCT_A_ID,
            price=data.FUNDS_PRICE,
            stock=data.DEFAULT_TEST_STOCK,
        )

        before = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_A_ID])

        response = orders_api.create_order_for(
            data.USER_ID,
            data.build_items([(data.PRODUCT_A_ID, 1)]),
        )

        with allure.step("Проверить 409 и точный текст ошибки про средства"):
            assert_error_response(
                response,
                STATUS_CONFLICT,
                expected_detail=DETAIL_INSUFFICIENT_FUNDS,
            )

        with allure.step("Проверить, что условное списание не оставило следов"):
            after = db.snapshot(user_ids=[data.USER_ID], product_ids=[data.PRODUCT_A_ID])
            assert_db_state_unchanged(before, after)
            assert db.count_rows(TABLE_ORDERS) == 0, (
                "При отказе списания заказ не должен создаваться"
            )

    @allure.title("Баланс ровно на один заказ: второй последовательный заказ отклонён")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_balance_covers_only_one_of_two_requests(self, orders_api, db) -> None:
        """Первый заказ проходит, второй упирается в исчерпанный баланс."""
        seed_user(db, balance=data.SINGLE_ORDER_BALANCE)
        seed_product(
            db,
            data.PRODUCT_A_ID,
            price=data.SINGLE_ORDER_PRICE,
            stock=data.SINGLE_ORDER_STOCK,
        )

        items = data.build_items([(data.PRODUCT_A_ID, 1)])

        with allure.step("Создать первый заказ на весь баланс"):
            first_response = orders_api.create_order_for(data.USER_ID, items)
            assert first_response.status_code == STATUS_CREATED, (
                f"Первый заказ должен создаваться: "
                f"{first_response.status_code} {first_response.text}"
            )

        with allure.step("Проверить, что второй заказ отклонён по средствам"):
            second_response = orders_api.create_order_for(data.USER_ID, items)
            assert_error_response(
                second_response,
                STATUS_CONFLICT,
                expected_detail=DETAIL_INSUFFICIENT_FUNDS,
            )

        with allure.step("Проверить состояние БД после двух запросов"):
            assert db.get_balance(data.USER_ID) == 0, (
                f"Баланс должен обнулиться, фактически {db.get_balance(data.USER_ID)}"
            )
            assert db.count_rows(TABLE_ORDERS) == 1, (
                f"Должен остаться один заказ, фактически {db.count_rows(TABLE_ORDERS)}"
            )
            assert db.get_stock(data.PRODUCT_A_ID) == data.SINGLE_ORDER_STOCK - 1, (
                "Остаток должен уменьшиться ровно на один заказ, "
                f"фактически {db.get_stock(data.PRODUCT_A_ID)}"
            )
