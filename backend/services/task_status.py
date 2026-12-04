"""Stan zadania do wyświetlenia na liście i w kalendarzu.

Jedno miejsce, w którym zapada decyzja, czy zadanie jest zaległe, w puli czy na dziś,
żeby lista, kalendarz i liczniki mówiły to samo.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from backend.models import Task

DisplayStatus = Literal["done", "pool", "overdue", "today", "upcoming"]


def display_status(task: Task, today: date) -> DisplayStatus:
    if task.is_done:
        return "done"
    if task.assignee_id is None:
        return "pool"
    if task.due_date < today:
        return "overdue"
    if task.due_date == today:
        return "today"
    return "upcoming"
