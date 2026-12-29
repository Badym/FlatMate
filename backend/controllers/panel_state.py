"""Zapamiętany stan zwijanych paneli (components/panel.html).

Skrypt js/components/panel.js zapisuje wybór użytkownika w ciasteczku ``fm_panels``
(np. ``calendar:1|members:0``), a szablon pyta ``panel_open(nazwa, domyślnie)`` przy
renderowaniu, więc panel od razu przychodzi zwinięty albo rozwinięty.

Ciasteczko to tylko preferencja widoku, nie dane: nic z niego nie trafia do HTML poza
wartością prawda/fałsz, błędne wpisy są pomijane, a za długie ciasteczko w całości.
"""

from __future__ import annotations

import re

from flask import has_request_context, request

PANEL_COOKIE = "fm_panels"
PANEL_COOKIE_MAX_LENGTH = 200
PANEL_NAME = re.compile(r"[a-z]+")


def saved_panels(cookie: str | None) -> dict[str, bool]:
    """Wybory z ciasteczka: ``"calendar:1|members:0"`` → ``{"calendar": True, "members": False}``."""
    if not cookie or len(cookie) > PANEL_COOKIE_MAX_LENGTH:
        return {}
    saved: dict[str, bool] = {}
    for entry in cookie.split("|"):
        name, _, value = entry.partition(":")
        if PANEL_NAME.fullmatch(name) and value in ("0", "1"):
            saved[name] = value == "1"
    return saved


def panel_open(name: str, default: bool = True) -> bool:
    """Czy panel ``name`` wyrenderować otwarty: zapisany wybór użytkownika, a bez niego ``default``."""
    if not has_request_context():
        return default
    return saved_panels(request.cookies.get(PANEL_COOKIE)).get(name, default)
