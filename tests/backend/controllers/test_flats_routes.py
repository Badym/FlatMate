"""Lista mieszkań zalogowanego użytkownika."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from backend.core.extensions import db
from backend.models import (
    Flat,
    Invite,
    MemberRole,
    MembershipStatus,
    Recurrence,
    Task,
    TaskStatus,
)
from backend.models.types import utcnow
from backend.security.tokens import hash_token


def test_requires_login(client) -> None:
    response = client.get("/flats")

    assert response.status_code == 302
    assert "/login?next=" in response.headers["Location"]


def test_empty_state(client, login, make_user) -> None:
    login(make_user())

    html = client.get("/flats").get_data(as_text=True)

    assert "Nie należysz jeszcze do żadnego mieszkania" in html


def test_lists_only_active_memberships(client, login, make_user, make_flat, add_member) -> None:
    user = make_user()
    own = make_flat(admin=user, name="Moje własne")
    joined = make_flat(name="Dołączone")
    add_member(joined, user)
    pending = make_flat(name="Czeka na akceptację")
    add_member(pending, user, status=MembershipStatus.PENDING)
    make_flat(name="Cudze")
    login(user)

    html = client.get("/flats").get_data(as_text=True)

    assert own.name in html and joined.name in html
    assert "Czeka na akceptację" not in html
    assert "Cudze" not in html
    assert html.count(">admin<") == 1


def test_counts_open_tasks_without_series_templates(client, login, make_user, make_flat, default_task_types) -> None:
    user = make_user()
    flat = make_flat(admin=user)
    task_type = default_task_types[0]

    def task(**fields) -> Task:
        fields.setdefault("due_date", date.today())
        return Task(flat=flat, task_type=task_type, title="Zadanie", **fields)

    # Seria startuje za dwa miesiące, więc lista mieszkań nie dopisuje jej wystąpień.
    template = task(recurrence=Recurrence.WEEKLY, due_date=date.today() + timedelta(days=60))
    db.session.add_all(
        [
            task(),
            task(),
            task(status=TaskStatus.DONE, done_at=utcnow()),
            template,
            task(parent=template, occurrence_index=0),
        ]
    )
    db.session.commit()
    login(user)

    html = client.get("/flats").get_data(as_text=True)

    assert "3 zadania do zrobienia" in html


@pytest.mark.security
def test_flat_name_is_escaped(client, login, make_user, make_flat) -> None:
    user = make_user()
    make_flat(admin=user, name="<img src=x onerror=alert(1)>")
    login(user)

    html = client.get("/flats").get_data(as_text=True)

    assert "<img src=x" not in html
    assert "&lt;img src=x onerror=alert(1)&gt;" in html


def test_create_flat_makes_creator_active_admin(client, login, make_user) -> None:
    user = make_user()
    login(user)

    response = client.post("/flats/new", data={"name": "  Nasze mieszkanie  "})

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/flats/1")
    flat = db.session.get(Flat, 1)
    membership = flat.memberships[0]
    assert flat.name == "Nasze mieszkanie"
    assert membership.user_id == user.id
    assert membership.role is MemberRole.ADMIN
    assert membership.status is MembershipStatus.ACTIVE


def test_create_flat_validates_name(client, login, make_user) -> None:
    login(make_user())

    response = client.post("/flats/new", data={"name": " "})

    assert response.status_code == 200
    assert "Podaj nazwę mieszkania." in response.get_data(as_text=True)


@pytest.mark.security
def test_flat_dashboard_and_member_routes_are_scoped(client, login, make_user, make_flat) -> None:
    owner, outsider = make_user(), make_user()
    flat = make_flat(admin=owner)
    login(outsider)

    assert client.get(f"/flats/{flat.id}").status_code == 404
    assert client.get(f"/flats/{flat.id}/members").status_code == 404


@pytest.mark.security
def test_member_cannot_use_admin_member_actions(client, login, make_user, make_flat, add_member) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    target = add_member(flat, make_user())
    add_member(flat, member)
    login(member)

    response = client.post(f"/flats/{flat.id}/members/{target.id}/remove")

    assert response.status_code == 403
    assert target in db.session


def test_invite_request_requires_admin_approval(client, login, make_user) -> None:
    admin, applicant = make_user(), make_user()
    login(admin)

    created = client.post("/flats/new", data={"name": "Wspólny lokal"})
    assert created.status_code == 302
    flat_id = int(created.headers["Location"].rsplit("/", 1)[1])

    invite_page = client.post(f"/flats/{flat_id}/invites")
    assert invite_page.status_code == 200
    token = db.session.query(Invite).one().token_hash
    html = invite_page.get_data(as_text=True)
    assert token not in html
    assert "Skopiuj link i przekaż go współlokatorowi" in html
    invite_link = next(
        line.split('href="', 1)[1].split('"', 1)[0]
        for line in html.splitlines()
        if "/join/" in line and 'href="' in line
    )
    raw_token = invite_link.rsplit("/", 1)[1]
    invite = db.session.query(Invite).one()
    assert invite.token_hash == hash_token(raw_token)

    login(applicant)
    request_page = client.post(invite_link)
    assert request_page.status_code == 200
    assert "Prośba oczekuje na akceptację administratora." in request_page.get_data(as_text=True)
    membership = next(item for item in invite.flat.memberships if item.user_id == applicant.id)
    assert membership.status is MembershipStatus.PENDING

    login(admin)
    approved = client.post(f"/flats/{flat_id}/members/{membership.id}/approve")
    assert approved.status_code == 302
    assert membership.status is MembershipStatus.ACTIVE


def test_rejected_join_request_is_not_duplicated(client, login, make_user, make_flat, add_member) -> None:
    admin, applicant = make_user(), make_user()
    flat = make_flat(admin=admin)
    rejected = add_member(flat, applicant, status=MembershipStatus.REJECTED)
    invite = Invite(
        flat=flat,
        created_by=admin,
        token_hash=hash_token("join-token"),
        expires_at=utcnow() + timedelta(days=1),
    )
    db.session.add(invite)
    db.session.commit()
    login(applicant)

    response = client.post("/join/join-token")

    assert response.status_code == 200
    assert "Twoja poprzednia prośba została odrzucona" in response.get_data(as_text=True)
    assert len(flat.memberships) == 2
    assert rejected.status is MembershipStatus.REJECTED


@pytest.mark.security
def test_expired_invite_cannot_be_used(client, login, make_user, make_flat) -> None:
    admin, applicant = make_user(), make_user()
    flat = make_flat(admin=admin)
    invite = Invite(
        flat=flat,
        created_by=admin,
        token_hash=hash_token("expired-token"),
        expires_at=datetime(2020, 1, 1, tzinfo=UTC),
    )
    db.session.add(invite)
    db.session.commit()
    login(applicant)

    assert client.get("/join/expired-token").status_code == 404


def test_admin_transfer_allows_previous_admin_to_leave(client, login, make_user, make_flat, add_member) -> None:
    old_admin, new_admin = make_user(), make_user()
    flat = make_flat(admin=old_admin)
    target = add_member(flat, new_admin)
    login(old_admin)

    transferred = client.post(f"/flats/{flat.id}/members/{target.id}/make-admin")
    assert transferred.status_code == 302
    assert target.role is MemberRole.ADMIN
    assert flat.memberships[0].role is MemberRole.MEMBER

    left = client.post(f"/flats/{flat.id}/leave")
    assert left.status_code == 302
    assert left.headers["Location"].endswith("/flats")
    assert all(item.user_id != old_admin.id for item in flat.memberships)


def test_last_admin_must_confirm_flat_deletion(client, login, make_user, make_flat) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    login(admin)

    leave = client.post(f"/flats/{flat.id}/leave")
    assert leave.status_code == 302
    assert leave.headers["Location"].endswith(f"/flats/{flat.id}/delete")

    wrong_name = client.post(
        f"/flats/{flat.id}/delete",
        data={"confirmation": "inna nazwa"},
    )
    assert wrong_name.status_code == 200
    assert "Wpisana nazwa nie pasuje" in wrong_name.get_data(as_text=True)
    assert db.session.get(type(flat), flat.id) is not None

    deleted = client.post(f"/flats/{flat.id}/delete", data={"confirmation": flat.name})
    assert deleted.status_code == 302
    assert db.session.get(type(flat), flat.id) is None


def test_removing_member_releases_open_tasks(client, login, make_user, make_flat, add_member, default_task_types) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    membership = add_member(flat, member)
    task = Task(
        flat=flat,
        task_type=default_task_types[0],
        title="Wynieść śmieci",
        due_date=date.today(),
        assignee=member,
    )
    db.session.add(task)
    db.session.commit()
    login(admin)

    response = client.post(f"/flats/{flat.id}/members/{membership.id}/remove")

    assert response.status_code == 302
    assert task.assignee_id is None
    assert membership not in flat.memberships


def test_invite_can_be_revoked(client, login, make_user, make_flat) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    invite = Invite(
        flat=flat,
        created_by=admin,
        token_hash=hash_token("revoke-token"),
        expires_at=utcnow() + timedelta(days=1),
    )
    db.session.add(invite)
    db.session.commit()
    login(admin)

    response = client.post(f"/flats/{flat.id}/invites/{invite.id}/revoke")

    assert response.status_code == 302
    assert invite.revoked is True
    login(make_user())
    assert client.get("/join/revoke-token").status_code == 404


def _invite(flat, admin, token: str) -> Invite:
    invite = Invite(
        flat=flat,
        created_by=admin,
        token_hash=hash_token(token),
        expires_at=utcnow() + timedelta(days=1),
    )
    db.session.add(invite)
    db.session.commit()
    return invite


def test_dashboard_shows_only_active_members(client, login, make_user, make_flat, add_member) -> None:
    admin, member = make_user(display_name="Aktywna Ania"), make_user(display_name="Zwykły Zenek")
    flat = make_flat(admin=admin)
    add_member(flat, member)
    add_member(flat, make_user(display_name="Czekający Czesiek"), status=MembershipStatus.PENDING)
    login(member)

    response = client.get(f"/flats/{flat.id}")

    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Aktywna Ania" in html and "Zwykły Zenek" in html
    assert "Czekający Czesiek" not in html


@pytest.mark.security
def test_join_requests_are_visible_only_to_admin(client, login, make_user, make_flat, add_member) -> None:
    admin, member = make_user(), make_user()
    pending = make_user(email="czeka@example.com")
    rejected = make_user(email="odrzucony@example.com")
    flat = make_flat(admin=admin)
    add_member(flat, member)
    add_member(flat, pending, status=MembershipStatus.PENDING)
    add_member(flat, rejected, status=MembershipStatus.REJECTED)

    login(member)
    member_view = client.get(f"/flats/{flat.id}/members").get_data(as_text=True)
    assert member.email in member_view
    assert "czeka@example.com" not in member_view
    assert "odrzucony@example.com" not in member_view
    assert "Akceptuj" not in member_view

    login(admin)
    admin_view = client.get(f"/flats/{flat.id}/members").get_data(as_text=True)
    assert "czeka@example.com" in admin_view and "odrzucony@example.com" in admin_view
    assert "Akceptuj" in admin_view and "Usuń odrzucenie" in admin_view


def test_admin_rejects_join_request(client, login, make_user, make_flat, add_member) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    join_request = add_member(flat, make_user(), status=MembershipStatus.PENDING)
    active = add_member(flat, make_user())
    login(admin)

    rejected = client.post(f"/flats/{flat.id}/members/{join_request.id}/reject", follow_redirects=True)
    assert "Odrzucono prośbę o dołączenie." in rejected.get_data(as_text=True)
    assert join_request.status is MembershipStatus.REJECTED

    not_pending = client.post(f"/flats/{flat.id}/members/{active.id}/reject", follow_redirects=True)
    assert "Nie można odrzucić tej prośby." in not_pending.get_data(as_text=True)
    assert active.status is MembershipStatus.ACTIVE


def test_member_actions_reject_invalid_transitions(client, login, make_user, make_flat, add_member) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    own = flat.memberships[0]
    active = add_member(flat, make_user())
    pending = add_member(flat, make_user(), status=MembershipStatus.PENDING)
    login(admin)

    approve = client.post(f"/flats/{flat.id}/members/{active.id}/approve", follow_redirects=True)
    assert "Nie można zaakceptować tego członkostwa." in approve.get_data(as_text=True)

    remove_admin = client.post(f"/flats/{flat.id}/members/{own.id}/remove", follow_redirects=True)
    assert "Nie można usunąć tego członkostwa." in remove_admin.get_data(as_text=True)
    assert own.role is MemberRole.ADMIN

    promote_pending = client.post(f"/flats/{flat.id}/members/{pending.id}/make-admin", follow_redirects=True)
    assert "Nie można przekazać tej osobie roli administratora." in promote_pending.get_data(as_text=True)
    assert pending.role is MemberRole.MEMBER


@pytest.mark.security
def test_admin_cannot_manage_memberships_or_invites_of_another_flat(
    client, login, make_user, make_flat, add_member
) -> None:
    admin, other_admin = make_user(), make_user()
    flat = make_flat(admin=admin)
    other_flat = make_flat(admin=other_admin)
    foreign = add_member(other_flat, make_user(), status=MembershipStatus.PENDING)
    foreign_invite = _invite(other_flat, other_admin, "foreign-token")
    login(admin)

    for action in ("approve", "reject", "remove", "make-admin"):
        response = client.post(f"/flats/{flat.id}/members/{foreign.id}/{action}")
        assert response.status_code == 404, action
    assert client.post(f"/flats/{flat.id}/invites/{foreign_invite.id}/revoke").status_code == 404
    assert foreign.status is MembershipStatus.PENDING
    assert foreign_invite.revoked is False


def test_join_page_shows_request_form_and_status(client, login, make_user, make_flat) -> None:
    admin, applicant = make_user(), make_user()
    flat = make_flat(admin=admin, name="Zielona 5")
    _invite(flat, admin, "page-token")
    login(applicant)

    before = client.get("/join/page-token").get_data(as_text=True)
    assert "Zielona 5" in before and "Poproś o dołączenie" in before

    client.post("/join/page-token")
    after = client.get("/join/page-token").get_data(as_text=True)
    assert "Twoja prośba oczekuje na akceptację administratora." in after
    assert "Poproś o dołączenie" not in after


def test_flat_page_shows_calendar_of_current_month(client, login, make_user, make_flat, default_task_types) -> None:
    from backend.services.calendar_service import MonthRef

    admin = make_user()
    flat = make_flat(admin=admin)
    today = date.today()
    db.session.add(
        Task(
            flat=flat, task_type=default_task_types[0], created_by=admin,
            title="Podlać kwiaty", due_date=today, assignee_id=admin.id,
        )
    )
    db.session.commit()
    login(admin)

    html = client.get(f"/flats/{flat.id}").get_data(as_text=True)

    current = MonthRef(today.year, today.month)
    assert current.label in html
    assert "Podlać kwiaty" in html
    assert f"?month={current.shift(1).key}" in html
    assert f"?month={current.shift(-1).key}" in html


def test_flat_page_shows_planned_series_in_later_month(
    client, login, make_user, make_flat, default_task_types
) -> None:
    from backend.services.calendar_service import MonthRef

    admin = make_user()
    flat = make_flat(admin=admin)
    login(admin)
    client.post(
        f"/flats/{flat.id}/tasks/new",
        data={
            "title": "Sprzątanie łazienki",
            "task_type_id": str(default_task_types[0].id),
            "due_date": date.today().isoformat(),
            "recurrence": "weekly",
            "assignee_id": "pool",
        },
    )
    later = MonthRef(date.today().year, date.today().month).shift(2)

    response = client.get(f"/flats/{flat.id}?month={later.key}")

    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert later.label in html
    assert "Sprzątanie łazienki" in html
    assert "planowane" in html


@pytest.mark.security
@pytest.mark.parametrize("month", ["2026-13", "grudzien", "9999-01", "2026-12-01"])
def test_flat_page_rejects_invalid_or_distant_month(client, login, make_user, make_flat, month: str) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    login(admin)

    assert client.get(f"/flats/{flat.id}", query_string={"month": month}).status_code == 400


def _task_list_section(html: str) -> str:
    import re

    match = re.search(r'<section[^>]*id="zadania".*?</section>', html, re.DOTALL)
    assert match is not None
    return match.group(0)


def _stat(html: str, label: str) -> str:
    import re

    match = re.search(rf'{label}</div>\s*<div class="fm-stat-value">(\d+)</div>', html)
    assert match is not None, label
    return match.group(1)


def test_flat_page_shows_counters_list_and_task_actions(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    today = date.today()

    def task(title: str, due: date, assignee) -> Task:
        created = Task(
            flat=flat, task_type=default_task_types[0], created_by=admin,
            title=title, due_date=due, assignee_id=assignee.id if assignee else None,
        )
        db.session.add(created)
        return created

    mine = task("Moje pranie", today, member)
    pool = task("Do wzięcia", today + timedelta(days=1), None)
    late = task("Zaległe okna", today - timedelta(days=2), admin)
    db.session.commit()
    login(member)

    html = client.get(f"/flats/{flat.id}").get_data(as_text=True)

    assert (_stat(html, "Moje zadania"), _stat(html, "Do wzięcia"), _stat(html, "Zaległe")) == ("1", "1", "1")
    section = _task_list_section(html)
    assert "<details" in section
    assert f'action="/flats/{flat.id}/tasks/{pool.id}/claim"' in section
    assert f'action="/flats/{flat.id}/tasks/{mine.id}/done"' in section
    assert f'action="/flats/{flat.id}/tasks/{late.id}/done"' not in section
    assert f"/flats/{flat.id}/tasks/{mine.id}/edit" not in section


def test_flat_page_keeps_month_and_filter_in_task_forms(
    client, login, make_user, make_flat, default_task_types
) -> None:
    from backend.services.calendar_service import MonthRef

    admin = make_user()
    flat = make_flat(admin=admin)
    task = Task(
        flat=flat, task_type=default_task_types[0], created_by=admin,
        title="Do wzięcia", due_date=date.today(), assignee_id=None,
    )
    db.session.add(task)
    db.session.commit()
    login(admin)
    next_month = MonthRef(date.today().year, date.today().month).shift(1).key

    section = _task_list_section(
        client.get(f"/flats/{flat.id}", query_string={"month": next_month, "filter": "pool"}).get_data(as_text=True)
    )
    assert f'name="month" value="{next_month}"' in section
    assert 'name="filter" value="pool"' in section

    response = client.post(
        f"/flats/{flat.id}/tasks/{task.id}/claim", data={"month": next_month, "filter": "pool"}
    )
    location = response.headers["Location"]
    assert f"month={next_month}" in location
    assert "filter=pool" in location
    assert location.endswith("#zadania")


@pytest.mark.security
def test_invalid_month_in_task_form_is_ignored(client, login, make_user, make_flat, default_task_types) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    task = Task(
        flat=flat, task_type=default_task_types[0], created_by=admin,
        title="Do wzięcia", due_date=date.today(), assignee_id=None,
    )
    db.session.add(task)
    db.session.commit()
    login(admin)

    response = client.post(
        f"/flats/{flat.id}/tasks/{task.id}/claim", data={"month": "9999-99", "filter": "pool"}
    )

    assert "month=" not in response.headers["Location"]


def test_flat_page_menu_offers_leaving_and_deleting(client, login, make_user, make_flat, add_member) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)

    login(admin)
    admin_html = client.get(f"/flats/{flat.id}").get_data(as_text=True)
    login(member)
    member_html = client.get(f"/flats/{flat.id}").get_data(as_text=True)

    assert f'action="/flats/{flat.id}/leave"' in admin_html
    assert f'href="/flats/{flat.id}/delete"' in admin_html
    assert f'action="/flats/{flat.id}/leave"' in member_html
    assert f'href="/flats/{flat.id}/delete"' not in member_html
    assert f'href="/flats/{flat.id}/tasks/new"' in member_html


def test_flat_card_shows_my_and_overdue_tasks(client, login, make_user, make_flat, add_member, default_task_types) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    member_id, admin_id = member.id, admin.id
    db.session.add_all([
        Task(
            flat=flat, task_type=default_task_types[0], created_by=admin, title="Moje",
            due_date=date.today(), assignee_id=member_id,
        ),
        Task(
            flat=flat, task_type=default_task_types[0], created_by=admin, title="Spóźnione",
            due_date=date.today() - timedelta(days=1), assignee_id=admin_id,
        ),
    ])
    db.session.commit()
    login(member)

    html = client.get("/flats").get_data(as_text=True)

    assert "Twoje: 1" in html
    assert "Zaległe: 1" in html


def _open_panels(html: str) -> dict[str, bool]:
    import re

    return {
        name: bool(is_open)
        for name, is_open in re.findall(r'<details class="fm-panel-details" data-fm-panel="(\w+)"( open)?>', html)
    }


def test_flat_page_panels_follow_saved_choice(client, login, make_user, make_flat) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    login(admin)

    assert _open_panels(client.get(f"/flats/{flat.id}").get_data(as_text=True)) == {
        "members": False, "calendar": True, "tasks": True,
    }

    client.set_cookie("fm_panels", "calendar:0|tasks:0|members:1")
    assert _open_panels(client.get(f"/flats/{flat.id}").get_data(as_text=True)) == {
        "members": True, "calendar": False, "tasks": False,
    }
    # Kafelek licznika prowadzi do listy z filtrem, więc lista musi być widoczna.
    filtered = client.get(f"/flats/{flat.id}", query_string={"filter": "pool"}).get_data(as_text=True)
    assert _open_panels(filtered)["tasks"] is True


@pytest.mark.security
@pytest.mark.parametrize(
    "cookie",
    [
        '"><script>alert(1)</script>',
        "calendar:2|tasks:yes|admin:1|members",
        "members:1" + "|x:1" * 200,
    ],
)
def test_flat_page_ignores_unexpected_panel_cookie(client, login, make_user, make_flat, cookie: str) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    login(admin)
    client.set_cookie("fm_panels", cookie)

    response = client.get(f"/flats/{flat.id}")

    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "<script>alert(1)</script>" not in html
    assert _open_panels(html) == {"members": False, "calendar": True, "tasks": True}


@pytest.mark.security
def test_only_admin_sees_join_requests_on_flat_page(client, login, make_user, make_flat, add_member) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    add_member(flat, make_user(display_name="Czekający Czesiek"), status=MembershipStatus.PENDING)

    login(member)
    member_html = client.get(f"/flats/{flat.id}").get_data(as_text=True)
    login(admin)
    admin_html = client.get(f"/flats/{flat.id}").get_data(as_text=True)

    assert "1 prośba" in admin_html and "Rozpatrz prośby" in admin_html
    assert "prośb" not in member_html
    assert "Czekający Czesiek" not in admin_html
    assert f'href="/flats/{flat.id}/invites"' not in member_html


def test_task_list_shows_urgent_groups_first_and_done_last(
    client, login, make_user, make_flat, default_task_types
) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    today = date.today()
    for title, due, assignee_id, status in [
        ("Wykonane pranie", today - timedelta(days=9), admin.id, TaskStatus.DONE),
        ("Spóźnione okna", today - timedelta(days=2), admin.id, TaskStatus.OPEN),
        ("Dzisiejsze śmieci", today, admin.id, TaskStatus.OPEN),
        ("Wolne zakupy", today + timedelta(days=1), None, TaskStatus.OPEN),
        ("Przyszły odkurzacz", today + timedelta(days=3), admin.id, TaskStatus.OPEN),
    ]:
        db.session.add(Task(
            flat=flat, task_type=default_task_types[0], created_by=admin, title=title, due_date=due,
            assignee_id=assignee_id, status=status,
            done_at=utcnow() if status is TaskStatus.DONE else None,
            done_by_id=admin.id if status is TaskStatus.DONE else None,
        ))
    db.session.commit()
    login(admin)

    section = _task_list_section(client.get(f"/flats/{flat.id}").get_data(as_text=True))

    groups = ["overdue", "today", "pool", "upcoming", "done"]
    positions = [section.index(f"fm-task-group-{group}") for group in groups]
    assert positions == sorted(positions)
    titles = ["Spóźnione okna", "Dzisiejsze śmieci", "Wolne zakupy", "Przyszły odkurzacz", "Wykonane pranie"]
    assert [section.index(title) for title in titles] == sorted(section.index(title) for title in titles)
