"""Obliczenia serii zadań cyklicznych: czyste funkcje, bez bazy danych (FR-7, sekcja 3.1 planu).

Wystąpienie numer *k* ma termin i osobę wyliczone wyłącznie z szablonu serii:
- termin: ``daily`` – start + k dni, ``weekly`` – start + 7k dni, ``monthly`` – ten sam
  dzień miesiąca co start, przycięty do końca krótszego miesiąca (31 stycznia →
  28/29 lutego → 31 marca), liczony zawsze od startu, a nie od poprzedniego terminu;
- osoba: ``fixed`` – osoba z szablonu, ``rotation`` – ``rotation[k mod n]``, ``pool`` – brak.
Zaległe wystąpienie niczego nie wstrzymuje: kolejne mają termin i osobę z tego wzoru.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING, NamedTuple

from backend.models import AssignmentMode, Recurrence

if TYPE_CHECKING:
    from backend.models import Task


class Occurrence(NamedTuple):
    index: int
    due_date: date
    assignee_id: int | None


def occurrence_date(start: date, recurrence: Recurrence, index: int) -> date:
    if index < 0:
        raise ValueError("Numer wystąpienia nie może być ujemny.")
    if recurrence is Recurrence.DAILY:
        return start + timedelta(days=index)
    if recurrence is Recurrence.WEEKLY:
        return start + timedelta(weeks=index)
    if recurrence is Recurrence.MONTHLY:
        months = start.month - 1 + index
        year, month = start.year + months // 12, months % 12 + 1
        return date(year, month, min(start.day, monthrange(year, month)[1]))
    raise ValueError("Zadanie jednorazowe nie ma kolejnych wystąpień.")


def _first_index_on_or_after(start: date, recurrence: Recurrence, day: date) -> int:
    if day <= start:
        return 0
    if recurrence is Recurrence.DAILY:
        return (day - start).days
    if recurrence is Recurrence.WEEKLY:
        return -(-(day - start).days // 7)
    # Miesięcznie: najpierw przybliżenie z różnicy miesięcy, potem krok do przodu.
    index = max(0, (day.year - start.year) * 12 + day.month - start.month - 1)
    while occurrence_date(start, recurrence, index) < day:
        index += 1
    return index


@dataclass(frozen=True)
class Schedule:
    start: date
    recurrence: Recurrence
    mode: AssignmentMode
    fixed_assignee_id: int | None
    rotation: tuple[int, ...]

    @classmethod
    def from_template(cls, template: Task) -> Schedule:
        return cls(
            start=template.due_date,
            recurrence=template.recurrence,
            mode=template.assignment_mode,
            fixed_assignee_id=template.assignee_id,
            rotation=tuple(member.user_id for member in template.rotation_members),
        )

    def assignee(self, index: int) -> int | None:
        if self.mode is AssignmentMode.FIXED:
            return self.fixed_assignee_id
        if self.mode is AssignmentMode.ROTATION and self.rotation:
            return self.rotation[index % len(self.rotation)]
        return None

    def occurrence(self, index: int) -> Occurrence:
        return Occurrence(index, occurrence_date(self.start, self.recurrence, index), self.assignee(index))

    def between(self, first_day: date, last_day: date) -> list[Occurrence]:
        """Wystąpienia z terminem w przedziale ``[first_day, last_day]``."""
        occurrences = []
        index = _first_index_on_or_after(self.start, self.recurrence, first_day)
        while (current := self.occurrence(index)).due_date <= last_day:
            occurrences.append(current)
            index += 1
        return occurrences
