"""Reguły członkostwa w mieszkaniu wspólne dla kolejnych etapów."""

from __future__ import annotations

from datetime import date

from backend.core import clock
from backend.repositories import MembershipRepository, TaskRepository


class MembershipService:
    def __init__(
        self,
        memberships: MembershipRepository | None = None,
        tasks: TaskRepository | None = None,
    ) -> None:
        self._memberships = memberships or MembershipRepository()
        self._tasks = tasks or TaskRepository()

    def is_active_member(self, flat_id: int, user_id: int) -> bool:
        """Do walidacji ID osób z formularzy: przypisać można tylko aktywnego członka (T-01, T-02)."""
        return self._memberships.is_active_member(flat_id, user_id)

    def member_choices(self, flat_id: int) -> list[tuple[int, str]]:
        """Opcje pola wyboru osoby: wyłącznie aktywni członkowie tego mieszkania."""
        return [(m.user_id, m.user.display_name) for m in self._memberships.list_active(flat_id)]

    def release_member_tasks(self, flat_id: int, user_id: int, today: date | None = None) -> int:
        """Odchodząca osoba znika z serii, a jej niewykonane zadania wracają do puli (D-10, sekcja 3.2).

        Wywołuje to usunięcie członka i opuszczenie mieszkania w swojej transakcji,
        więc metoda nie zatwierdza zmian. Zwraca liczbę zadań oddanych do puli.
        """
        from backend.services.recurrence_service import RecurrenceService

        RecurrenceService(tasks=self._tasks, memberships=self._memberships).remove_member_from_series(
            flat_id, user_id, today or clock.today()
        )
        return self._tasks.unassign_open_tasks(flat_id, user_id)
