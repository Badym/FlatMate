"""Komponenty i filtry szablonów używane przez strony z prawdziwymi danymi."""

from __future__ import annotations

from datetime import date

import pytest
from flask import render_template_string

from backend.controllers import due_label, plural_pl
from backend.models import User


@pytest.mark.parametrize(
    ("count", "expected"),
    [(0, "zadań"), (1, "zadanie"), (2, "zadania"), (4, "zadania"), (5, "zadań"), (12, "zadań"), (14, "zadań"), (22, "zadania"), (25, "zadań"), (104, "zadania")],
)
def test_polish_plural(count: int, expected: str) -> None:
    assert plural_pl(count, "zadanie", "zadania", "zadań") == expected


@pytest.mark.parametrize(
    ("display_name", "initials"),
    [("Ola Nowak", "ON"), ("kuba", "KU"), ("Łucja Żak-Ślęzak", "ŁŻ"), ("X", "X"), ("   ", "?")],
)
def test_user_initials(display_name: str, initials: str) -> None:
    assert User(display_name=display_name).initials == initials


def _avatar(app, member) -> str:
    with app.test_request_context():
        return render_template_string(
            '{% from "components/avatar.html" import avatar %}{{ avatar(member, "sm") }}', member=member
        )


def test_avatar_shows_initials_in_user_color(app) -> None:
    html = _avatar(app, User(display_name="Ola Nowak", color_index=3))

    assert 'class="fm-avatar fm-avatar-sm u-color-3"' in html
    assert ">ON<" in html


def test_avatar_shows_uploaded_image(app) -> None:
    html = _avatar(app, User(display_name="Ola", color_index=0, avatar_filename="a" * 32 + ".png"))

    assert '<img class="fm-avatar fm-avatar-img fm-avatar-sm"' in html
    assert 'src="/static/uploads/avatars/' + "a" * 32 + '.png"' in html


def test_avatar_without_person_is_empty_slot(app) -> None:
    assert "fm-avatar-empty" in _avatar(app, None)


def test_navbar_for_logged_in_user(client, login, make_user) -> None:
    login(make_user(display_name="Ola Nowak"))

    html = client.get("/flats").get_data(as_text=True)

    assert "Ola Nowak" in html
    assert 'action="/logout"' in html
    assert 'href="/flats"' in html
    assert ">Zaloguj się<" not in html


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 12, 7), "Dziś"),
        (date(2026, 12, 8), "Jutro"),
        (date(2026, 12, 6), "Wczoraj"),
        (date(2026, 12, 11), "Pt, 11 gru"),
        (date(2027, 1, 15), "Pt, 15 sty 2027"),
    ],
)
def test_due_label(day: date, expected: str) -> None:
    assert due_label(day, date(2026, 12, 7)) == expected


def _render(app, source: str, **context) -> str:
    with app.test_request_context():
        return render_template_string(source, **context)


def test_task_item_shows_person_and_actions_from_caller(app) -> None:
    task = {
        "title": "Umyć okna", "icon": "bi-stars", "due": "Dziś", "status": "today",
        "mode": "once", "assignee": User(display_name="Ola Nowak", color_index=2),
    }

    html = _render(
        app,
        '{% from "components/task_item.html" import task_item %}'
        '{% call task_item(task) %}<button class="akcja">Wykonane</button>{% endcall %}',
        task=task,
    )

    assert "Umyć okna" in html
    assert "Jednorazowe" in html
    assert "u-color-2" in html
    assert '<button class="akcja">Wykonane</button>' in html


def _december(person: User):
    from backend.services.calendar_service import CalendarDay, CalendarEntry, CalendarMonth, MonthRef

    today = CalendarDay(
        date(2026, 12, 7), True, True,
        [
            CalendarEntry("Sprzątanie", "bi-stars", "planned", person, None),
            CalendarEntry("Pranie", "bi-stars", "done", person, 5),
            CalendarEntry("Zakupy", "bi-basket2", "pool", None, 6),
        ],
    )
    outside = CalendarDay(date(2026, 11, 30), False, False, [])
    return CalendarMonth(MonthRef(2026, 12), [[outside] + [today] * 6], MonthRef(2026, 11), None)


