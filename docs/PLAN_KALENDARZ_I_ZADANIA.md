# Plan: strona mieszkania z kalendarzem i zadaniami

Rozwinięcie etapów 6–8 z [PLAN_IMPLEMENTACJI.md](PLAN_IMPLEMENTACJI.md). Kolejność: najpierw backend warstwa po warstwie (testy przed kodem), potem frontend. Schemat bazy już ma wszystkie potrzebne kolumny (`tasks.status`, `done_at`, `done_by_id`, `recurrence`, `assignment_mode`, `parent_task_id`, `occurrence_index`, tabela `rotation_members`), więc **plan nie wymaga migracji**. Po przeglądzie kodu doszła jedna: kolumna `tasks.assigned_manually` (osoba ustawiona ręcznie w wystąpieniu serii zostaje po edycji serii).

**Stan (2026-12-04): fazy 1–5 zrobione.** Różnice względem planu:
- filtr listy na stronie mieszkania i przekierowanie `/flats/<id>/tasks` weszły w fazie 4, a nie 3, żeby lista nie zniknęła ze strony przed powstaniem nowego miejsca;
- edycja serii: zmiana daty startu lub częstotliwości zaczyna serię od nowa (D-34 w PLAN_IMPLEMENTACJI.md);
- „Oddaję” (zwrot wziętego zadania do puli) i strona typów zadań mieszkania nie są zrobione.

## Cel

1. Po zalogowaniu: lista mieszkań (`/flats`, jest), karta prowadzi do strony mieszkania.
2. Strona mieszkania (`/flats/<id>`): duży kalendarz miesiąca z zadaniami oraz zwijana lista zadań z filtrami. Przy zadaniu przyciski „Biorę” i „Wykonane”.
3. Członkowie, zaproszenia, opuszczenie i usunięcie mieszkania: osobne podstrony, dostępne z nagłówka strony mieszkania.

## Co dochodzi

| Funkcja | Etap planu | Stan |
| --- | --- | --- |
| „Biorę” (zadanie z puli), „Wykonane”, przypisanie osoby przez admina | 6 | brak |
| Zadania cykliczne: seria i wystąpienia, tryby stała osoba / rotacja / pula | 7 | brak (jest tylko szkielet `release_member_tasks`) |
| Kalendarz miesiąca z zadaniami zapisanymi i planowanymi | 8 | brak |
| Strona mieszkania łącząca kalendarz i listę | nowe | brak (dziś są tylko współlokatorzy) |

## Zasady dla każdej fazy

- **Testy najpierw:** w każdej fazie najpierw testy (czerwone), potem kod (zielone). Nowe testy dostają markery: `security` dla scenariuszy nadużyć, `integration` dla przebiegów użytkownika, reszta jest `unit`.
- **Warstwy jak dotąd:** controller (żądanie, formularz, szablon) → service (reguły, `commit`) → repository (zapytania ORM) → model. Repozytoria zadań dziedziczą po `FlatScopedRepository`, każde zapytanie ma `flat_id`.
- **Jedna gałąź i jeden PR do `develop` na fazę,** CI musi być zielone.

---

## Faza 1. Backend: „Biorę”, „Wykonane”, przypisanie

**Repozytorium** `TaskRepository`:
- `claim_if_open(flat_id, task_id, user_id) -> bool`: warunkowy `UPDATE … SET assignee_id = :user WHERE id, flat_id, assignee_id IS NULL, status = 'open'`, zwraca, czy zmieniono wiersz,
- `mark_done_if_open(flat_id, task_id, user_id, done_at) -> bool`: `UPDATE … SET status = 'done', done_at, done_by_id WHERE id, flat_id, status = 'open', assignee_id IS NOT NULL`,
- oba pomijają szablony serii (`is_template`), bo szablon nie jest zadaniem do zrobienia.

**Serwis** `TaskService`:
- `claim(flat_id, task_id, user_id)`: każdy aktywny członek; zadanie już zajęte → `TaskAlreadyClaimed`; wykonane → `TaskAlreadyDone`,
- `mark_done(flat_id, task_id, user_id, is_admin)`: przypisana osoba albo admin (D-9); zadanie bez osoby → `TaskNotAssigned`; drugie kliknięcie → `TaskAlreadyDone`,
- `assign(flat_id, task_id, admin_id, assignee_id)`: tylko admin, osoba musi być aktywnym członkiem (`is_active_member`),
- zdarzenia `audit_event`: `task_claimed`, `task_done`, `task_assigned`.

