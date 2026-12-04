"""Kalendarz miesiąca mieszkania (FR-9).

Siatka tygodni od poniedziałku z modułu ``calendar``. W dniu są zadania zapisane
(jednorazowe i wystąpienia serii) oraz, dalej niż horyzont zapisu wystąpień,
terminy serii wyliczone z ``recurrence.Schedule`` i oznaczone jako planowane.
Planowane wystąpienia nie trafiają do bazy.
"""

from __future__ import annotations

import calendar
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING, Literal

from backend.repositories import MembershipRepository, TaskRepository
from backend.services.recurrence import Schedule
from backend.services.recurrence_service import HORIZON_DAYS, RecurrenceService

if TYPE_CHECKING:
    from backend.models import Task, User

MONTH_PATTERN = re.compile(r"(\d{4})-(\d{2})")
# Zakres nawigacji: wyliczanie terminów serii ma ograniczony koszt.
MAX_MONTHS_FROM_TODAY = 24
MONTH_NAMES = (
    "styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec",
    "lipiec", "sierpień", "wrzesień", "październik", "listopad", "grudzień",
)
WEEKDAY_NAMES = ("Pn", "Wt", "Śr", "Cz", "Pt", "So", "Nd")

EntryStatus = Literal["open", "overdue", "done", "pool", "planned"]


class InvalidMonth(ValueError):
    """Parametr ``month`` w złym formacie albo poza dozwolonym zakresem."""


@dataclass(frozen=True, order=True)
class MonthRef:
    year: int
    month: int

    @property
    def key(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"

    @property
    def label(self) -> str:
        return f"{MONTH_NAMES[self.month - 1]} {self.year}"

    @property
    def number(self) -> int:
        return self.year * 12 + self.month - 1

    def shift(self, months: int) -> MonthRef:
        number = self.number + months
        return MonthRef(number // 12, number % 12 + 1)


def parse_month(value: str | None, today: date) -> MonthRef:
    """``RRRR-MM`` z adresu; brak wartości oznacza bieżący miesiąc."""
    current = MonthRef(today.year, today.month)
    if not value:
        return current
    match = MONTH_PATTERN.fullmatch(value)
    if match is None:
        raise InvalidMonth
    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        raise InvalidMonth
    requested = MonthRef(year, month)
    if abs(requested.number - current.number) > MAX_MONTHS_FROM_TODAY:
        raise InvalidMonth
    return requested


@dataclass(frozen=True)
class CalendarEntry:
    title: str
    icon: str
    status: EntryStatus
    assignee: User | None
    task_id: int | None

    @property
    def planned(self) -> bool:
        return self.status == "planned"


@dataclass(frozen=True)
class CalendarDay:
    day: date
    in_month: bool
    is_today: bool
    entries: list[CalendarEntry]


@dataclass(frozen=True)
class CalendarMonth:
    month: MonthRef
    weeks: list[list[CalendarDay]]
    previous: MonthRef | None
    next: MonthRef | None
    weekday_names: tuple[str, ...] = WEEKDAY_NAMES


class CalendarService:
    def __init__(
        self,
        tasks: TaskRepository | None = None,
        memberships: MembershipRepository | None = None,
    ) -> None:
        self._tasks = tasks or TaskRepository()
        self._memberships = memberships or MembershipRepository()

    def month(self, flat_id: int, month: MonthRef, today: date) -> CalendarMonth:
        RecurrenceService(tasks=self._tasks, memberships=self._memberships).ensure_occurrences(flat_id, today)
        dates = calendar.Calendar(firstweekday=calendar.MONDAY).monthdatescalendar(month.year, month.month)
        first_day, last_day = dates[0][0], dates[-1][-1]

        entries: dict[date, list[CalendarEntry]] = defaultdict(list)
        for task in self._tasks.list_between(flat_id, first_day, last_day):
            entries[task.due_date].append(self._saved_entry(task, today))
        planned_from = max(first_day, today + timedelta(days=HORIZON_DAYS + 1))
        if planned_from <= last_day:
            for day, entry in self._planned_entries(flat_id, planned_from, last_day):
                entries[day].append(entry)

        current = MonthRef(today.year, today.month)
        weeks = [
            [
                CalendarDay(
                    day=day,
                    in_month=day.month == month.month,
                    is_today=day == today,
                    entries=entries.get(day, []),
                )
                for day in week
            ]
            for week in dates
        ]
        return CalendarMonth(
            month=month,
            weeks=weeks,
            previous=self._within_range(month.shift(-1), current),
            next=self._within_range(month.shift(1), current),
        )

    def _planned_entries(
        self, flat_id: int, first_day: date, last_day: date
    ) -> Iterator[tuple[date, CalendarEntry]]:
        members = {membership.user_id: membership.user for membership in self._memberships.list_active(flat_id)}
        for template in self._tasks.list_templates(flat_id):
            existing = self._tasks.existing_occurrence_indices(flat_id, template.id)
            for occurrence in Schedule.from_template(template).between(first_day, last_day):
                if occurrence.index in existing:
                    continue
                yield occurrence.due_date, CalendarEntry(
                    title=template.title,
                    icon=template.task_type.icon,
                    status="planned",
                    assignee=members.get(occurrence.assignee_id),
                    task_id=None,
                )

    @staticmethod
    def _saved_entry(task: Task, today: date) -> CalendarEntry:
        if task.is_done:
            status: EntryStatus = "done"
        elif task.assignee_id is None:
            status = "pool"
        elif task.due_date < today:
            status = "overdue"
        else:
            status = "open"
        return CalendarEntry(
            title=task.title,
            icon=task.task_type.icon,
            status=status,
            assignee=task.assignee,
            task_id=task.id,
        )

    @staticmethod
    def _within_range(month: MonthRef, current: MonthRef) -> MonthRef | None:
        return month if abs(month.number - current.number) <= MAX_MONTHS_FROM_TODAY else None
