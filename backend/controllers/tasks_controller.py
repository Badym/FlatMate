"""Trasy zadań: lista, zadania jednorazowe i serie, „Biorę”, „Wykonane” i przypisanie osoby."""

from __future__ import annotations

from typing import NamedTuple, TypedDict

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from flask_login import current_user
from werkzeug.wrappers import Response

from backend.core import clock
from backend.forms.task_forms import POOL_CHOICE, ROTATION_CHOICE, AssignTaskForm, TaskForm
from backend.models import AssignmentMode, Recurrence, Task
from backend.security.access import flat_admin_required, flat_member_required
from backend.services.calendar_service import InvalidMonth, parse_month
from backend.services.recurrence_service import RecurrenceService
from backend.services.task_service import (
    ASSIGNEE_NOT_MEMBER_MESSAGE,
    InvalidTaskData,
    TaskAlreadyClaimed,
    TaskAlreadyDone,
    TaskNotAssigned,
    TaskNotFound,
    TaskPermissionDenied,
    TaskService,
)

bp = Blueprint("tasks", __name__, url_prefix="/flats/<int:flat_id>/tasks")

TASK_DONE_MESSAGE = "Wykonanego zadania nie można zmienić ani usunąć."
TASK_CLAIMED_MESSAGE = "Zadanie jest Twoje."
TASK_TAKEN_MESSAGE = "Ktoś już wziął to zadanie."
TASK_MARKED_DONE_MESSAGE = "Zadanie oznaczone jako wykonane."
TASK_ALREADY_DONE_MESSAGE = "To zadanie jest już wykonane."
TASK_NOT_ASSIGNED_MESSAGE = "Najpierw weź zadanie z puli."
TASK_ASSIGNED_MESSAGE = "Przypisano zadanie."
ROTATION_ONE_OFF_MESSAGE = "Rotacja jest dostępna tylko dla zadań cyklicznych."
ONE_OFF_KIND_MESSAGE = "Zadania jednorazowego nie można zmienić w serię."
SERIES_KIND_MESSAGE = "Serii nie można zmienić w zadanie jednorazowe."
SERIES_DELETED_MESSAGE = "Usunięto serię. Wykonane zadania zostały w historii."


class TaskFormData(TypedDict):
    title: str
    description: str
    task_type_id: int


class Assignment(NamedTuple):
    mode: AssignmentMode
    assignee_id: int | None
    rotation_member_ids: list[int]


def _service() -> TaskService:
    return TaskService()


def _stored_assignment(task: Task | None) -> Assignment | None:
    """Przypisanie zapisane w edytowanym zadaniu albo serii (kolejka rotacji w zapisanej kolejności)."""
    if task is None:
        return None
    if task.is_template and task.assignment_mode is AssignmentMode.ROTATION:
        return Assignment(
            AssignmentMode.ROTATION, None, [member.user_id for member in task.rotation_members]
        )
    if task.assignee_id is None:
        return Assignment(AssignmentMode.POOL, None, [])
    return Assignment(AssignmentMode.FIXED, task.assignee_id, [])


def _prepare_form(form: TaskForm, flat_id: int, task: Task | None = None) -> TaskForm:
    """Listy wyboru tylko z tego mieszkania (D-8).

    Członek przypisuje sobie albo do puli, a rotację z innymi ustawia admin. Przy edycji
    listy zawierają też zapisane przypisanie (np. ustawione przez admina albo „Biorę”),
    żeby formularz je pokazał i zapis bez zmian go nie kasował; serwis przepuszcza je
    tylko niezmienione. Osoby w rotacji są w zapisanej kolejności, bo kolejność
    zaznaczonych pól to kolejka rotacji.
    """
    service = _service()
    form.task_type_id.choices = [
        ("", "Wybierz typ"),
        *((str(task_type.id), task_type.name) for task_type in service.list_task_types(flat_id)),
    ]
    member_choices = service.member_choices(flat_id)
    names = dict(member_choices)
    stored = _stored_assignment(task)
    stored_rotation = stored.rotation_member_ids if stored else []
    is_admin = g.membership.is_admin
    if is_admin:
        assignable = set(names)
        rotation_people = set(names)
    else:
        assignable = {current_user.id}
        if stored is not None and stored.assignee_id is not None:
            assignable.add(stored.assignee_id)
        rotation_people = {current_user.id, *stored_rotation}
    offers_rotation = is_admin or bool(stored_rotation)
    form.assignee_id.choices = [
        (POOL_CHOICE, "Do puli"),
        *([(ROTATION_CHOICE, "Rotacja: kolejno osoby zaznaczone niżej")] if offers_rotation else []),
        *((str(member_id), name) for member_id, name in member_choices if member_id in assignable),
    ]
    rotation_order = [member_id for member_id in stored_rotation if member_id in names]
    rotation_order += [member_id for member_id in names if member_id not in rotation_order]
    form.rotation_member_ids.choices = [
        (str(member_id), names[member_id]) for member_id in rotation_order if member_id in rotation_people
    ]
    return form