**Kontroler** `tasks_controller` (wszystko POST z CSRF, `@flat_member_required`, zadanie przez `get_in_flat`):
- `POST /flats/<id>/tasks/<tid>/claim`, `POST …/done`, `POST …/assign` (`@flat_admin_required`),
- wynik jako komunikat flash i powrót na stronę mieszkania (z zachowaniem miesiąca i filtra).

**Testy:**
- unit: każda reguła serwisu z danymi poprawnymi i błędnymi; `done_at` w UTC, `done_by_id` ustawione,
- security: zadanie z innego mieszkania → 404; członek oznacza cudze zadanie → 403; członek przypisuje osobę → 403; osoba spoza mieszkania jako `assignee_id` → błąd; brak tokenu CSRF → 400,
- wyścig: drugie „Biorę” i drugie „Wykonane” dostają komunikat, a stan w bazie się nie zmienia,
- integration: członek bierze zadanie z puli, oznacza je jako wykonane, zadanie trafia do filtra „Wykonane”.

## Faza 2. Backend: zadania cykliczne

**Czas:** nowy moduł `backend/core/clock.py` z `today()` w strefie `Europe/Warsaw` (ustawienie `APP_TIMEZONE`). Zastępuje `date.today()` w kontrolerze, formularzu i repozytorium, żeby „dziś” i „zaległe” zgadzały się z czasem w Polsce, a testy mogły podać własną datę.

**Moduł** `services/recurrence.py`, funkcje czyste, bez bazy:
- `occurrence(template, k, rotation) -> (due_date, assignee_id)`: `daily` +k dni, `weekly` +7k dni, `monthly` ten sam dzień przycięty do końca miesiąca (31 stycznia → 28/29 lutego → 31 marca), liczony zawsze od daty startu; `fixed` → osoba z szablonu, `rotation` → `rotation[k mod n]`, `pool` → brak osoby,
- `occurrences_between(template, rotation, start, end)`: wystąpienia z zakresu dat, potrzebne kalendarzowi.

**Repozytoria:**
- `RotationRepository` (nowy, `rotation_members`): `set_for_template(template, user_ids)` (pozycje według kolejności), `list_for_template`, `remove_user(flat_id, user_id)`,
- `TaskRepository`: `list_templates(flat_id)`, `existing_indices(template_id)`, `delete_open_from(template_id, day)`, lista zadań do widoku (jednorazowe i wystąpienia, bez szablonów) z filtrami jak dziś.

**Serwis** `RecurrenceService`:
- `ensure_occurrences(flat_id, today, horizon_days=28)`: zapisuje brakujące wystąpienia do horyzontu; idempotentne; `IntegrityError` z równoległego żądania jest przechwytywany (unikalność `parent_task_id, occurrence_index`),
- `create_series(...)`, `update_series(...)` (aktualizuje niewykonane wystąpienia z terminem od dziś i zachowuje terminy wzięte albo przypisane ręcznie; zmiana daty startu lub częstotliwości tworzy je od nowa; wykonane i zaległe zostają), `delete_series(...)` (usuwa szablon i niewykonane wystąpienia, wykonane zostają jako historia),
- `MembershipService.release_member_tasks` w pełnej wersji (sekcja 3.2 planu): osoba znika z rotacji, pusta rotacja przechodzi w pulę, serie `fixed` tej osoby przechodzą w pulę, przyszłe wystąpienia zmienionych serii są przeliczane, pozostałe otwarte zadania wracają do puli.

**Formularz** `TaskForm`: pola `recurrence` (jednorazowe / codziennie / co tydzień / co miesiąc), `assignment_mode` (stała osoba / rotacja / pula), `rotation_member_ids` (lista aktywnych członków). Walidacja: rotacja wymaga co najmniej jednej osoby; członek może utworzyć serię tylko dla siebie lub do puli, a rotację z innymi tylko admin (D-8); każde ID sprawdzane względem mieszkania.

