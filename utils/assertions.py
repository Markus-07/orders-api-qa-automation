"""Переиспользуемые проверки ответов API и состояния БД.

Хелперы не скрывают падения: каждый содержит строгий assert с сообщением,
объясняющим ожидание. Внутри прикладываются срезы БД, чтобы падение можно
было разобрать по отчёту Allure без повторного запуска.
"""

from typing import Any

from api.orders_client import ApiResponse
from utils.allure_attach import attach_db_snapshot


def assert_error_response(
    response: ApiResponse,
    expected_status: int,
    expected_detail: str | None = None,
    detail_prefix: str | None = None,
) -> str:
    """Проверяет доменную ошибку и возвращает её `detail`.

    `expected_detail` сравнивается полностью, `detail_prefix` — по началу
    строки (для ошибок, содержащих список id из запроса). Тело доменной
    ошибки обязано состоять ровно из одного поля `detail`: лишние поля
    раскрывали бы внутренние детали и ломали контракт.
    """
    assert response.status_code == expected_status, (
        f"Ожидался статус {expected_status}, получен {response.status_code}: {response.text}"
    )
    assert response.payload is not None, (
        "Ответ об ошибке должен содержать JSON с полем detail, получено пустое тело"
    )
    assert isinstance(response.payload, dict), (
        f"Тело ответа должно быть JSON-объектом, получено: {response.payload}"
    )
    assert set(response.payload) == {"detail"}, (
        "Тело доменной ошибки должно содержать только поле detail, "
        f"фактически поля: {sorted(response.payload)}"
    )

    detail = response.payload["detail"]
    assert isinstance(detail, str), (
        f"Для доменной ошибки detail должен быть строкой, получено: {detail!r}"
    )

    if expected_detail is not None:
        assert detail == expected_detail, (
            f"Текст ошибки не совпадает с контрактом. "
            f"Ожидалось: '{expected_detail}'. Фактически: '{detail}'"
        )

    if detail_prefix is not None:
        assert detail.startswith(detail_prefix), (
            f"Текст ошибки должен начинаться с '{detail_prefix}', фактически: '{detail}'"
        )

    return detail


def assert_validation_error(
    response: ApiResponse,
    expected_field: str,
    message_prefix: str | None = None,
) -> list[dict[str, Any]]:
    """Проверяет, что 422 получен именно из-за указанного поля запроса.

    Возвращает список ошибок валидации, чтобы тест мог дополнительно
    проверить текст сообщения (`message_prefix` делает это централизованно).
    """
    assert response.status_code == 422, (
        f"Ожидался статус 422, получен {response.status_code}: {response.text}"
    )
    assert isinstance(response.payload, dict), (
        f"Тело ответа 422 должно быть JSON-объектом, получено: {response.payload}"
    )

    detail = response.payload.get("detail")
    assert isinstance(detail, list), (
        f"Для 422 detail должен быть списком ошибок валидации, получено: {detail!r}"
    )
    assert detail, "Список ошибок валидации не должен быть пустым"

    # Последний элемент loc — это имя проблемного поля (body.user_id, items.0.quantity).
    # Для ошибки уровня всего тела (model_validator) loc равен ["body"].
    invalid_fields = [str(error.get("loc", [])[-1]) for error in detail if error.get("loc")]
    assert expected_field in invalid_fields, (
        f"422 должен относиться к полю '{expected_field}', "
        f"фактически ошибки по полям: {invalid_fields}"
    )

    # Текст проверяется только при явном запросе: для доменных ограничений
    # сообщение стабильно и является частью контракта.
    if message_prefix is not None:
        messages = [str(error.get("msg", "")) for error in detail]
        assert any(message_prefix in message for message in messages), (
            f"Текст 422 должен содержать '{message_prefix}', фактически: {messages}"
        )

    return detail


def assert_db_state_unchanged(before: dict[str, Any], after: dict[str, Any]) -> None:
    """Проверяет, что состояние БД не изменилось после неуспешного запроса.

    Сравнивает срезы целиком: балансы, остатки, количество заказов и позиций.
    Срезы прикладываются к Allure для разбора падения.
    """
    attach_db_snapshot("Состояние БД до запроса", before)
    attach_db_snapshot("Состояние БД после запроса", after)

    assert after == before, (
        "Состояние БД изменилось при неуспешном создании заказа. "
        f"Ожидалось: {before}. Фактически: {after}"
    )
