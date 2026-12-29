"""„Biorę”, „Wykonane” i przypisanie zadania w TaskService (D-8, D-9, FR-8)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, date, timedelta
from types import SimpleNamespace

import pytest

from backend.core.extensions import db
from backend.models import MembershipStatus, Recurrence, Task, TaskStatus
from backend.models.types import utcnow
from backend.repositories import TaskRepository
from backend.services.task_service import (
    InvalidTaskData,
    TaskAlreadyClaimed,
    TaskAlreadyDone,
    TaskNotAssigned,
    TaskNotFound,
    TaskPermissionDenied,
    TaskService,
)


def _task(flat, task_type, author, **fields) -> Task:
    fields.setdefault("title", "Wynieść śmieci")
    fields.setdefault("due_date", date(2026, 12, 10))
    task = Task(flat=flat, task_type=task_type, created_by=author, **fields)
    db.session.add(task)
    db.session.commit()
    return task


@pytest.fixture
def home(make_user, make_flat, add_member, default_task_types):
    """Mieszkanie z adminem i dwoma członkami."""
    admin, member, other = make_user(), make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    add_member(flat, other)
    return SimpleNamespace(
        flat=flat, admin=admin, member=member, other=other, task_type=default_task_types[0]
    )


def _pool_task(home, **fields) -> Task:
    return _task(home.flat, home.task_type, home.admin, assignee_id=None, **fields)


def _done_task(home, assignee) -> Task:
    return _task(
        home.flat,
        home.task_type,
        home.admin,
        assignee_id=assignee.id,
        status=TaskStatus.DONE,
        done_at=utcnow(),
        done_by_id=assignee.id,
    )


def _template(home) -> Task:
    return _task(home.flat, home.task_type, home.admin, recurrence=Recurrence.WEEKLY)


class TestClaim:
    def test_member_takes_task_from_pool(self, home) -> None:
        task = _pool_task(home)

        TaskService().claim(home.flat.id, task.id, home.member.id)

        assert task.assignee_id == home.member.id
        assert task.status is TaskStatus.OPEN

    def test_task_already_taken_stays_with_first_person(self, home) -> None:
        task = _task(home.flat, home.task_type, home.admin, assignee_id=home.other.id)

        with pytest.raises(TaskAlreadyClaimed):
            TaskService().claim(home.flat.id, task.id, home.member.id)

        assert task.assignee_id == home.other.id

    def test_done_task_cannot_be_taken(self, home) -> None:
        task = _done_task(home, home.other)

        with pytest.raises(TaskAlreadyDone):
            TaskService().claim(home.flat.id, task.id, home.member.id)

    def test_series_template_is_not_a_task_to_take(self, home) -> None:
        template = _template(home)

        with pytest.raises(TaskNotFound):
            TaskService().claim(home.flat.id, template.id, home.member.id)

        assert template.assignee_id is None

    def test_taking_own_task_again_changes_nothing(self, home) -> None:
        task = _pool_task(home)
        TaskService().claim(home.flat.id, task.id, home.member.id)

        TaskService().claim(home.flat.id, task.id, home.member.id)

        assert (task.assignee_id, task.assigned_manually) == (home.member.id, True)

    def test_losing_race_to_own_earlier_click_is_success(self, home, monkeypatch) -> None:
        task = _pool_task(home)
        original = TaskRepository.claim_if_open

        def earlier_click_was_faster(self, flat_id, task_id, user_id):
            original(self, flat_id, task_id, user_id)
            return False

        monkeypatch.setattr(TaskRepository, "claim_if_open", earlier_click_was_faster)

        TaskService().claim(home.flat.id, task.id, home.member.id)

        assert task.assignee_id == home.member.id

    def test_lost_race_reports_task_as_taken(self, home, monkeypatch) -> None:
        task = _pool_task(home)
        original = TaskRepository.claim_if_open

        def other_person_was_faster(self, flat_id, task_id, user_id):
            original(self, flat_id, task_id, home.other.id)
            return False

        monkeypatch.setattr(TaskRepository, "claim_if_open", other_person_was_faster)

        with pytest.raises(TaskAlreadyClaimed):
            TaskService().claim(home.flat.id, task.id, home.member.id)

        assert task.assignee_id == home.other.id

    @pytest.mark.security
    def test_task_from_another_flat_is_not_found(self, home, make_flat) -> None:
        foreign_task = _task(make_flat(), home.task_type, home.admin)

        with pytest.raises(TaskNotFound):
            TaskService().claim(home.flat.id, foreign_task.id, home.member.id)

        assert foreign_task.assignee_id is None

    @pytest.mark.security
    def test_only_active_member_can_take_task(self, home, make_user, add_member) -> None:
        pending = make_user()
        add_member(home.flat, pending, status=MembershipStatus.PENDING)
        task = _pool_task(home)

        with pytest.raises(TaskPermissionDenied):
            TaskService().claim(home.flat.id, task.id, pending.id)

        assert task.assignee_id is None


class TestMarkDone:
    def test_assignee_marks_task_done(self, home) -> None:
        task = _task(home.flat, home.task_type, home.admin, assignee_id=home.member.id)

        TaskService().mark_done(home.flat.id, task.id, home.member.id, is_admin=False)

        assert task.status is TaskStatus.DONE
        assert task.done_by_id == home.member.id
        assert task.done_at is not None
        assert task.done_at.tzinfo == UTC

    def test_admin_marks_members_task_done(self, home) -> None:
        task = _task(home.flat, home.task_type, home.admin, assignee_id=home.member.id)

        TaskService().mark_done(home.flat.id, task.id, home.admin.id, is_admin=True)

        assert task.status is TaskStatus.DONE
        assert task.assignee_id == home.member.id
        assert task.done_by_id == home.admin.id

    def test_pool_task_must_be_taken_first(self, home) -> None:
        task = _pool_task(home)

        with pytest.raises(TaskNotAssigned):
            TaskService().mark_done(home.flat.id, task.id, home.admin.id, is_admin=True)

        assert task.status is TaskStatus.OPEN

    def test_done_task_is_not_marked_twice(self, home) -> None:
        task = _done_task(home, home.member)
        first_done_at = task.done_at

        with pytest.raises(TaskAlreadyDone):
            TaskService().mark_done(home.flat.id, task.id, home.member.id, is_admin=False)

        assert task.done_at == first_done_at

    def test_series_template_cannot_be_marked_done(self, home) -> None:
        template = _template(home)
        template.assignee_id = home.member.id
        db.session.commit()

        with pytest.raises(TaskNotFound):
            TaskService().mark_done(home.flat.id, template.id, home.member.id, is_admin=False)

        assert template.status is TaskStatus.OPEN

    def test_lost_race_reports_task_as_done(self, home, monkeypatch) -> None:
        task = _task(home.flat, home.task_type, home.admin, assignee_id=home.member.id)
        original = TaskRepository.mark_done_if_open

        def admin_was_faster(self, flat_id, task_id, **kwargs):
            original(self, flat_id, task_id, **{**kwargs, "done_by_id": home.admin.id})
            return False

        monkeypatch.setattr(TaskRepository, "mark_done_if_open", admin_was_faster)

        with pytest.raises(TaskAlreadyDone):
            TaskService().mark_done(home.flat.id, task.id, home.member.id, is_admin=False)

        assert task.done_by_id == home.admin.id

    @pytest.mark.security
    def test_member_cannot_mark_someone_elses_task(self, home) -> None:
        task = _task(home.flat, home.task_type, home.admin, assignee_id=home.other.id)

        with pytest.raises(TaskPermissionDenied):
            TaskService().mark_done(home.flat.id, task.id, home.member.id, is_admin=False)

        assert task.status is TaskStatus.OPEN


class TestAssign:
    def test_admin_assigns_pool_task_to_member(self, home) -> None:
        task = _pool_task(home)

        TaskService().assign(home.flat.id, task.id, is_admin=True, assignee_id=home.member.id)

        assert task.assignee_id == home.member.id

    def test_admin_reassigns_task_to_another_member(self, home) -> None:
        task = _task(home.flat, home.task_type, home.admin, assignee_id=home.member.id)

        TaskService().assign(home.flat.id, task.id, is_admin=True, assignee_id=home.other.id)

        assert task.assignee_id == home.other.id

    def test_done_task_cannot_be_reassigned(self, home) -> None:
        task = _done_task(home, home.member)

        with pytest.raises(TaskAlreadyDone):
            TaskService().assign(home.flat.id, task.id, is_admin=True, assignee_id=home.other.id)

        assert task.assignee_id == home.member.id

    @pytest.mark.security
    def test_member_cannot_assign_tasks(self, home) -> None:
        task = _pool_task(home)

        with pytest.raises(TaskPermissionDenied):
            TaskService().assign(home.flat.id, task.id, is_admin=False, assignee_id=home.member.id)

        assert task.assignee_id is None

    @pytest.mark.security
    @pytest.mark.parametrize("who", ["outsider", "pending"])
    def test_task_goes_only_to_active_member(self, home, make_user, add_member, who: str) -> None:
        person = make_user()
        if who == "pending":
            add_member(home.flat, person, status=MembershipStatus.PENDING)
        task = _pool_task(home)

        with pytest.raises(InvalidTaskData) as error:
            TaskService().assign(home.flat.id, task.id, is_admin=True, assignee_id=person.id)

        assert error.value.field == "assignee_id"
        assert task.assignee_id is None


class TestUpdateOneOff:
    @staticmethod
    def _update(home, task, by, **changes) -> Task:
        values = {
            "title": task.title,
            "description": task.description or "",
            "task_type_id": task.task_type_id,
            "due_date": task.due_date,
            "assignee_id": task.assignee_id,
        }
        values.update(changes)
        return TaskService().update_one_off(home.flat.id, task.id, by.id, False, **values)

    def test_author_keeps_person_who_took_the_task(self, home) -> None:
        task = _task(home.flat, home.task_type, home.member, assignee_id=None)
        TaskService().claim(home.flat.id, task.id, home.other.id)

        self._update(home, task, home.member, title="Wynieść śmieci i szkło")

        assert (task.title, task.assignee_id) == ("Wynieść śmieci i szkło", home.other.id)

    @pytest.mark.security
    def test_author_cannot_hand_task_to_someone_else(self, home) -> None:
        task = _task(home.flat, home.task_type, home.member, assignee_id=home.other.id)

        with pytest.raises(InvalidTaskData) as error:
            self._update(home, task, home.member, assignee_id=home.admin.id)

        assert error.value.field == "assignee_id"
        assert task.assignee_id == home.other.id


def test_task_actions_are_written_to_audit_log(home, caplog) -> None:
    task = _pool_task(home)
    service = TaskService()

    with caplog.at_level(logging.INFO, logger="flatmate.security"):
        service.claim(home.flat.id, task.id, home.member.id)
        service.mark_done(home.flat.id, task.id, home.member.id, is_admin=False)

    events = [json.loads(record.getMessage()) for record in caplog.records]
    assert [event["event"] for event in events] == ["task_claimed", "task_done"]
    assert all(event["task_id"] == task.id and event["flat_id"] == home.flat.id for event in events)


def test_lost_race_on_assign_reports_task_as_done(home, monkeypatch) -> None:
    task = _task(home.flat, home.task_type, home.admin, assignee_id=home.member.id)
    original = TaskRepository.mark_done_if_open

    def task_was_finished_meanwhile(self, flat_id, task_id, assignee_id):
        original(
            self, flat_id, task_id,
            assignee_id=home.member.id, done_by_id=home.member.id, done_at=utcnow(),
        )
        return False

    monkeypatch.setattr(TaskRepository, "assign_if_open", task_was_finished_meanwhile)

    with pytest.raises(TaskAlreadyDone):
        TaskService().assign(home.flat.id, task.id, is_admin=True, assignee_id=home.other.id)

    assert task.assignee_id == home.member.id


def test_unexplained_conflict_falls_back_to_operation_error(home, monkeypatch) -> None:
    task = _pool_task(home)
    monkeypatch.setattr(TaskRepository, "claim_if_open", lambda self, flat_id, task_id, user_id: False)

    with pytest.raises(TaskAlreadyClaimed):
        TaskService().claim(home.flat.id, task.id, home.member.id)

    assert task.assignee_id is None


def test_summary_counts_my_pool_and_overdue_tasks(home) -> None:
    today = date(2026, 12, 10)
    _task(home.flat, home.task_type, home.admin, assignee_id=home.member.id, due_date=today)
    _task(home.flat, home.task_type, home.admin, assignee_id=home.member.id, due_date=today - timedelta(days=1))
    _pool_task(home, due_date=today + timedelta(days=1))
    _pool_task(home, due_date=today - timedelta(days=3))
    _task(home.flat, home.task_type, home.admin, assignee_id=home.other.id, due_date=today + timedelta(days=2))
    _done_task(home, home.member)
    _template(home)

    summary = TaskService().summary(home.flat.id, home.member.id, today)

    assert (summary.mine, summary.pool, summary.overdue) == (2, 2, 2)