**Kontroler:** `tasks/new` i `tasks/<tid>/edit` obsługują też serie, `tasks/<tid>/delete` usuwa serię według zasad wyżej. Lista i strona mieszkania wywołują `ensure_occurrences` przed odczytem.

**Testy:**
- unit `occurrence`: daily, weekly, monthly z 31 stycznia i 29 lutego, rotacja `k mod n`, pula bez osoby,
- unit serwisu: idempotentność `ensure_occurrences`, zaległe wystąpienie nie wstrzymuje kolejnych, edycja serii przelicza tylko przyszłe niewykonane, usunięcie serii zostawia wykonane, `release_member_tasks` w każdym z kroków,
- security: członek tworzy rotację z innymi → odmowa; osoba z innego mieszkania w rotacji → błąd walidacji; szablon serii nie da się oznaczyć jako wykonany ani wziąć,
- integration: admin tworzy cotygodniową serię z rotacją trzech osób, kolejne wystąpienia trafiają do kolejnych osób, po wykonaniu jednego rotacja idzie dalej.

## Faza 3. Backend: kalendarz

**Serwis** `CalendarService.month(flat_id, year, month, today)`:
- siatka miesiąca z modułu `calendar` (tydzień od poniedziałku), 4–6 tygodni, dni spoza miesiąca oznaczone,
- w każdym dniu: zadania zapisane (jednorazowe i wystąpienia z zakresu dat), a poza horyzontem 28 dni wystąpienia wyliczone przez `occurrences_between`, oznaczone jako „planowane” i niezapisywane w bazie,
- dla zadania: tytuł, ikona typu, osoba (kolor `.u-color-N`), status: otwarte / zaległe / wykonane / planowane / w puli.

**Kontroler:** strona mieszkania `GET /flats/<id>?month=RRRR-MM&filter=…`. Parametr `month` sprawdzany formatem i zakresem (±24 miesiące od dziś), błędny → 400. Dotychczasowe `GET /flats/<id>/tasks` przekierowuje na stronę mieszkania z tym samym filtrem, więc stare linki działają.

**Testy:**
- unit: liczba tygodni, poniedziałek jako pierwszy dzień, zadanie w dobrym dniu, wystąpienia planowane poza horyzontem nie trafiają do bazy, szablon nigdy nie jest pokazany jako zadanie,
- security: zadania innego mieszkania nie pojawiają się w kalendarzu; `month` spoza zakresu albo w złym formacie → 400,
- integration: strona mieszkania pokazuje zadanie w kalendarzu i na liście, nawigacja do następnego miesiąca.

---

## Faza 4. Frontend

**Lista mieszkań** (`/flats`): zostają karty (zakładki) mieszkań; na karcie dochodzi liczba moich zadań na dziś i zaległych.

