"""Kalendarz miesiąca mieszkania: siatka, zadania zapisane i planowane wystąpienia serii (FR-9)."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from backend.core.extensions import db
from backend.models import AssignmentMode, Recurrence, Task, TaskStatus
from backend.models.types import utcnow
from backend.services.calendar_service import CalendarService, InvalidMonth, MonthRef, parse_month
from backend.services.recurrence_service import RecurrenceService

TODAY = date(2026, 12, 7)


@pytest.fixture
def home(make_user, make_flat, add_member, default_task_types):
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    return SimpleNamespace(flat=flat, admin=admin, member=member, task_type=default_task_types[0])


def _task(home, title: str, due: date, **fields) -> Task:
    task = Task(
        flat=home.flat, task_type=home.task_type, created_by=home.admin,
        title=title, due_date=due, **fields,
    )
    db.session.add(task)
    db.session.commit()
    return task


def _weekly_rotation(home, start: date = TODAY) -> Task:
    return RecurrenceService().create_series(
        home.flat.id, home.admin.id, True,
        title="Sprzątanie łazienki", description="", task_type_id=home.task_type.id,
        start_date=start, recurrence=Recurrence.WEEKLY, assignment_mode=AssignmentMode.ROTATION,
        assignee_id=None, rotation_member_ids=[home.member.id, home.admin.id], today=TODAY,
    )


def _entries(calendar_month, day: date) -> list:
    return next(d for week in calendar_month.weeks for d in week if d.day == day).entries


class TestParseMonth:
    def test_missing_value_means_current_month(self) -> None:
        assert parse_month(None, TODAY) == MonthRef(2026, 12)
        assert parse_month("", TODAY) == MonthRef(2026, 12)

    def test_valid_month(self) -> None:
        assert parse_month("2027-03", TODAY) == MonthRef(2027, 3)

    @pytest.mark.security
    @pytest.mark.parametrize("value", ["2026-13", "2026-00", "26-12", "2026-1", "2026-12-01", "grudzien", " 2026-12"])
    def test_malformed_month_is_rejected(self, value: str) -> None:
        with pytest.raises(InvalidMonth):
            parse_month(value, TODAY)

    @pytest.mark.security
    def test_month_range_is_limited_to_two_years(self) -> None:
        assert parse_month("2028-12", TODAY) == MonthRef(2028, 12)
        assert parse_month("2024-12", TODAY) == MonthRef(2024, 12)
        with pytest.raises(InvalidMonth):
            parse_month("2029-01", TODAY)
        with pytest.raises(InvalidMonth):
            parse_month("2024-11", TODAY)

    def test_label_and_neighbours(self) -> None:
        month = MonthRef(2026, 12)

        assert month.label == "grudzień 2026"
        assert month.key == "2026-12"
        assert (month.shift(1), month.shift(-12)) == (MonthRef(2027, 1), MonthRef(2025, 12))


class TestGrid:
    def test_weeks_start_on_monday_and_cover_the_month(self, home) -> None:
        december = CalendarService().month(home.flat.id, MonthRef(2026, 12), TODAY)

        assert december.weeks[0][0].day == date(2026, 11, 30)
        assert december.weeks[-1][-1].day == date(2027, 1, 3)
        assert all(len(week) == 7 for week in december.weeks)
        assert len(december.weeks) == 5
        assert not december.weeks[0][0].in_month
        assert december.weeks[0][1].in_month
        assert [d.day for week in december.weeks for d in week if d.is_today] == [TODAY]

    def test_month_starting_on_monday_has_four_weeks(self, home) -> None:
        february = CalendarService().month(home.flat.id, MonthRef(2027, 2), TODAY)

        assert len(february.weeks) == 4
        assert february.weeks[0][0].day == date(2027, 2, 1)

    def test_navigation_stops_at_range_edge(self, home) -> None:
        service = CalendarService()

        assert service.month(home.flat.id, MonthRef(2026, 12), TODAY).previous == MonthRef(2026, 11)
        assert service.month(home.flat.id, MonthRef(2028, 12), TODAY).next is None
        assert service.month(home.flat.id, MonthRef(2024, 12), TODAY).previous is None


class TestEntries:
    def test_saved_tasks_appear_on_their_day_with_status(self, home) -> None:
        _task(home, "Zaległe pranie", TODAY - timedelta(days=2), assignee_id=home.member.id)
        _task(home, "Zakupy", TODAY + timedelta(days=1), assignee_id=home.member.id)
        _task(home, "Do wzięcia", TODAY + timedelta(days=1))
        _task(
            home, "Zrobione", TODAY, assignee_id=home.admin.id,
            status=TaskStatus.DONE, done_at=utcnow(), done_by_id=home.admin.id,
        )

        december = CalendarService().month(home.flat.id, MonthRef(2026, 12), TODAY)

        assert [(e.title, e.status) for e in _entries(december, TODAY - timedelta(days=2))] == [
            ("Zaległe pranie", "overdue")
        ]
        assert {(e.title, e.status) for e in _entries(december, TODAY + timedelta(days=1))} == {
            ("Zakupy", "open"), ("Do wzięcia", "pool"),
        }
        done = _entries(december, TODAY)[0]
        assert (done.title, done.status, done.assignee) == ("Zrobione", "done", home.admin)
        assert done.task_id is not None

    def test_series_shows_saved_occurrences_and_planned_ones_after_horizon(self, home) -> None:
        template = _weekly_rotation(home)
        saved_count = db.session.query(Task).count()

        january = CalendarService().month(home.flat.id, MonthRef(2027, 1), TODAY)

        saved = _entries(january, date(2027, 1, 4))
        planned = _entries(january, date(2027, 1, 11))
        assert [(e.status, e.planned, e.assignee) for e in saved] == [("open", False, home.member)]
        assert [(e.status, e.planned, e.task_id, e.assignee) for e in planned] == [
            ("planned", True, None, home.admin)
        ]
        assert db.session.query(Task).count() == saved_count
        assert template.title in {e.title for e in planned}

    def test_template_row_is_never_an_entry(self, home) -> None:
        template = _weekly_rotation(home)

        december = CalendarService().month(home.flat.id, MonthRef(2026, 12), TODAY)

        task_ids = {e.task_id for week in december.weeks for d in week for e in d.entries}
        assert template.id not in task_ids
        assert len(_entries(december, TODAY)) == 1

    @pytest.mark.security
    def test_tasks_of_another_flat_are_not_shown(self, home, make_user, make_flat) -> None:
        stranger = make_user()
        other = SimpleNamespace(
            flat=make_flat(admin=stranger), admin=stranger, member=stranger, task_type=home.task_type
        )
        _task(other, "Cudze zadanie", TODAY)
        _weekly_rotation(other)

        december = CalendarService().month(home.flat.id, MonthRef(2026, 12), TODAY)
        january = CalendarService().month(home.flat.id, MonthRef(2027, 1), TODAY)

        assert not [e for m in (december, january) for week in m.weeks for d in week for e in d.entries]
