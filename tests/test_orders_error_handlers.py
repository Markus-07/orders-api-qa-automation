"""Инфраструктурные обработчики ошибок: 409/500/503, логирование, классификация.

Сбой БД внедряется через monkeypatch бизнес-метода: так тест детерминированно
попадает в нужный обработчик и не портит реальный файл SQLite. Используется
клиент без перевыброса серверных исключений, поэтому ответ 500 проверяется
как обычный HTTP-ответ, а не как падение теста.
"""

import logging
import sqlite3

import allure
import pytest
from sqlalchemy.exc import IntegrityError, OperationalError

from app.database import is_transient_operational_error
from app.service import OrderService
from config.contract import (
    DETAIL_DATA_CONFLICT,
    DETAIL_INTERNAL_ERROR,
    DETAIL_SERVICE_UNAVAILABLE,
    STATUS_CONFLICT,
    STATUS_INTERNAL_ERROR,
    STATUS_SERVICE_UNAVAILABLE,
)
from data import orders_data as data
from utils.assertions import assert_db_state_unchanged, assert_error_response

FEATURE_NAME = "Обработка инфраструктурных ошибок"

# Срез БД для проверки «ничего не изменилось»: полный сидированный каталог.
SNAPSHOT_USER_IDS = [data.USER_ID]
SNAPSHOT_PRODUCT_IDS = [data.PRODUCT_A_ID, data.PRODUCT_B_ID, data.PRODUCT_C_ID]

# Тело корректного запроса: важно, чтобы валидация прошла и дело дошло до сервиса.
ORDER_BODY_ITEMS = data.build_items([(data.PRODUCT_A_ID, 1)])


