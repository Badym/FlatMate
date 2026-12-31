"""Dane, których nie wyśle przeglądarka, ale wyśle skaner DAST: odpowiedź to błąd formularza albo 404, nigdy 500."""

from __future__ import annotations

from datetime import date

import pytest
from flask import Flask
from werkzeug.routing import IntegerConverter

from backend.core.converters import DATABASE_INTEGER_MAX
from backend.core.extensions import db
from backend.models import Flat, Task, User

pytestmark = pytest.mark.security

NULL_CHARACTER_MESSAGE = "Usuń niedozwolony znak z tekstu."


def _task_data(task_type, **changes: str) -> dict[str, str]:
    data = {
        "title": "Odkurzyć salon",
        "description": "",
        "task_type_id": str(task_type.id),
        "due_date": "2026-11-12",
        "assignee_id": "pool",
    }
    return data | changes


def _assert_form_error(response) -> None:
    assert response.status_code == 200
    assert NULL_CHARACTER_MESSAGE in response.get_data(as_text=True)


def test_null_character_in_registration_name(client, app_ctx, test_password) -> None:
    response = client.post(
        "/register",
        data={
            "display_name": "Ola\x00",
            "email": "ola@example.com",
            "password": test_password,
            "password_confirm": test_password,
        },
    )

    _assert_form_error(response)
    assert db.session.query(User).count() == 0


@pytest.mark.parametrize("path", ["/login", "/register"])
def test_null_character_in_email(client, app_ctx, test_password, path: str) -> None:
    response = client.post(
        path,
        data={
            "display_name": "Ola",
            "email": "ola\x00@example.com",
            "password": test_password,
            "password_confirm": test_password,
        },
    )

    assert response.status_code == 200
    assert "Podaj poprawny adres e-mail." in response.get_data(as_text=True)


def test_null_character_in_profile_name(client, login, make_user) -> None:
    user = make_user(display_name="Ola")
    login(user)

    response = client.post("/profile", data={"profile-display_name": "O\x00la", "profile-color_index": "1"})

    _assert_form_error(response)
    db.session.refresh(user)
    assert user.display_name == "Ola"


def test_null_character_in_flat_name(client, login, make_user) -> None:
    login(make_user())

    response = client.post("/flats/new", data={"name": "Dom\x00"})

    _assert_form_error(response)
    assert db.session.query(Flat).count() == 0


@pytest.mark.parametrize("field", ["title", "description"])
@pytest.mark.parametrize("recurrence", ["none", "weekly"])
def test_null_character_in_new_task(
    client, login, make_user, make_flat, default_task_types, field: str, recurrence: str
) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    login(admin)

    response = client.post(
        f"/flats/{flat.id}/tasks/new",
        data=_task_data(default_task_types[0], recurrence=recurrence, **{field: "tekst\x00"}),
    )

    _assert_form_error(response)
    assert db.session.query(Task).count() == 0


@pytest.mark.parametrize("field", ["title", "description"])
def test_null_character_in_edited_task(client, login, make_user, make_flat, default_task_types, field: str) -> None:
    admin = make_user()
    flat = make_flat(admin=admin)
    task = Task(
        flat=flat,
        task_type=default_task_types[0],
        created_by=admin,
        title="Odkurzyć salon",
        due_date=date(2026, 11, 12),
    )
    db.session.add(task)
    db.session.commit()
    login(admin)

    response = client.post(
        f"/flats/{flat.id}/tasks/{task.id}/edit", data=_task_data(default_task_types[0], **{field: "tekst\x00"})
    )

    _assert_form_error(response)
    db.session.refresh(task)
    assert task.title == "Odkurzyć salon"


def test_every_id_in_url_is_limited_to_database_range(app: Flask, client) -> None:
    """Obejmuje też trasy dodane w przyszłości, bo lista pochodzi z mapy adresów."""
    checked = 0
    for rule in app.url_map.iter_rules():
        id_names = [name for name, converter in rule._converters.items() if isinstance(converter, IntegerConverter)]
        for too_big in id_names:
            values = {name: DATABASE_INTEGER_MAX + 1 if name == too_big else 1 for name in id_names}
            url = rule.rule
            for name, value in values.items():
                url = url.replace(f"<int:{name}>", str(value))
            assert "<" not in url, url
            for method in rule.methods - {"HEAD", "OPTIONS"}:
                assert client.open(url, method=method).status_code == 404, f"{method} {url}"
                checked += 1

    assert checked > 0


def test_largest_database_id_is_a_normal_not_found(client, login, make_user) -> None:
    login(make_user())

    assert client.get(f"/flats/{DATABASE_INTEGER_MAX}").status_code == 404


def test_error_page_works_after_failed_database_write(app: Flask, client, login, make_user) -> None:
    app.config["PROPAGATE_EXCEPTIONS"] = False

    @app.get("/failed-write")
    def failed_write() -> str:
        db.session.add(Flat(name="Dom\x00"))
        db.session.commit()
        return "zapisano"

    login(make_user(display_name="Ola"))

    response = client.get("/failed-write")

    assert response.status_code == 500
    html = response.get_data(as_text=True)
    assert "Coś poszło nie tak" in html
    assert "psycopg" not in html
    assert client.get("/flats").status_code == 200
