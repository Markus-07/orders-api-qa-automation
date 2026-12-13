"""Конкурентные заказы: последняя единица товара и «баланс на один заказ».

Проверяется, что условный UPDATE и блокировка записи SQLite не допускают
oversell и двойного списания. Перекрытие транзакций делается детерминированно:
первый запрос останавливается внутри резервирования остатка и ждёт события
«второй запрос отправлен» — без sleep и без надежды на планировщик.
"""

import threading
from concurrent.futures import ThreadPoolExecutor

import allure
import pytest

from api.orders_client import ApiResponse, OrdersApiClient
from app.service import OrderService
from config.contract import (
    DETAIL_INSUFFICIENT_FUNDS,
    DETAIL_INSUFFICIENT_STOCK,
    STATUS_CONFLICT,
    STATUS_CREATED,
    TABLE_ORDER_ITEMS,
    TABLE_ORDERS,
)
from data import orders_data as data
from utils.seeding import seed_product, seed_user

FEATURE_NAME = "Создание заказа"

# Маркеры модуля: конкурентные сценарии с проверкой БД.
pytestmark = [pytest.mark.concurrency, pytest.mark.db]

# Сколько потоков одновременно пытаются создать заказ.
CONCURRENT_REQUESTS = 2

# Сколько раз повторяется сценарий гонки: ловит нестабильность, не маскируя баг.
CONCURRENCY_ITERATIONS = 3

# Дедлайн ожидания события синхронизации: защищает тест от зависания.
EVENT_TIMEOUT_SECONDS = 10

# Дедлайн ожидания результатов потоков.
RESULTS_TIMEOUT_SECONDS = 60


def _place_order(client, payload: dict) -> ApiResponse:
    """Отправляет заказ через клиент, созданный внутри текущего потока.

    `OrdersApiClient` не делится между потоками: каждый поток получает
    собственный экземпляр над общим TestClient, как и в реальном приложении.
    """
    api = OrdersApiClient(client)
    return api.create_order(payload)


def _statuses(responses: list[ApiResponse]) -> list[int]:
    """Возвращает отсортированные статусы ответов для сравнения с ожиданием."""
    return sorted(response.status_code for response in responses)