def _render_form(flat_id: int, form: TaskForm, *, task: Task | None = None) -> str:
    _prepare_form(form, flat_id, task)
    offers_rotation = any(value == ROTATION_CHOICE for value, _label in form.assignee_id.choices)
    return render_template(
        "pages/tasks/form.html",
        flat=g.flat,
        form=form,
        task=task,
        can_rotate=offers_rotation,
        is_admin=g.membership.is_admin,
    )


def _prefill(form: TaskForm, task: Task) -> None:
    form.task_type_id.data = str(task.task_type_id)
    form.recurrence.data = task.recurrence.value
    if task.is_template and task.assignment_mode is AssignmentMode.ROTATION:
        form.assignee_id.data = ROTATION_CHOICE
    elif task.assignee_id is None:
        form.assignee_id.data = POOL_CHOICE
    else:
        form.assignee_id.data = str(task.assignee_id)
    form.rotation_member_ids.data = [str(member.user_id) for member in task.rotation_members]


def _common_values(form: TaskForm) -> TaskFormData:
    return {
        "title": form.title.data,
        "description": form.description.data or "",
        "task_type_id": int(form.task_type_id.data),
    }


def _assignment(form: TaskForm) -> Assignment:
    value = form.assignee_id.data
    if value == POOL_CHOICE:
        return Assignment(AssignmentMode.POOL, None, [])
    if value == ROTATION_CHOICE:
        return Assignment(
            AssignmentMode.ROTATION, None, [int(member_id) for member_id in form.rotation_member_ids.data or []]
        )
    return Assignment(AssignmentMode.FIXED, int(value), [])


def _save_task(form: TaskForm, flat_id: int, task: Task | None) -> str:
    """Zapisuje formularz jako zadanie jednorazowe albo serię; zwraca komunikat po sukcesie.

    Rodzaj zadania nie zmienia się przy edycji: jednorazowe zostaje jednorazowym, a seria serią.
    """
    recurrence = Recurrence(form.recurrence.data)
    assignment = _assignment(form)
    common = _common_values(form)
    is_admin = g.membership.is_admin
    if task is not None and task.is_template != (recurrence is not Recurrence.NONE):
        raise InvalidTaskData("recurrence", SERIES_KIND_MESSAGE if task.is_template else ONE_OFF_KIND_MESSAGE)

    if recurrence is Recurrence.NONE:
        if assignment.mode is AssignmentMode.ROTATION:
            raise InvalidTaskData("assignee_id", ROTATION_ONE_OFF_MESSAGE)
        if task is None:
            _service().create_one_off(
                flat_id, current_user.id, is_admin,
                **common, due_date=form.due_date.data, assignee_id=assignment.assignee_id,
            )
            return "Dodano zadanie."
        _service().update_one_off(
            flat_id, task.id, current_user.id, is_admin,
            **common, due_date=form.due_date.data, assignee_id=assignment.assignee_id,
        )
        return "Zapisano zmiany w zadaniu."

    series = {
        **common,
        "start_date": form.due_date.data,
        "recurrence": recurrence,
        "assignment_mode": assignment.mode,
        "assignee_id": assignment.assignee_id,
        "rotation_member_ids": assignment.rotation_member_ids,
        "today": clock.today(),
    }
    if task is None:
        RecurrenceService().create_series(flat_id, current_user.id, is_admin, **series)
        return "Dodano serię zadań."
    RecurrenceService().update_series(flat_id, task.id, current_user.id, is_admin, **series)
    return "Zapisano zmiany w serii."


def _add_task_error(form: TaskForm, error: InvalidTaskData) -> None:
    getattr(form, error.field).errors.append(str(error))


@bp.get("")
@flat_member_required
def index(flat_id: int) -> Response:
    """Dawny adres listy: lista zadań jest teraz na stronie mieszkania."""
    list_filter = request.args.get("filter", "all")
    if list_filter not in TaskService.LIST_FILTERS:
        abort(400)
    return redirect(flat_page_url(flat_id, list_filter=list_filter))


@bp.route("/new", methods=["GET", "POST"])
@flat_member_required
def create(flat_id: int) -> str | Response:
    form = _prepare_form(TaskForm(), flat_id)
    if not form.is_submitted() and not form.assignee_id.data:
        form.assignee_id.data = str(current_user.id)
    if form.validate_on_submit():
        try:
            message = _save_task(form, flat_id, task=None)
        except InvalidTaskData as exc:
            _add_task_error(form, exc)
        else:
            flash(message, "success")
            return redirect(flat_page_url(flat_id))
    return _render_form(flat_id, form)


