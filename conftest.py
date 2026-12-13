"""Корневой conftest: sys.path проекта и артефакты упавших тестов.

Pytest при запуске из другой рабочей директории может не добавить корень
проекта в `sys.path`. Здесь это делается явно и ровно один раз.

Дополнительно при падении теста его файл SQLite копируется в `var/failed_db/`:
после прогона тестовая БД удаляется, и без копии разбор дефекта был бы
невозможен. Копия делается на фазе `call`, пока файл ещё существует.
"""

import shutil
import sys
import uuid
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent

# Добавляем корень проекта в начало пути импорта, если его там ещё нет.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Импорт после правки sys.path: settings зависит от корня проекта.
from config.settings import ensure_failed_db_dir  # noqa: E402


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """Сохраняет копию тестовой БД, если сам тест упал.

    Хук оборачивает формирование отчёта: результат нужно вернуть без изменений,
    иначе pytest потеряет статус теста.
    """
    report = yield

    # Интересует только падение самого теста, а не ошибки setup/teardown.
    if report.when == "call" and report.failed:
        db_path = item.funcargs.get("test_db_path")
        if isinstance(db_path, Path) and db_path.exists():
            target = ensure_failed_db_dir() / f"{item.name}_{uuid.uuid4().hex}.db"
            try:
                shutil.copy2(db_path, target)
            except OSError as error:
                # Ошибка копирования не должна ломать отчётность: фиксируем
                # причину прямо в секции отчёта теста.
                report.sections.append(
                    ("failed_db", f"Не удалось сохранить копию БД: {error}")
                )

    return report