def test_calendar_month_marks_planned_done_and_pool_entries(app) -> None:
    month = _december(User(display_name="Ola Nowak", color_index=3))

    html = _render(
        app,
        '{% from "components/calendar_month.html" import calendar_month %}{{ calendar_month(month, 1, "pool") }}',
        month=month,
    )

    assert "grudzień 2026" in html
    assert "fm-event-planned" in html and "planowane" in html
    assert "fm-event-done" in html and "fm-event-pool" in html
    assert "u-color-3" in html
    assert "is-today" in html and "is-outside" in html
    assert 'aria-label="Poprzedni miesiąc"' in html
    assert 'aria-label="Następny miesiąc"' not in html
    assert "month=2026-11" in html and "filter=pool" in html
    assert "fm-month-legend" not in html


def test_calendar_month_in_panel_has_caption_legend_and_anchor(app) -> None:
    month = _december(User(display_name="Ola Nowak", color_index=3))

    html = _render(
        app,
        '{% from "components/calendar_month.html" import calendar_month %}'
        '{{ calendar_month(month, 1, title=false, legend=true, anchor="kalendarz") }}',
        month=month,
    )

    assert 'id="calendar-title"' not in html
    assert '<caption class="visually-hidden">grudzień 2026</caption>' in html
    assert 'aria-label="Legenda kalendarza"' in html and "do zrobienia (kolor osoby)" in html
    assert "month=2026-11#kalendarz" in html


def test_task_group_title_and_row_without_status_badge(app) -> None:
    task = {
        "title": "Umyć okna", "icon": "bi-stars", "due": "Wczoraj", "status": "overdue",
        "mode": "once", "assignee": User(display_name="Ola Nowak", color_index=2),
    }

    html = _render(
        app,
        '{% from "components/task_item.html" import task_item, task_group_title %}'
        '{{ task_group_title("overdue", 2) }}{{ task_item(task, show_status=False) }}',
        task=task,
    )

    assert '<h3 class="fm-task-group-title fm-task-group-overdue">' in html
    assert '<span class="fm-task-group-count">2</span>' in html
    assert html.count("Zaległe") == 1
    assert "fm-task-overdue" in html


PANEL = (
    '{% from "components/panel.html" import panel %}'
    '{% set meta %}<span class="dodatek">awatary</span>{% endset %}'
    '{% call panel("members", "Członkowie", "bi-people", anchor="czlonkowie", default_open=false,'
    ' count=3, subtitle="Administrator: Ola", meta=meta) %}<p>Lista osób</p>{% endcall %}'
)


def test_panel_renders_header_and_content(app) -> None:
    html = _render(app, PANEL)

    assert '<section class="fm-card fm-panel" id="czlonkowie" aria-labelledby="panel-members-title">' in html
    assert '<details class="fm-panel-details" data-fm-panel="members">' in html
    assert '<h2 class="fm-panel-title" id="panel-members-title">Członkowie</h2>' in html
    assert '<span class="fm-badge">3</span>' in html
    assert '<span class="fm-panel-subtitle">Administrator: Ola</span>' in html
    assert '<span class="fm-panel-meta"><span class="dodatek">awatary</span></span>' in html
    assert "<p>Lista osób</p>" in html


def test_panel_opens_as_user_left_it(app) -> None:
    with app.test_request_context(headers={"Cookie": "fm_panels=members:1"}):
        html = render_template_string(PANEL)

    assert '<details class="fm-panel-details" data-fm-panel="members" open>' in html


def test_forced_panel_stays_open_and_heading_level_is_configurable(app) -> None:
    source = (
        '{% from "components/panel.html" import panel %}'
        '{% call panel("tasks", "Zadania", "bi-list-check", force_open=true, level=3) %}…{% endcall %}'
    )
    with app.test_request_context(headers={"Cookie": "fm_panels=tasks:0"}):
        html = render_template_string(source)

    assert '<details class="fm-panel-details" data-fm-panel="tasks" open>' in html
    assert '<h3 class="fm-panel-title" id="panel-tasks-title">Zadania</h3>' in html
