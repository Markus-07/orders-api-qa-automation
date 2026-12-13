"""Валидация тела запроса: 422 Unprocessable Entity.

Каждый невалидный запрос должен отклоняться до обращения к бизнес-логике,
поэтому БД обязана остаться неизменной. Дополнительно проверяется, что 422
относится именно к ожидаемому полю, а не просто «какая-то ошибка».
"""

import allure
import pytest

from config.contract import STATUS_VALIDATION_ERROR, TABLE_ORDERS
from data import orders_data as data
from utils.assertions import assert_db_state_unchanged, assert_validation_error

FEATURE_NAME = "Создание заказа"

# Значения за пределами 64-битного целого SQLite: должны отсекаться валидацией.
TOO_LARGE_USER_ID = 10**30
TOO_LARGE_QUANTITY = 10**19

# Набор невалидных тел запроса: тело, название случая и ожидаемое поле ошибки.
INVALID_PAYLOADS = [
    pytest.param(
        {"user_id": data.USER_ID, "items": []},
        "пустой список items",
        "items",
        id="empty-items",
    ),
    pytest.param(
        {"items": data.build_items([(data.PRODUCT_A_ID, 1)])},
        "отсутствует user_id",
        "user_id",
        id="missing-user-id",
    ),
    pytest.param(
        {"user_id": "abc", "items": data.build_items([(data.PRODUCT_A_ID, 1)])},
        "user_id не число",
        "user_id",
        id="user-id-not-int",
    ),
    pytest.param(
        {"user_id": "1", "items": data.build_items([(data.PRODUCT_A_ID, 1)])},
        "user_id строкой '1' не коэрцится в int",
        "user_id",
        id="user-id-numeric-string",
    ),
    pytest.param(
        {"user_id": 1.0, "items": data.build_items([(data.PRODUCT_A_ID, 1)])},
        "user_id дробным числом 1.0",
        "user_id",
        id="user-id-float",
    ),
    pytest.param(
        {"user_id": TOO_LARGE_USER_ID, "items": data.build_items([(data.PRODUCT_A_ID, 1)])},
        "user_id больше 64-битного диапазона",
        "user_id",
        id="user-id-too-large",
    ),
    pytest.param(
        {"user_id": data.USER_ID},
        "отсутствует items",
        "items",
        id="missing-items",
    ),
    pytest.param(
        {"user_id": data.USER_ID, "items": {"product_id": data.PRODUCT_A_ID, "quantity": 1}},
        "items не список",
        "items",
        id="items-not-list",
    ),
    pytest.param(
        {"user_id": data.USER_ID, "items": [{"product_id": data.PRODUCT_A_ID, "quantity": 0}]},
        "quantity равен нулю",
        "quantity",
        id="quantity-zero",
    ),
    pytest.param(
        {"user_id": data.USER_ID, "items": [{"product_id": data.PRODUCT_A_ID, "quantity": -2}]},
        "quantity отрицательный",
        "quantity",
        id="quantity-negative",
    ),
    pytest.param(
        {"user_id": data.USER_ID, "items": [{"product_id": data.PRODUCT_A_ID, "quantity": 1.5}]},
        "quantity дробный",
        "quantity",
        id="quantity-float",
    ),
    pytest.param(
        {
            "user_id": data.USER_ID,
            "items": [{"product_id": data.PRODUCT_A_ID, "quantity": 2.0}],
        },
        "quantity дробным числом 2.0 (не коэрцится)",
        "quantity",
        id="quantity-integral-float",
    ),
    pytest.param(
        {"user_id": data.USER_ID, "items": [{"product_id": data.PRODUCT_A_ID, "quantity": "1"}]},
        "quantity строкой '1'",
        "quantity",
        id="quantity-numeric-string",
    ),
    pytest.param(
        {"user_id": data.USER_ID, "items": [{"product_id": data.PRODUCT_A_ID, "quantity": "abc"}]},
        "quantity не число",
        "quantity",
        id="quantity-not-int",
    ),
    pytest.param(
        {
            "user_id": data.USER_ID,
            "items": [{"product_id": data.PRODUCT_A_ID, "quantity": TOO_LARGE_QUANTITY}],
        },
        "quantity больше допустимого лимита",
        "quantity",
        id="quantity-too-large",
    ),
    pytest.param(
        {"user_id": data.USER_ID, "items": [{"product_id": "101", "quantity": 1}]},
        "product_id строкой",
        "product_id",
        id="product-id-numeric-string",
    ),
    pytest.param(
        {"user_id": data.USER_ID, "items": [{"quantity": 1}]},
        "отсутствует product_id",
        "product_id",
        id="missing-product-id",
    ),
]


@allure.feature(FEATURE_NAME)
@allure.story("Валидация запроса")
@pytest.mark.contract
class TestOrderValidation:
    """Невалидные данные не должны доходить до БД."""

    @allure.title("Невалидное тело запроса отклоняется с 422: {case}")
    @allure.severity(allure.severity_level.NORMAL)
    @pytest.mark.parametrize("payload, case, expected_field", INVALID_PAYLOADS)
    def test_invalid_payload_returns_422(
        self,
        orders_api,
        seeded_catalog,
        payload: dict,
        case: str,
        expected_field: str,
    ) -> None:
        """Проверяет 422 по конкретному полю и неизменность БД."""
        # Сидируется полный набор, чтобы при ошибочной валидации списание было заметно.
        before = seeded_catalog.snapshot(
            user_ids=[data.USER_ID],
            product_ids=[data.PRODUCT_A_ID, data.PRODUCT_B_ID, data.PRODUCT_C_ID],
        )

        response = orders_api.create_order(payload)

        with allure.step(f"Проверить 422 по полю '{expected_field}' для случая: {case}"):
            assert response.status_code == STATUS_VALIDATION_ERROR, (
                f"Для случая '{case}' ожидался статус 422, "
                f"получен {response.status_code}: {response.text}"
            )
            assert_validation_error(response, expected_field)

        with allure.step("Проверить, что БД не изменилась и заказ не создан"):
            after = seeded_catalog.snapshot(
                user_ids=[data.USER_ID],
                product_ids=[data.PRODUCT_A_ID, data.PRODUCT_B_ID, data.PRODUCT_C_ID],
            )
            assert_db_state_unchanged(before, after)
            assert seeded_catalog.count_rows(TABLE_ORDERS) == 0, (
                f"При невалидном запросе ('{case}') заказ создаваться не должен"
            )
