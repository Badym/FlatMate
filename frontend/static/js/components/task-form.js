/*
 * Formularz zadania (pages/tasks/form.html): [data-fm-task-form].
 * Lista osób do rotacji [data-fm-rotation-fields] jest widoczna tylko dla zadania
 * cyklicznego z przypisaniem „Rotacja”. Bez JavaScriptu formularz pokazuje wszystkie
 * pola, a poprawność i tak sprawdza serwer.
 */

const ROTATION = "rotation";
const ONE_OFF = "none";
const POOL = "pool";

function sync(form) {
  const recurrence = form.querySelector('[name="recurrence"]');
  const assignee = form.querySelector('[name="assignee_id"]');
  if (!recurrence || !assignee) {
    return;
  }
  const isSeries = recurrence.value !== ONE_OFF;
  const rotationOption = assignee.querySelector(`option[value="${ROTATION}"]`);
  if (rotationOption) {
    rotationOption.disabled = !isSeries;
    if (!isSeries && assignee.value === ROTATION) {
      assignee.value = POOL;
    }
  }
  const rotationFields = form.querySelector("[data-fm-rotation-fields]");
  if (rotationFields) {
    rotationFields.hidden = !(isSeries && assignee.value === ROTATION);
  }
}

export function initTaskForm() {
  document.querySelectorAll("[data-fm-task-form]").forEach((form) => {
    sync(form);
    form.addEventListener("change", (event) => {
      if (event.target.matches('[name="recurrence"], [name="assignee_id"]')) {
        sync(form);
      }
    });
  });
}
