"""Проверки жизненного цикла приложения: освобождение ресурсов на shutdown.

Незакрытый пул соединений удерживает файл SQLite на Windows, из-за чего БД
нельзя удалить или скопировать после теста. Поэтому shutdown обязан вызывать
`engine.dispose()` — это проверяется явно.
"""

import allure
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from config.contract import HEALTH_PATH, STATUS_OK

FEATURE_NAME = "Жизненный цикл приложения"

# Маркеры модуля: проверки контракта сборки приложения.
pytestmark = [pytest.mark.contract]


@allure.feature(FEATURE_NAME)
@allure.story("Остановка приложения")
class TestAppLifecycle:
    """Сборка приложения должна корректно освобождать движок БД."""

    @allure.title("На shutdown вызывается engine.dispose()")
    @allure.severity(allure.severity_level.NORMAL)
    def test_engine_disposed_on_shutdown(
        self,
        database_url: str,
        test_db_path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Проверяет, что остановка приложения освобождает пул соединений."""
        application = create_app(database_url=database_url)
        engine = application.state.engine

        # Фиксируем обращения к dispose, не подменяя сам движок.
        dispose_calls: list[bool] = []
        original_dispose = engine.dispose

        def tracking_dispose(*args, **kwargs):
            dispose_calls.append(True)
            return original_dispose(*args, **kwargs)

        monkeypatch.setattr(engine, "dispose", tracking_dispose)

        with TestClient(application) as client:
            assert client.get(HEALTH_PATH).status_code == STATUS_OK, (
                "Приложение должно отвечать на /health во время работы"
            )
            assert not dispose_calls, (
                "Пока приложение работает, движок не должен освобождаться"
            )

        assert dispose_calls, (
            "На остановке приложения должен вызываться engine.dispose(), "
            "иначе файл БД останется занятым"
        )
