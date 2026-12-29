from __future__ import annotations

import re
from datetime import date, timedelta

import pytest

from backend.core.extensions import db
from backend.models import AssignmentMode, Recurrence, Task, TaskStatus, TaskType
from backend.models.types import utcnow


def _list_section(response) -> str:
    """Lista zadań ze strony mieszkania, bez kalendarza, który też pokazuje tytuły."""
    assert response.status_code == 200
    match = re.search(r'<section[^>]*id="zadania".*?</section>', response.get_data(as_text=True), re.DOTALL)
    assert match is not None
    return match.group(0)


def _task(flat, task_type, author, **fields) -> Task:
    fields.setdefault("due_date", date(2026, 11, 12))
    fields.setdefault("title", "Odkurzyć salon")
    task = Task(
        flat=flat,
        task_type=task_type,
        created_by=author,
        **fields,
    )
    db.session.add(task)
    db.session.commit()
    return task


def test_member_can_create_one_off_task_for_self_or_pool(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    login(member)

    response = client.post(
        f"/flats/{flat.id}/tasks/new",
        data={
            "title": "  Odkurzyć salon ",
            "description": "Przed wizytą",
            "task_type_id": str(default_task_types[0].id),
            "due_date": "2026-11-12",
            "assignee_id": str(member.id),
        },
    )

    assert response.status_code == 302
    task = db.session.query(Task).one()
    assert task.flat_id == flat.id
    assert task.created_by_id == member.id
    assert task.assignee_id == member.id
    assert task.title == "Odkurzyć salon"
    assert task.description == "Przed wizytą"
    assert task.due_date == date(2026, 11, 12)
    assert task.recurrence is Recurrence.NONE
    assert task.status is TaskStatus.OPEN

    pool_response = client.post(
        f"/flats/{flat.id}/tasks/new",
        data={
            "title": "Wynieść śmieci",
            "task_type_id": str(default_task_types[0].id),
            "due_date": "2026-11-13",
            "assignee_id": "pool",
        },
    )
    assert pool_response.status_code == 302
    assert db.session.query(Task).count() == 2
    assert db.session.query(Task).order_by(Task.id.desc()).first().assignee_id is None


def test_admin_can_assign_new_task_to_active_member(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    login(admin)

    response = client.post(
        f"/flats/{flat.id}/tasks/new",
        data={
            "title": "Posprzątać kuchnię",
            "task_type_id": str(default_task_types[0].id),
            "due_date": "2026-11-13",
            "assignee_id": str(member.id),
        },
    )

    assert response.status_code == 302
    assert db.session.query(Task).one().assignee_id == member.id


def test_author_can_edit_and_delete_own_task(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, author, other = make_user(), make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, author)
    add_member(flat, other)
    task = _task(flat, default_task_types[0], author, assignee_id=author.id)
    login(author)

    edited = client.post(
        f"/flats/{flat.id}/tasks/{task.id}/edit",
        data={
            "title": "Umyć podłogę",
            "description": "Dokładnie",
            "task_type_id": str(default_task_types[1].id),
            "due_date": "2026-11-15",
            "assignee_id": "pool",
        },
    )
    assert edited.status_code == 302
    assert task.title == "Umyć podłogę"
    assert task.task_type_id == default_task_types[1].id
    assert task.due_date == date(2026, 11, 15)
    assert task.assignee_id is None

    deleted = client.post(f"/flats/{flat.id}/tasks/{task.id}/delete")
    assert deleted.status_code == 302
    assert db.session.get(Task, task.id) is None


def test_admin_can_manage_other_members_task(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, author = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, author)
    task = _task(flat, default_task_types[0], author)
    login(admin)

    response = client.post(
        f"/flats/{flat.id}/tasks/{task.id}/edit",
        data={
            "title": "Umyć łazienkę",
            "task_type_id": str(default_task_types[1].id),
            "due_date": "2026-11-16",
            "assignee_id": str(author.id),
        },
    )

    assert response.status_code == 302
    assert task.title == "Umyć łazienkę"


@pytest.mark.security
def test_member_cannot_manage_another_authors_task(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, author, member = make_user(), make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, author)
    add_member(flat, member)
    task = _task(flat, default_task_types[0], author)
    login(member)

    assert client.get(f"/flats/{flat.id}/tasks/{task.id}/edit").status_code == 403
    assert client.post(f"/flats/{flat.id}/tasks/{task.id}/delete").status_code == 403
    assert db.session.get(Task, task.id) is not None


@pytest.mark.security
def test_task_routes_are_scoped_to_flat(
    client, login, make_user, make_flat, default_task_types
) -> None:
    owner, outsider = make_user(), make_user()
    flat = make_flat(admin=owner)
    task = _task(flat, default_task_types[0], owner)
    login(outsider)

    assert client.get(f"/flats/{flat.id}/tasks").status_code == 404
    assert client.get(f"/flats/{flat.id}/tasks/{task.id}/edit").status_code == 404
    assert client.post(f"/flats/{flat.id}/tasks/{task.id}/delete").status_code == 404


def test_member_can_open_task_list_and_admin_controls_are_visible(
    client, login, make_user, make_flat, default_task_types
) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    _task(flat, default_task_types[0], admin)
    login(admin)

    html = _list_section(client.get(f"/flats/{flat.id}"))

    assert "Odkurzyć salon" in html
    assert "Edytuj" in html
    assert "Usuń" in html


def test_task_list_filters(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    tasks = {
        "mine": _task(
            flat, default_task_types[0], admin,
            title="Moje otwarte", assignee_id=member.id, due_date=date.today() + timedelta(days=2),
        ),
        "pool": _task(
            flat, default_task_types[0], admin,
            title="Do wzięcia", assignee_id=None, due_date=date.today() + timedelta(days=3),
        ),
        "overdue": _task(
            flat, default_task_types[0], admin,
            title="Zaległe zadanie", assignee_id=member.id, due_date=date.today() - timedelta(days=1),
        ),
        "done": _task(
            flat, default_task_types[0], admin,
            title="Zakończone zadanie",
            assignee_id=member.id,
            status=TaskStatus.DONE,
            done_at=utcnow(),
        ),
        "other": _task(
            flat, default_task_types[0], admin,
            title="Przypisane adminowi", assignee_id=admin.id, due_date=date.today() + timedelta(days=1),
        ),
    }
    login(member)
    route = f"/flats/{flat.id}"

    for selected_filter, expected_titles in (
        ("mine", {"Moje otwarte", "Zaległe zadanie"}),
        ("pool", {"Do wzięcia"}),
        ("overdue", {"Zaległe zadanie"}),
        ("done", {"Zakończone zadanie"}),
    ):
        html = _list_section(client.get(route, query_string={"filter": selected_filter}))
        found = [task.title for task in tasks.values() if task.title in html]
        assert set(found) == expected_titles, f"{selected_filter}: {found}"

    all_html = _list_section(client.get(route, query_string={"filter": "all"}))
    assert all(task.title in all_html for task in tasks.values())


@pytest.mark.parametrize("route", ["/flats/{flat_id}/tasks?filter=unknown", "/flats/{flat_id}?filter=unknown"])
def test_task_list_rejects_unknown_filter(client, login, make_user, make_flat, route: str) -> None:
    user = make_user()
    flat = make_flat(admin=user)
    login(user)

    assert client.get(route.format(flat_id=flat.id)).status_code == 400


def test_old_task_list_address_leads_to_flat_page(client, login, make_user, make_flat) -> None:
    user = make_user()
    flat = make_flat(admin=user)
    login(user)

    filtered = client.get(f"/flats/{flat.id}/tasks", query_string={"filter": "pool"})
    everything = client.get(f"/flats/{flat.id}/tasks")

    assert filtered.status_code == 302
    assert filtered.headers["Location"].endswith(f"/flats/{flat.id}?filter=pool#zadania")
    assert everything.headers["Location"].endswith(f"/flats/{flat.id}#zadania")


@pytest.mark.security
def test_task_form_rejects_type_from_another_flat(
    client, login, make_user, make_flat, default_task_types
) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    foreign_flat = make_flat()
    foreign_type = TaskType(flat_id=foreign_flat.id, name="Obcy typ")
    db.session.add(foreign_type)
    db.session.commit()
    login(admin)

    response = client.post(
        f"/flats/{flat.id}/tasks/new",
        data={
            "title": "Niepoprawne zadanie",
            "task_type_id": str(foreign_type.id),
            "due_date": "2026-11-16",
            "assignee_id": "pool",
        },
    )

    assert response.status_code == 200
    assert "Wybierz prawidłową opcję." in response.get_data(as_text=True)
    assert db.session.query(Task).count() == 0


def test_done_task_cannot_be_edited_or_deleted(
    client, login, make_user, make_flat, default_task_types
) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    task = _task(
        flat, default_task_types[0], admin,
        assignee_id=admin.id, status=TaskStatus.DONE, done_at=utcnow(), done_by_id=admin.id,
    )
    login(admin)

    listing = _list_section(client.get(f"/flats/{flat.id}?filter=done"))
    assert task.title in listing
    assert "Edytuj" not in listing

    edit_page = client.get(f"/flats/{flat.id}/tasks/{task.id}/edit", follow_redirects=True)
    assert "Wykonanego zadania nie można zmienić ani usunąć." in edit_page.get_data(as_text=True)

    edited = client.post(
        f"/flats/{flat.id}/tasks/{task.id}/edit",
        data={
            "title": "Nowa nazwa",
            "task_type_id": str(default_task_types[0].id),
            "due_date": "2026-11-20",
            "assignee_id": "pool",
        },
    )
    assert edited.status_code == 302
    assert task.title == "Odkurzyć salon"
    assert task.assignee_id == admin.id

    deleted = client.post(f"/flats/{flat.id}/tasks/{task.id}/delete")
    assert deleted.status_code == 302
    assert db.session.get(Task, task.id) is not None


def _checkboxes(page: str, name: str) -> list[tuple[str, bool]]:
    """Pola wyboru w kolejności z formularza: (wartość, czy zaznaczone)."""
    fields = re.findall(rf'<input[^>]*name="{name}"[^>]*>', page)
    return [(re.search(r'value="([^"]*)"', field).group(1), bool(re.search(r"\bchecked\b", field))) for field in fields]


def _checked(boxes: list[tuple[str, bool]]) -> list[str]:
    """Wartości, które przeglądarka wyśle: zaznaczone pola w kolejności z formularza."""
    return [value for value, checked in boxes if checked]


def test_rotation_checkboxes_keep_saved_order_so_saving_again_changes_nothing(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    login(admin)
    client.post(
        f"/flats/{flat.id}/tasks/new",
        data=_series_form(default_task_types[0].id, rotation_member_ids=[str(member.id), str(admin.id)]),
    )
    template = db.session.query(Task).filter(Task.recurrence == Recurrence.WEEKLY).one()
    before = [o.assignee_id for o in _series_rows(template.id)]

    page = client.get(f"/flats/{flat.id}/tasks/{template.id}/edit").get_data(as_text=True)
    boxes = _checkboxes(page, "rotation_member_ids")
    response = client.post(
        f"/flats/{flat.id}/tasks/{template.id}/edit",
        data=_series_form(default_task_types[0].id, title="Łazienka", rotation_member_ids=_checked(boxes)),
    )

    assert boxes == [(str(member.id), True), (str(admin.id), True)]
    assert response.status_code == 302
    assert [o.assignee_id for o in _series_rows(template.id)] == before
    assert [m.user_id for m in template.rotation_members] == [member.id, admin.id]


def test_author_edit_form_shows_and_keeps_person_who_has_the_task(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, author, other = make_user(), make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, author)
    add_member(flat, other)
    task = _task(flat, default_task_types[0], author, assignee_id=other.id)
    login(author)

    page = client.get(f"/flats/{flat.id}/tasks/{task.id}/edit").get_data(as_text=True)
    response = client.post(
        f"/flats/{flat.id}/tasks/{task.id}/edit",
        data={
            "title": "Umyć okna",
            "task_type_id": str(default_task_types[0].id),
            "due_date": "2026-11-15",
            "assignee_id": str(other.id),
        },
    )

    assert f'selected value="{other.id}"' in page
    assert response.status_code == 302
    assert (task.title, task.assignee_id) == ("Umyć okna", other.id)


def test_author_edit_form_keeps_rotation_set_by_admin(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, author = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, author)
    login(author)
    client.post(f"/flats/{flat.id}/tasks/new", data=_series_form(default_task_types[0].id, assignee_id="pool"))
    template = db.session.query(Task).filter(Task.recurrence == Recurrence.WEEKLY).one()
    login(admin)
    client.post(
        f"/flats/{flat.id}/tasks/{template.id}/edit",
        data=_series_form(default_task_types[0].id, rotation_member_ids=[str(author.id), str(admin.id)]),
    )
    login(author)

    page = client.get(f"/flats/{flat.id}/tasks/{template.id}/edit").get_data(as_text=True)
    boxes = _checkboxes(page, "rotation_member_ids")
    response = client.post(
        f"/flats/{flat.id}/tasks/{template.id}/edit",
        data=_series_form(default_task_types[0].id, title="Łazienka", rotation_member_ids=_checked(boxes)),
    )

    assert 'selected value="rotation"' in page
    assert "Kolejkę z innymi osobami zmienia administrator." in page
    assert boxes == [(str(author.id), True), (str(admin.id), True)]
    assert response.status_code == 302
    db.session.expire_all()
    assert (template.title, template.assignment_mode) == ("Łazienka", AssignmentMode.ROTATION)
    assert [m.user_id for m in template.rotation_members] == [author.id, admin.id]


def _flash(client) -> str:
    """Odbiera komunikaty flash zapisane w sesji przez ostatnie żądanie."""
    with client.session_transaction() as session:
        messages = [message for _category, message in session.pop("_flashes", [])]
    return " ".join(messages)


def test_member_takes_task_from_pool_and_marks_it_done(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    task = _task(flat, default_task_types[0], admin, assignee_id=None)
    login(member)

    claimed = client.post(f"/flats/{flat.id}/tasks/{task.id}/claim", data={"filter": "pool"})
    assert claimed.status_code == 302
    assert claimed.headers["Location"].endswith(f"/flats/{flat.id}?filter=pool#zadania")
    assert "Zadanie jest Twoje." in _flash(client)
    assert task.assignee_id == member.id

    done = client.post(f"/flats/{flat.id}/tasks/{task.id}/done", data={"filter": "mine"})
    assert done.status_code == 302
    assert done.headers["Location"].endswith(f"/flats/{flat.id}?filter=mine#zadania")
    assert "Zadanie oznaczone jako wykonane." in _flash(client)
    assert task.status is TaskStatus.DONE
    assert task.done_by_id == member.id


def test_double_click_on_take_says_task_is_yours(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    task = _task(flat, default_task_types[0], admin, assignee_id=None)
    login(member)

    client.post(f"/flats/{flat.id}/tasks/{task.id}/claim")
    _flash(client)
    client.post(f"/flats/{flat.id}/tasks/{task.id}/claim")

    assert _flash(client) == "Zadanie jest Twoje."
    assert task.assignee_id == member.id


def test_task_actions_explain_why_nothing_changed(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    taken = _task(flat, default_task_types[0], admin, assignee_id=admin.id)
    pool = _task(flat, default_task_types[0], admin, title="Do wzięcia", assignee_id=None)
    login(member)

    client.post(f"/flats/{flat.id}/tasks/{taken.id}/claim")
    assert "Ktoś już wziął to zadanie." in _flash(client)
    assert taken.assignee_id == admin.id

    client.post(f"/flats/{flat.id}/tasks/{pool.id}/done")
    assert "Najpierw weź zadanie z puli." in _flash(client)
    assert pool.status is TaskStatus.OPEN

    client.post(f"/flats/{flat.id}/tasks/{pool.id}/claim")
    client.post(f"/flats/{flat.id}/tasks/{pool.id}/done")
    _flash(client)
    client.post(f"/flats/{flat.id}/tasks/{pool.id}/done")
    assert "To zadanie jest już wykonane." in _flash(client)


def test_unknown_filter_in_action_form_falls_back_to_all(
    client, login, make_user, make_flat, default_task_types
) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    task = _task(flat, default_task_types[0], admin, assignee_id=None)
    login(admin)

    response = client.post(f"/flats/{flat.id}/tasks/{task.id}/claim", data={"filter": "https://evil.example"})

    assert response.headers["Location"].endswith(f"/flats/{flat.id}#zadania")


def test_admin_assigns_task_to_member(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    task = _task(flat, default_task_types[0], admin, assignee_id=None)
    login(admin)

    response = client.post(f"/flats/{flat.id}/tasks/{task.id}/assign", data={"assignee_id": str(member.id)})

    assert response.status_code == 302
    assert "Przypisano zadanie." in _flash(client)
    assert task.assignee_id == member.id


@pytest.mark.security
def test_member_cannot_mark_another_members_task_done(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member, other = make_user(), make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    add_member(flat, other)
    task = _task(flat, default_task_types[0], admin, assignee_id=other.id)
    login(member)

    assert client.post(f"/flats/{flat.id}/tasks/{task.id}/done").status_code == 403
    assert task.status is TaskStatus.OPEN


@pytest.mark.security
def test_only_admin_assigns_and_only_to_active_member(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member, outsider = make_user(), make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    task = _task(flat, default_task_types[0], admin, assignee_id=None)

    login(member)
    assert client.post(
        f"/flats/{flat.id}/tasks/{task.id}/assign", data={"assignee_id": str(member.id)}
    ).status_code == 403

    login(admin)
    client.post(f"/flats/{flat.id}/tasks/{task.id}/assign", data={"assignee_id": str(outsider.id)})
    assert "Wybierz aktywnego członka tego mieszkania." in _flash(client)
    assert task.assignee_id is None


@pytest.mark.security
def test_task_actions_are_scoped_to_flat(
    client, login, make_user, make_flat, default_task_types
) -> None:
    owner, intruder = make_user(), make_user()
    flat = make_flat(admin=owner)
    own_flat = make_flat(admin=intruder)
    task = _task(flat, default_task_types[0], owner, assignee_id=None)
    login(intruder)

    for action in ("claim", "done", "assign"):
        assert client.post(f"/flats/{flat.id}/tasks/{task.id}/{action}").status_code == 404
        assert client.post(
            f"/flats/{own_flat.id}/tasks/{task.id}/{action}", data={"assignee_id": str(intruder.id)}
        ).status_code == 404
    assert task.assignee_id is None
    assert task.status is TaskStatus.OPEN


@pytest.mark.security
def test_task_actions_require_post_and_csrf_token(
    make_app, make_user, make_flat, default_task_types
) -> None:
    client = make_app(WTF_CSRF_ENABLED=True).test_client()
    admin = make_user()
    flat = make_flat(admin=admin)
    task = _task(flat, default_task_types[0], admin, assignee_id=None)
    with client.session_transaction() as session:
        session["_user_id"] = admin.session_token

    assert client.get(f"/flats/{flat.id}/tasks/{task.id}/claim").status_code == 405
    assert client.post(f"/flats/{flat.id}/tasks/{task.id}/claim").status_code == 400
    assert client.post(f"/flats/{flat.id}/tasks/{task.id}/done").status_code == 400
    assert task.assignee_id is None


def test_done_task_cannot_be_taken_or_reassigned(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    task = _task(
        flat, default_task_types[0], admin,
        assignee_id=admin.id, status=TaskStatus.DONE, done_at=utcnow(), done_by_id=admin.id,
    )
    login(admin)

    client.post(f"/flats/{flat.id}/tasks/{task.id}/claim")
    assert "To zadanie jest już wykonane." in _flash(client)

    client.post(f"/flats/{flat.id}/tasks/{task.id}/assign", data={"assignee_id": str(member.id)})
    assert "To zadanie jest już wykonane." in _flash(client)
    assert task.assignee_id == admin.id


def _series_form(task_type_id: int, **fields) -> dict:
    data = {
        "title": "Sprzątanie łazienki",
        "description": "",
        "task_type_id": str(task_type_id),
        "due_date": date.today().isoformat(),
        "recurrence": "weekly",
        "assignee_id": "rotation",
    }
    data.update(fields)
    return data


def _series_rows(template_id: int) -> list[Task]:
    db.session.expire_all()
    return (
        db.session.query(Task)
        .filter(Task.parent_task_id == template_id)
        .order_by(Task.occurrence_index)
        .all()
    )


def test_admin_creates_rotation_series_and_list_shows_occurrences(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    login(admin)

    response = client.post(
        f"/flats/{flat.id}/tasks/new",
        data=_series_form(default_task_types[0].id, rotation_member_ids=[str(member.id), str(admin.id)]),
    )

    assert response.status_code == 302
    assert "Dodano serię zadań." in _flash(client)
    template = db.session.query(Task).filter(Task.recurrence == Recurrence.WEEKLY).one()
    occurrences = _series_rows(template.id)
    assert [o.assignee_id for o in occurrences] == [member.id, admin.id, member.id, admin.id, member.id]
    listing = _list_section(client.get(f"/flats/{flat.id}"))
    assert listing.count('<div class="fm-task-title">Sprzątanie łazienki</div>') == len(occurrences)
    assert f"/flats/{flat.id}/tasks/{template.id}/edit" in listing


@pytest.mark.security
def test_member_cannot_create_rotation_series(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    login(member)

    response = client.post(
        f"/flats/{flat.id}/tasks/new",
        data=_series_form(default_task_types[0].id, rotation_member_ids=[str(member.id), str(admin.id)]),
    )

    assert response.status_code == 200
    assert db.session.query(Task).count() == 0


def test_series_is_edited_and_deleted_through_its_template(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    login(admin)
    client.post(
        f"/flats/{flat.id}/tasks/new",
        data=_series_form(default_task_types[0].id, assignee_id="pool", recurrence="daily"),
    )
    _flash(client)
    template = db.session.query(Task).filter(Task.recurrence == Recurrence.DAILY).one()
    template_id = template.id

    edit_page = client.get(f"/flats/{flat.id}/tasks/{template_id}/edit")
    assert edit_page.status_code == 200
    assert 'selected value="daily"' in edit_page.get_data(as_text=True)

    edited = client.post(
        f"/flats/{flat.id}/tasks/{template_id}/edit",
        data=_series_form(default_task_types[0].id, title="Wynieść śmieci", assignee_id="pool", recurrence="daily"),
    )
    assert edited.status_code == 302
    assert "Zapisano zmiany w serii." in _flash(client)
    assert {o.title for o in _series_rows(template_id)} == {"Wynieść śmieci"}

    deleted = client.post(f"/flats/{flat.id}/tasks/{template_id}/delete")
    assert deleted.status_code == 302
    assert "Usunięto serię." in _flash(client)
    assert db.session.query(Task).count() == 0


@pytest.mark.security
def test_single_occurrence_cannot_be_edited_or_deleted(
    client, login, make_user, make_flat, default_task_types
) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    login(admin)
    client.post(f"/flats/{flat.id}/tasks/new", data=_series_form(default_task_types[0].id, assignee_id="pool"))
    template = db.session.query(Task).filter(Task.recurrence == Recurrence.WEEKLY).one()
    occurrence = _series_rows(template.id)[0]

    assert client.get(f"/flats/{flat.id}/tasks/{occurrence.id}/edit").status_code == 404
    assert client.post(f"/flats/{flat.id}/tasks/{occurrence.id}/delete").status_code == 404
    assert db.session.get(Task, occurrence.id) is not None


def test_occurrence_from_pool_series_is_taken_and_marked_done(
    client, login, make_user, make_flat, add_member, default_task_types
) -> None:
    admin, member = make_user(), make_user()
    flat = make_flat(admin=admin)
    add_member(flat, member)
    login(admin)
    client.post(f"/flats/{flat.id}/tasks/new", data=_series_form(default_task_types[0].id, assignee_id="pool"))
    template = db.session.query(Task).filter(Task.recurrence == Recurrence.WEEKLY).one()
    occurrence_id = _series_rows(template.id)[0].id
    login(member)

    client.post(f"/flats/{flat.id}/tasks/{occurrence_id}/claim")
    client.post(f"/flats/{flat.id}/tasks/{occurrence_id}/done")

    occurrence = db.session.get(Task, occurrence_id)
    assert (occurrence.assignee_id, occurrence.status, occurrence.done_by_id) == (
        member.id, TaskStatus.DONE, member.id,
    )


def test_one_off_task_and_series_keep_their_kind_when_edited(
    client, login, make_user, make_flat, default_task_types
) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    task = _task(flat, default_task_types[0], admin, assignee_id=None)
    login(admin)

    response = client.post(
        f"/flats/{flat.id}/tasks/{task.id}/edit",
        data=_series_form(default_task_types[0].id, title="Nowa nazwa", assignee_id="pool"),
    )

    assert response.status_code == 200
    assert "Zadania jednorazowego nie można zmienić w serię." in response.get_data(as_text=True)
    assert task.title == "Odkurzyć salon"
