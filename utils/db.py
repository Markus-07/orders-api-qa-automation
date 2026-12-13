"""Прямой доступ к тестовой SQLite через `sqlite3`.

Слой намеренно не использует ORM: проверки состояния БД должны быть
независимы от приложения и его сессий. Каждая операция открывает отдельное
соединение и видит только закоммиченные данные.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from config.contract import (
    TABLE_ORDER_ITEMS,
    TABLE_ORDERS,
    TABLE_PRODUCTS,
    TABLE_USERS,
)

# Белый список таблиц: защищает от подстановки произвольного SQL в имя таблицы.
ALLOWED_TABLES = frozenset(
    {TABLE_USERS, TABLE_PRODUCTS, TABLE_ORDERS, TABLE_ORDER_ITEMS}
)

# Таймаут ожидания снятия блокировки SQLite (секунды).
CONNECT_TIMEOUT_SECONDS = 5

# Тестовое соединение тоже должно проверять внешние ключи, иначе проверка
# ссылочной целостности в тестах была бы фиктивной.
FOREIGN_KEYS_PRAGMA = "PRAGMA foreign_keys=ON"


class OrdersTestDatabase:
    """Хелпер чтения и сидирования тестовой БД заказов."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    # ------------------------------------------------------------------ #
    # Служебное
    # ------------------------------------------------------------------ #
    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Открывает соединение и гарантированно закрывает его после использования.

        Стандартный `with sqlite3.connect(...)` коммитит транзакцию, но НЕ
        закрывает соединение: на Windows открытый файл блокируется и мешает
        удалить тестовую БД.
        """
        connection = sqlite3.connect(self._db_path, timeout=CONNECT_TIMEOUT_SECONDS)
        connection.row_factory = sqlite3.Row
        connection.execute(FOREIGN_KEYS_PRAGMA)
        try:
            yield connection
        finally:
            connection.close()

    def _fetch_one(
        self,
        query: str,
        parameters: tuple[Any, ...],
    ) -> dict[str, Any] | None:
        """Выполняет SELECT и возвращает одну строку как словарь или None."""
        with self._connect() as connection:
            row = connection.execute(query, parameters).fetchone()
            return dict(row) if row is not None else None

    def _fetch_all(
        self,
        query: str,
        parameters: tuple[Any, ...] = (),
    ) -> list[dict[str, Any]]:
        """Выполняет SELECT и возвращает все строки как список словарей."""
        with self._connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
            return [dict(row) for row in rows]

    # ------------------------------------------------------------------ #
    # Запись (только тестовая БД)
    # ------------------------------------------------------------------ #
    def insert_user(self, user_id: int, balance: int, name: str) -> None:
        """Создаёт пользователя с заданным балансом (копейки)."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO users (id, name, balance) VALUES (?, ?, ?)",
                (user_id, name, balance),
            )
            connection.commit()

    def insert_product(self, product_id: int, price: int, stock: int, name: str) -> None:
        """Создаёт товар с ценой (копейки) и остатком на складе."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO products (id, name, price, stock) VALUES (?, ?, ?, ?)",
                (product_id, name, price, stock),
            )
            connection.commit()

    def execute_statement(self, sql: str, parameters: tuple[Any, ...] = ()) -> None:
        """Выполняет произвольный DML в тестовой БД (используется в проверках ограничений).

        При нарушении ограничения SQLite поднимает `IntegrityError`,
        соединение откатывает транзакцию автоматически.
        """
        with self._connect() as connection:
            connection.execute(sql, parameters)
            connection.commit()

    # ------------------------------------------------------------------ #
    # Чтение состояния
    # ------------------------------------------------------------------ #
    def get_user(self, user_id: int) -> dict[str, Any] | None:
        """Возвращает строку пользователя или None, если его нет."""
        return self._fetch_one("SELECT * FROM users WHERE id = ?", (user_id,))

    def get_product(self, product_id: int) -> dict[str, Any] | None:
        """Возвращает строку товара или None, если его нет."""
        return self._fetch_one("SELECT * FROM products WHERE id = ?", (product_id,))

    def get_balance(self, user_id: int) -> int | None:
        """Возвращает текущий баланс пользователя (или None, если пользователя нет)."""
        user = self.get_user(user_id)
        return None if user is None else int(user["balance"])

    def get_stock(self, product_id: int) -> int | None:
        """Возвращает текущий остаток товара (или None, если товара нет)."""
        product = self.get_product(product_id)
        return None if product is None else int(product["stock"])

    def count_rows(self, table_name: str) -> int:
        """Считает строки в разрешённой таблице."""
        if table_name not in ALLOWED_TABLES:
            raise ValueError(f"Таблица '{table_name}' не разрешена для подсчёта строк")

        query = f"SELECT COUNT(*) AS rows_count FROM {table_name}"
        with self._connect() as connection:
            row = connection.execute(query).fetchone()
            return int(row["rows_count"])

    def fetch_orders(self) -> list[dict[str, Any]]:
        """Возвращает все заказы из БД (в тестовой БД их немного)."""
        return self._fetch_all("SELECT * FROM orders ORDER BY id")

    def fetch_order_items(self) -> list[dict[str, Any]]:
        """Возвращает все позиции заказов из БД."""
        return self._fetch_all("SELECT * FROM order_items ORDER BY id")

    def snapshot(
        self,
        user_ids: list[int],
        product_ids: list[int],
    ) -> dict[str, Any]:
        """Снимает срез состояния БД для проверок «БД не меняется».

        В срез входят балансы, остатки и количество строк в заказах и позициях.
        """
        return {
            "balances": {user_id: self.get_balance(user_id) for user_id in user_ids},
            "stocks": {
                product_id: self.get_stock(product_id) for product_id in product_ids
            },
            "orders_count": self.count_rows(TABLE_ORDERS),
            "order_items_count": self.count_rows(TABLE_ORDER_ITEMS),
        }
