"""Bieżąca data w strefie czasowej aplikacji.

Terminy zadań to daty bez godziny (D-17). „Dziś” i „zaległe” liczymy w strefie
mieszkańców (domyślnie Europe/Warsaw), a nie w UTC serwera, żeby zadanie nie
stawało się zaległe o pierwszej w nocy czasu polskiego.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from flask import current_app, has_app_context

from backend.core.config import DEFAULT_TIMEZONE


def timezone() -> ZoneInfo:
    name = current_app.config.get("APP_TIMEZONE", DEFAULT_TIMEZONE) if has_app_context() else DEFAULT_TIMEZONE
    return ZoneInfo(name)


def today(now: datetime | None = None) -> date:
    """Dzisiejsza data w strefie aplikacji; ``now`` (ze strefą) służy testom."""
    moment = now if now is not None else datetime.now(UTC)
    return moment.astimezone(timezone()).date()
