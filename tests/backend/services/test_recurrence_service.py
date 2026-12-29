"""Serie zadań cyklicznych: tworzenie, wystąpienia, edycja, usuwanie i odejście osoby (FR-7, sekcje 3.1–3.2 planu)."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, insert

from backend.core.extensions import db
from backend.models import (
    AssignmentMode,
    MembershipStatus,
    Recurrence,
    RotationMember,
    Task,
    TaskStatus,
    TaskType,
)
from backend.models.types import utcnow
from backend.repositories import TaskRepository
from backend.services.membership_service import MembershipService
from backend.services.recurrence_service import RecurrenceService
from backend.services.task_service import (
    InvalidTaskData,
    TaskNotFound,
    TaskPermissionDenied,
    TaskService,
)

TODAY = date(2026, 12, 7)
WEEK = timedelta(days=7)


@pytest.fixture
def home(make_user, make_flat, add_member, default_task_types):
    admin, member, other = make_user(), make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    add_member(flat, other)
    return SimpleNamespace(
        flat=flat, admin=admin, member=member, other=other, task_type=default_task_types[0]
    )


def _series(
    home,
    *,
    by=None,
    is_admin=True,
    recurrence=Recurrence.WEEKLY,
    mode=AssignmentMode.ROTATION,
    assignee=None,
    rotation=None,
    start=TODAY,
    title="Sprzątanie łazienki",
    task_type_id=None,
    today=TODAY,
    flat=None,
) -> Task:
    if rotation is None:
        rotation = [home.member.id, home.other.id] if mode is AssignmentMode.ROTATION else []
    return RecurrenceService().create_series(
        (flat or home.flat).id,
        (by or home.admin).id,
        is_admin,
        title=title,
        description="",
        task_type_id=task_type_id or home.task_type.id,
        start_date=start,
        recurrence=recurrence,
        assignment_mode=mode,
        assignee_id=assignee,
        rotation_member_ids=rotation,
        today=today,
    )


def _update(home, template, *, by=None, is_admin=True, today=TODAY, **changes) -> Task:
    values = {
        "title": template.title,
        "description": template.description,
        "task_type_id": template.task_type_id,
        "start_date": template.due_date,
        "recurrence": template.recurrence,
        "assignment_mode": template.assignment_mode,
        "assignee_id": template.assignee_id,
        "rotation_member_ids": [m.user_id for m in template.rotation_members],
    }
    values.update(changes)
    return RecurrenceService().update_series(
        home.flat.id, template.id, (by or home.admin).id, is_admin, today=today, **values
    )


def _occurrences(template_id: int) -> list[Task]:
    db.session.expire_all()
    return (
        db.session.query(Task)
        .filter(Task.parent_task_id == template_id)
        .order_by(Task.occurrence_index)
        .all()
    )


def _mark_done(task: Task, user) -> None:
    task.status = TaskStatus.DONE
    task.done_at = utcnow()
    task.done_by_id = user.id
    db.session.commit()


def _task_count() -> int:
    return db.session.query(Task).count()


class TestCreateSeries:
    def test_admin_creates_weekly_rotation_with_four_weeks_ahead(self, home) -> None:
        template = _series(home)

        assert template.is_template
        assert template.assignment_mode is AssignmentMode.ROTATION
        assert [m.user_id for m in template.rotation_members] == [home.member.id, home.other.id]
        occurrences = _occurrences(template.id)
        assert [(o.due_date, o.assignee_id) for o in occurrences] == [
            (TODAY, home.member.id),
            (TODAY + WEEK, home.other.id),
            (TODAY + 2 * WEEK, home.member.id),
            (TODAY + 3 * WEEK, home.other.id),
            (TODAY + 4 * WEEK, home.member.id),
        ]
        assert all(o.title == "Sprzątanie łazienki" for o in occurrences)
        assert all(o.status is TaskStatus.OPEN and o.recurrence is Recurrence.NONE for o in occurrences)

    def test_member_creates_series_for_self_or_for_pool(self, home) -> None:
        own = _series(
            home, by=home.member, is_admin=False,
            recurrence=Recurrence.DAILY, mode=AssignmentMode.FIXED, assignee=home.member.id,
        )
        pool = _series(home, by=home.member, is_admin=False, recurrence=Recurrence.MONTHLY, mode=AssignmentMode.POOL)

        assert {o.assignee_id for o in _occurrences(own.id)} == {home.member.id}
        assert len(_occurrences(own.id)) == 29
        assert {o.assignee_id for o in _occurrences(pool.id)} == {None}

    def test_series_cannot_start_in_the_past(self, home) -> None:
        with pytest.raises(InvalidTaskData) as error:
            _series(home, start=TODAY - timedelta(days=1))

        assert error.value.field == "due_date"
        assert _task_count() == 0

    def test_rotation_needs_at_least_one_person(self, home) -> None:
        with pytest.raises(InvalidTaskData) as error:
            _series(home, rotation=[])

        assert error.value.field == "rotation_member_ids"

    def test_one_off_recurrence_is_not_a_series(self, home) -> None:
        with pytest.raises(InvalidTaskData) as error:
            _series(home, recurrence=Recurrence.NONE)

        assert error.value.field == "recurrence"

    @pytest.mark.security
    def test_member_cannot_create_rotation_with_others(self, home) -> None:
        with pytest.raises(InvalidTaskData) as error:
            _series(home, by=home.member, is_admin=False)

        assert error.value.field == "rotation_member_ids"
        assert _task_count() == 0

    @pytest.mark.security
    def test_member_cannot_create_series_for_someone_else(self, home) -> None:
        with pytest.raises(InvalidTaskData) as error:
            _series(home, by=home.member, is_admin=False, mode=AssignmentMode.FIXED, assignee=home.other.id)

        assert error.value.field == "assignee_id"

    @pytest.mark.security
    @pytest.mark.parametrize("who", ["outsider", "pending"])
    def test_rotation_accepts_only_active_members(self, home, make_user, add_member, who: str) -> None:
        person = make_user()
        if who == "pending":
            add_member(home.flat, person, status=MembershipStatus.PENDING)

        with pytest.raises(InvalidTaskData) as error:
            _series(home, rotation=[home.member.id, person.id])

        assert error.value.field == "rotation_member_ids"
        assert _task_count() == 0

    @pytest.mark.security
    def test_task_type_of_another_flat_is_rejected(self, home, make_flat) -> None:
        foreign_type = TaskType(flat=make_flat(), name="Ogród")
        db.session.add(foreign_type)
        db.session.commit()

        with pytest.raises(InvalidTaskData) as error:
            _series(home, task_type_id=foreign_type.id)

        assert error.value.field == "task_type_id"


class TestEnsureOccurrences:
    def test_second_call_creates_nothing(self, home) -> None:
        _series(home)
        count = _task_count()

        assert RecurrenceService().ensure_occurrences(home.flat.id, TODAY) == 0
        assert _task_count() == count

    def test_adds_occurrences_as_time_passes(self, home) -> None:
        template = _series(home)

        created = RecurrenceService().ensure_occurrences(home.flat.id, TODAY + 2 * WEEK)

        assert created == 2
        assert _occurrences(template.id)[-1].due_date == TODAY + 6 * WEEK

    def test_overdue_occurrence_does_not_stop_rotation(self, home) -> None:
        template = _series(home)

        RecurrenceService().ensure_occurrences(home.flat.id, TODAY + WEEK + timedelta(days=3))

        occurrences = _occurrences(template.id)
        assert occurrences[0].status is TaskStatus.OPEN
        assert occurrences[0].assignee_id == home.member.id
        assert occurrences[5].assignee_id == home.other.id

    def test_parallel_request_does_not_duplicate_occurrences(self, home, monkeypatch) -> None:
        template = _series(home)
        monkeypatch.setattr(
            TaskRepository, "existing_occurrence_indices", lambda self, flat_id, template_id: set()
        )

        assert RecurrenceService().ensure_occurrences(home.flat.id, TODAY) == 0
        assert len(_occurrences(template.id)) == 5

    @pytest.mark.security
    def test_touches_only_the_given_flat(self, home, make_user, make_flat) -> None:
        other_admin = make_user()
        other_flat = make_flat(admin=other_admin)
        foreign = _series(
            home, by=other_admin, flat=other_flat, mode=AssignmentMode.POOL, recurrence=Recurrence.DAILY
        )
        foreign_count = len(_occurrences(foreign.id))

        RecurrenceService().ensure_occurrences(home.flat.id, TODAY + 2 * WEEK)

        assert len(_occurrences(foreign.id)) == foreign_count


class TestUpdateSeries:
    def test_new_title_reaches_only_future_open_occurrences(self, home) -> None:
        template = _series(home)
        _mark_done(_occurrences(template.id)[0], home.member)
        later = TODAY + WEEK + timedelta(days=1)

        _update(home, template, title="Łazienka i lustro", today=later)

        occurrences = _occurrences(template.id)
        assert [(o.occurrence_index, o.title) for o in occurrences] == [
            (0, "Sprzątanie łazienki"),
            (1, "Sprzątanie łazienki"),
            (2, "Łazienka i lustro"),
            (3, "Łazienka i lustro"),
            (4, "Łazienka i lustro"),
            (5, "Łazienka i lustro"),
        ]
        assert occurrences[0].status is TaskStatus.DONE
        assert occurrences[1].status is TaskStatus.OPEN

    def test_new_rotation_applies_to_future_occurrences(self, home) -> None:
        template = _series(home)

        _update(home, template, rotation_member_ids=[home.other.id, home.admin.id])

        assert [o.assignee_id for o in _occurrences(template.id)][:3] == [
            home.other.id, home.admin.id, home.other.id,
        ]

    def test_taken_and_assigned_occurrences_keep_their_people(self, home) -> None:
        template = _series(home, mode=AssignmentMode.POOL)
        ids = [o.id for o in _occurrences(template.id)]
        TaskService().claim(home.flat.id, ids[1], home.member.id)
        TaskService().assign(home.flat.id, ids[2], is_admin=True, assignee_id=home.other.id)

        _update(home, template, title="Pranie ręczników")

        occurrences = _occurrences(template.id)
        assert [o.id for o in occurrences] == ids
        assert [o.assignee_id for o in occurrences] == [None, home.member.id, home.other.id, None, None]
        assert {o.title for o in occurrences} == {"Pranie ręczników"}

    def test_new_rotation_skips_occurrence_assigned_by_hand(self, home) -> None:
        template = _series(home)
        swapped = _occurrences(template.id)[1]
        TaskService().assign(home.flat.id, swapped.id, is_admin=True, assignee_id=home.admin.id)

        _update(home, template, rotation_member_ids=[home.other.id, home.member.id])

        assert [o.assignee_id for o in _occurrences(template.id)] == [
            home.other.id, home.admin.id, home.other.id, home.member.id, home.other.id,
        ]

    def test_taken_occurrence_keeps_person_after_series_goes_back_to_pool(self, home) -> None:
        template = _series(home, mode=AssignmentMode.POOL)
        taken_id = _occurrences(template.id)[2].id
        TaskService().claim(home.flat.id, taken_id, home.member.id)
        _update(home, template, assignment_mode=AssignmentMode.FIXED, assignee_id=home.member.id)

        _update(home, template, assignment_mode=AssignmentMode.POOL, assignee_id=None)

        assert [(o.assignee_id, o.assigned_manually) for o in _occurrences(template.id)] == [
            (None, False), (None, False), (home.member.id, True), (None, False), (None, False),
        ]

    def test_second_save_sees_rotation_saved_by_first(self, home) -> None:
        """Podwójne kliknięcie „Zapisz”: drugie żądanie ma w sesji kolejkę sprzed pierwszego zapisu."""
        template = _series(home)
        stale_ids = {member.id for member in template.rotation_members}
        with db.engine.begin() as first_request:
            first_request.execute(delete(RotationMember).where(RotationMember.task_id == template.id))
            first_request.execute(
                insert(RotationMember),
                [
                    {"task_id": template.id, "user_id": home.member.id, "position": 0},
                    {"task_id": template.id, "user_id": home.other.id, "position": 1},
                ],
            )

        _update(home, template, title="Łazienka")

        db.session.expire_all()
        assert template.title == "Łazienka"
        assert [m.user_id for m in template.rotation_members] == [home.member.id, home.other.id]
        assert stale_ids.isdisjoint(member.id for member in template.rotation_members)

    def test_member_keeps_rotation_set_by_admin_when_editing_own_series(self, home) -> None:
        template = _series(home, by=home.member, is_admin=False, mode=AssignmentMode.POOL)
        _update(
            home, template,
            assignment_mode=AssignmentMode.ROTATION, rotation_member_ids=[home.other.id, home.member.id],
        )

        _update(home, template, by=home.member, is_admin=False, title="Łazienka")

        assert template.title == "Łazienka"
        assert [m.user_id for m in template.rotation_members] == [home.other.id, home.member.id]
        assert [o.assignee_id for o in _occurrences(template.id)][:2] == [home.other.id, home.member.id]

    @pytest.mark.security
    def test_member_cannot_change_rotation_set_by_admin(self, home) -> None:
        template = _series(home, by=home.member, is_admin=False, mode=AssignmentMode.POOL)
        _update(
            home, template,
            assignment_mode=AssignmentMode.ROTATION, rotation_member_ids=[home.other.id, home.member.id],
        )

        for rotation in (
            [home.member.id, home.other.id],
            [home.other.id, home.member.id, home.admin.id],
        ):
            with pytest.raises(InvalidTaskData) as error:
                _update(home, template, by=home.member, is_admin=False, rotation_member_ids=rotation)
            assert error.value.field == "rotation_member_ids"

        assert [m.user_id for m in template.rotation_members] == [home.other.id, home.member.id]

    @pytest.mark.security
    def test_member_keeps_but_cannot_change_person_set_by_admin(self, home) -> None:
        template = _series(home, by=home.member, is_admin=False, mode=AssignmentMode.POOL)
        _update(home, template, assignment_mode=AssignmentMode.FIXED, assignee_id=home.other.id)

        _update(home, template, by=home.member, is_admin=False, title="Śmieci")
        with pytest.raises(InvalidTaskData) as error:
            _update(home, template, by=home.member, is_admin=False, assignee_id=home.admin.id)

        assert error.value.field == "assignee_id"
        assert (template.title, template.assignee_id) == ("Śmieci", home.other.id)

    def test_changing_schedule_starts_series_again(self, home) -> None:
        template = _series(home)
        _mark_done(_occurrences(template.id)[0], home.member)
        later = TODAY + WEEK + timedelta(days=1)

        _update(
            home, template, today=later,
            start_date=later, recurrence=Recurrence.DAILY,
            assignment_mode=AssignmentMode.POOL, rotation_member_ids=[],
        )

        kept = db.session.query(Task).filter(
            Task.parent_task_id.is_(None), Task.occurrence_index.is_not(None)
        ).order_by(Task.due_date).all()
        assert [(t.due_date, t.status) for t in kept] == [
            (TODAY, TaskStatus.DONE),
            (TODAY + WEEK, TaskStatus.OPEN),
        ]
        occurrences = _occurrences(template.id)
        assert occurrences[0].due_date == later
        assert len(occurrences) == 29
        assert {o.assignee_id for o in occurrences} == {None}
        assert (template.due_date, template.recurrence) == (later, Recurrence.DAILY)

    def test_new_schedule_cannot_start_in_the_past(self, home) -> None:
        template = _series(home)

        with pytest.raises(InvalidTaskData) as error:
            _update(home, template, start_date=TODAY - timedelta(days=1))

        assert error.value.field == "due_date"

    def test_single_occurrence_is_not_a_series(self, home) -> None:
        template = _series(home)
        occurrence = _occurrences(template.id)[0]

        with pytest.raises(TaskNotFound):
            RecurrenceService().get_series_for_management(home.flat.id, occurrence.id, home.admin.id, True)

    @pytest.mark.security
    def test_member_cannot_edit_someone_elses_series(self, home) -> None:
        template = _series(home)

        with pytest.raises(TaskPermissionDenied):
            _update(home, template, by=home.member, is_admin=False, title="Przejęte")

        assert template.title == "Sprzątanie łazienki"


class TestDeleteSeries:
    def test_removes_open_occurrences_and_keeps_done_ones_as_history(self, home) -> None:
        template = _series(home)
        template_id = template.id
        done = _occurrences(template_id)[0]
        _mark_done(done, home.member)
        done_id = done.id

        RecurrenceService().delete_series(home.flat.id, template_id, home.admin.id, True)

        db.session.expire_all()
        assert db.session.get(Task, template_id) is None
        remaining = db.session.query(Task).all()
        assert [t.id for t in remaining] == [done_id]
        assert remaining[0].parent_task_id is None

    @pytest.mark.security
    def test_member_cannot_delete_someone_elses_series(self, home) -> None:
        template = _series(home)

        with pytest.raises(TaskPermissionDenied):
            RecurrenceService().delete_series(home.flat.id, template.id, home.member.id, False)

        assert db.session.get(Task, template.id) is not None


class TestMemberLeaves:
    def test_leaving_person_drops_out_of_rotation(self, home) -> None:
        template = _series(home)

        MembershipService().release_member_tasks(home.flat.id, home.member.id, today=TODAY + timedelta(days=1))
        db.session.commit()

        assert [m.user_id for m in template.rotation_members] == [home.other.id]
        occurrences = _occurrences(template.id)
        assert occurrences[0].due_date == TODAY
        assert occurrences[0].assignee_id is None
        assert {o.assignee_id for o in occurrences[1:]} == {home.other.id}

    def test_rotation_without_people_becomes_pool(self, home) -> None:
        template = _series(home, rotation=[home.member.id])

        MembershipService().release_member_tasks(home.flat.id, home.member.id, today=TODAY)
        db.session.commit()

        assert template.assignment_mode is AssignmentMode.POOL
        assert {o.assignee_id for o in _occurrences(template.id)} == {None}

    def test_fixed_series_of_leaving_person_goes_to_pool(self, home) -> None:
        template = _series(home, mode=AssignmentMode.FIXED, assignee=home.member.id)
        untouched = _series(home, mode=AssignmentMode.FIXED, assignee=home.other.id, title="Śmieci")

        MembershipService().release_member_tasks(home.flat.id, home.member.id, today=TODAY)
        db.session.commit()

        assert (template.assignment_mode, template.assignee_id) == (AssignmentMode.POOL, None)
        assert {o.assignee_id for o in _occurrences(template.id)} == {None}
        assert {o.assignee_id for o in _occurrences(untouched.id)} == {home.other.id}

    def test_occurrence_assigned_by_hand_survives_someone_else_leaving(self, home) -> None:
        template = _series(home)
        occurrences = _occurrences(template.id)
        TaskService().assign(home.flat.id, occurrences[1].id, is_admin=True, assignee_id=home.admin.id)
        TaskService().assign(home.flat.id, occurrences[3].id, is_admin=True, assignee_id=home.member.id)

        MembershipService().release_member_tasks(home.flat.id, home.member.id, today=TODAY)
        db.session.commit()

        assert [o.assignee_id for o in _occurrences(template.id)] == [
            home.other.id, home.admin.id, home.other.id, home.other.id, home.other.id,
        ]
