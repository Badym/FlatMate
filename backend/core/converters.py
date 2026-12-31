"""Konwertery parametrów w adresach URL."""

from __future__ import annotations

from typing import Any

from flask import Flask
from werkzeug.routing import IntegerConverter

# Największa wartość typu INTEGER w PostgreSQL, czyli największy możliwy identyfikator.
DATABASE_INTEGER_MAX = 2**31 - 1


class DatabaseIdConverter(IntegerConverter):
    """``<int:...>`` ograniczony do zakresu bazy: większa liczba daje 404, a nie błąd zapytania (500)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("max", DATABASE_INTEGER_MAX)
        super().__init__(*args, **kwargs)


def register_converters(app: Flask) -> None:
    """Musi działać przed rejestracją blueprintów, bo trasy wybierają konwerter w chwili dodania."""
    app.url_map.converters["int"] = DatabaseIdConverter
