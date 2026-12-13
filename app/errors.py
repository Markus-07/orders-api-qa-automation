"""Доменные исключения сервиса заказов.

Исключения не зависят от HTTP: слой API преобразует их в нужные статусы
через обработчики в `app.main`. Благодаря этому бизнес-логика остаётся
тестируемой отдельно от транспорта.
"""


class OrderError(Exception):
    """Базовое исключение предметной области заказов."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class UserNotFoundError(OrderError):
    """Пользователь с указанным идентификатором отсутствует в БД."""


class ProductNotFoundError(OrderError):
    """Хотя бы один товар из заказа отсутствует в каталоге."""


class InsufficientFundsError(OrderError):
    """На балансе пользователя недостаточно денег для оплаты заказа."""


class InsufficientStockError(OrderError):
    """Остатка хотя бы одного товара не хватает для выполнения заказа."""


class OrderTotalTooLargeError(OrderError):
    """Сумма заказа выходит за пределы 64-битного целого SQLite.

    Такое значение нельзя записать в колонку INTEGER без переполнения,
    поэтому запрос отклоняется до любых изменений в БД.
    """
