"""Formularze zadań: zadanie jednorazowe albo seria cykliczna oraz przypisanie osoby."""

from __future__ import annotations

from flask_wtf import FlaskForm
from wtforms import (
    DateField,
    SelectField,
    SelectMultipleField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, InputRequired, Length, Optional, ValidationError
from wtforms.widgets import CheckboxInput, ListWidget

from backend.core import clock
from backend.core.constants import TASK_DESCRIPTION_MAX_LENGTH, TASK_TITLE_MAX_LENGTH
from backend.forms.auth_forms import no_null_character, strip_whitespace

# Wartość pola przypisania oznaczająca kolejkę rotacji zamiast jednej osoby.
ROTATION_CHOICE = "rotation"
POOL_CHOICE = "pool"

RECURRENCE_CHOICES = [
    ("none", "Jednorazowe"),
    ("daily", "Codziennie"),
    ("weekly", "Co tydzień"),
    ("monthly", "Co miesiąc"),
]


def validate_selected_choice(_form: FlaskForm, field: SelectField) -> None:
    if not any(str(value) == field.data for value, _label in field.choices):
        raise ValidationError("Wybierz prawidłową opcję.")


def validate_selected_choices(_form: FlaskForm, field: SelectMultipleField) -> None:
    allowed = {str(value) for value, _label in field.choices}
    if any(value not in allowed for value in field.data or []):
        raise ValidationError("Wybierz osoby z listy członków mieszkania.")


class TaskForm(FlaskForm):
    title = StringField(
        "Nazwa zadania",
        filters=[strip_whitespace],
        validators=[
            DataRequired(message="Podaj nazwę zadania."),
            no_null_character,
            Length(max=TASK_TITLE_MAX_LENGTH, message="Nazwa może mieć najwyżej 100 znaków."),
        ],
    )
    description = TextAreaField(
        "Opis",
        filters=[strip_whitespace],
        validators=[
            Optional(),
            no_null_character,
            Length(
                max=TASK_DESCRIPTION_MAX_LENGTH,
                message="Opis może mieć najwyżej 1000 znaków.",
            ),
        ],
    )
    task_type_id = SelectField(
        "Typ zadania",
        choices=[],
        validate_choice=False,
        validators=[
            InputRequired(message="Wybierz typ zadania."),
            validate_selected_choice,
        ],
    )
    due_date = DateField(
        "Termin",
        default=clock.today,
        validators=[DataRequired(message="Podaj termin zadania.")],
    )
    # Brak pola w żądaniu oznacza zadanie jednorazowe (wartość domyślna).
    recurrence = SelectField(
        "Powtarzanie",
        choices=RECURRENCE_CHOICES,
        default="none",
        validate_choice=False,
        validators=[validate_selected_choice],
    )
    assignee_id = SelectField(
        "Przypisanie",
        choices=[],
        validate_choice=False,
        validators=[
            InputRequired(message="Wybierz przypisanie."),
            validate_selected_choice,
        ],
    )
    rotation_member_ids = SelectMultipleField(
        "Osoby w rotacji",
        choices=[],
        validate_choice=False,
        validators=[validate_selected_choices],
        widget=ListWidget(prefix_label=False),
        option_widget=CheckboxInput(),
    )
    submit = SubmitField()


class AssignTaskForm(FlaskForm):
    """Przypisanie zadania przez admina; lista wyboru to aktywni członkowie mieszkania."""

    assignee_id = SelectField(
        "Osoba",
        choices=[],
        validate_choice=False,
        validators=[
            InputRequired(message="Wybierz osobę."),
            validate_selected_choice,
        ],
    )
    submit = SubmitField("Przypisz")
