"""Общие фикстуры API-тестов сервиса заказов.

Каждый тест получает собственное приложение и собственный файл SQLite,
поэтому тесты независимы, изолированы и не зависят от порядка запуска.
"""

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.orders_client import OrdersApiClient
from app.config import build_database_url
from app.main import create_app
from config.settings import ensure_test_db_dir
from utils.db import OrdersTestDatabase
from utils.seeding import seed_default_catalog


@pytest.fixture()
def test_db_path() -> Iterator[Path]:
    """Возвращает уникальный путь к файлу тестовой БД внутри проекта.

    Уникальное имя на каждый тест даёт полную изоляцию данных. После теста
    удаляется только собственный файл, созданный этим тестом (согласовано).
    """
    db_dir = ensure_test_db_dir()
    db_path = db_dir / f"orders_test_{uuid.uuid4().hex}.db"
    yield db_path

    # Файл удаляется последним: движок уже освободил соединения в teardown `app`.
    db_path.unlink(missing_ok=True)


@pytest.fixture()
def database_url(test_db_path: Path) -> str:
    """Формирует SQLAlchemy URL для изолированной тестовой БД."""
    return build_database_url(test_db_path)


@pytest.fixture()
def app(database_url: str) -> Iterator[FastAPI]:
    """Поднимает приложение на тестовой БД; схема создаётся внутри фабрики."""
    application = create_app(database_url=database_url)
    yield application

    # Освобождаем соединения с файлом БД после теста. Для тестов без TestClient
    # lifespan не срабатывает, поэтому dispose нужен и здесь.
    application.state.engine.dispose()


@pytest.fixture()
def client(app: FastAPI) -> Iterator[TestClient]:
    """Возвращает синхронный TestClient с корректным жизненным циклом."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def lenient_client(app: FastAPI) -> Iterator[TestClient]:
    """TestClient, который не перевыбрасывает серверные исключения.

    Нужен для проверки отката транзакции при неожиданном сбое: ответ должен
    быть 500, но сам тест не должен падать на исключении внутри приложения.
    """
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture()
def orders_api(client: TestClient) -> OrdersApiClient:
    """API-клиент заказов поверх TestClient."""
    return OrdersApiClient(client)


@pytest.fixture()
def lenient_orders_api(lenient_client: TestClient) -> OrdersApiClient:
    """API-клиент заказов поверх TestClient без перевыброса исключений."""
    return OrdersApiClient(lenient_client)


@pytest.fixture()
def db(app: FastAPI, test_db_path: Path) -> OrdersTestDatabase:
    """Прямой доступ к тестовой SQLite.

    Зависимость от `app` гарантирует, что таблицы уже созданы до сидирования
    и чтения данных.
    """
    return OrdersTestDatabase(test_db_path)


@pytest.fixture()
def seeded_catalog(db: OrdersTestDatabase) -> OrdersTestDatabase:
    """Заполняет БД базовым набором: пользователь и три товара."""
    seed_default_catalog(db)
    return db
