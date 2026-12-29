"""Stan zadania do wyświetlenia na liście i w kalendarzu.

Jedno miejsce, w którym zapada decyzja, czy zadanie jest zaległe, w puli czy na dziś,
żeby lista, kalendarz i liczniki mówiły to samo.
"""

from __future__ import annotations

from collections.abc import Iterable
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


# Kolejność grup na liście zadań: najpierw to, co pilne, wykonane na końcu.
GROUP_ORDER: tuple[DisplayStatus, ...] = ("overdue", "today", "pool", "upcoming", "done")


def group_by_display_status(tasks: Iterable[Task], today: date) -> list[tuple[DisplayStatus, list[Task]]]:
    """Zadania w grupach według stanu (kolejność ``GROUP_ORDER``), bez pustych grup.

    W grupie zostaje kolejność wejściowa (z repozytorium: termin, potem id).
    """
    groups: dict[DisplayStatus, list[Task]] = {status: [] for status in GROUP_ORDER}
    for task in tasks:
        groups[display_status(task, today)].append(task)
    return [(status, items) for status, items in groups.items() if items]
