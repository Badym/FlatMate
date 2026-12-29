"""Kolejka rotacji szablonu serii (``rotation_members``).

Szablon przychodzi już sprawdzony względem mieszkania (``TaskRepository.get_in_flat``
albo ``list_templates``), dlatego repozytorium działa na obiekcie szablonu.
"""

from __future__ import annotations

from collections.abc import Sequence

from backend.models import RotationMember, Task
from backend.repositories.base_repository import Repository


class RotationRepository(Repository[RotationMember]):
    model = RotationMember

    def replace(self, template: Task, user_ids: Sequence[int]) -> None:
        """Ustawia kolejkę w podanej kolejności (pozycje od zera)."""
        template.rotation_members.clear()
        # Stare wiersze znikają przed nowymi, bo para (task_id, user_id) jest unikalna.
        self._session.flush()
        template.rotation_members.extend(
            RotationMember(user_id=user_id, position=position)
            for position, user_id in enumerate(user_ids)
        )
