"""Точка входа сервиса: фабрика приложения и обработчики ошибок.

Модуль не создаёт ASGI-объект на импорте: это избавляет от побочного эффекта
(создания файла БД) и позволяет тестам импортировать только фабрику.
Готовый ASGI-объект объявлен в `app/asgi.py`.

Инфраструктурные сбои (IntegrityError, OperationalError) логируются с
трейсбеком: без логов такие отказы невозможно разобрать на стенде. В журнал
не попадают тела запросов, токены и персональные данные — только метод и путь.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError

from app.config import resolve_database_url
from app.database import (
    build_engine,
    build_session_factory,
    create_tables,
    is_transient_operational_error,
)
from app.errors import (
    InsufficientFundsError,
    InsufficientStockError,
    OrderTotalTooLargeError,
    ProductNotFoundError,
    UserNotFoundError,
)
from app.messages import DATA_CONFLICT, INTERNAL_ERROR, SERVICE_UNAVAILABLE
from app.routers.orders import router as orders_router

# Логгер приложения: обработчики ошибок пишут сюда, тесты проверяют записи
# именно по этому имени и уровню ERROR.
logger = logging.getLogger(__name__)


def create_app(database_url: str | None = None) -> FastAPI:
    """Создаёт и настраивает экземпляр FastAPI-приложения.

    `database_url` позволяет подставить тестовую БД; схема таблиц создаётся
    сразу при сборке приложения.
    """
    # Движок и фабрика сессий живут в состоянии приложения, а не в модуле.
    engine = build_engine(database_url or resolve_database_url())
    session_factory = build_session_factory(engine)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        """Управляет ресурсами приложения на старте и остановке.

        На shutdown пул соединений освобождается: иначе на Windows файл БД
        остаётся занятым и его нельзя удалить или скопировать после теста.
        """
        yield
        application.state.engine.dispose()

    application = FastAPI(
        title="Orders Mini Service",
        version="1.0.0",
        description="Мини-сервис создания заказов со списанием баланса и остатков",
        lifespan=lifespan,
    )
    application.state.engine = engine
    application.state.session_factory = session_factory

    # Схема БД создаётся при старте приложения.
    create_tables(engine)

    # Регистрируем обработчики ошибок: доменные и инфраструктурные.
    _register_error_handlers(application)

    # Подключаем роутеры заказов.
    application.include_router(orders_router)

    return application


def _register_error_handlers(application: FastAPI) -> None:
    """Регистрирует маппинг исключений в HTTP-статусы контракта."""

    @application.exception_handler(UserNotFoundError)
    async def _user_not_found(_request: Request, exc: UserNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": exc.message},
        )

    @application.exception_handler(ProductNotFoundError)
    async def _product_not_found(
        _request: Request, exc: ProductNotFoundError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": exc.message},
        )

    @application.exception_handler(InsufficientFundsError)
    async def _insufficient_funds(
        _request: Request, exc: InsufficientFundsError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": exc.message},
        )

    @application.exception_handler(InsufficientStockError)
    async def _insufficient_stock(
        _request: Request, exc: InsufficientStockError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": exc.message},
        )

    @application.exception_handler(OrderTotalTooLargeError)
    async def _order_total_too_large(
        _request: Request, exc: OrderTotalTooLargeError
    ) -> JSONResponse:
        # Сумму нельзя записать в INTEGER: это ошибка данных запроса (422),
        # а не конфликт состояния, поэтому статус отличается от 409.
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": exc.message},
        )

    @application.exception_handler(IntegrityError)
    async def _integrity_error(request: Request, _exc: IntegrityError) -> JSONResponse:
        # Страховка от нарушений ограничений БД: клиенту отдаётся нейтральный текст,
        # а в журнал — трейсбек без тел запросов и персональных данных.
        logger.exception(
            "IntegrityError при обработке %s %s", request.method, request.url.path
        )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": DATA_CONFLICT},
        )

    @application.exception_handler(OperationalError)
    async def _operational_error(request: Request, exc: OperationalError) -> JSONResponse:
        # Логируем любой сбой БД: и 503, и 500 должны быть видны в журнале.
        logger.exception(
            "OperationalError при обработке %s %s", request.method, request.url.path
        )

        # 503 отдаём только для заведомо временных сбоев (блокировка, недоступный
        # файл). Остальное — дефект сервиса, и клиент не должен думать, что
        # достаточно повторить запрос.
        if is_transient_operational_error(exc):
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"detail": SERVICE_UNAVAILABLE},
            )

        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": INTERNAL_ERROR},
        )