@allure.feature(FEATURE_NAME)
@allure.story("Конкурентные заказы")
class TestOrderConcurrency:
    """Остаток и баланс не должны уходить в минус при одновременных запросах."""

    @allure.title("Последняя единица товара: успешен ровно один из двух заказов")
    @allure.severity(allure.severity_level.CRITICAL)
    @pytest.mark.parametrize("iteration", range(CONCURRENCY_ITERATIONS))
    def test_only_one_order_for_last_unit(
        self,
        client,
        db,
        monkeypatch: pytest.MonkeyPatch,
        iteration: int,
    ) -> None:
        """Два перекрывающихся заказа по 1 единице при остатке 1.

        Параметр `iteration` нужен только для повторяемости прогона; сценарий
        каждый раз начинается с чистой БД, поэтому результаты независимы.
        """
        seed_user(db, balance=data.DEFAULT_USER_BALANCE)
        seed_product(
            db,
            data.PRODUCT_A_ID,
            price=data.CONCURRENCY_PRICE,
            stock=data.CONCURRENCY_STOCK,
        )

        payload = {
            "user_id": data.USER_ID,
            "items": data.build_items([(data.PRODUCT_A_ID, 1)]),
        }

        # События и флаг перекрытия создаются заново на каждую итерацию,
        # чтобы результаты прогонов не влияли друг на друга.
        first_reserve_entered = threading.Event()
        second_request_dispatched = threading.Event()
        coordination_lock = threading.Lock()
        overlap_confirmed = {"value": False}

        original_reserve_stock = OrderService._reserve_stock

        def coordinated_reserve_stock(service_self, requested_quantities):
            """Тормозит первый заказ в резервировании до отправки второго.

            Первый поток уже держит блокировку записи (BEGIN IMMEDIATE), поэтому
            второй запрос гарантированно окажется в состоянии гонки за остаток.
            """
            with coordination_lock:
                enters_first = not first_reserve_entered.is_set()
                if enters_first:
                    first_reserve_entered.set()

            if enters_first:
                # Ждём фактической отправки второго запроса; таймаут не даёт зависнуть.
                received = second_request_dispatched.wait(timeout=EVENT_TIMEOUT_SECONDS)
                with coordination_lock:
                    overlap_confirmed["value"] = received

            return original_reserve_stock(service_self, requested_quantities)

        monkeypatch.setattr(OrderService, "_reserve_stock", coordinated_reserve_stock)

        def place_first_order() -> ApiResponse:
            return _place_order(client, payload)

        def place_second_order() -> ApiResponse:
            # Сигнал выставляется до HTTP-вызова: первый поток уже ждёт его.
            second_request_dispatched.set()
            return _place_order(client, payload)

        with ThreadPoolExecutor(max_workers=CONCURRENT_REQUESTS) as executor:
            first_future = executor.submit(place_first_order)
            try:
                assert first_reserve_entered.wait(timeout=EVENT_TIMEOUT_SECONDS), (
                    "Первый запрос не дошёл до резервирования остатка за "
                    f"{EVENT_TIMEOUT_SECONDS} с: гонку воспроизвести не удалось"
                )
                second_future = executor.submit(place_second_order)
                first_response = first_future.result(timeout=RESULTS_TIMEOUT_SECONDS)
                second_response = second_future.result(timeout=RESULTS_TIMEOUT_SECONDS)
            finally:
                # Отпускаем первый поток, даже если второй запрос не стартовал.
                second_request_dispatched.set()

        responses = [first_response, second_response]

        with allure.step("Проверить, что запросы действительно перекрывались"):
            assert overlap_confirmed["value"], (
                "Второй запрос не был отправлен, пока первый держал блокировку: "
                "сценарий гонки не воспроизведён"
            )

        with allure.step("Проверить, что успешен ровно один запрос"):
            statuses = _statuses(responses)
            assert statuses == [STATUS_CREATED, STATUS_CONFLICT], (
                "Ожидалось ровно одно успешное создание и один отказ, "
                f"фактические статусы: {statuses}"
            )

        with allure.step("Проверить точный текст отказа по остатку"):
            rejected = next(
                response
                for response in responses
                if response.status_code == STATUS_CONFLICT
            )
            actual_detail = rejected.payload.get("detail") if rejected.payload else None
            assert actual_detail == DETAIL_INSUFFICIENT_STOCK, (
                f"Ожидался текст '{DETAIL_INSUFFICIENT_STOCK}', "
                f"фактически: '{actual_detail}'"
            )

        with allure.step("Проверить, что остаток не ушёл в минус и списан один раз"):
            assert db.get_stock(data.PRODUCT_A_ID) == 0, (
                f"Остаток должен стать нулевым, фактически {db.get_stock(data.PRODUCT_A_ID)}"
            )
            assert db.count_rows(TABLE_ORDERS) == 1, (
                f"Должен быть создан ровно один заказ, "
                f"фактически {db.count_rows(TABLE_ORDERS)}"
            )
            assert db.count_rows(TABLE_ORDER_ITEMS) == 1, (
                f"Должна быть создана ровно одна позиция заказа, "
                f"фактически {db.count_rows(TABLE_ORDER_ITEMS)}"
            )
            expected_balance = data.DEFAULT_USER_BALANCE - data.CONCURRENCY_PRICE
            assert db.get_balance(data.USER_ID) == expected_balance, (
                f"Деньги должны быть списаны ровно за один заказ: "
                f"ожидался баланс {expected_balance}, "
                f"фактически {db.get_balance(data.USER_ID)}"
            )

    @allure.title("Баланс ровно на один заказ: параллельно создаётся только один")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_only_one_order_when_balance_covers_single_order(self, client, db) -> None:
        """Остатка хватает на оба заказа, а денег — только на один.

        Проверяет, что второй запрос получает отказ именно по средствам и не
        оставляет частичных изменений.
        """
        seed_user(db, balance=data.SINGLE_ORDER_BALANCE)
        seed_product(
            db,
            data.PRODUCT_A_ID,
            price=data.SINGLE_ORDER_PRICE,
            stock=data.SINGLE_ORDER_STOCK,
        )

        payload = {
            "user_id": data.USER_ID,
            "items": data.build_items([(data.PRODUCT_A_ID, 1)]),
        }

        # Барьер синхронизирует старт потоков, чтобы запросы шли одновременно.
        start_barrier = threading.Barrier(CONCURRENT_REQUESTS)

        def place_order() -> ApiResponse:
            start_barrier.wait(timeout=EVENT_TIMEOUT_SECONDS)
            return _place_order(client, payload)

        with ThreadPoolExecutor(max_workers=CONCURRENT_REQUESTS) as executor:
            futures = [
                executor.submit(place_order) for _ in range(CONCURRENT_REQUESTS)
            ]
            responses = [
                future.result(timeout=RESULTS_TIMEOUT_SECONDS) for future in futures
            ]

        with allure.step("Проверить, что успешен ровно один заказ"):
            statuses = _statuses(responses)
            assert statuses == [STATUS_CREATED, STATUS_CONFLICT], (
                "Ожидалось ровно одно успешное создание и один отказ, "
                f"фактические статусы: {statuses}"
            )

        with allure.step("Проверить точный текст отказа по средствам"):
            rejected = next(
                response
                for response in responses
                if response.status_code == STATUS_CONFLICT
            )
            actual_detail = rejected.payload.get("detail") if rejected.payload else None
            assert actual_detail == DETAIL_INSUFFICIENT_FUNDS, (
                f"Ожидался текст '{DETAIL_INSUFFICIENT_FUNDS}', "
                f"фактически: '{actual_detail}'"
            )

        with allure.step("Проверить баланс, остаток и единственный заказ в БД"):
            assert db.get_balance(data.USER_ID) == 0, (
                f"Баланс должен обнулиться, фактически {db.get_balance(data.USER_ID)}"
            )
            assert db.get_stock(data.PRODUCT_A_ID) == data.SINGLE_ORDER_STOCK - 1, (
                "Остаток должен уменьшиться ровно на один заказ, "
                f"фактически {db.get_stock(data.PRODUCT_A_ID)}"
            )
            assert db.count_rows(TABLE_ORDERS) == 1, (
                f"Должен остаться один заказ, фактически {db.count_rows(TABLE_ORDERS)}"
            )
