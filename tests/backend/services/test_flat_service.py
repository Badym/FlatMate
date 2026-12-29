from __future__ import annotations

from datetime import timedelta

from backend.core.extensions import db
from backend.models import Invite, Membership, MembershipStatus, MemberRole
from backend.models.types import utcnow
from backend.repositories import MembershipRepository
from backend.security.tokens import hash_token
from backend.services.flat_service import FlatService


def test_flat_summaries(make_user, make_flat, add_member) -> None:
    user, other = make_user(), make_user()
    own = make_flat(admin=user, name="A")
    joined = make_flat(admin=other, name="B")
    add_member(joined, user)

    summaries = FlatService().list_for_user(user.id)

    assert [(s.flat, s.role, s.is_admin) for s in summaries] == [
        (own, MemberRole.ADMIN, True),
        (joined, MemberRole.MEMBER, False),
    ]
    assert summaries[1].members == [other, user]
    assert summaries[0].open_tasks == 0


def test_concurrent_join_request_returns_existing_status(make_user, make_flat, add_member, monkeypatch) -> None:
    admin, applicant = make_user(), make_user()
    flat = make_flat(admin=admin)
    db.session.add(
        Invite(
            flat=flat,
            created_by=admin,
            token_hash=hash_token("race-token"),
            expires_at=utcnow() + timedelta(days=1),
        )
    )
    db.session.commit()
    add_member(flat, applicant, status=MembershipStatus.PENDING)
    original = MembershipRepository.get_for_user
    lookups = []

    def first_lookup_misses(self, flat_id: int, user_id: int):
        # Pierwsze sprawdzenie nie widzi prośby zapisanej przez równoległe żądanie.
        lookups.append(user_id)
        return None if len(lookups) == 1 else original(self, flat_id, user_id)

    monkeypatch.setattr(MembershipRepository, "get_for_user", first_lookup_misses)

    status = FlatService().request_to_join("race-token", applicant.id)

    assert status is MembershipStatus.PENDING
    assert db.session.query(Membership).filter_by(flat_id=flat.id, user_id=applicant.id).count() == 1


def test_flat_summary_counts_my_and_overdue_tasks(make_user, make_flat, add_member, default_task_types) -> None:
    from datetime import date

    from backend.core import clock
    from backend.models import Task

    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    today = clock.today()
    db.session.add_all([
        Task(flat=flat, task_type=default_task_types[0], created_by=admin, title="Moje", due_date=today, assignee=member),
        Task(
            flat=flat, task_type=default_task_types[0], created_by=admin, title="Spóźnione",
            due_date=date.fromordinal(today.toordinal() - 1), assignee=admin,
        ),
        Task(flat=flat, task_type=default_task_types[0], created_by=admin, title="Pula", due_date=today),
    ])
    db.session.commit()

    summary = FlatService().list_for_user(member.id)[0]

    assert (summary.open_tasks, summary.my_tasks, summary.overdue_tasks) == (3, 1, 1)


def test_flat_summary_counts_series_occurrences_nobody_has_opened_yet(
    make_user, make_flat, add_member, default_task_types
) -> None:
    """Mieszkania nikt nie otwierał od 10 tygodni: lista mieszkań liczy też brakujące wystąpienia serii."""
    from datetime import timedelta

    from backend.core import clock
    from backend.models import AssignmentMode, Recurrence
    from backend.services.recurrence_service import RecurrenceService

    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    start = clock.today() - timedelta(weeks=10)
    RecurrenceService().create_series(
        flat.id, admin.id, True,
        title="Śmieci", description="", task_type_id=default_task_types[0].id,
        start_date=start, recurrence=Recurrence.WEEKLY,
        assignment_mode=AssignmentMode.FIXED, assignee_id=member.id, rotation_member_ids=[],
        today=start,
    )

    summary = FlatService().list_for_user(member.id)[0]

    # Terminy co tydzień od startu do dziś + 28 dni: 10 zaległych, dzisiejszy i 4 kolejne.
    assert (summary.my_tasks, summary.overdue_tasks) == (15, 10)
