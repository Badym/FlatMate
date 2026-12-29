"""Serie zadań cyklicznych: szablon i jego wystąpienia (FR-7, sekcje 3.1–3.2 planu).

Szablon serii (``recurrence != none``, bez rodzica) nie jest zadaniem do zrobienia.
Zadania do zrobienia to jego wystąpienia, zapisywane z wyprzedzeniem ``HORIZON_DAYS``
dni. Dalsze terminy kalendarz wylicza z ``recurrence.Schedule`` bez zapisu do bazy.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta

from sqlalchemy.exc import IntegrityError

from backend.audit import audit_event
from backend.core.extensions import db
from backend.models import AssignmentMode, Recurrence, Task, TaskStatus
from backend.repositories import (
    MembershipRepository,
    RotationRepository,
    TaskRepository,
    TaskTypeRepository,
)
from backend.services.recurrence import Occurrence, Schedule
from backend.services.task_service import (
    ASSIGNEE_NOT_MEMBER_MESSAGE,
    InvalidTaskData,
    TaskNotFound,
    TaskPermissionDenied,
)

HORIZON_DAYS = 28

SERIES_IN_PAST_MESSAGE = "Pierwszy termin serii nie może być w przeszłości."
SERIES_NEEDS_RECURRENCE_MESSAGE = "Wybierz, jak często zadanie ma się powtarzać."
TASK_TYPE_MESSAGE = "Wybierz typ dostępny w tym mieszkaniu."
ASSIGNEE_REQUIRED_MESSAGE = "Wybierz osobę."
ONLY_SELF_MESSAGE = "Możesz przypisać zadanie tylko sobie lub do puli."
ROTATION_EMPTY_MESSAGE = "Wybierz co najmniej jedną osobę do rotacji."
ROTATION_MEMBERS_MESSAGE = "W rotacji mogą być tylko aktywni członkowie mieszkania."
ROTATION_ADMIN_MESSAGE = "Rotację z innymi osobami może ustawić tylko administrator."


def _keeps_assignment(
    current: Task | None, mode: AssignmentMode, assignee_id: int | None, rotation: list[int]
) -> bool:
    """Czy edycja zostawia przypisanie serii dokładnie takie, jakie jest (ta sama osoba albo kolejka)."""
    if current is None or current.assignment_mode is not mode:
        return False
    if mode is AssignmentMode.FIXED:
        return current.assignee_id == assignee_id
    return [member.user_id for member in current.rotation_members] == rotation


class RecurrenceService:
    def __init__(
        self,
        tasks: TaskRepository | None = None,
        task_types: TaskTypeRepository | None = None,
        memberships: MembershipRepository | None = None,
        rotations: RotationRepository | None = None,
    ) -> None:
        self._tasks = tasks or TaskRepository()
        self._task_types = task_types or TaskTypeRepository()
        self._memberships = memberships or MembershipRepository()
        self._rotations = rotations or RotationRepository()

    def create_series(
        self,
        flat_id: int,
        user_id: int,
        is_admin: bool,
        *,
        title: str,
        description: str,
        task_type_id: int,
        start_date: date,
        recurrence: Recurrence,
        assignment_mode: AssignmentMode,
        assignee_id: int | None,
        rotation_member_ids: Sequence[int],
        today: date,
    ) -> Task:
        if start_date < today:
            raise InvalidTaskData("due_date", SERIES_IN_PAST_MESSAGE)
        assignee_id, rotation = self._validate(
            flat_id, user_id, is_admin, task_type_id, recurrence,
            assignment_mode, assignee_id, rotation_member_ids,
        )
        template = self._tasks.add(
            Task(
                flat_id=flat_id,
                task_type_id=task_type_id,
                created_by_id=user_id,
                assignee_id=assignee_id,
                title=title,
                description=description,
                due_date=start_date,
                status=TaskStatus.OPEN,
                recurrence=recurrence,
                assignment_mode=assignment_mode,
            )
        )
        self._tasks.flush()
        self._rotations.replace(template, rotation)
        self._create_missing(template, today)
        db.session.commit()
        audit_event("series_created", flat_id=flat_id, task_id=template.id)
        return template

    def update_series(
        self,
        flat_id: int,
        template_id: int,
        user_id: int,
        is_admin: bool,
        *,
        title: str,
        description: str,
        task_type_id: int,
        start_date: date,
        recurrence: Recurrence,
        assignment_mode: AssignmentMode,
        assignee_id: int | None,
        rotation_member_ids: Sequence[int],
        today: date,
    ) -> Task:
        """Zmiany obejmują niewykonane wystąpienia od dziś; wykonane i zaległe zostają.

        Wystąpienia od dziś są aktualizowane, a nie tworzone od nowa, więc termin wzięty
        z puli („Biorę”) albo przypisany przez admina zachowuje osobę.

        Zmiana terminu startu lub częstotliwości zaczyna serię od nowa: niewykonane terminy
        od dziś znikają (także wzięte), a starsze wystąpienia zostają jako zwykłe zadania,
        bo ich numery przestają pasować do terminów.

        Szablon jest blokowany do końca transakcji, więc dwie zmiany tej samej serii
        (np. podwójne kliknięcie „Zapisz”) idą po kolei, a druga widzi wynik pierwszej.
        """
        template = self.get_series_for_management(
            flat_id, template_id, user_id, is_admin, for_update=True
        )
        schedule_changed = (start_date, recurrence) != (template.due_date, template.recurrence)
        if schedule_changed and start_date < today:
            raise InvalidTaskData("due_date", SERIES_IN_PAST_MESSAGE)
        assignee_id, rotation = self._validate(
            flat_id, user_id, is_admin, task_type_id, recurrence,
            assignment_mode, assignee_id, rotation_member_ids, current=template,
        )
        if schedule_changed:
            self._tasks.delete_open_occurrences(flat_id, template.id, from_day=today)
            self._tasks.detach_occurrences(flat_id, template.id)
        template.title = title
        template.description = description
        template.task_type_id = task_type_id
        template.due_date = start_date
        template.recurrence = recurrence
        template.assignment_mode = assignment_mode
        template.assignee_id = assignee_id
        self._rotations.replace(template, rotation)
        if not schedule_changed:
            self._apply_to_open_occurrences(template, today)
        self._create_missing(template, today)
        db.session.commit()
        audit_event("series_updated", flat_id=flat_id, task_id=template.id)
        return template

    def delete_series(self, flat_id: int, template_id: int, user_id: int, is_admin: bool) -> None:
        """Usuwa szablon i niewykonane wystąpienia; wykonane zostają jako historia (FK SET NULL)."""
        template = self.get_series_for_management(flat_id, template_id, user_id, is_admin)
        self._tasks.delete_open_occurrences(flat_id, template.id, from_day=None)
        self._tasks.delete(template)
        db.session.commit()
        audit_event("series_deleted", flat_id=flat_id, task_id=template_id)

    def get_series_for_management(
        self, flat_id: int, template_id: int, user_id: int, is_admin: bool, *, for_update: bool = False
    ) -> Task:
        if for_update:
            template = self._tasks.get_in_flat_for_update(flat_id, template_id)
        else:
            template = self._tasks.get_in_flat(flat_id, template_id)
        if template is None or not template.is_template:
            raise TaskNotFound
        if not is_admin and template.created_by_id != user_id:
            raise TaskPermissionDenied
        return template

    def ensure_occurrences(self, flat_id: int, today: date) -> int:
        """Zapisuje brakujące wystąpienia wszystkich serii do horyzontu; zwraca ich liczbę."""
        created = sum(
            self._create_missing(template, today) for template in self._tasks.list_templates(flat_id)
        )
        if created:
            db.session.commit()
        return created

    def remove_member_from_series(self, flat_id: int, user_id: int, today: date) -> int:
        """Kroki 1–3 z sekcji 3.2 planu, bez zatwierdzania (transakcję zamyka wywołujący).

        Osoba znika z kolejek rotacji (pusta rotacja przechodzi w pulę), jej serie
        ``fixed`` przechodzą w pulę, a niewykonane wystąpienia zmienionych serii od
        dziś dostają osoby z nowej kolejki. Terminy przypisane ręcznie innym osobom
        zostają bez zmian. Szablony są blokowane jak przy edycji serii. Zwraca liczbę
        zmienionych serii.
        """
        changed = []
        for template in self._tasks.list_templates(flat_id, for_update=True):
            rotation = [member.user_id for member in template.rotation_members]
            if user_id in rotation:
                remaining = [member_id for member_id in rotation if member_id != user_id]
                self._rotations.replace(template, remaining)
                if not remaining:
                    template.assignment_mode = AssignmentMode.POOL
                changed.append(template)
            elif template.assignment_mode is AssignmentMode.FIXED and template.assignee_id == user_id:
                template.assignment_mode = AssignmentMode.POOL
                template.assignee_id = None
                changed.append(template)
        for template in changed:
            self._apply_to_open_occurrences(template, today, leaving_user_id=user_id)
            self._create_missing(template, today)
        return len(changed)

    def _validate(
        self,
        flat_id: int,
        user_id: int,
        is_admin: bool,
        task_type_id: int,
        recurrence: Recurrence,
        mode: AssignmentMode,
        assignee_id: int | None,
        rotation_member_ids: Sequence[int],
        *,
        current: Task | None = None,
    ) -> tuple[int | None, list[int]]:
        """Sprawdza serię względem mieszkania i uprawnień (D-8); zwraca osobę i kolejkę rotacji.

        Członek ustawia tylko siebie albo pulę. Przy edycji (``current``) może też zostawić
        bez zmian przypisanie ustawione przez admina, żeby zapis np. nowego tytułu go nie kasował.
        """
        if recurrence is Recurrence.NONE:
            raise InvalidTaskData("recurrence", SERIES_NEEDS_RECURRENCE_MESSAGE)
        if self._task_types.get_available(flat_id, task_type_id) is None:
            raise InvalidTaskData("task_type_id", TASK_TYPE_MESSAGE)
        if mode is AssignmentMode.POOL:
            return None, []
        if mode is AssignmentMode.FIXED:
            if assignee_id is None:
                raise InvalidTaskData("assignee_id", ASSIGNEE_REQUIRED_MESSAGE)
            if not self._memberships.is_active_member(flat_id, assignee_id):
                raise InvalidTaskData("assignee_id", ASSIGNEE_NOT_MEMBER_MESSAGE)
            if (
                not is_admin
                and assignee_id != user_id
                and not _keeps_assignment(current, mode, assignee_id, [])
            ):
                raise InvalidTaskData("assignee_id", ONLY_SELF_MESSAGE)
            return assignee_id, []
        rotation = list(dict.fromkeys(rotation_member_ids))
        if not rotation:
            raise InvalidTaskData("rotation_member_ids", ROTATION_EMPTY_MESSAGE)
        if not all(self._memberships.is_active_member(flat_id, member_id) for member_id in rotation):
            raise InvalidTaskData("rotation_member_ids", ROTATION_MEMBERS_MESSAGE)
        if (
            not is_admin
            and rotation != [user_id]
            and not _keeps_assignment(current, mode, None, rotation)
        ):
            raise InvalidTaskData("rotation_member_ids", ROTATION_ADMIN_MESSAGE)
        return None, rotation

    def _apply_to_open_occurrences(
        self, template: Task, today: date, *, leaving_user_id: int | None = None
    ) -> None:
        """Przenosi zmiany szablonu na niewykonane wystąpienia od dziś, bez ich kasowania.

        Termin serii się nie zmienia, więc numer wystąpienia nadal wskazuje ten sam dzień.
        Osoba jest liczona od nowa z szablonu, chyba że ustawiono ją ręcznie
        (``assigned_manually``: „Biorę” albo przypisanie przez admina). Wyjątek to osoba
        opuszczająca mieszkanie: jej terminy dostają osoby z nowej kolejki.
        """
        schedule = Schedule.from_template(template)
        occurrences = self._tasks.list_open_occurrences_for_update(
            template.flat_id, template.id, from_day=today
        )
        for occurrence in occurrences:
            leaving = leaving_user_id is not None and occurrence.assignee_id == leaving_user_id
            if not occurrence.assigned_manually or leaving:
                occurrence.assignee_id = schedule.assignee(occurrence.occurrence_index)
                occurrence.assigned_manually = False
            occurrence.title = template.title
            occurrence.description = template.description
            occurrence.task_type_id = template.task_type_id
            occurrence.assignment_mode = template.assignment_mode

    def _create_missing(self, template: Task, today: date) -> int:
        """Dodaje brakujące wystąpienia serii do horyzontu (bez zatwierdzania transakcji)."""
        horizon = today + timedelta(days=HORIZON_DAYS)
        existing = self._tasks.existing_occurrence_indices(template.flat_id, template.id)
        missing = [
            occurrence
            for occurrence in Schedule.from_template(template).between(template.due_date, horizon)
            if occurrence.index not in existing
        ]
        if not missing:
            return 0
        try:
            with db.session.begin_nested():
                for occurrence in missing:
                    self._tasks.add(self._occurrence_row(template, occurrence))
        except IntegrityError:
            # Równoległe żądanie zapisało te wystąpienia pierwsze (unikalne parent + numer).
            return 0
        return len(missing)

    @staticmethod
    def _occurrence_row(template: Task, occurrence: Occurrence) -> Task:
        return Task(
            flat_id=template.flat_id,
            task_type_id=template.task_type_id,
            created_by_id=template.created_by_id,
            assignee_id=occurrence.assignee_id,
            parent_task_id=template.id,
            occurrence_index=occurrence.index,
            title=template.title,
            description=template.description,
            due_date=occurrence.due_date,
            status=TaskStatus.OPEN,
            recurrence=Recurrence.NONE,
            assignment_mode=template.assignment_mode,
        )
