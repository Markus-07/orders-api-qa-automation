"""Проверка служебного эндпоинта доступности сервиса."""

import allure
import pytest

from config.contract import HEALTH_PATH, HEALTH_RESPONSE, STATUS_OK

FEATURE_NAME = "Служебные эндпоинты"

# Маркеры модуля: быстрая проверка живости и контракта.
pytestmark = [pytest.mark.smoke, pytest.mark.contract]


@allure.feature(FEATURE_NAME)
@allure.story("Проверка доступности")
class TestHealthEndpoint:
    """Эндпоинт /health должен отвечать 200 и фиксированным телом."""

    @allure.title("GET /health возвращает 200 и статус ok")
    @allure.severity(allure.severity_level.MINOR)
    def test_health_returns_ok(self, client) -> None:
        """Проверяет код ответа и точное тело по контракту."""
        response = client.get(HEALTH_PATH)

        with allure.step("Проверить статус 200 и тело ответа"):
            assert response.status_code == STATUS_OK, (
                f"Ожидался статус 200, получен {response.status_code}: {response.text}"
            )
            assert response.json() == HEALTH_RESPONSE, (
                f"Тело ответа не совпадает с контрактом: {response.json()}"
            )
