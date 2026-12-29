/*
 * Zwijany panel (components/panel.html, <details data-fm-panel="nazwa">).
 *
 * Zwijanie robi sam <details>, także bez JavaScriptu. Ten moduł:
 * - zapamiętuje wybór w ciasteczku fm_panels („calendar:1|members:0”), które serwer czyta
 *   przy renderowaniu (backend/controllers/panel_state.py), więc po odświeżeniu nic nie mruga,
 * - włącza animację rozwinięcia dopiero po kliknięciu, a nie przy każdym wczytaniu strony,
 * - otwiera panel, do którego prowadzi kotwica w adresie (np. #zadania).
 *
 * Nazwa ciasteczka, wzór nazwy panelu i limit długości są takie same jak w panel_state.py.
 */

const COOKIE_NAME = "fm_panels";
const COOKIE_MAX_LENGTH = 200;
const MAX_AGE_SECONDS = 60 * 60 * 24 * 365;
const NAME_PATTERN = /^[a-z]+$/;

function readSaved() {
  const cookie = document.cookie.split("; ").find((part) => part.startsWith(`${COOKIE_NAME}=`));
  const saved = new Map();
  (cookie ? cookie.slice(COOKIE_NAME.length + 1) : "").split("|").forEach((entry) => {
    const [name, value] = entry.split(":");
    if (NAME_PATTERN.test(name ?? "") && (value === "0" || value === "1")) {
      saved.set(name, value);
    }
  });
  return saved;
}

function save(panel) {
  const name = panel.dataset.fmPanel;
  if (!NAME_PATTERN.test(name ?? "")) {
    return;
  }
  const saved = readSaved();
  saved.set(name, panel.open ? "1" : "0");
  let value = [...saved].map(([key, open]) => `${key}:${open}`).join("|");
  if (value.length > COOKIE_MAX_LENGTH) {
    // Serwer pomija za długie ciasteczko w całości, więc zostaje tylko bieżący wybór.
    value = `${name}:${saved.get(name)}`;
  }
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${COOKIE_NAME}=${value}; Path=/; Max-Age=${MAX_AGE_SECONDS}; SameSite=Lax${secure}`;
}

function openFromHash() {
  const id = window.location.hash.slice(1);
  const panel = id ? document.getElementById(id)?.querySelector("details[data-fm-panel]") : null;
  if (panel && !panel.open) {
    panel.open = true;
  }
}

export function initPanels() {
  const panels = document.querySelectorAll("details[data-fm-panel]");
  if (!panels.length) {
    return;
  }
  panels.forEach((panel) => {
    panel.querySelector(":scope > summary")?.addEventListener("click", () => {
      panel.dataset.fmAnimate = "";
    });
    panel.addEventListener("toggle", () => save(panel));
  });
  openFromHash();
  window.addEventListener("hashchange", openFromHash);
}
