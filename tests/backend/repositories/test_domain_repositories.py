"""Repozytoria encji domeny."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from backend.core.extensions import db
from backend.models import MembershipStatus, MemberRole, Recurrence, Task, TaskStatus, TaskType
from backend.models.types import utcnow
from backend.repositories import (
    FlatRepository,
    MembershipRepository,
    TaskRepository,
    TaskTypeRepository,
    UserRepository,
)


class TestUserRepository:
    def test_get_by_email_ignores_case_and_spaces(self, make_user) -> None:
        user = make_user(email="ola@example.com")

        assert UserRepository().get_by_email("  OLA@Example.com ") == user
        assert UserRepository().get_by_email("ktos@example.com") is None

    def test_get_by_session_token(self, make_user) -> None:
        user = make_user()

        assert UserRepository().get_by_session_token(user.session_token) == user
        assert UserRepository().get_by_session_token("0" * 64) is None


def test_flats_of_user_are_only_active_ones(make_flat, make_user, add_member) -> None:
    user = make_user()
    active = make_flat(name="B mieszkanie")
    own = make_flat(admin=user, name="A mieszkanie")
    pending = make_flat()
    add_member(active, user)
    add_member(pending, user, status=MembershipStatus.PENDING)

    assert FlatRepository().list_for_user(user.id) == [own, active]


class TestMembershipRepository:
    def test_active_membership_lookup(self, make_flat, make_user, add_member) -> None:
        flat, member, pending = make_flat(), make_user(), make_user()
        add_member(flat, member)
        add_member(flat, pending, status=MembershipStatus.PENDING)
        repository = MembershipRepository()

        assert repository.get_active(flat.id, member.id).user == member
        assert repository.get_active(flat.id, pending.id) is None
        assert repository.get_for_user(flat.id, pending.id).status is MembershipStatus.PENDING
        assert repository.is_active_member(flat.id, member.id)
        assert not repository.is_active_member(flat.id, pending.id)

    def test_list_active_puts_admin_first(self, make_user, make_flat, add_member) -> None:
        admin = make_user(display_name="Zenon")
        flat = make_flat(admin=admin)
        add_member(flat, make_user(display_name="Ola"))
        add_member(flat, make_user(display_name="Basia"))
        add_member(flat, make_user(display_name="Pending"), status=MembershipStatus.PENDING)

        names = [m.user.display_name for m in MembershipRepository().list_active(flat.id)]

        assert names == ["Zenon", "Basia", "Ola"]
        assert MembershipRepository().get_admin(flat.id).user == admin
        assert MembershipRepository().get_admin(flat.id).role is MemberRole.ADMIN


class TestTaskTypeRepository:
    def test_available_types_are_global_and_own(self, make_flat, default_task_types) -> None:
        flat, other_flat = make_flat(), make_flat()
        own = TaskType(flat=flat, name="Akwarium")
        foreign = TaskType(flat=other_flat, name="Ogród")
        db.session.add_all([own, foreign])
        db.session.commit()
        repository = TaskTypeRepository()

        available = repository.list_available(flat.id)

        assert own in available
        assert foreign not in available
        assert set(default_task_types) <= set(available)
        assert available[-1] == own
        assert repository.get_available(flat.id, foreign.id) is None
        assert repository.get_available(flat.id, default_task_types[0].id) == default_task_types[0]


def test_unassign_open_tasks_only_for_user_in_flat(make_flat, make_user, add_member, default_task_types) -> None:
    flat, other_flat, user, other_user = make_flat(), make_flat(), make_user(), make_user()
    add_member(flat, user)
    add_member(other_flat, user)
    add_member(flat, other_user)
    task_type = default_task_types[0]

    def task(flat_, assignee, **fields) -> Task:
        return Task(flat=flat_, task_type=task_type, title="Zadanie", due_date=date.today(), assignee=assignee, **fields)

    open_task = task(flat, user, assigned_manually=True)
    done_task = task(flat, user, status=TaskStatus.DONE, done_at=utcnow())
    colleague_task = task(flat, other_user)
    other_flat_task = task(other_flat, user)
    db.session.add_all([open_task, done_task, colleague_task, other_flat_task])
    db.session.commit()

    released = TaskRepository().unassign_open_tasks(flat.id, user.id)
    db.session.commit()

    assert released == 1
    assert (open_task.assignee_id, open_task.assigned_manually) == (None, False)
    assert done_task.assignee_id == user.id
    assert colleague_task.assignee_id == other_user.id
    assert other_flat_task.assignee_id == user.id


class TestTaskStateUpdates:
    """Warunkowe UPDATE: zmiana przechodzi tylko z oczekiwanego stanu (wyścigi, SR-4)."""

    @pytest.fixture
    def flat_with_people(self, make_flat, make_user, add_member, default_task_types):
        flat, user, other = make_flat(), make_user(), make_user()
        add_member(flat, user)
        add_member(flat, other)

        def task(**fields) -> Task:
            created = Task(
                flat=flat,
                task_type=default_task_types[0],
                title="Zadanie",
                due_date=date(2026, 12, 10),
                **fields,
            )
            db.session.add(created)
            db.session.commit()
            return created

        return flat, user, other, task

    def test_claim_succeeds_once(self, flat_with_people) -> None:
        flat, user, other, task = flat_with_people
        pool_task = task()
        repository = TaskRepository()

        assert repository.claim_if_open(flat.id, pool_task.id, user.id) is True
        assert repository.claim_if_open(flat.id, pool_task.id, other.id) is False
        assert (pool_task.assignee_id, pool_task.assigned_manually) == (user.id, True)

    def test_claim_skips_templates_and_done_tasks(self, flat_with_people) -> None:
        flat, user, _other, task = flat_with_people
        template = task(recurrence=Recurrence.WEEKLY)
        done = task(status=TaskStatus.DONE, done_at=utcnow())
        repository = TaskRepository()

        assert repository.claim_if_open(flat.id, template.id, user.id) is False
        assert repository.claim_if_open(flat.id, done.id, user.id) is False
        assert template.assignee_id is None
        assert done.assignee_id is None

    @pytest.mark.security
    def test_updates_are_scoped_to_flat(self, flat_with_people, make_flat) -> None:
        _flat, user, _other, task = flat_with_people
        pool_task = task()
        foreign_flat = make_flat()
        repository = TaskRepository()

        assert repository.claim_if_open(foreign_flat.id, pool_task.id, user.id) is False
        assert repository.assign_if_open(foreign_flat.id, pool_task.id, user.id) is False
        assert pool_task.assignee_id is None

    def test_mark_done_requires_expected_assignee(self, flat_with_people) -> None:
        flat, user, other, task = flat_with_people
        assigned = task(assignee_id=user.id)
        repository = TaskRepository()
        now = utcnow()

        assert repository.mark_done_if_open(
            flat.id, assigned.id, assignee_id=other.id, done_by_id=other.id, done_at=now
        ) is False
        assert assigned.status is TaskStatus.OPEN

        assert repository.mark_done_if_open(
            flat.id, assigned.id, assignee_id=user.id, done_by_id=user.id, done_at=now
        ) is True
        assert (assigned.status, assigned.done_by_id, assigned.done_at) == (TaskStatus.DONE, user.id, now)

        assert repository.mark_done_if_open(
            flat.id, assigned.id, assignee_id=user.id, done_by_id=user.id, done_at=now
        ) is False

    def test_assign_changes_only_open_tasks(self, flat_with_people) -> None:
        flat, user, other, task = flat_with_people
        open_task = task(assignee_id=user.id)
        done = task(assignee_id=user.id, status=TaskStatus.DONE, done_at=utcnow())
        repository = TaskRepository()

        assert repository.assign_if_open(flat.id, open_task.id, other.id) is True
        assert repository.assign_if_open(flat.id, done.id, other.id) is False
        assert (open_task.assignee_id, open_task.assigned_manually) == (other.id, True)
        assert (done.assignee_id, done.assigned_manually) == (user.id, False)


def test_open_occurrences_for_update_are_open_ones_of_series_from_day(make_flat, default_task_types) -> None:
    flat, other_flat = make_flat(), make_flat()
    day = date(2026, 12, 10)

    def task(**fields) -> Task:
        fields.setdefault("due_date", day)
        created = Task(flat=flat, task_type=default_task_types[0], title="Zadanie", **fields)
        db.session.add(created)
        db.session.flush()
        return created

    template = task(recurrence=Recurrence.WEEKLY)
    other_series = task(recurrence=Recurrence.WEEKLY)
    task(parent_task_id=template.id, occurrence_index=0, due_date=day - timedelta(days=7))
    current = task(parent_task_id=template.id, occurrence_index=1)
    task(
        parent_task_id=template.id, occurrence_index=2, due_date=day + timedelta(days=7),
        status=TaskStatus.DONE, done_at=utcnow(),
    )
    later = task(parent_task_id=template.id, occurrence_index=3, due_date=day + timedelta(days=14))
    task(parent_task_id=other_series.id, occurrence_index=0)
    db.session.commit()
    repository = TaskRepository()

    assert repository.list_open_occurrences_for_update(flat.id, template.id, from_day=day) == [current, later]
    assert repository.list_open_occurrences_for_update(other_flat.id, template.id, from_day=day) == []


@pytest.mark.security
def test_locked_read_is_scoped_to_flat(make_flat, default_task_types) -> None:
    flat, other_flat = make_flat(), make_flat()
    template = Task(
        flat=flat, task_type=default_task_types[0], title="Seria",
        due_date=date(2026, 12, 10), recurrence=Recurrence.WEEKLY,
    )
    db.session.add(template)
    db.session.commit()
    repository = TaskRepository()

    assert repository.get_in_flat_for_update(flat.id, template.id) is template
    assert repository.get_in_flat_for_update(other_flat.id, template.id) is None