def _inject_service_error(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    """Подменяет создание заказа так, чтобы API получил заданное исключение."""
    def _failing_create_order(_service_self, _request) -> None:
        raise error

    monkeypatch.setattr(OrderService, "create_order", _failing_create_order)


def _app_main_error_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    """Возвращает записи уровня ERROR, сделанные логгером `app.main`."""
    return [
        record
        for record in caplog.records
        if record.name == "app.main" and record.levelno >= logging.ERROR
    ]


@allure.feature(FEATURE_NAME)
@allure.story("Сбои БД в обработчиках")
@pytest.mark.negative
@pytest.mark.contract
class TestInfrastructureErrorHandlers:
    """Каждый тип сбоя БД даёт свой статус, свой текст и запись в журнале."""

    @allure.title("Блокировка БД: 503 и запись ERROR в журнал")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_locked_database_returns_service_unavailable(
        self,
        monkeypatch: pytest.MonkeyPatch,
        lenient_orders_api,
        db,
        seeded_catalog,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """«database is locked» — временный сбой, клиент может повторить запрос."""
        # Внедряем ровно ту ошибку, которую SQLite отдаёт при блокировке записи.
        _inject_service_error(
            monkeypatch,
            OperationalError(
                "SELECT 1", {}, sqlite3.OperationalError("database is locked")
            ),
        )

        before = db.snapshot(SNAPSHOT_USER_IDS, SNAPSHOT_PRODUCT_IDS)

        with caplog.at_level(logging.ERROR, logger="app.main"):
            response = lenient_orders_api.create_order_for(data.USER_ID, ORDER_BODY_ITEMS)

        with allure.step("Проверить статус 503 и точный текст из контракта"):
            assert_error_response(
                response,
                STATUS_SERVICE_UNAVAILABLE,
                expected_detail=DETAIL_SERVICE_UNAVAILABLE,
            )

        with allure.step("Проверить запись ERROR с методом и путём запроса"):
            records = _app_main_error_records(caplog)
            assert records, "Для ответа 503 обязательна запись ERROR от логгера app.main"
            assert any(
                "POST" in record.getMessage() and "/orders" in record.getMessage()
                for record in records
            ), (
                "В сообщении лога должны быть метод и путь запроса, "
                f"фактически: {[record.getMessage() for record in records]}"
            )

        with allure.step("Проверить, что сбой не изменил данные"):
            after = db.snapshot(SNAPSHOT_USER_IDS, SNAPSHOT_PRODUCT_IDS)
            assert_db_state_unchanged(before, after)

    @allure.title("Недоступный файл БД: 503 и точный текст")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_unavailable_database_file_returns_service_unavailable(
        self,
        monkeypatch: pytest.MonkeyPatch,
        lenient_orders_api,
        db,
        seeded_catalog,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """«unable to open database file» тоже считается временным сбоем."""
        _inject_service_error(
            monkeypatch,
            OperationalError(
                "SELECT 1", {}, sqlite3.OperationalError("unable to open database file")
            ),
        )

        before = db.snapshot(SNAPSHOT_USER_IDS, SNAPSHOT_PRODUCT_IDS)

        with caplog.at_level(logging.ERROR, logger="app.main"):
            response = lenient_orders_api.create_order_for(data.USER_ID, ORDER_BODY_ITEMS)

        with allure.step("Проверить 503 и точный текст недоступности"):
            assert_error_response(
                response,
                STATUS_SERVICE_UNAVAILABLE,
                expected_detail=DETAIL_SERVICE_UNAVAILABLE,
            )

        with allure.step("Проверить запись ERROR в журнал"):
            assert _app_main_error_records(caplog), (
                "Для 503 обязательна запись ERROR от логгера app.main"
            )

        with allure.step("Проверить, что БД не изменилась"):
            after = db.snapshot(SNAPSHOT_USER_IDS, SNAPSHOT_PRODUCT_IDS)
            assert_db_state_unchanged(before, after)

    @allure.title("Дефект схемы БД: 500 Internal Server Error, а не 503")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_missing_table_returns_internal_error(
        self,
        monkeypatch: pytest.MonkeyPatch,
        lenient_orders_api,
        db,
        seeded_catalog,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """«no such table» — не временный сбой: 503 здесь маскировал бы дефект."""
        _inject_service_error(
            monkeypatch,
            OperationalError(
                "SELECT 1", {}, sqlite3.OperationalError("no such table: orders")
            ),
        )

        before = db.snapshot(SNAPSHOT_USER_IDS, SNAPSHOT_PRODUCT_IDS)

        with caplog.at_level(logging.ERROR, logger="app.main"):
            response = lenient_orders_api.create_order_for(data.USER_ID, ORDER_BODY_ITEMS)

        with allure.step("Проверить 500 и точный текст внутренней ошибки"):
            detail = assert_error_response(
                response,
                STATUS_INTERNAL_ERROR,
                expected_detail=DETAIL_INTERNAL_ERROR,
            )

        with allure.step("Убедиться, что ошибка схемы не выдана за 503"):
            assert detail != DETAIL_SERVICE_UNAVAILABLE, (
                "Ошибка схемы БД не должна маскироваться под временную недоступность: "
                f"получен текст '{detail}'"
            )

        with allure.step("Проверить запись ERROR в журнал"):
            assert _app_main_error_records(caplog), (
                "Для 500 обязательна запись ERROR от логгера app.main"
            )

        with allure.step("Проверить, что БД не изменилась"):
            after = db.snapshot(SNAPSHOT_USER_IDS, SNAPSHOT_PRODUCT_IDS)
            assert_db_state_unchanged(before, after)

    @allure.title("Нарушение ограничения БД: 409 и запись ERROR в журнал")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_integrity_error_returns_data_conflict(
        self,
        monkeypatch: pytest.MonkeyPatch,
        lenient_orders_api,
        db,
        seeded_catalog,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """IntegrityError — конфликт данных: клиент получает нейтральный 409."""
        _inject_service_error(
            monkeypatch,
            IntegrityError(
                "INSERT INTO orders ...",
                {},
                sqlite3.IntegrityError("CHECK constraint failed"),
            ),
        )

        before = db.snapshot(SNAPSHOT_USER_IDS, SNAPSHOT_PRODUCT_IDS)

        with caplog.at_level(logging.ERROR, logger="app.main"):
            response = lenient_orders_api.create_order_for(data.USER_ID, ORDER_BODY_ITEMS)

        with allure.step("Проверить 409 и точный текст конфликта данных"):
            assert_error_response(
                response,
                STATUS_CONFLICT,
                expected_detail=DETAIL_DATA_CONFLICT,
            )

        with allure.step("Проверить запись ERROR в журнал"):
            assert _app_main_error_records(caplog), (
                "Для 409 обязательна запись ERROR от логгера app.main"
            )

        with allure.step("Проверить, что БД не изменилась"):
            after = db.snapshot(SNAPSHOT_USER_IDS, SNAPSHOT_PRODUCT_IDS)
            assert_db_state_unchanged(before, after)


@allure.feature(FEATURE_NAME)
@allure.story("Классификация ошибок SQLite")
@pytest.mark.contract
class TestTransientErrorDetection:
    """Юнит-проверка функции, от которой зависит выбор 503 или 500."""

    @allure.title("Временный сбой БД распознаётся по маркеру: {message}")
    @allure.severity(allure.severity_level.NORMAL)
    @pytest.mark.parametrize(
        "message, expected",
        [
            pytest.param("database is locked", True, id="database-is-locked"),
            pytest.param("database table is locked", True, id="table-is-locked"),
            pytest.param("unable to open database file", True, id="file-unavailable"),
            pytest.param("no such table: orders", False, id="missing-table"),
            pytest.param('near "SELEC": syntax error', False, id="syntax-error"),
            pytest.param("disk I/O error", False, id="disk-io-error"),
        ],
    )
    def test_transient_detection(self, message: str, expected: bool) -> None:
        """503 допустим только для блокировок и недоступного файла."""
        error = OperationalError("SELECT 1", {}, sqlite3.OperationalError(message))

        actual = is_transient_operational_error(error)

        assert actual is expected, (
            f"Для сообщения '{message}' ожидалось is_transient={expected}, "
            f"получено {actual}"
        )
