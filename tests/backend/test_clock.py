"""Bieżąca data w strefie czasowej aplikacji (terminy zadań, „zaległe”)."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from backend.core import clock
from backend.core import config as config_module

LATE_EVENING_UTC = datetime(2026, 12, 31, 23, 30, tzinfo=UTC)


def test_today_follows_application_timezone_after_utc_midnight(make_app) -> None:
    with make_app(APP_TIMEZONE="Europe/Warsaw").app_context():
        assert clock.today(now=LATE_EVENING_UTC) == date(2027, 1, 1)


def test_today_in_utc_stays_on_the_same_day(make_app) -> None:
    with make_app(APP_TIMEZONE="UTC").app_context():
        assert clock.today(now=LATE_EVENING_UTC) == date(2026, 12, 31)


def test_today_outside_application_uses_polish_time() -> None:
    summer_evening_utc = datetime(2026, 6, 30, 22, 30, tzinfo=UTC)

    assert clock.today(now=summer_evening_utc) == date(2026, 7, 1)


def test_default_timezone_is_polish(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_TIMEZONE", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pass@localhost:5432/flatmate")

    assert config_module.DevelopmentConfig().APP_TIMEZONE == "Europe/Warsaw"


def test_unknown_timezone_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_TIMEZONE", "Mars/Olympus")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pass@localhost:5432/flatmate")

    with pytest.raises(RuntimeError, match="APP_TIMEZONE"):
        config_module.DevelopmentConfig()
