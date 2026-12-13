"""Проверки конфигурации приложения: путь к файлу БД и строка подключения.

Переменная окружения подменяется через monkeypatch, поэтому тесты не зависят
от реального окружения разработчика и не создают файлов вне проекта.
"""

import allure
import pytest

from app import config as app_config

FEATURE_NAME = "Конфигурация приложения"

# Маркеры модуля: проверки контракта конфигурации.
pytestmark = [pytest.mark.contract]

# Относительный путь из переменной окружения: должен достроиться до корня проекта.
ENV_RELATIVE_PATH = "custom_dir/orders.db"

# Имя файла для сценария с абсолютным путём (внутри каталога var).
ABSOLUTE_DB_FILE_NAME = "absolute_orders.db"


@allure.feature(FEATURE_NAME)
@allure.story("Путь к файлу БД")
class TestDatabasePathResolution:
    """Путь к SQLite всегда остаётся внутри рабочей директории проекта."""

    @allure.title("Без переменной окружения используется путь по умолчанию")
    @allure.severity(allure.severity_level.NORMAL)
    def test_default_path(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Путь по умолчанию лежит в корне проекта рядом с кодом."""
        monkeypatch.delenv(app_config.DB_PATH_ENV_VAR, raising=False)

        resolved = app_config.resolve_db_path()

        assert resolved == app_config.DEFAULT_DB_PATH, (
            f"Ожидался путь по умолчанию {app_config.DEFAULT_DB_PATH}, "
            f"фактически {resolved}"
        )
        assert app_config.PROJECT_ROOT in resolved.parents, (
            f"Путь по умолчанию должен лежать внутри проекта, фактически {resolved}"
        )

    @allure.title("Относительный ORDERS_DB_PATH достраивается до корня проекта")
    @allure.severity(allure.severity_level.NORMAL)
    def test_relative_env_path(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Относительный путь не должен зависеть от текущего каталога запуска."""
        monkeypatch.setenv(app_config.DB_PATH_ENV_VAR, ENV_RELATIVE_PATH)

        resolved = app_config.resolve_db_path()
        expected = app_config.PROJECT_ROOT / ENV_RELATIVE_PATH

        assert resolved == expected, (
            f"Ожидался путь {expected}, фактически {resolved}"
        )
        assert not resolved.exists(), (
            "resolve_db_path не должен создавать файл БД побочным эффектом"
        )

    @allure.title("Абсолютный ORDERS_DB_PATH используется без изменений")
    @allure.severity(allure.severity_level.NORMAL)
    def test_absolute_env_path(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Абсолютный путь внутри проекта подставляется как есть."""
        absolute_path = app_config.PROJECT_ROOT / "var" / ABSOLUTE_DB_FILE_NAME
        monkeypatch.setenv(app_config.DB_PATH_ENV_VAR, str(absolute_path))

        resolved = app_config.resolve_db_path()

        assert resolved == absolute_path, (
            f"Ожидался абсолютный путь {absolute_path}, фактически {resolved}"
        )
        assert not resolved.exists(), (
            "resolve_db_path не должен создавать файл БД побочным эффектом"
        )

    @allure.title("Строка подключения собирается из итогового пути")
    @allure.severity(allure.severity_level.NORMAL)
    def test_database_url_is_built_from_path(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """URL подключения должен соответствовать пути, а не другому файлу."""
        monkeypatch.setenv(app_config.DB_PATH_ENV_VAR, ENV_RELATIVE_PATH)
        expected_path = app_config.PROJECT_ROOT / ENV_RELATIVE_PATH

        actual_url = app_config.resolve_database_url()
        expected_url = app_config.build_database_url(expected_path)

        assert actual_url == expected_url, (
            f"Ожидался URL {expected_url}, фактически {actual_url}"
        )
        assert actual_url.startswith("sqlite:///"), (
            f"URL должен указывать на файловую SQLite, фактически {actual_url}"
        )