**Strona mieszkania** (`pages/flats/detail.html`):
- nagłówek: nazwa, „Nowe zadanie” i menu ⋯ (Członkowie, Zaproszenia dla admina, Opuść, Usuń dla admina),
- pod licznikami trzy zwijane panele (komponent `panel()`) na całą szerokość: **Członkowie** (domyślnie zwinięty; w nagłówku administrator, awatary i dla admina liczba próśb o dołączenie), **Kalendarz** (miesiąc w podpisie nagłówka) i **Zadania** (liczba i wybrany filtr). Wybór zapamiętuje `js/components/panel.js` w ciasteczku `fm_panels`, a `panel_open()` czyta je przy renderowaniu, więc po odświeżeniu nic nie mruga. Wybrany filtr zawsze otwiera panel zadań, a link z kotwicą (#zadania, #kalendarz) otwiera panel, do którego prowadzi,
- **kalendarz**: legenda oznaczeń, nawigacja ‹ „Dziś” › z kotwicą #kalendarz (strona nie wraca na górę), siatka 7 kolumn; w dniu kafelki zadań w kolorze osoby, planowane z przerywaną ramką, wykonane przekreślone, zaległe czerwone; na telefonie siatka zamienia się w listę dni (samym CSS),
- **lista zadań**: filtry Wszystkie / Moje / Pula / Zaległe / Wykonane jako linki, zadania w grupach według pilności (zaległe, dziś, do wzięcia, zaplanowane, wykonane na końcu), zadanie w jednym wierszu: formularz POST „Biorę” albo „Wykonane”, a edycja i usuwanie (autor lub admin) w menu ⋯; na telefonie przyciski schodzą pod tytuł.

**Komponenty** (makra Jinja2, styl w `css/components/`, przykład w `/_ui/`):
- `panel()`: `components/panel.html` + `panel.css` + `js/components/panel.js`, stan w `backend/controllers/panel_state.py`,
- `calendar_month()`: `components/calendar_month.html` + `calendar.css`, opcje `title`, `legend`, `anchor`,
- `task_item()` i `task_group_title()`: prawdziwe zadania, przyciski akcji, nagłówki grup,
- `task_filters()`: przyciski filtrów.

**Formularz zadania:** pola serii pokazywane tylko dla zadań cyklicznych przez mały moduł `js/components/task-form.js` (atrybuty `data-fm-*`); bez JavaScriptu formularz nadal działa.

**Zasady:** bez inline JS i CSS, bez `|safe`, kolory jako klasy, tokeny z `tokens.css`, tryb ciemny. Kalendarz jako tabela z nagłówkami dni (dostępność). `scripts/check_templates.py` i `tests/frontend/` muszą przechodzić.

## Faza 5. Dane demo i dokumentacja

- `seed-demo`: cotygodniowa seria z rotacją, comiesięczna seria w puli, kilka zadań wykonanych i zaległych, żeby kalendarz od razu coś pokazywał,
- README: „Główne funkcje” i „Obecnie działają”, sekcja testów (nowe liczby), zrzut strony mieszkania,
- `PLAN_IMPLEMENTACJI.md`: etapy 6–8 jako zrobione, nowe decyzje (strefa czasowa, kalendarz na stronie mieszkania).

---

## Bezpieczeństwo: lista kontrolna

| Ryzyko | Ochrona |
| --- | --- |
| Dostęp do cudzego mieszkania (T-01) | każda trasa z `<int:flat_id>` i dekoratorem; zadania tylko przez `get_in_flat` |
| Eskalacja uprawnień (T-02) | wykonanie: osoba przypisana lub admin; przypisanie i rotacja z innymi: admin; edycja i usuwanie: autor lub admin |
| Podmiana ID w formularzu | `assignee_id`, `rotation_member_ids`, `task_type_id` sprawdzane względem mieszkania w formularzu i w serwisie |
| Wyścigi (podwójne kliknięcie) | warunkowy `UPDATE` i unikalność wystąpień; drugie żądanie dostaje komunikat |
| CSRF | wszystkie zmiany przez POST z tokenem |
| Nadmierne obliczenia | `month` w zakresie ±24 miesięcy, horyzont zapisu 28 dni |
| XSS | tytuły i opisy escapowane przez Jinja2, bez `|safe`, kolory jako klasy |
| Ślad zdarzeń | `audit_event` przy wzięciu, wykonaniu, przypisaniu i zmianach serii |

## Kolejność pracy

| Faza | Gałąź | Rezultat |
| --- | --- | --- |
| 1 | `feat/wykonanie-zadan` | „Biorę”, „Wykonane”, przypisanie; testy |
| 2 | `feat/zadania-cykliczne` | serie, rotacja, `clock.today()`, pełne `release_member_tasks`; testy |
| 3 | `feat/kalendarz` | `CalendarService`, trasa strony mieszkania z `month` i `filter`; testy |
| 4 | `feat/strona-mieszkania` | kalendarz, zwijana lista, komponenty, formularz serii |
| 5 | `docs/kalendarz-i-zadania` | dane demo, README, plan |

## Decyzje (potwierdzone)

1. Kalendarz i lista na stronie mieszkania (`/flats/<id>`), a dotychczasowa lista `/flats/<id>/tasks` przekierowuje tam (D-33).
2. Strefa czasowa `Europe/Warsaw` dla „dziś” i „zaległe” (D-32).
3. Tydzień w kalendarzu od poniedziałku.
4. „Wykonane” może kliknąć osoba przypisana albo admin (D-9).
5. „Oddaję” (zwrot wziętego zadania do puli): poza zakresem tego planu.
