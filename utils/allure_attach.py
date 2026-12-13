"""Вложения Allure: запрос, ответ и срез состояния БД.

Для API-тестов скриншоты неприменимы, поэтому диагностика строится на
JSON-вложениях: они позволяют разобрать падение без повторного запуска.
"""

import json
from typing import Any

import allure


def _to_json(payload: Any) -> str:
    """Сериализует данные в читаемый JSON (кириллица не экранируется)."""
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


def attach_json(name: str, payload: Any) -> None:
    """Прикладывает произвольные данные к текущему шагу/тесту."""
    allure.attach(
        _to_json(payload),
        name=name,
        attachment_type=allure.attachment_type.JSON,
    )


def attach_request(method: str, path: str, payload: Any) -> None:
    """Прикладывает описание HTTP-запроса без секретов."""
    attach_json(
        "HTTP-запрос",
        {"method": method, "path": path, "body": payload},
    )


def attach_response(status_code: int, payload: Any, text: str) -> None:
    """Прикладывает статус и тело HTTP-ответа."""
    attach_json(
        "HTTP-ответ",
        {"status_code": status_code, "body": payload, "raw": text},
    )


def attach_db_snapshot(title: str, snapshot: dict[str, Any]) -> None:
    """Прикладывает срез состояния БД (балансы, остатки, счётчики)."""
    attach_json(title, snapshot)