@bp.route("/<int:task_id>/edit", methods=["GET", "POST"])
@flat_member_required
def edit(flat_id: int, task_id: int) -> str | Response:
    """Edycja zadania jednorazowego albo całej serii; pojedyncze wystąpienie daje 404."""
    try:
        task = _service().get_editable(flat_id, task_id, current_user.id, g.membership.is_admin)
    except TaskNotFound:
        abort(404)
    except TaskPermissionDenied:
        abort(403)
    except TaskAlreadyDone:
        flash(TASK_DONE_MESSAGE, "warning")
        return redirect(flat_page_url(flat_id))

    form = TaskForm(obj=task)
    _prepare_form(form, flat_id, task)
    if not form.is_submitted():
        _prefill(form, task)
    if form.validate_on_submit():
        try:
            message = _save_task(form, flat_id, task)
        except TaskNotFound:
            abort(404)
        except TaskPermissionDenied:
            abort(403)
        except TaskAlreadyDone:
            flash(TASK_DONE_MESSAGE, "warning")
            return redirect(flat_page_url(flat_id))
        except InvalidTaskData as exc:
            _add_task_error(form, exc)
        else:
            flash(message, "success")
            return redirect(flat_page_url(flat_id))
    return _render_form(flat_id, form, task=task)


@bp.post("/<int:task_id>/delete")
@flat_member_required
def delete(flat_id: int, task_id: int) -> Response:
    """Usuwa zadanie jednorazowe albo całą serię (wykonane wystąpienia zostają)."""
    service = _service()
    is_admin = g.membership.is_admin
    try:
        task = service.get_editable(flat_id, task_id, current_user.id, is_admin)
        if task.is_template:
            RecurrenceService().delete_series(flat_id, task_id, current_user.id, is_admin)
            message = SERIES_DELETED_MESSAGE
        else:
            service.delete_one_off(flat_id, task_id, current_user.id, is_admin)
            message = "Usunięto zadanie."
    except TaskNotFound:
        abort(404)
    except TaskPermissionDenied:
        abort(403)
    except TaskAlreadyDone:
        flash(TASK_DONE_MESSAGE, "warning")
        return redirect(flat_page_url(flat_id))
    flash(message, "info")
    return redirect(flat_page_url(flat_id))


@bp.post("/<int:task_id>/claim")
@flat_member_required
def claim(flat_id: int, task_id: int) -> Response:
    try:
        _service().claim(flat_id, task_id, current_user.id)
    except TaskNotFound:
        abort(404)
    except TaskPermissionDenied:
        abort(403)
    except TaskAlreadyClaimed:
        flash(TASK_TAKEN_MESSAGE, "warning")
    except TaskAlreadyDone:
        flash(TASK_ALREADY_DONE_MESSAGE, "info")
    else:
        flash(TASK_CLAIMED_MESSAGE, "success")
    return _back_to_list(flat_id)


@bp.post("/<int:task_id>/done")
@flat_member_required
def done(flat_id: int, task_id: int) -> Response:
    try:
        _service().mark_done(flat_id, task_id, current_user.id, g.membership.is_admin)
    except TaskNotFound:
        abort(404)
    except TaskPermissionDenied:
        abort(403)
    except TaskNotAssigned:
        flash(TASK_NOT_ASSIGNED_MESSAGE, "warning")
    except TaskAlreadyDone:
        flash(TASK_ALREADY_DONE_MESSAGE, "info")
    else:
        flash(TASK_MARKED_DONE_MESSAGE, "success")
    return _back_to_list(flat_id)


@bp.post("/<int:task_id>/assign")
@flat_admin_required
def assign(flat_id: int, task_id: int) -> Response:
    service = _service()
    form = AssignTaskForm()
    form.assignee_id.choices = [
        (str(member_id), name) for member_id, name in service.member_choices(flat_id)
    ]
    if not form.validate_on_submit():
        flash(ASSIGNEE_NOT_MEMBER_MESSAGE, "warning")
        return _back_to_list(flat_id)
    try:
        service.assign(
            flat_id,
            task_id,
            is_admin=g.membership.is_admin,
            assignee_id=int(form.assignee_id.data),
        )
    except TaskNotFound:
        abort(404)
    except TaskPermissionDenied:
        abort(403)
    except TaskAlreadyDone:
        flash(TASK_ALREADY_DONE_MESSAGE, "info")
    except InvalidTaskData as exc:
        flash(str(exc), "warning")
    else:
        flash(TASK_ASSIGNED_MESSAGE, "success")
    return _back_to_list(flat_id)


def flat_page_url(flat_id: int, *, list_filter: str | None = None, month: str | None = None) -> str:
    """Adres listy zadań na stronie mieszkania; pomija filtr „wszystkie” i bieżący miesiąc."""
    params: dict[str, str] = {}
    if month:
        params["month"] = month
    if list_filter and list_filter != "all":
        params["filter"] = list_filter
    return url_for("flats.detail", flat_id=flat_id, _anchor="zadania", **params)


def _back_to_list(flat_id: int) -> Response:
    """Powrót po akcji z zachowaniem filtra i miesiąca z formularza.

    Wartości z formularza są sprawdzane jak parametry adresu: nieznany filtr i zły
    albo zbyt odległy miesiąc są pomijane, więc nie trafiają do przekierowania.
    """
    list_filter = request.form.get("filter", "all")
    if list_filter not in TaskService.LIST_FILTERS:
        list_filter = "all"
    month_key = None
    raw_month = request.form.get("month")
    if raw_month:
        try:
            month_key = parse_month(raw_month, clock.today()).key
        except InvalidMonth:
            month_key = None
    return redirect(flat_page_url(flat_id, list_filter=list_filter, month=month_key))
