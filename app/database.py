"""Создание движка SQLAlchemy, базового класса моделей и фабрики сессий.

Модуль не хранит глобального состояния: и рабочий сервер, и тесты создают
собственный движок через `create_app`, указывая нужный файл SQLite.

Для SQLite включены две важные настройки:
1. `PRAGMA foreign_keys=ON` — иначе ссылочная целостность не проверяется.
2. `BEGIN IMMEDIATE` — транзакция сразу получает блокировку записи. Это
   сериализует конкурентные заказы и исключает гонку «прочитали остаток,
   потом записали вычисленное значение».
"""

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# SQLite по умолчанию не проверяет внешние ключи, поэтому включаем PRAGMA
# при каждом новом соединении.
_FOREIGN_KEYS_PRAGMA = "PRAGMA foreign_keys=ON"

# Сколько секунд SQLite ждёт освобождения блокировки записи, прежде чем упасть.
BUSY_TIMEOUT_SECONDS = 15

# Маркеры временных сбоев SQLite: только они означают «повторите запрос позже».
# Всё остальное (нет таблицы, битый SQL, сбой диска) — ошибка сервиса, не 503.
TRANSIENT_OPERATIONAL_ERROR_MARKERS = (
    "database is locked",
    "database table is locked",
    "unable to open database file",
)


class Base(DeclarativeBase):
    """Базовый класс декларативных ORM-моделей сервиса."""


def build_engine(database_url: str) -> Engine:
    """Создаёт движок SQLAlchemy для указанного URL базы.

    `check_same_thread=False` необходим, потому что TestClient и ASGI-сервер
    обращаются к соединению из разных потоков в пределах одного процесса.
    """
    engine = create_engine(
        database_url,
        connect_args={
            "check_same_thread": False,
            "timeout": BUSY_TIMEOUT_SECONDS,
        },
        future=True,
    )

    # Настраиваем каждое новое соединение: внешние ключи и ручное управление BEGIN.
    @event.listens_for(engine, "connect")
    def _configure_connection(dbapi_connection, _connection_record) -> None:  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute(_FOREIGN_KEYS_PRAGMA)
        finally:
            cursor.close()

        # Отключаем неявный BEGIN драйвера: транзакции начинаем сами,
        # чтобы гарантированно получить блокировку записи сразу.
        dbapi_connection.isolation_level = None

    # Каждая транзакция начинается как BEGIN IMMEDIATE: конкурентные заказы
    # выстраиваются в очередь и не теряют обновления остатков и баланса.
    @event.listens_for(engine, "begin")
    def _begin_immediate(connection) -> None:  # noqa: ANN001
        connection.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Создаёт фабрику сессий, привязанную к конкретному движку.

    `expire_on_commit=False` позволяет читать атрибуты созданного заказа после
    коммита без дополнительных запросов к БД.
    """
    return sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
        future=True,
    )


def create_tables(engine: Engine) -> None:
    """Создаёт схему БД по описанным ORM-моделям.

    Вызывается при старте приложения и в тестовой фикстуре для чистой БД.
    """
    Base.metadata.create_all(bind=engine)


def is_transient_operational_error(exc: OperationalError) -> bool:
    """Определяет, является ли ошибка OperationalError временной.

    Временными считаются только блокировки и недоступный файл БД: такие сбои
    клиент может безопасно повторить (503). Остальные ошибки (нет таблицы,
    синтаксис SQL, сбой диска) — дефект или отказ сервиса, поэтому они должны
    отдаваться как 500, а не маскироваться под «попробуйте позже».
    """
    # У SQLAlchemy исходное исключение драйвера лежит в `orig`; если его нет —
    # анализируем строковое представление самой ошибки.
    original = getattr(exc, "orig", None)
    message = str(original) if original is not None else str(exc)
    lowered = message.lower()

    return any(marker in lowered for marker in TRANSIENT_OPERATIONAL_ERROR_MARKERS)
