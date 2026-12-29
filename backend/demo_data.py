"""Przykładowe dane do makiet: podgląd na stronie głównej i w /_ui.

To wyłącznie treść prezentacyjna; nie trafia do bazy. Kształt słowników
odpowiada parametrom komponentów w frontend/templates/components/
(avatar, task_item), więc makiety i prawdziwe ekrany używają tych samych
komponentów.
"""

from __future__ import annotations

from typing import Any

MEMBERS: list[dict[str, Any]] = [
    {"display_name": "Ola Nowak", "initials": "ON", "color_index": 0, "role": "admin"},
    {"display_name": "Kuba Wiśniewski", "initials": "KW", "color_index": 9, "role": "member"},
    {"display_name": "Marta Zając", "initials": "MZ", "color_index": 3, "role": "member"},
    {"display_name": "Piotr Lis", "initials": "PL", "color_index": 6, "role": "member"},
]

TASKS: list[dict[str, Any]] = [
    {
        "title": "Sprzątanie łazienki",
        "type": "Sprzątanie",
        "icon": "bi-droplet-half",
        "due": "Dziś",
        "status": "today",
        "mode": "rotation",
        "assignee": MEMBERS[0],
    },
    {
        "title": "Zakupy: środki czystości",
        "type": "Zakupy",
        "icon": "bi-basket2",
        "due": "Pt, 24 paź",
        "status": "pool",
        "mode": "pool",
        "assignee": None,
    },
    {
        "title": "Wyniesienie śmieci",
        "type": "Śmieci",
        "icon": "bi-trash3",
        "due": "Wczoraj",
        "status": "overdue",
        "mode": "fixed",
        "assignee": MEMBERS[1],
    },
    {
        "title": "Odkurzanie salonu",
        "type": "Sprzątanie",
        "icon": "bi-stars",
        "due": "Sob, 25 paź",
        "status": "upcoming",
        "mode": "rotation",
        "assignee": MEMBERS[2],
    },
    {
        "title": "Rozmrożenie lodówki",
        "type": "Kuchnia",
        "icon": "bi-snow",
        "due": "Pn, 20 paź",
        "status": "done",
        "mode": "fixed",
        "assignee": MEMBERS[3],
    },
]

WEEK: list[dict[str, Any]] = [
    {"day": "Pn", "date": 20, "events": [{"title": "Lodówka", "color": 6}]},
    {"day": "Wt", "date": 21, "events": []},
    {"day": "Śr", "date": 22, "events": [{"title": "Śmieci", "color": 9}], "today": True},
    {"day": "Cz", "date": 23, "events": [{"title": "Łazienka", "color": 0}]},
    {"day": "Pt", "date": 24, "events": [{"title": "Zakupy", "color": None}]},
    {"day": "So", "date": 25, "events": [{"title": "Salon", "color": 3}, {"title": "Pranie", "color": 0}]},
    {"day": "Nd", "date": 26, "events": []},
]


def demo_month() -> Any:
    """Makieta kalendarza miesiąca (components/calendar_month.html) na przykładowych danych."""
    from calendar import Calendar
    from datetime import date

    from backend.services.calendar_service import CalendarDay, CalendarEntry, CalendarMonth, MonthRef

    today = date(2026, 10, 22)
    events: dict[int, list[tuple[str, str, str, dict[str, Any] | None]]] = {
        5: [("Lodówka", "bi-snow", "done", MEMBERS[3])],
        12: [("Śmieci", "bi-trash3", "done", MEMBERS[1])],
        19: [("Łazienka", "bi-droplet-half", "overdue", MEMBERS[0])],
        22: [("Śmieci", "bi-trash3", "open", MEMBERS[1]), ("Zakupy", "bi-basket2", "pool", None)],
        24: [("Salon", "bi-stars", "open", MEMBERS[2])],
        29: [("Łazienka", "bi-droplet-half", "open", MEMBERS[1])],
        31: [("Łazienka", "bi-droplet-half", "planned", MEMBERS[2])],
    }
    weeks = [
        [
            CalendarDay(
                day=day,
                in_month=day.month == today.month,
                is_today=day == today,
                entries=[
                    CalendarEntry(title=title, icon=icon, status=status, assignee=person, task_id=None)
                    for title, icon, status, person in (events.get(day.day, []) if day.month == today.month else [])
                ],
            )
            for day in week
        ]
        for week in Calendar().monthdatescalendar(today.year, today.month)
    ]
    return CalendarMonth(month=MonthRef(2026, 10), weeks=weeks, previous=MonthRef(2026, 9), next=MonthRef(2026, 11))
