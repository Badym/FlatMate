"""Czyste obliczenia serii: terminy kolejnych wystąpień i osoba w rotacji (FR-7)."""

from __future__ import annotations

from datetime import date

import pytest

from backend.models import AssignmentMode, Recurrence
from backend.services.recurrence import Schedule, occurrence_date


def _schedule(start: date, recurrence: Recurrence, mode=AssignmentMode.POOL, assignee=None, rotation=()):
    return Schedule(
        start=start,
        recurrence=recurrence,
        mode=mode,
        fixed_assignee_id=assignee,
        rotation=tuple(rotation),
    )


class TestOccurrenceDate:
    def test_daily_crosses_year_end(self) -> None:
        start = date(2026, 12, 30)

        dates = [occurrence_date(start, Recurrence.DAILY, k) for k in range(4)]

        assert dates == [date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2)]

    def test_weekly_adds_seven_days(self) -> None:
        assert occurrence_date(date(2026, 12, 1), Recurrence.WEEKLY, 2) == date(2026, 12, 15)

    def test_monthly_keeps_day_and_crosses_year(self) -> None:
        assert occurrence_date(date(2026, 12, 15), Recurrence.MONTHLY, 1) == date(2027, 1, 15)

    @pytest.mark.parametrize(
        ("start", "expected"),
        [
            (date(2027, 1, 31), [date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31), date(2027, 4, 30)]),
            (date(2028, 1, 31), [date(2028, 1, 31), date(2028, 2, 29), date(2028, 3, 31), date(2028, 4, 30)]),
        ],
        ids=["zwykly-rok", "przestepny-rok"],
    )
    def test_monthly_clips_to_month_end_and_counts_from_start(self, start: date, expected: list[date]) -> None:
        dates = [occurrence_date(start, Recurrence.MONTHLY, k) for k in range(4)]

        assert dates == expected

    def test_negative_index_is_rejected(self) -> None:
        with pytest.raises(ValueError):
            occurrence_date(date(2026, 12, 1), Recurrence.WEEKLY, -1)

    def test_one_off_task_has_no_occurrences(self) -> None:
        with pytest.raises(ValueError):
            occurrence_date(date(2026, 12, 1), Recurrence.NONE, 0)


class TestAssignee:
    def test_rotation_goes_round_in_order(self) -> None:
        schedule = _schedule(date(2026, 12, 1), Recurrence.WEEKLY, AssignmentMode.ROTATION, rotation=(10, 20, 30))

        assert [schedule.assignee(k) for k in range(5)] == [10, 20, 30, 10, 20]

    def test_fixed_person_gets_every_occurrence(self) -> None:
        schedule = _schedule(date(2026, 12, 1), Recurrence.DAILY, AssignmentMode.FIXED, assignee=7)

        assert {schedule.assignee(k) for k in range(5)} == {7}

    def test_pool_and_empty_rotation_have_no_person(self) -> None:
        pool = _schedule(date(2026, 12, 1), Recurrence.DAILY, AssignmentMode.POOL, assignee=7)
        empty_rotation = _schedule(date(2026, 12, 1), Recurrence.DAILY, AssignmentMode.ROTATION)

        assert pool.assignee(3) is None
        assert empty_rotation.assignee(3) is None


class TestBetween:
    def test_returns_occurrences_inside_range_with_their_numbers(self) -> None:
        schedule = _schedule(date(2026, 12, 1), Recurrence.WEEKLY, AssignmentMode.ROTATION, rotation=(1, 2))

        occurrences = schedule.between(date(2026, 12, 10), date(2026, 12, 29))

        assert [(o.index, o.due_date, o.assignee_id) for o in occurrences] == [
            (2, date(2026, 12, 15), 1),
            (3, date(2026, 12, 22), 2),
            (4, date(2026, 12, 29), 1),
        ]

    def test_range_before_start_begins_at_first_occurrence(self) -> None:
        schedule = _schedule(date(2026, 12, 10), Recurrence.DAILY)

        occurrences = schedule.between(date(2026, 12, 1), date(2026, 12, 11))

        assert [(o.index, o.due_date) for o in occurrences] == [(0, date(2026, 12, 10)), (1, date(2026, 12, 11))]

    def test_range_ending_before_start_is_empty(self) -> None:
        schedule = _schedule(date(2026, 12, 10), Recurrence.DAILY)

        assert schedule.between(date(2026, 12, 1), date(2026, 12, 9)) == []

    def test_monthly_range_uses_clipped_dates(self) -> None:
        schedule = _schedule(date(2027, 1, 31), Recurrence.MONTHLY)

        occurrences = schedule.between(date(2027, 2, 1), date(2027, 3, 31))

        assert [(o.index, o.due_date) for o in occurrences] == [(1, date(2027, 2, 28)), (2, date(2027, 3, 31))]
