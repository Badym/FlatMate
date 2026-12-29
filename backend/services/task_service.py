"""Operacje na zadaniach: zadania jednorazowe, „Biorę”, „Wykonane” i przypisanie osoby."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, NoReturn

from backend.audit import audit_event
from backend.core import clock
from backend.core.extensions import db
from backend.models import Recurrence, Task, TaskStatus
from backend.models.types import utcnow
from backend.repositories import MembershipRepository, TaskRepository, TaskTypeRepository
from backend.repositories.task_repository import TaskListFilter

if TYPE_CHECKING:
    from backend.models import TaskType

ASSIGNEE_NOT_MEMBER_MESSAGE = "Wybierz aktywnego członka tego mieszkania."


class TaskActionError(Exception):
    """Nieprawidłowa lub niedozwolona operacja na zadaniu."""


class TaskNotFound(TaskActionError):
    pass


class TaskPermissionDenied(TaskActionError):
    pass


class TaskAlreadyDone(TaskActionError):
    """Wykonane zadanie zostaje jako historia: bez edycji i usuwania."""


class TaskAlreadyClaimed(TaskActionError):
    """Zadanie z puli wziął już ktoś inny."""


class TaskNotAssigned(TaskActionError):
    """Zadania bez osoby nie da się oznaczyć jako wykonane: najpierw „Biorę” (D-9)."""


class InvalidTaskData(TaskActionError):
    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


class InvalidTaskFilter(TaskActionError):
    pass


@dataclass(frozen=True)
class TaskSummary:
    mine: int
    pool: int
    overdue: int


class TaskService:
    LIST_FILTERS: tuple[TaskListFilter, ...] = ("all", "mine", "pool", "overdue", "done")

    def __init__(
        self,
        tasks: TaskRepository | None = None,
        task_types: TaskTypeRepository | None = None,
        memberships: MembershipRepository | None = None,
    ) -> None:
        self._tasks = tasks or TaskRepository()
        self._task_types = task_types or TaskTypeRepository()
        self._memberships = memberships or MembershipRepository()

    def list_tasks(
        self, flat_id: int, user_id: int, list_filter: str = "all", today: date | None = None
    ) -> list[Task]:
        """Zadania jednorazowe i wystąpienia serii; najpierw uzupełnia wystąpienia do horyzontu."""
        if list_filter not in self.LIST_FILTERS:
            raise InvalidTaskFilter
        today = today or clock.today()
        from backend.services.recurrence_service import RecurrenceService

        RecurrenceService(tasks=self._tasks).ensure_occurrences(flat_id, today)
        return self._tasks.list_tasks(flat_id, list_filter, user_id, today)

    def summary(self, flat_id: int, user_id: int, today: date) -> TaskSummary:
        """Liczniki na stronie mieszkania: moje otwarte, w puli i zaległe zadania."""
        mine, pool, overdue = self._tasks.count_summary(flat_id, user_id, today)
        return TaskSummary(mine=mine, pool=pool, overdue=overdue)

    def get_editable(self, flat_id: int, task_id: int, user_id: int, is_admin: bool) -> Task:
        """Zadanie jednorazowe albo szablon serii do edycji lub usunięcia (autor lub admin).

        Pojedyncze wystąpienie serii nie jest edytowalne: zmienia się całą serię.
        """
        task = self._tasks.get_in_flat(flat_id, task_id)
        if task is None or task.is_occurrence:
            raise TaskNotFound
        if not is_admin and task.created_by_id != user_id:
            raise TaskPermissionDenied
        if task.is_done:
            raise TaskAlreadyDone
        return task

    def list_task_types(self, flat_id: int) -> list[TaskType]:
        return self._task_types.list_available(flat_id)

    def member_choices(self, flat_id: int) -> list[tuple[int, str]]:
        return [
            (membership.user_id, membership.user.display_name)
            for membership in self._memberships.list_active(flat_id)
        ]

    def create_one_off(
        self,
        flat_id: int,
        user_id: int,
        is_admin: bool,
        *,
        title: str,
        description: str,
        task_type_id: int,
        due_date: date,
        assignee_id: int | None,
    ) -> Task:
        task_type = self._task_types.get_available(flat_id, task_type_id)
        if task_type is None:
            raise InvalidTaskData("task_type_id", "Wybierz typ dostępny w tym mieszkaniu.")
        self._validate_assignee(flat_id, user_id, is_admin, assignee_id)

        task = self._tasks.add(
            Task(
                flat_id=flat_id,
                task_type_id=task_type.id,
                created_by_id=user_id,
                assignee_id=assignee_id,
                title=title,
                description=description,
                due_date=due_date,
                status=TaskStatus.OPEN,
                recurrence=Recurrence.NONE,
            )
        )
        db.session.commit()
        audit_event("task_created", flat_id=flat_id, task_id=task.id)
        return task

    def update_one_off(
        self,
        flat_id: int,
        task_id: int,
        user_id: int,
        is_admin: bool,
        *,
        title: str,
        description: str,
        task_type_id: int,
        due_date: date,
        assignee_id: int | None,
    ) -> Task:
        task = self._get_manageable_task(flat_id, task_id, user_id, is_admin)
        task_type = self._task_types.get_available(flat_id, task_type_id)
        if task_type is None:
            raise InvalidTaskData("task_type_id", "Wybierz typ dostępny w tym mieszkaniu.")
        self._validate_assignee(
            flat_id, user_id, is_admin, assignee_id, current_assignee_id=task.assignee_id
        )

        task.title = title
        task.description = description
        task.task_type_id = task_type.id
        task.due_date = due_date
        task.assignee_id = assignee_id
        db.session.commit()
        audit_event("task_updated", flat_id=flat_id, task_id=task.id)
        return task

    def delete_one_off(self, flat_id: int, task_id: int, user_id: int, is_admin: bool) -> None:
        task = self._get_manageable_task(flat_id, task_id, user_id, is_admin)
        self._tasks.delete(task)
        db.session.commit()
        audit_event("task_deleted", flat_id=flat_id, task_id=task_id)

    def claim(self, flat_id: int, task_id: int, user_id: int) -> Task:
        """„Biorę”: aktywny członek bierze otwarte zadanie z puli (FR-8).

        Zadanie, które już należy do tej osoby (np. drugie żądanie po podwójnym
        kliknięciu), to sukces bez zmian, a nie „ktoś już wziął”.
        """
        if not self._memberships.is_active_member(flat_id, user_id):
            raise TaskPermissionDenied
        task = self._get_actionable_task(flat_id, task_id)

        def ensure_claimable_by_user(current: Task) -> None:
            self._ensure_open(current)
            if current.assignee_id not in (None, user_id):
                raise TaskAlreadyClaimed

        ensure_claimable_by_user(task)
        if task.assignee_id == user_id:
            return task
        if not self._tasks.claim_if_open(flat_id, task_id, user_id):
            # Inne żądanie było szybsze: decyduje obecny stan zadania.
            db.session.refresh(task)
            ensure_claimable_by_user(task)
            if task.assignee_id != user_id:
                raise TaskAlreadyClaimed
            return task
        db.session.commit()
        audit_event("task_claimed", flat_id=flat_id, task_id=task_id)
        return task

    def mark_done(self, flat_id: int, task_id: int, user_id: int, is_admin: bool) -> Task:
        """„Wykonane”: osoba przypisana albo admin; zadanie z puli trzeba najpierw wziąć (D-9)."""
        task = self._get_actionable_task(flat_id, task_id)

        def ensure_can_mark_done(current: Task) -> None:
            if current.is_done:
                raise TaskAlreadyDone
            if current.assignee_id is None:
                raise TaskNotAssigned
            if not is_admin and current.assignee_id != user_id:
                raise TaskPermissionDenied

        ensure_can_mark_done(task)
        marked = self._tasks.mark_done_if_open(
            flat_id,
            task_id,
            assignee_id=task.assignee_id,
            done_by_id=user_id,
            done_at=utcnow(),
        )
        if not marked:
            self._raise_current_state(task, ensure_can_mark_done, TaskAlreadyDone)
        db.session.commit()
        audit_event("task_done", flat_id=flat_id, task_id=task_id)
        return task

    def assign(self, flat_id: int, task_id: int, *, is_admin: bool, assignee_id: int) -> Task:
        """Admin przypisuje otwarte zadanie aktywnemu członkowi mieszkania (D-8)."""
        if not is_admin:
            raise TaskPermissionDenied
        task = self._get_actionable_task(flat_id, task_id)
        self._ensure_open(task)
        if not self._memberships.is_active_member(flat_id, assignee_id):
            raise InvalidTaskData("assignee_id", ASSIGNEE_NOT_MEMBER_MESSAGE)
        if not self._tasks.assign_if_open(flat_id, task_id, assignee_id):
            self._raise_current_state(task, self._ensure_open, TaskAlreadyDone)
        db.session.commit()
        audit_event("task_assigned", flat_id=flat_id, task_id=task_id, assignee_id=assignee_id)
        return task

    def _get_actionable_task(self, flat_id: int, task_id: int) -> Task:
        """Zadanie do zrobienia z tego mieszkania: jednorazowe albo wystąpienie serii, nigdy szablon."""
        task = self._tasks.get_in_flat(flat_id, task_id)
        if task is None or task.is_template:
            raise TaskNotFound
        return task

    @staticmethod
    def _ensure_open(task: Task) -> None:
        if task.is_done:
            raise TaskAlreadyDone

    @staticmethod
    def _raise_current_state(
        task: Task, check: Callable[[Task], None], fallback: type[TaskActionError]
    ) -> NoReturn:
        """Warunkowy UPDATE nic nie zmienił: inne żądanie było szybsze.

        Odczytujemy zadanie ponownie i zgłaszamy błąd właściwy dla jego obecnego
        stanu, a gdy stan nic nie wyjaśnia – błąd domyślny dla tej operacji.
        """
        db.session.refresh(task)
        check(task)
        raise fallback

    def _get_manageable_task(
        self, flat_id: int, task_id: int, user_id: int, is_admin: bool
    ) -> Task:
        task = self._tasks.get_in_flat(flat_id, task_id)
        if (
            task is None
            or task.parent_task_id is not None
            or task.recurrence is not Recurrence.NONE
        ):
            raise TaskNotFound
        if not is_admin and task.created_by_id != user_id:
            raise TaskPermissionDenied
        if task.is_done:
            raise TaskAlreadyDone
        return task

    def _validate_assignee(
        self,
        flat_id: int,
        user_id: int,
        is_admin: bool,
        assignee_id: int | None,
        *,
        current_assignee_id: int | None = None,
    ) -> None:
        """Członek przypisuje sobie albo do puli (D-8).

        Przy edycji może też zostawić osobę, która już ma zadanie (wzięła je z puli
        albo przypisał ją admin), żeby zapis innych pól nie oddawał zadania do puli.
        """
        if assignee_id is None:
            return
        if not self._memberships.is_active_member(flat_id, assignee_id):
            raise InvalidTaskData("assignee_id", ASSIGNEE_NOT_MEMBER_MESSAGE)
        if not is_admin and assignee_id not in (user_id, current_assignee_id):
            raise InvalidTaskData("assignee_id", "Możesz przypisać zadanie tylko sobie lub do puli.")
