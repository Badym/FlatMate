"""Stan zadania na liście i w kalendarzu: wykonane, w puli, zaległe, dziś, zaplanowane."""

from __future__ import annotations

from datetime import date

import pytest

from backend.models import Task, TaskStatus
from backend.services.task_status import display_status, group_by_display_status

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


def test_groups_put_urgent_tasks_first_and_skip_empty_groups() -> None:
    def task(**fields) -> Task:
        fields.setdefault("status", TaskStatus.OPEN)
        return Task(title="Zadanie", **fields)

    done = task(status=TaskStatus.DONE, assignee_id=1, due_date=date(2026, 12, 1))
    late = task(assignee_id=1, due_date=date(2026, 12, 2))
    pool = task(assignee_id=None, due_date=date(2026, 12, 3))
    soon = task(assignee_id=1, due_date=date(2026, 12, 8))
    later = task(assignee_id=1, due_date=date(2026, 12, 9))

    groups = group_by_display_status([done, late, pool, soon, later], TODAY)

    assert groups == [("overdue", [late]), ("pool", [pool]), ("upcoming", [soon, later]), ("done", [done])]
