"""Zapamiętany stan zwijanych paneli: odczyt ciasteczka fm_panels zapisywanego przez panel.js."""

from __future__ import annotations

import pytest

from backend.controllers.panel_state import PANEL_COOKIE, panel_open, saved_panels


def test_saved_panels_reads_user_choices() -> None:
    assert saved_panels("calendar:0|members:1") == {"calendar": False, "members": True}


@pytest.mark.security
@pytest.mark.parametrize(
    "cookie",
    [None, "", "calendar", "calendar:2", "Calendar:1", "kal3ndarz:1", '"><script>alert(1)</script>:1', "members:1|" + "x:1|" * 60],
    ids=["brak", "puste", "bez-wartosci", "zla-wartosc", "wielka-litera", "cyfra", "html", "za-dlugie"],
)
def test_saved_panels_skips_unexpected_values(cookie: str | None) -> None:
    assert saved_panels(cookie) == {}


def test_panel_open_prefers_saved_choice_over_default(app) -> None:
    with app.test_request_context(headers={"Cookie": f"{PANEL_COOKIE}=calendar:0|members:1"}):
        assert panel_open("calendar", default=True) is False
        assert panel_open("members", default=False) is True
        assert panel_open("tasks", default=True) is True


def test_panel_open_outside_request_uses_default() -> None:
    assert panel_open("calendar", default=False) is False
