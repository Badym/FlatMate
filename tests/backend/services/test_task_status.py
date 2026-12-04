"""Stan zadania na liście i w kalendarzu: wykonane, w puli, zaległe, dziś, zaplanowane."""

from __future__ import annotations

from datetime import date

import pytest

from backend.models import Task, TaskStatus
from backend.services.task_status import display_status

TODAY = date(2026, 12, 7)


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"status": TaskStatus.DONE, "assignee_id": 1, "due_date": date(2026, 12, 1)}, "done"),
        ({"assignee_id": None, "due_date": date(2026, 12, 1)}, "pool"),
        ({"assignee_id": 1, "due_date": date(2026, 12, 6)}, "overdue"),
        ({"assignee_id": 1, "due_date": TODAY}, "today"),
        ({"assignee_id": 1, "due_date": date(2026, 12, 8)}, "upcoming"),
    ],
    ids=["wykonane", "pula", "zalegle", "dzis", "zaplanowane"],
)
def test_display_status(fields: dict, expected: str) -> None:
    fields.setdefault("status", TaskStatus.OPEN)

    assert display_status(Task(title="Zadanie", **fields), TODAY) == expected
