"""Тестовые настройки и пути артефактов внутри рабочей директории проекта."""

from pathlib import Path

# Корень проекта: всё создаётся строго внутри рабочей директории.
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Каталог служебных артефактов тестов (исключается из репозитория).
VAR_DIR = PROJECT_ROOT / "var"

# Каталог с файлами тестовых SQLite: каждый тест получает отдельный файл.
TEST_DB_DIR = VAR_DIR / "test_db"

# Каталог с копиями БД упавших тестов: после прогона тестовая БД удаляется,
# поэтому без копии разбор дефекта был бы невозможен.
FAILED_DB_DIR = VAR_DIR / "failed_db"


def ensure_test_db_dir() -> Path:
    """Создаёт каталог для тестовых БД (если его нет) и возвращает путь."""
    TEST_DB_DIR.mkdir(parents=True, exist_ok=True)
    return TEST_DB_DIR


def ensure_failed_db_dir() -> Path:
    """Создаёт каталог для БД упавших тестов (если его нет) и возвращает путь."""
    FAILED_DB_DIR.mkdir(parents=True, exist_ok=True)
    return FAILED_DB_DIR
