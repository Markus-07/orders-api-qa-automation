"""Конфигурация приложения: путь к файлу SQLite и сборка строки подключения.

Путь к базе задаётся переменной окружения, чтобы тесты могли подставлять
отдельный файл БД и никогда не затрагивать рабочие данные.
"""

import os
from pathlib import Path

# Корень проекта: на уровень выше пакета `app`. Нужен для предсказуемого
# расположения файла БД внутри рабочей директории (без выхода за её пределы).
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Имя переменной окружения с путём к файлу SQLite.
DB_PATH_ENV_VAR = "ORDERS_DB_PATH"

# Путь по умолчанию: файл `orders.db` в корне проекта.
DEFAULT_DB_PATH = PROJECT_ROOT / "orders.db"


def resolve_db_path() -> Path:
    """Возвращает путь к файлу БД с учётом переменной окружения.

    Переменная окружения имеет приоритет над значением по умолчанию, что
    позволяет запускать тесты на изолированной БД.
    """
    raw_path = os.getenv(DB_PATH_ENV_VAR)

    # Если переменная не задана — используем путь по умолчанию внутри проекта.
    if not raw_path:
        return DEFAULT_DB_PATH

    # Приводим относительный путь к абсолютному внутри рабочей директории,
    # чтобы SQLite не создавал файл в непредсказуемом месте.
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate

    return candidate


def build_database_url(db_path: Path) -> str:
    """Формирует SQLAlchemy URL для файловой SQLite.

    `as_posix()` используется, чтобы Windows-путь корректно попадал в URL.
    """
    return f"sqlite:///{db_path.as_posix()}"


def resolve_database_url() -> str:
    """Возвращает итоговый URL подключения к БД для рабочего запуска сервиса."""
    return build_database_url(resolve_db_path())
