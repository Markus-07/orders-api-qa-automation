"""Сидирование тестовой БД через прямые SQL-вставки.

Данные создаются только в изолированном файле тестовой SQLite. Никаких
массовых удалений, `DROP` и `TRUNCATE`: каждый тест работает со своей БД.
"""

from data import orders_data
from utils.db import OrdersTestDatabase


def seed_user(
    db: OrdersTestDatabase,
    balance: int = orders_data.DEFAULT_USER_BALANCE,
    user_id: int = orders_data.USER_ID,
    name: str | None = None,
) -> int:
    """Создаёт пользователя с заданным балансом и возвращает его id."""
    user = orders_data.build_user(user_id=user_id, balance=balance, name=name)
    db.insert_user(user_id=user["id"], balance=user["balance"], name=user["name"])
    return user["id"]


def seed_product(
    db: OrdersTestDatabase,
    product_id: int,
    price: int,
    stock: int,
    name: str | None = None,
) -> int:
    """Создаёт товар с ценой и остатком, возвращает его id."""
    product = orders_data.build_product(
        product_id=product_id,
        price=price,
        stock=stock,
        name=name,
    )
    db.insert_product(
        product_id=product["id"],
        price=product["price"],
        stock=product["stock"],
        name=product["name"],
    )
    return product["id"]


def seed_default_catalog(db: OrdersTestDatabase) -> None:
    """Создаёт базовый набор: пользователя и три товара с известными значениями."""
    seed_user(db, balance=orders_data.DEFAULT_USER_BALANCE)
    seed_product(db, orders_data.PRODUCT_A_ID, orders_data.PRODUCT_A_PRICE, orders_data.PRODUCT_A_STOCK)
    seed_product(db, orders_data.PRODUCT_B_ID, orders_data.PRODUCT_B_PRICE, orders_data.PRODUCT_B_STOCK)
    seed_product(db, orders_data.PRODUCT_C_ID, orders_data.PRODUCT_C_PRICE, orders_data.PRODUCT_C_STOCK)
