"""Бизнес-логика создания заказа.

Ключевое требование: создание заказа строго атомарно. Все изменения
(баланс пользователя, остатки товаров, сам заказ и его позиции) выполняются
в одной транзакции, которой управляет слой зависимостей FastAPI. Любая
ошибка приводит к откату — БД остаётся неизменной.

Остатки и баланс изменяются условными UPDATE (`... WHERE stock >= :qty`),
а не перезаписью вычисленного в Python значения: так исключается
потерянное обновление при параллельных запросах.
"""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.errors import (
    InsufficientFundsError,
    InsufficientStockError,
    OrderTotalTooLargeError,
    ProductNotFoundError,
    UserNotFoundError,
)
from app.messages import (
    INSUFFICIENT_FUNDS,
    INSUFFICIENT_STOCK,
    ORDER_TOTAL_TOO_LARGE,
    PRODUCTS_NOT_FOUND_TEMPLATE,
    USER_NOT_FOUND_TEMPLATE,
)
from app.models import Order, OrderItem, Product, User
from app.schemas import SQLITE_MAX_INT, OrderCreateRequest, OrderItemRequest


class OrderService:
    """Сервис оформления заказов поверх ORM-сессии."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create_order(self, request: OrderCreateRequest) -> Order:
        """Создаёт заказ, списывая деньги и остатки, и возвращает ORM-объект заказа.

        Транзакция открыта вызывающей стороной (зависимость `get_session`):
        при исключении она откатывается целиком, при успехе — коммитится.
        """
        # Шаг 1. Проверяем существование покупателя.
        user = self._session.get(User, request.user_id)
        if user is None:
            raise UserNotFoundError(
                USER_NOT_FOUND_TEMPLATE.format(user_id=request.user_id)
            )

        # Шаг 2. Схлопываем позиции: повторяющиеся product_id суммируются,
        # чтобы остаток проверялся и списывался по суммарному количеству.
        requested_quantities = self._aggregate_requested_quantities(request.items)

        # Шаг 3. Загружаем товары одним запросом и проверяем их наличие.
        products = self._load_products(requested_quantities)

        # Шаг 4. Считаем итоговую сумму в копейках целочисленной арифметикой.
        total_price = self._calculate_total_price(products, requested_quantities)

        # Шаг 4a. Сумма обязана помещаться в 64-битное целое SQLite: иначе
        # запись в orders.total_price переполнится уже после списаний.
        self._ensure_total_price_within_limit(total_price)

        # Шаг 5. Проверяем достаточность средств до каких-либо изменений.
        self._ensure_sufficient_funds(user, total_price)

        # Шаг 6. Резервируем остатки и списываем деньги условными UPDATE:
        # если за время выполнения данные изменились — изменение не применится.
        self._reserve_stock(requested_quantities)
        self._deduct_balance(user.id, total_price)

        # Шаг 7. Создаём запись заказа с позициями, зафиксировав цены покупки.
        return self._create_order_record(
            user=user,
            products=products,
            requested_quantities=requested_quantities,
            total_price=total_price,
        )

    @staticmethod
    def _aggregate_requested_quantities(items: list[OrderItemRequest]) -> dict[int, int]:
        """Суммирует количества по каждому товару, сохраняя порядок первого появления.

        Спецификация не описывает дубли product_id, поэтому принято допущение:
        дубли не отклоняются, а складываются в одно требование по товару.
        """
        aggregated: dict[int, int] = {}
        for item in items:
            aggregated[item.product_id] = aggregated.get(item.product_id, 0) + item.quantity
        return aggregated

    def _load_products(self, requested_quantities: dict[int, int]) -> dict[int, Product]:
        """Загружает все запрошенные товары и падает с 404-семантикой, если чего-то нет."""
        product_ids = list(requested_quantities)
        statement = select(Product).where(Product.id.in_(product_ids))
        products = {
            product.id: product for product in self._session.scalars(statement).all()
        }

        # Перечисляем все отсутствующие товары, чтобы сообщение об ошибке было полным.
        missing_product_ids = sorted(set(product_ids) - set(products))
        if missing_product_ids:
            raise ProductNotFoundError(
                PRODUCTS_NOT_FOUND_TEMPLATE.format(product_ids=missing_product_ids)
            )

        return products

    @staticmethod
    def _calculate_total_price(
        products: dict[int, Product],
        requested_quantities: dict[int, int],
    ) -> int:
        """Считает сумму заказа в копейках: сумма (цена за единицу * количество)."""
        return sum(
            products[product_id].price * quantity
            for product_id, quantity in requested_quantities.items()
        )

    @staticmethod
    def _ensure_sufficient_funds(user: User, total_price: int) -> None:
        """Проверяет, что баланса пользователя хватает на всю сумму заказа."""
        if user.balance < total_price:
            raise InsufficientFundsError(INSUFFICIENT_FUNDS)

    @staticmethod
    def _ensure_total_price_within_limit(total_price: int) -> None:
        """Не даёт сумме заказа выйти за пределы 64-битного целого SQLite.

        Проверка стоит до любых UPDATE: иначе переполнение INTEGER проявилось бы
        уже после списания денег и остатков, и клиент получил бы другой статус.
        """
        if total_price > SQLITE_MAX_INT:
            raise OrderTotalTooLargeError(ORDER_TOTAL_TOO_LARGE)

    def _reserve_stock(self, requested_quantities: dict[int, int]) -> None:
        """Атомарно уменьшает остатки условным UPDATE по каждой позиции.

        Условие `stock >= quantity` проверяется самой БД под блокировкой записи,
        поэтому два параллельных заказа не могут списать одну и ту же единицу.
        """
        for product_id, quantity in requested_quantities.items():
            statement = (
                update(Product)
                .where(Product.id == product_id, Product.stock >= quantity)
                .values(stock=Product.stock - quantity)
                .execution_options(synchronize_session=False)
            )
            result = self._session.execute(statement)
            if result.rowcount != 1:
                # Строка не обновилась: остатка не хватает или товар исчез.
                raise InsufficientStockError(INSUFFICIENT_STOCK)

    def _deduct_balance(self, user_id: int, total_price: int) -> None:
        """Атомарно списывает сумму с баланса условным UPDATE."""
        statement = (
            update(User)
            .where(User.id == user_id, User.balance >= total_price)
            .values(balance=User.balance - total_price)
            .execution_options(synchronize_session=False)
        )
        result = self._session.execute(statement)
        if result.rowcount != 1:
            # Баланс изменился между проверкой и списанием.
            raise InsufficientFundsError(INSUFFICIENT_FUNDS)

    def _create_order_record(
        self,
        user: User,
        products: dict[int, Product],
        requested_quantities: dict[int, int],
        total_price: int,
    ) -> Order:
        """Создаёт заказ и его позиции с зафиксированными ценами покупки."""
        order = Order(user_id=user.id, total_price=total_price, status="created")

        # По каждой позиции фиксируем цену на момент покупки.
        for product_id, quantity in requested_quantities.items():
            order.items.append(
                OrderItem(
                    product_id=product_id,
                    quantity=quantity,
                    price=products[product_id].price,
                )
            )

        # Сохраняем заказ и получаем его идентификатор в рамках транзакции.
        self._session.add(order)
        self._session.flush()
        return order
