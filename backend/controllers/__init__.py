"""Warstwa kontrolerów: endpointy HTTP pogrupowane w blueprinty.

Kontroler przyjmuje żądanie, waliduje formularz, wywołuje serwis i wybiera
szablon. Nie zawiera logiki biznesowej ani zapytań do bazy.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from flask import Flask

from backend.controllers import (
    auth_controller,
    flats_controller,
    main_controller,
    profile_controller,
    tasks_controller,
    ui_controller,
)
from backend.controllers.error_controller import register_error_handlers
from backend.controllers.panel_state import panel_open
from backend.services.task_status import display_status

SHORT_WEEKDAYS = ("Pn", "Wt", "Śr", "Cz", "Pt", "So", "Nd")
SHORT_MONTHS = ("sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru")


def register_controllers(app: Flask) -> None:
    app.register_blueprint(main_controller.bp)
    app.register_blueprint(auth_controller.bp)
    app.register_blueprint(flats_controller.bp)
    app.register_blueprint(flats_controller.join_bp)
    app.register_blueprint(profile_controller.bp)
    app.register_blueprint(tasks_controller.bp)
    if app.config["ENABLE_UI_PREVIEW"]:
        app.register_blueprint(ui_controller.bp)
    register_error_handlers(app)

    app.add_template_filter(plural_pl, "plural")
    app.add_template_filter(due_label, "due_label")
    app.add_template_global(display_status, "task_status")
    app.add_template_global(panel_open, "panel_open")

    @app.context_processor
    def inject_template_globals() -> dict[str, object]:
        return {"current_year": datetime.now(UTC).year}


def plural_pl(count: int, one: str, few: str, many: str) -> str:
    """Polska odmiana po liczebniku: 1 zadanie, 2–4 zadania, 5 zadań, 22 zadania, 12 zadań."""
    if count == 1:
        return one
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return few
    return many


def due_label(day: date, today: date) -> str:
    """Krótki termin zadania: „Dziś”, „Jutro”, „Wczoraj” albo „Pt, 11 gru” (z rokiem, gdy inny)."""
    offset = (day - today).days
    if offset == 0:
        return "Dziś"
    if offset == 1:
        return "Jutro"
    if offset == -1:
        return "Wczoraj"
    label = f"{SHORT_WEEKDAYS[day.weekday()]}, {day.day} {SHORT_MONTHS[day.month - 1]}"
    return label if day.year == today.year else f"{label} {day.year}"
