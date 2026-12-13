"""Зависимости FastAPI: сессия БД и границы транзакции.

Фабрика сессий хранится в `app.state`, поэтому одно и то же приложение
можно поднять на разных БД (рабочая файловая или отдельная тестовая).

Транзакция принадлежит слою зависимостей: коммит выполняется только при
успешном ответе, а при любом исключении (включая доменные ошибки) —
откат всех изменений запроса.
"""

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session


def get_session(request: Request) -> Iterator[Session]:
    """Открывает сессию и транзакцию на время запроса.

    Контекстный менеджер `session.begin()` коммитит транзакцию при успехе и
    откатывает её, если из эндпоинта пришло исключение.
    """
    session_factory = request.app.state.session_factory
    session = session_factory()
    try:
        with session.begin():
            yield session
    finally:
        # Закрытие сессии освобождает соединение, даже если обработчик упал.
        session.close()
