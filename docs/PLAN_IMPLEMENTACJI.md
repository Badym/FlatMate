# Plan implementacji – FlatMate

Plan opiera się na [README.md](../README.md), [REQUIREMENTS.md](../REQUIREMENTS.md) i diagramach w katalogu `docs/`:

- `diagram_A_architektura.png` – architektura i ścieżka żądania,
- `diagram_B_przeplyw.png` – przepływ działania aplikacji,
- `diagram_C_devsecops.png` – proces DevSecOps,
- `diagram_bazy_danych.md` – aktualny model danych (Mermaid, od etapu 3); `diagram_bazy_danych.png` – pierwotny szkic kluczy.

Oznaczenia: **FR-x** to wymaganie funkcjonalne, **SR-x** to wymaganie bezpieczeństwa, a **T-xx** to zagrożenie z modelu zagrożeń w REQUIREMENTS.md.

---

## 0. Decyzje projektowe

| # | Temat | Decyzja | Uzasadnienie |
| --- | --- | --- | --- |
| D-1 | Minimalna długość hasła | **12 znaków**, ujednolicone w SR-1 i T-03 (zrobione) | ostrzejsza z dwóch wartości |
| D-2 | Flask-Limiter, Pillow | dopisane do listy bibliotek w README (zrobione) | używane w T-03 i T-10 |
| D-3 | Punkty | wycofane, zastępuje je D-31 | |
| D-4 | Prośba o dołączenie | `membership.status`: `pending` / `active` / `rejected` | odrzucenie zostaje w bazie, więc nie da się zasypywać admina prośbami; admin może usunąć odrzucenie i wtedy prośbę można wysłać ponownie |
| D-5 | Brak dostępu | **404** dla osoby spoza mieszkania (T-01), **403** dla członka bez roli admina na trasach admina (T-02) | członek i tak wie, że mieszkanie istnieje; 403 jest czytelniejsze w testach |
| D-6 | Kolor użytkownika | paleta 12 kolorów; w bazie `color_index`, w HTML klasa `.u-color-N` | CSP (`style-src 'self'`) blokuje atrybuty `style=""` |
| D-7 | Zadania cykliczne | szablon serii + wystąpienia wyliczane z numeru wystąpienia (sekcja 3.1) | rotacja nie zatrzymuje się na osobie, która nie wykonała zadania; kalendarz widzi przyszłe terminy |
| D-8 | Przypisywanie | członek tworzy zadania **dla siebie albo do puli**; wskazanie innej osoby (także w rotacji i przy edycji) może zrobić tylko admin | w REQUIREMENTS przypisanie zadania jest uprawnieniem admina |
| D-9 | Wykonanie zadania z puli | najpierw „Biorę”, potem „Wykonane”; zadania bez osoby nie da się oznaczyć jako wykonane | jednoznacznie wiadomo, kto odpowiada za zadanie |
| D-10 | Odejście lub usunięcie członka | jego otwarte zadania wracają do puli, a on znika z rotacji (sekcja 3.2) | nic nie zostaje przypisane osobie spoza mieszkania |
| D-11 | Ostatni członek | admin wychodzi dopiero po przekazaniu roli; gdy jest jedynym członkiem, wyjście oznacza usunięcie mieszkania (z potwierdzeniem nazwą) | mieszkanie zawsze ma admina |
| D-12 | Zaproszenia | link wielorazowy, ważny do wygaśnięcia (7 dni) albo unieważnienia | każde dołączenie i tak akceptuje admin |
| D-13 | Sesje | bez opcji „zapamiętaj mnie”; `User.session_token` zwracany przez `get_id()`, zmieniany przy wylogowaniu i zmianie hasła | sesja Flaska jest w ciasteczku po stronie klienta, więc `session.clear()` nie unieważnia skradzionej kopii; ceną jest wylogowanie na wszystkich urządzeniach |
| D-14 | Enumeracja kont | rejestracja ujawnia, że e-mail jest zajęty; **akceptujemy to jako ryzyko szczątkowe**, ograniczone limitem na `/register` i opisane w modelu zagrożeń | bez weryfikacji e-mailem nie da się tego ukryć |
| D-15 | Migracje | **Flask-Migrate (Alembic)**: `uv run flask --app wsgi db migrate` tworzy migrację, kontener uruchamia `db upgrade` przy starcie; dane testowe odtwarza `flask seed-demo` | baza PostgreSQL trzyma dane w wolumenie Dockera, więc zmiany schematu potrzebują migracji |
| D-16 | Baza i wdrożenie | **PostgreSQL 17 w Dockerze** (`compose.yaml`, port tylko na `127.0.0.1`); obraz aplikacji: gunicorn (1 proces, kilka wątków), użytkownik bez roota, system plików tylko do odczytu; za reverse proxy z HTTPS; host do potwierdzenia w etapie 9 (np. Render albo VPS z Caddy) | SR-3 wymaga HTTPS (`Secure`, HSTS); jeden proces oznacza wspólne liczniki limitera w pamięci |
| D-17 | Czas | znaczniki czasu w UTC; terminy zadań (`due_date`) jako `Date` | proste porównania wygasania zaproszeń i blokad |
| D-18 | Zależności | **uv**: `pyproject.toml` + `uv.lock` (zamiast `requirements.txt`); grupa `dev` dla testów i skanerów; `uv sync --locked` w Dockerze i CI | powtarzalne wersje z lockfile'a (T-12), jedno narzędzie do Pythona i zależności |
| D-19 | Architektura | dwa katalogi główne: `backend/` i `frontend/`; w backendzie warstwy MVC: `controllers` (endpointy) → `services` (logika, transakcje) → `repositories` (zapytania ORM) → `models`, obok `forms` (walidacja), `security`, `core` (konfiguracja, rozszerzenia, stałe) i `migrations`; jedna aplikacja Flask renderująca widok z `frontend/` (bez osobnego API i SPA) | kontroler nie dotyka bazy, repozytorium nie zatwierdza transakcji; łatwe testy warstw |
| D-20 | Frontend | cały widok w `frontend/`: szablony podzielone na `layouts/`, `components/` (makra Jinja2, jeden komponent na plik) i `pages/`; CSS i JS podzielone tak samo (`main.css` z importami, `main.js` jako moduł ES); renderowanie po stronie serwera (Jinja2) + Bootstrap 5.3, Bootstrap Icons i font Inter lokalnie w `static/vendor`; motyw jasny i ciemny; biblioteka komponentów pod `/_ui/` (tylko dev) | bez zewnętrznych CDN i bez inline JS/CSS, więc CSP zostaje ścisły |
| D-21 | Nazwy tabel | liczba mnoga (`users`, `flats`, `memberships`, …) | `user` jest słowem zastrzeżonym w PostgreSQL i wymagałby cudzysłowów w każdym zapytaniu |
| D-22 | Typy wyliczeniowe | `VARCHAR` z ograniczeniem `CHECK` (`native_enum=False`), w bazie wartości, np. `admin` | nowa wartość to zwykła migracja zmieniająca CHECK, bez `ALTER TYPE` w PostgreSQL |
| D-23 | Znaczniki czasu | własny typ `UTCDateTime` (`timestamptz`): zawsze UTC, czas bez strefy jest odrzucany | porównania wygasania zaproszeń i blokad nie zależą od strefy czasowej serwera ani sesji bazy |
| D-24 | Jeden admin na mieszkanie | indeks częściowy `UNIQUE (flat_id) WHERE role = 'admin'` w bazie | niezmiennik pilnuje baza; przekazanie roli w etapie 5 najpierw degraduje starego admina, potem awansuje nowego (w jednej transakcji) |
| D-25 | Typy zadań | 7 typów globalnych (`flat_id = NULL`) tworzy pierwsza migracja; mieszkanie może dodać własne | typy istnieją także na produkcji, nie tylko po `seed-demo` |
| D-26 | Baza w testach | wyłącznie PostgreSQL (osobna, ulotna baza `db-test`), bez SQLite | testy sprawdzają tę samą bazę, która działa na produkcji; brak obejść dla innego silnika w kodzie aplikacji |
| D-27 | Weryfikacja e-maila i reset hasła | poza zakresem projektu; brak serwera pocztowego. Ryzyko szczątkowe: konto można założyć na cudzy adres, a zapomniane hasło resetuje tylko administrator bazy | wymagania (FR-1, SR-1–SR-3) tego nie przewidują |
| D-28 | Ciasteczko sesji w produkcji | nazwa `__Host-flatmate` | prefiks `__Host-` wymusza w przeglądarce HTTPS, brak domeny i ścieżkę `/`, więc ciasteczka nie da się podmienić z subdomeny |
| D-29 | Awatary | pliki statyczne `frontend/static/uploads/avatars/` z losową 128-bitową nazwą, w Dockerze osobny wolumen; każdy obraz dekodowany i zapisywany od nowa (PNG/JPEG, 256×256, bez metadanych) | prosto i bez osobnej trasy; nazwa nie do zgadnięcia, a treść pliku zawsze pochodzi z Pillow |
| D-30 | Adresy kont demo i testów | demo: `@flatmate.example`, testy: `@example.com` | domeny zarezerwowane (RFC 2606); `.test` odpada, bo email-validator odrzuca ją jako domenę specjalnego użytku |
| D-31 | Bez punktów i rankingu | aplikacja nie liczy punktów; kolumny `task_types.default_points` i `tasks.points` usuwa migracja `6149f4a785f5`; diagram B (PNG) nadal pokazuje „oznaczenie + punkty” | prostszy interfejs i mniej pól w formularzach zadań |
| D-32 | Strefa czasowa dat | „dziś” i „zaległe” liczone w strefie mieszkańców: `core/clock.py` (`clock.today()`), ustawienie `APP_TIMEZONE` (domyślnie `Europe/Warsaw`, w testach `UTC`); zależność `tzdata` | zadanie nie staje się zaległe o pierwszej w nocy czasu polskiego; na Windowsie bez Dockera nie ma systemowej bazy stref |
| D-33 | Kalendarz i lista na stronie mieszkania | `GET /flats/<id>?month=RRRR-MM&filter=…` pokazuje liczniki, kalendarz miesiąca i zwijaną listę zadań; dawny adres `/flats/<id>/tasks` przekierowuje tam z filtrem | jedno miejsce pracy z zadaniami zamiast trzech ekranów (pulpit, kalendarz, lista) |
| D-34 | Edycja serii | zmiany obejmują niewykonane wystąpienia od dziś i zachowują terminy wzięte z puli albo przypisane przez admina; zmiana daty startu lub częstotliwości zaczyna serię od nowa (formularz o tym uprzedza), a dotychczasowe wystąpienia zostają jako zwykłe zadania (historia i zaległe); pojedynczego wystąpienia nie edytuje się osobno; członek może zapisać swoje zadanie lub serię z przypisaniem ustawionym przez admina, jeśli go nie zmienia | numery wystąpień przestałyby pasować do terminów; edycja całej serii jest prostsza i przewidywalna |

---

## 1. Stack i zależności

Zależności w `pyproject.toml`, dokładne wersje w `uv.lock` (D-18, T-12). Python 3.13 (`.python-version`).

| Grupa | Pakiety |
| --- | --- |
| produkcyjne | Flask, Flask-SQLAlchemy + SQLAlchemy 2, Flask-Migrate (Alembic), Flask-Login, Flask-WTF (CSRF + WTForms), email-validator, Flask-Limiter (T-03, `memory://`), Pillow (T-10), python-dotenv (SR-10), psycopg 3 (PostgreSQL), gunicorn |
| `dev` | pytest, pytest-cov, bandit, pip-audit |
| frontend (`static/vendor`) | Bootstrap 5.3.8, Bootstrap Icons 1.13.2, Inter (variable) – pliki sprawdzone sumami SHA-256 z jsDelivr |

Dodanie pakietu: `uv add <pakiet>` (lub `uv add --group dev <pakiet>`). Dependabot (`package-ecosystem: uv`) aktualizuje `uv.lock` przez PR-y.

---

## 2. Struktura katalogów

Warstwy MVC (D-19). Pliki oznaczone `*` istnieją od etapu 2, pozostałe dochodzą w kolejnych etapach.

```
FlatMate/
├── backend/                     *  cały backend w jednym miejscu (D-19, zasady: backend/README.md)
│   ├── __init__.py              *  create_app(): konfiguracja, rozszerzenia, nagłówki, kontrolery, ProxyFix
│   ├── core/
│   │   ├── config.py            *  DevelopmentConfig, TestingConfig, ProductionConfig (konfiguracja z .env)
│   │   ├── extensions.py        *  db, migrate, csrf, limiter, login_manager
│   │   └── constants.py         *  USER_COLORS (12 kolorów, D-6), limity długości pól
│   ├── demo_data.py             *  przykładowe dane do makiet (/ i /_ui/)
│   ├── audit.py                    logger zdarzeń bezpieczeństwa (etap 3)
│   ├── cli.py                      flask seed-demo (etap 3)
│   ├── controllers/             *  C – endpointy (blueprinty), bez logiki i zapytań
│   │   ├── main_controller.py   *  /, /health, /ready
│   │   ├── auth_controller.py   *  /login, /register, /logout
│   │   ├── ui_controller.py     *  /_ui/ – biblioteka komponentów (tylko dev)
│   │   ├── error_controller.py  *  strony błędów 400–500
│   │   ├── profile_controller.py *  /profile: dane i kolor, hasło, awatar
│   │   ├── flats_controller.py  *  /flats: lista mieszkań; w etapie 5 tworzenie, członkowie, zaproszenia
│   │   ├── tasks_controller.py     etapy 6–7
│   │   └── calendar_controller.py  etap 8
│   ├── services/                *  logika biznesowa i granice transakcji
│   │   ├── health_service.py    * 
│   │   ├── auth_service.py      *  rejestracja, logowanie z blokadą konta, wylogowanie, zmiana hasła
│   │   ├── profile_service.py   *  nazwa i kolor
│   │   ├── flat_service.py      *  mieszkania użytkownika z członkami i liczbą zadań
│   │   ├── membership.py           etap 5 (odejście/usunięcie członka, przekazanie roli)
│   │   ├── tasks.py                etap 6 (claim/done jako warunkowe UPDATE)
│   │   ├── recurrence.py           etap 7 (wystąpienia zadań cyklicznych)
│   │   └── avatar_service.py    *  walidacja (Pillow), przetwarzanie i zapis awatarów
│   ├── repositories/            *  jedyne miejsce z zapytaniami do bazy (ORM)
│   │   ├── base_repository.py   *  Repository (zasoby globalne), FlatScopedRepository (zawsze z flat_id, T-01)
│   │   └── health_repository.py * 
│   ├── models/                  *  M – encje ORM, jedna na plik (etap 3)
│   │   └── base.py              *  DeclarativeBase z konwencją nazw ograniczeń (Alembic)
│   ├── forms/                   *  WTForms: walidacja i CSRF
│   ├── security/                *  headers.py (CSP i nagłówki); dekoratory dostępu i is_safe_next (etapy 3–4)
│   └── migrations/              *  Alembic (Flask-Migrate), wersje od etapu 3
├── frontend/                    *  V – cały widok w jednym miejscu (D-20, zasady: frontend/README.md)
│   ├── templates/
│   │   ├── layouts/             *  base.html, auth.html
│   │   ├── components/          *  makra Jinja2, jeden komponent na plik (brand, navbar, footer,
│   │   │                           theme_toggle, flash_messages, form_field, avatar, badge,
│   │   │                           task_item, stat_card, empty_state)
│   │   └── pages/               *  home.html, auth/, errors/, ui/ (później flats/, tasks/, calendar/, profile/)
│   └── static/
│       ├── css/                 *  main.css (importy) + base/, components/, layouts/, pages/
│       ├── js/                  *  theme-init.js (motyw w <head>), main.js (moduł ES) + components/
│       ├── img/                 *  favicon.svg
│       ├── vendor/              *  Bootstrap, Bootstrap Icons, Inter
│       └── uploads/                awatary, w .gitignore (etap 4, wolumen Dockera)
├── docker/entrypoint.sh         *  db upgrade + start gunicorna
├── docker/scan.sh               *  skan uruchomionego kontenera (Trivy)
├── scripts/check_templates.py   *  kontrola szablonów w CI (|safe, Markup, inline JS/style)
├── tests/                       *  pytest; conftest.py wspólny
│   ├── backend/                 *  konfiguracja, strony i healthcheck, nagłówki, błędy, formularze, repozytoria
│   ├── frontend/                *  struktura frontend/ (szablony, importy CSS/JS, paleta kolorów)
│   └── scripts/                 *  skrypt kontroli szablonów
├── .github/                     *  workflows/ci.yml, dependabot.yml
├── .zap/automation.yaml            plan skanu ZAP z logowaniem
├── Dockerfile                   *  etapy base (uv sync --locked) → test, osobny runtime
├── compose.yaml                 *  web + db (PostgreSQL 17), profil test: tests + db-test, profil scan: Trivy
├── compose.dev.yaml             *  nakładka dev: flask run --debug z kodem z dysku
├── .env.example                 *  wzór bez prawdziwych sekretów
├── pyproject.toml, uv.lock      *  zależności i konfiguracja narzędzi (D-18)
└── wsgi.py                      *  punkt wejścia (gunicorn, flask CLI)
```

---

## 3. Model danych

Zaimplementowany w etapie 3 (`backend/models/`, pierwsza migracja). Pełny diagram z ograniczeniami: [diagram_bazy_danych.md](diagram_bazy_danych.md). Tabele mają nazwy w liczbie mnogiej (D-21), wartości wyliczeniowe są tekstem z CHECK (D-22), a znaczniki czasu typem `UTCDateTime` (D-23).

Baza to PostgreSQL (D-16), także w testach (D-26). Relacje `Flat → memberships / invites / tasks / task_types` mają `cascade="all, delete-orphan"`, a klucze obce `ondelete="CASCADE"` (wyjątki opisane przy polach).

### `users`
| Pole | Typ | Uwagi |
| --- | --- | --- |
| id | Integer PK | |
| email | String(254), unique, index | zapisywany małymi literami |
| display_name | String(50) | |
| password_hash | String(255) | `werkzeug.security.generate_password_hash` (scrypt z solą), SR-1 |
| color_index | SmallInteger | 0–11, indeks w `PALETTE` (D-6) |
| avatar_filename | String(64), nullable | losowa nazwa, SR-9 |
| session_token | String(64), unique, index | `secrets.token_hex(32)`; zwracany przez `get_id()`, nowy przy wylogowaniu i zmianie hasła (D-13) |
| failed_logins | Integer, default 0 | licznik nieudanych logowań na konto (sekcja 5) |
| locked_until | DateTime, nullable | czasowa blokada konta |
| created_at | DateTime | |

### `flats`
| Pole | Typ | Uwagi |
| --- | --- | --- |
| id | Integer PK | |
| name | String(80) | |
| created_at | DateTime | |

### `memberships` (users ↔ flats, N:M)
| Pole | Typ | Uwagi |
| --- | --- | --- |
| id | Integer PK | |
| user_id | FK → user, CASCADE | |
| flat_id | FK → flat, CASCADE | |
| role | Enum(`admin`, `member`) | |
| status | Enum(`pending`, `active`, `rejected`) | D-4 |
| joined_at | DateTime | |
| | | `UniqueConstraint(user_id, flat_id)` |

Niezmiennik: każde mieszkanie ma dokładnie jednego admina ze statusem `active`.

### `invites`
| Pole | Typ | Uwagi |
| --- | --- | --- |
| id | Integer PK | |
| flat_id | FK → flat, CASCADE | |
| user_id | FK → user | autor zaproszenia (admin) |
| token_hash | String(64), unique | SHA-256 tokenu; sam token jest tylko w linku (T-08) |
| expires_at | DateTime | teraz + 7 dni |
| revoked | Boolean | unieważnienie przez admina |
| created_at | DateTime | |

Token: `secrets.token_urlsafe(32)`. W bazie trzymamy tylko jego hash, więc wyciek bazy nie ujawnia działających linków.

### `task_types`
| Pole | Typ | Uwagi |
| --- | --- | --- |
| id | Integer PK | |
| flat_id | FK → flat, nullable, CASCADE | NULL = typ domyślny (sprzątanie, zakupy, śmieci…) |
| name | String(50) | |

### `tasks`
| Pole | Typ | Uwagi |
| --- | --- | --- |
| id | Integer PK | |
| flat_id | FK → flat, CASCADE, index | **każde zapytanie filtrowane po tym polu** (T-01) |
| task_type_id | FK → task_type | |
| assignee_id | FK → user, nullable | NULL = zadanie w puli |
| created_by_id | FK → user | autor (edycja własnych zadań) |
| parent_task_id | FK → task, nullable, **SET NULL** | rodzaj wiersza, patrz niżej |
| occurrence_index | Integer, nullable | numer wystąpienia *k*; `UniqueConstraint(parent_task_id, occurrence_index)` |
| title | String(100) | |
| description | Text (≤ 1000 znaków) | |
| due_date | Date | w szablonie: data pierwszego wystąpienia |
| status | Enum(`open`, `done`) | |
| done_at / done_by_id | DateTime / FK → user | kto kliknął „Wykonane” |
| recurrence | Enum(`none`, `daily`, `weekly`, `monthly`) | FR-7 |
| assignment_mode | Enum(`fixed`, `rotation`, `pool`) | FR-7 |
| assigned_manually | Boolean | osoba ustawiona ręcznie („Biorę” albo admin), a nie z szablonu serii; edycja serii jej nie zmienia (D-34) |

Rodzaj wiersza:
- `parent_task_id IS NULL` i `recurrence = none` → **zadanie jednorazowe**,
- `parent_task_id IS NULL` i `recurrence ≠ none` → **szablon serii** (nie jest wyświetlany jako zadanie do zrobienia),
- `parent_task_id` ustawione → **wystąpienie serii** (`recurrence = none`).

### `rotation_members`
| Pole | Typ | Uwagi |
| --- | --- | --- |
| id | Integer PK | |
| task_id | FK → task (szablon serii), CASCADE | |
| user_id | FK → user, CASCADE | |
| position | Integer | kolejność w rotacji |
| | | `UniqueConstraint(task_id, user_id)` |

### 3.1 Zadania cykliczne (`services/recurrence.py`)

- **Funkcja czysta** `occurrence(template, k, rotation) → (due_date, assignee_id)`:
  - `daily`: start + *k* dni; `weekly`: start + 7·*k* dni;
  - `monthly`: ten sam dzień miesiąca co start, w miesiącu start + *k*, przycięty do ostatniego dnia miesiąca (31 sty → 28/29 lut → 31 mar). Liczony zawsze od startu, a nie od poprzedniego wystąpienia;
  - `fixed` → `template.assignee_id`; `rotation` → `rotation[k mod n]` według `position`; `pool` → `None`.
- `ensure_occurrences(flat, horizon=dziś + 28 dni)` zapisuje brakujące wystąpienia do horyzontu. Wywołują ją pulpit, lista zadań i kalendarz. `UniqueConstraint(parent_task_id, occurrence_index)` chroni przed duplikatami przy równoległych żądaniach (`IntegrityError` jest przechwytywany).
- Kalendarz poza horyzontem pokazuje wystąpienia wyliczone funkcją `occurrence`, ale niezapisane w bazie (oznaczone jako „planowane”).
- Zaległe wystąpienia zostają otwarte i oznaczone jako zaległe. Nie wstrzymują kolejnych, więc rotacja idzie dalej.
- Edycja szablonu bez zmiany daty startu i częstotliwości aktualizuje niewykonane wystąpienia z terminem ≥ dziś (tytuł, opis, typ, osoba). Osoba jest liczona od nowa z szablonu, chyba że ustawiono ją ręcznie (`assigned_manually`: „Biorę” albo przypisanie przez admina), więc termin wzięty z puli albo przypisany przez admina ją zachowuje. Szablon jest blokowany na czas edycji (`SELECT … FOR UPDATE`), więc dwa równoczesne zapisy tej samej serii idą po kolei. Zmiana daty startu lub częstotliwości usuwa niewykonane wystąpienia z terminem ≥ dziś i zaczyna serię od nowa (D-34). Wykonane i zaległe zostają.
- Usunięcie serii usuwa szablon i jego niewykonane wystąpienia. Wykonane zostają z `parent_task_id = NULL`, żeby nie zniknęła historia wykonanych zadań.

### 3.2 Odejście lub usunięcie członka (`services/membership.py`)

`remove_member(membership)` w jednej transakcji, wspólne dla „opuść mieszkanie” i „usuń członka”:
1. usuwa osobę z `rotation_member`; pusta rotacja zmienia tryb serii na `pool`,
2. szablony `fixed` przypisane do tej osoby przechodzą w tryb `pool`,
3. niewykonane wystąpienia z terminem ≥ dziś w zmienionych seriach dostają osoby z nowej kolejki (przy zmianie *n* kolejka rotacji się przesuwa, co świadomie akceptujemy); terminy przypisane ręcznie innym osobom zostają,
4. pozostałe niewykonane zadania przypisane do tej osoby wracają do puli (`assignee_id = NULL`),
5. usuwa wiersz `membership`. Wykonane zadania zostają jako historia.

Interfejs `release_member_tasks(flat, user)` z kroków 1–4 ustalamy w etapie 3 jako szkielet. Ścieżka B implementuje go w etapie 7, a ścieżka A wywołuje go w etapie 5.

---

## 4. Trasy (blueprinty)

Wszystkie trasy zmieniające dane to **POST** z tokenem CSRF (SR-5, T-06). Trasy mieszkań mają dekoratory z sekcji 5.

Zasoby mieszkania pobieramy zawsze zapytaniem z `flat_id` z adresu, np. `Task.query.filter_by(id=tid, flat_id=id).first_or_404()`, nigdy samym `get(tid)` (T-01). Dotyczy to też `<mid>` (membership) i `<iid>` (invite).

**ID z formularzy** (`assignee_id`, członkowie rotacji, `task_type_id`) są sprawdzane względem mieszkania. Lista wyboru `SelectField` jest budowana tylko z aktywnych członków tego mieszkania lub z jego typów zadań i typów globalnych, a warstwa `services/` sprawdza to drugi raz. Obca wartość daje błąd walidacji formularza.

### auth
| Metoda | URL | Opis | Ochrona |
| --- | --- | --- | --- |
| GET/POST | `/register` | rejestracja | walidacja, hasło ≥ 12; limit `10/hour` na IP (D-14) |
| GET/POST | `/login` | logowanie; nieudana próba zwraca **401** z formularzem | limit IP liczący tylko nieudane próby + blokada konta; ogólny komunikat (SR-2, T-03); parametr `next` przez `is_safe_next()` |
| POST | `/logout` | wylogowanie | nowy `session_token`, `session.clear()` (T-07, D-13) |

Zalogowany użytkownik wchodzący na `/login` lub `/register` trafia na `/flats`. Przed zalogowaniem sesja jest czyszczona (session fixation), sesja trwa 12 h. Konto blokuje się na 15 minut po 10 nieudanych próbach (licznik zeruje się z chwilą blokady); w czasie blokady także poprawne hasło dostaje ogólny komunikat.

### profile
| Metoda | URL | Opis |
| --- | --- | --- |
| GET/POST | `/profile` | nazwa, kolor z palety (D-6) |
| POST | `/profile/avatar` | upload awatara (SR-9, T-10) |
| POST | `/profile/avatar/delete` | usunięcie awatara |
| POST | `/profile/password` | zmiana hasła, wymaga starego hasła i innego nowego; limit `10/hour`; nowy `session_token`, po czym ponowne zalogowanie bieżącej sesji |

Strona profilu ma trzy niezależne formularze z prefiksami (`profile-`, `password-`, `avatar-`), każdy z własnym tokenem CSRF.

### flats
| Metoda | URL | Opis | Rola |
| --- | --- | --- | --- |
| GET | `/flats` | „Moje mieszkania” | zalogowany |
| GET/POST | `/flats/new` | utworzenie, twórca = admin (FR-3) | zalogowany |
| GET | `/flats/<id>` | strona mieszkania: liczniki (moje, do wzięcia, zaległe), kalendarz miesiąca (`?month=`) i lista zadań z filtrami (`?filter=`), D-33 | członek |
| POST | `/flats/<id>/leave` | opuszczenie; admin dostaje komunikat o przekazaniu roli, a jedyny członek trafia do potwierdzenia usunięcia mieszkania (D-11) | członek |
| GET | `/flats/<id>/members` | lista członków i prośby | członek (akcje: admin) |
| POST | `/flats/<id>/members/<mid>/approve` | akceptacja, tylko `pending` (FR-4) | admin |
| POST | `/flats/<id>/members/<mid>/reject` | odrzucenie, tylko `pending` → `rejected` | admin |
| POST | `/flats/<id>/members/<mid>/remove` | usunięcie członka przez `remove_member` albo usunięcie odrzucenia; nie dotyczy admina (FR-5) | admin |
| POST | `/flats/<id>/members/<mid>/make-admin` | przekazanie roli, tylko `active`, w jednej transakcji (FR-5) | admin |
| POST | `/flats/<id>/delete` | usunięcie mieszkania (z potwierdzeniem nazwą) | admin |
| GET/POST | `/flats/<id>/invites` | lista i tworzenie zaproszeń | admin |
| POST | `/flats/<id>/invites/<iid>/revoke` | unieważnienie | admin |
| GET/POST | `/join/<token>` | podgląd i prośba o dołączenie; istniejący wiersz `pending`/`active`/`rejected` → komunikat bez nowego wiersza | zalogowany |

### tasks
| Metoda | URL | Opis | Rola |
| --- | --- | --- | --- |
| GET | `/flats/<id>/tasks` | przekierowanie na stronę mieszkania z tym samym filtrem (D-33) | członek |
| GET/POST | `/flats/<id>/tasks/new` | nowe zadanie lub seria (FR-6, FR-7) | członek: dla siebie lub do puli; inna osoba lub rotacja z innymi → admin (D-8) |
| GET/POST | `/flats/<id>/tasks/<tid>/edit` | edycja zadania lub szablonu serii | autor lub admin; zmiana osoby na inną niż autor → admin |
| POST | `/flats/<id>/tasks/<tid>/delete` | usunięcie zadania lub serii (sekcja 3.1) | autor lub admin |
| POST | `/flats/<id>/tasks/<tid>/claim` | „Biorę” z puli (FR-8), warunkowy UPDATE | członek |
| POST | `/flats/<id>/tasks/<tid>/assign` | przypisanie osoby | admin |
| POST | `/flats/<id>/tasks/<tid>/done` | oznaczenie wykonania, warunkowy UPDATE; zadanie bez osoby → komunikat (D-9) | przypisany lub admin |
| GET/POST | `/flats/<id>/task-types` | typy zadań mieszkania (jeszcze niezrobione; są typy globalne) | admin |

### calendar
| Metoda | URL | Opis |
| --- | --- | --- |
| GET | `/flats/<id>?month=YYYY-MM` (D-33) | siatka miesiąca renderowana po stronie serwera (FR-9): zapisane wystąpienia oraz wyliczone „planowane” poza horyzontem; kolor = klasa `.u-color-N` |

Kalendarz robimy bez zewnętrznej biblioteki JS, żeby utrzymać prosty CSP. Siatkę generuje moduł `calendar` z biblioteki standardowej. Parametr `month` przechodzi walidację formatu i zakresu (np. ±24 miesiące), żeby nie generować dowolnie dużych wyliczeń.

---

## 5. Warstwa bezpieczeństwa (mapowanie SR / T → implementacja)

| Kontrola | Implementacja | SR / T |
| --- | --- | --- |
| Hash haseł | `generate_password_hash` / `check_password_hash`, min. 12 znaków, max 128 | SR-1, T-04 |
| Limit logowań na IP | `@limiter.limit("5/minute;20/hour", methods=["POST"], deduct_when=lambda r: r.status_code == 401)`, czyli liczone są tylko nieudane próby; magazyn `memory://` przy jednym procesie gunicorna (D-16) | SR-2, T-03 |
| Blokada konta | `failed_logins` ≥ 10 → `locked_until` = teraz + 15 min; w czasie blokady ten sam ogólny komunikat; sukces zeruje licznik. Ryzyko szczątkowe: atakujący może celowo zablokować cudze konto na 15 min | SR-2, T-03 |
| Komunikat i czas logowania | ten sam komunikat dla złego e-maila, złego hasła i blokady; dla nieistniejącego konta `check_password_hash` na stałym hashu, żeby czas odpowiedzi był podobny | SR-2, T-03 |
| Prawdziwy adres IP | w prod za proxy `ProxyFix(app.wsgi_app, x_for=1, x_proto=1)`, włączane zmienną `TRUST_PROXY=1`; bez tego limiter widziałby wszystkich pod adresem proxy | SR-2, T-03 |
| Sesja | `SESSION_COOKIE_HTTPONLY=True`, `SESSION_COOKIE_SECURE=True` (prod), `SESSION_COOKIE_SAMESITE="Lax"`, `PERMANENT_SESSION_LIFETIME=12h`; po zalogowaniu `session.clear()` + `login_user` (ochrona przed fixation); bez „zapamiętaj mnie” | SR-3, T-07 |
| Unieważnianie sesji | `get_id()` zwraca `session_token`, a `user_loader` szuka po nim; nowy token przy wylogowaniu i zmianie hasła, więc stare ciasteczka przestają działać (D-13) | SR-3, T-07 |
| Członkostwo | dekorator `@flat_member_required` ładuje `Membership(user, flat, status=active)` do `g.membership`, w przeciwnym razie `abort(404)` | SR-4, T-01 |
| Rola admina | dekorator `@flat_admin_required` (wymaga członkostwa) sprawdza `g.membership.role == "admin"`, w przeciwnym razie `abort(403)` (D-5) | SR-4, T-02 |
| ID z URL i formularzy | zapytania filtrowane po `flat_id`; listy wyboru i ponowna kontrola w `services/` (sekcja 4) | SR-4, T-01, T-02 |
| Bezpieczne przekierowanie | `is_safe_next(url)`: tylko ścieżki względne zaczynające się od `/`, bez `//`, `\`, schematu i hosta; w przeciwnym razie przekierowanie na `/flats` | SR-6 |
| Wyścigi „sprawdź i zmień” | „Biorę”: `UPDATE task SET assignee_id=… WHERE id=… AND flat_id=… AND assignee_id IS NULL AND status='open'`; „Wykonane”: `… WHERE status='open'`; `rowcount == 0` → komunikat „zadanie już zajęte / już wykonane”. Zadanie nie zostaje wykonane dwa razy | SR-4 |
| CSRF | `CSRFProtect(app)` globalnie, `{{ form.csrf_token }}` / `csrf_token()` w każdym formularzu, także w przyciskach „Biorę” i „Usuń” | SR-5, T-06 |
| XSS | autoescape Jinja2; **zakaz `|safe` i `Markup()`** na danych użytkownika (kontrola `scripts/check_templates.py` w CI); walidatory `Length`, `Regexp`, `NumberRange` | SR-6, T-05 |
| CSP i nagłówki | `security/headers.py`, `after_request`: `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `X-Frame-Options: DENY`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, HSTS w prod. `data:` w `img-src` jest potrzebne dla ikon SVG osadzonych w CSS Bootstrapa (strzałki selectów, checkboxy, przycisk zamknięcia); obrazy nie wykonują skryptów. Bez inline JS i atrybutów `style` (kolory przez klasy, D-6) | SR-6, T-05 |
| SQLi | wyłącznie ORM, bez `text()` z f-stringami; Bandit w CI | SR-7, T-09 |
| Integralność bazy | klucze obce PostgreSQL, kaskady w relacjach, ograniczenia unikalności i CHECK (sekcja 3, [diagram](diagram_bazy_danych.md)) | SR-4, SR-7 |
| Zaproszenia | `token_urlsafe(32)`, w bazie SHA-256, `expires_at` = +7 dni, `revoked`; wyszukiwanie po hashu tokenu; użycie zaproszenia tworzy tylko `pending` | SR-8, T-08 |
| Awatary | `MAX_CONTENT_LENGTH = 2 MB`; Pillow: `Image.open` + `verify()`, potem **ponowne otwarcie** (po `verify()` obiekt nie nadaje się do użycia); format ∈ {PNG, JPEG} sprawdzany po zawartości; `Image.MAX_IMAGE_PIXELS` ≈ 16 Mpx i `DecompressionBombWarning` traktowane jako błąd; zmniejszenie do 256×256 i ponowny zapis (usuwa metadane i ewentualny payload); nazwa `secrets.token_hex(16) + ext`; usunięcie starego pliku | SR-9, T-10 |
| Logi bezpieczeństwa | `audit.py`, logger `flatmate.security` (JSON na stdout): nieudane i udane logowania, blokady kont, wylogowanie, zmiana hasła, zaproszenia, prośby, akceptacje, odrzucenia, usunięcia członków, przekazanie roli, usunięcie mieszkania, odrzucone uploady, odmowy dostępu 403/404 na trasach mieszkań. Zapisujemy ID użytkownika i IP; **nigdy** haseł, tokenów ani ciasteczek | OWASP A09 |
| Sekrety | `SECRET_KEY` z `.env` (python-dotenv); aplikacja **nie startuje**, gdy w prod brakuje klucza; `DEBUG=False` domyślnie; `.env.example` w repo; gitleaks w CI | SR-10, T-11 |
| Zależności | przypięte wersje, pip-audit i skan uruchomionego kontenera (Trivy) w CI, Dependabot co tydzień | T-12 |
| Baza | PostgreSQL w osobnym kontenerze z wolumenem; port wystawiony tylko na `127.0.0.1`; hasło bazy z `.env`; oba kontenery bez roota i bez uprawnień (`cap_drop: ALL`, `no-new-privileges`), z limitami pamięci, procesora i procesów; kontener aplikacji tylko do odczytu | T-04 |
| Strony błędów | własne 400/403/404/413/429/500 bez stack trace'ów | T-11 |
| Nietypowe dane | znak zerowy w tekście daje błąd formularza, a numer w adresie spoza zakresu bazy 404; wcześniej 500, znalezione skanem OWASP ZAP | T-11 |

---

## 6. Szablony i UI

- Każdy nowy ekran to strona w `frontend/templates/pages/` złożona z komponentów (`components/`); powtarzający się fragment HTML staje się nowym komponentem. Zasady i lista komponentów: [frontend/README.md](../frontend/README.md).
- `layouts/base.html`: Bootstrap 5 (lokalnie w `static/vendor`), navbar z wyborem mieszkania, komunikaty `flash`.
- Pulpit mieszkania: „Moje zadania”, „Pula do wzięcia”, zaległe, lista członków.
- Przyciski akcji („Biorę”, „Wykonane”, „Usuń”) to małe formularze POST z CSRF, bez linków GET.
- Potwierdzenia akcji destrukcyjnych przez osobną stronę lub modal Bootstrapa (JS z pliku, nie inline).
- Kolor użytkownika: `USER_COLORS` w `backend/core/constants.py` i odpowiadające mu klasy `.u-color-0` … `.u-color-11` w `frontend/static/css/components/avatar.css` (zgodność pilnuje test). W formularzu profilu wybór z listy, a `color_index` jest walidowany zakresem 0–11 (D-6).
- Wystąpienia „planowane” w kalendarzu są wyróżnione (np. przerywana ramka), żeby było widać, że nie istnieją jeszcze w bazie.

---

## 7. Testy (pytest)

`conftest.py`:
- fabryka aplikacji z `TestingConfig`: osobna baza PostgreSQL z `TEST_DATABASE_URL` (lokalnie `docker compose up -d db-test`, w CI usługa postgres, w Dockerze profil `test`), `WTF_CSRF_ENABLED=False` (poza testami CSRF), `RATELIMIT_ENABLED=False` (poza testami limitera, bo inaczej testy logowania losowo dostawałyby 429), `SESSION_COOKIE_SECURE=False`;
- fixture `make_app(**overrides)` do aplikacji z innymi ustawieniami (np. włączony CSRF, wyłączony `/_ui/`);
- fixture'y `client`, `user_a`, `user_b`, `flat_a` (admin A), `flat_b` (admin B), `member_of_a`;
- helper `login(client, user)` ustawiający `_user_id = user.session_token` przez `client.session_transaction()`. Dzięki temu ścieżka B może testować zadania, zanim powstanie interfejs logowania ze ścieżki A.

Kluczowe scenariusze:

1. **Auth:** rejestracja, odrzucenie hasła < 12 znaków, duplikat e-maila, ogólny komunikat i status 401 przy błędzie, 429 po 5 nieudanych próbach (udane się nie liczą), blokada konta po 10 nieudanych z tym samym komunikatem, flagi ciasteczka.
2. **Sesje (T-07):** ciasteczko zapisane przed wylogowaniem po wylogowaniu nie działa; to samo po zmianie hasła; `next=https://evil.example` i `next=//evil.example` przekierowują na `/flats`.
3. **IDOR (T-01):** użytkownik B próbuje GET/POST na każdą trasę `/flats/<flat_a>/…` → 404; B podstawia ID zadania, członkostwa albo zaproszenia z mieszkania A pod własne mieszkanie → 404.
4. **Eskalacja (T-02):** członek (nie admin) wysyła POST na każdą trasę admina → 403, stan bazy bez zmian. Jeden test sparametryzowany listą tras admina.
5. **ID z formularzy:** członek przypisuje zadanie innej osobie lub tworzy rotację z innymi → odmowa; admin przypisuje osobę z innego mieszkania lub `pending` → błąd walidacji; `task_type_id` z innego mieszkania → błąd walidacji.
6. **CSRF (T-06):** z włączonym CSRF POST bez tokenu → 400.
7. **Zaproszenia (T-08):** wygasły, unieważniony i błędny token → brak dołączenia; poprawny token → `pending`, dopiero akceptacja admina → `active`; ponowne użycie przez członka lub osobę odrzuconą nie tworzy nowego wiersza.
8. **XSS (T-05):** zadanie z tytułem `<script>alert(1)</script>` jest w HTML escapowane; nagłówek CSP jest obecny i ma `style-src 'self'`.
9. **Awatary (T-10):** PNG/JPEG przechodzą i są zmniejszane do ≤ 256×256; SVG, HTML z rozszerzeniem `.png`, „bomba dekompresyjna” i plik > 2 MB (413) są odrzucane; nazwa pliku jest losowa.
10. **Zadania:** podwójne „Biorę” → drugie dostaje komunikat „już zajęte”; drugie „Wykonane” dostaje komunikat „już wykonane”; zadania z puli bez osoby nie da się oznaczyć jako wykonane.
11. **Zadania cykliczne (FR-7):** testy jednostkowe funkcji `occurrence`: `daily` / `weekly` / `monthly` z 31 stycznia, rotacja `k mod n`, `pool` bez osoby; `ensure_occurrences` jest idempotentne; zaległe wystąpienie nie wstrzymuje kolejnych; edycja szablonu przelicza tylko przyszłe niewykonane.
12. **Członkowie:** przekazanie roli zostawia jednego admina; admin nie wychodzi bez przekazania roli; jedyny członek po „Opuść” trafia do usunięcia mieszkania; `remove_member` oddaje zadania do puli i usuwa osobę z rotacji; usunięcie mieszkania kasuje zadania, zaproszenia i członkostwa (kaskady z włączonym `PRAGMA foreign_keys`).
13. **Logi:** nieudane logowanie emituje zdarzenie (`caplog`), a w logach nie ma hasła ani tokenu.

Cel pokrycia: **≥ 80%** (`pytest --cov=backend --cov-fail-under=80`).

---

## 8. CI/CD – GitHub Actions (diagram C)

`.github/workflows/ci.yml`, uruchamiany na każdy `pull_request` i `push` na dowolną gałąź (poza `dependabot/**`, które sprawdza ich pull request), z równoległymi jobami:

Każdy job instaluje zależności przez `astral-sh/setup-uv` i `uv sync --locked`.

| Job | Polecenie | Blokuje merge |
| --- | --- | --- |
| tests | `uv run pytest --cov=backend --cov-fail-under=80` na usłudze PostgreSQL 17 | tak |
| bandit (SAST) | `uv run bandit -c pyproject.toml -r backend -ll` | tak |
| pip-audit | `uv export --frozen --no-dev` → `uv run pip-audit --strict --require-hashes -r …` (dokładnie wersje z `uv.lock`) | tak |
| gitleaks | `gitleaks/gitleaks-action` | tak |
| templates | `uv run --no-project python scripts/check_templates.py`: błąd przy `|safe`, `Markup(`, inline `<script>` bez `src`, atrybutach `on*=`, `style=` i adresach `javascript:` | tak |
| container | po wszystkich powyższych: budowa obrazu `runtime` (bez publikacji), start przez `compose.yaml`, sprawdzenie ograniczeń i skan uruchomionego kontenera Trivy (`docker/scan.sh`); blokuje przy `HIGH`, `CRITICAL` i sekretach | tak |
| dast | po zadaniu container: osobna kopia aplikacji z kontami demo (`compose.dast.yaml`) i OWASP ZAP z logowaniem (`.zap/automation.yaml`, `docker/dast.sh`). Szybki skan pasywny przy każdym pushu i pull requeście, pełny z atakami co tydzień i ręcznie (`.github/workflows/dast.yml`); raport HTML jako artefakt; blokuje przy `Medium`, `High`, odpowiedzi 5xx i niepełnym skanie | tak |

Wyniki skanu, wyjątki i ograniczenia: [RAPORT_DAST.md](RAPORT_DAST.md).

`.github/dependabot.yml`: ekosystemy `uv`, `github-actions`, `docker` i `docker-compose`, co tydzień.

Ochrona gałęzi `main` w ustawieniach repo: wymagane zielone checki i PR. Ustawia ją właściciel repozytorium ręcznie.

`Dockerfile` (od etapu 2): `python:3.13-alpine` + uv, etapy `base` → `test` oraz osobny `runtime`, który dostaje z `base` tylko gotowe zależności; w obrazie produkcyjnym użytkownik bez roota, bez `pip` i `uv`, `HEALTHCHECK` na `/ready`, `gunicorn --workers 1 --threads 4 --no-control-socket wsgi:app` (D-16). `/health` jest liveness probe (HTTP 200, bez zależności od bazy), a `/ready` sprawdza połączenie z bazą. W etapie 9 dochodzi wolumen na awatary i konfiguracja proxy z HTTPS.

---

## 9. Etapy realizacji

Każdy etap to osobna gałąź i PR przechodzący przez CI. Po wspólnym etapie 3 praca idzie dwiema równoległymi ścieżkami.

| Etap | Kto | Zakres | Rezultat |
| --- | --- | --- | --- |
| **1** (zrobione) | razem | README, REQUIREMENTS, diagramy, plan | zrobione |
| **2. Szkielet + CI** (zrobione) | A | warstwy MVC, `create_app`, config z `.env`, rozszerzenia, Alembic, nagłówki bezpieczeństwa, strony błędów; frontend: motyw jasny/ciemny, strona główna, logowanie i rejestracja (formularze z walidacją), biblioteka komponentów `/_ui/`; uv; Docker (aplikacja + PostgreSQL); workflow CI (testy na PostgreSQL, Bandit, pip-audit, gitleaks, kontrola szablonów, obraz Dockera), Dependabot | aplikacja startuje w Dockerze, testy zielone |
| **3. Fundament** (zrobione) | razem, krótko | wszystkie modele z sekcji 3 (kaskady, ograniczenia) i pierwsza migracja Alembica, `flask seed-demo`, typy domyślne, dekoratory `@flat_member_required` / `@flat_admin_required`, helpery walidacji przynależności, `audit.py`, fixture'y testowe z logowaniem przez sesję, szkielet `release_member_tasks`, aktualizacja diagramu bazy | obie ścieżki mogą pracować niezależnie |
| **4. Auth + profil** (zrobione) | A | rejestracja, logowanie z limiterem i blokadą konta, `session_token`, wylogowanie, `is_safe_next`, profil z paletą kolorów, zmiana hasła, awatary | FR-1, FR-2; SR-1, 2, 3, 9 |
| **5. Mieszkania i członkowie** (zrobione) | A | tworzenie, pulpit, zaproszenia, prośby, akceptacja, odrzucenie, usuwanie, przekazanie roli, opuszczenie, usunięcie mieszkania, `remove_member` | FR-3, 4, 5; SR-4, 8; testy IDOR i eskalacji |
| **6. Zadania** (zrobione) | B | CRUD zadań jednorazowych, typy, pula, „Biorę”, przypisanie, wykonanie (warunkowe UPDATE), walidacja ID z formularzy | FR-6, FR-8 |
| **7. Zadania cykliczne** (zrobione) | B | `services/recurrence.py`, szablony i wystąpienia, tryby fixed / rotation / pool, `rotation_member`, implementacja `release_member_tasks` | FR-7, testy rotacji |
| **8. Kalendarz** (zrobione) | B | widok miesiąca, nawigacja, wystąpienia planowane, kolory użytkowników | FR-9 |
| **9. Utwardzenie, DAST, wdrożenie** | A (review B) | przegląd CSP i szablonów, wolumen na awatary, `ProxyFix` za proxy, wybór hosta z HTTPS (D-16), ZAP z logowaniem, poprawki z raportu, pokrycie ≥ 80% | raport ZAP, raport Bandit, działająca instancja |
| **10. Dokumentacja końcowa** | razem | instrukcja uruchomienia w README, zrzuty ekranu, opis wyników skanów, aktualizacja modelu zagrożeń: status kontroli i ryzyka szczątkowe (enumeracja przy rejestracji, celowa blokada cudzego konta, wylogowanie na wszystkich urządzeniach, przesuwanie kolejki rotacji) | gotowe do oddania |

Zasady współpracy:
- każdy PR recenzuje druga osoba;
- PR-y z etapów 5 i 7 (uprawnienia, przypisania, odejście członka) muszą zawierać testy dostępu z obcego konta i z konta członka;
- zmiany w modelach po etapie 3 uzgadniamy wspólnie, a każda trafia do PR-a razem z migracją Alembica (D-15).

---

## 10. Uruchomienie lokalne

Instrukcja krok po kroku jest w [README.md](../README.md#uruchomienie). W skrócie:

```bash
cp .env.example .env                                            # uzupełnić SECRET_KEY i POSTGRES_PASSWORD
docker compose up --build                                       # aplikacja + PostgreSQL, http://localhost:8000
docker compose -f compose.yaml -f compose.dev.yaml up --build   # tryb dev z przeładowaniem
docker compose --profile test run --rm tests                    # testy na PostgreSQL
docker compose up -d db-test && uv run pytest                   # testy lokalnie na bazie testowej PostgreSQL
uv run flask --app wsgi db migrate -m "opis zmiany"             # nowa migracja po zmianie modeli
```

---

## 11. Definition of Done dla każdego PR

- [ ] CI zielone (testy, Bandit, pip-audit, gitleaks, kontrola szablonów),
- [ ] nowe trasy mieszkania mają `@flat_member_required` / `@flat_admin_required` i testy: obce konto → 404, członek na trasie admina → 403,
- [ ] zasoby mieszkania pobierane z filtrem `flat_id`, a ID z formularzy sprawdzane względem mieszkania,
- [ ] formularze zmieniające dane mają CSRF i używają POST,
- [ ] brak `|safe` i `Markup()` na danych użytkownika, brak inline JS i atrybutów `style`,
- [ ] operacje typu „sprawdź i zmień” (np. „Biorę”, „Wykonane”) zrobione jako warunkowy UPDATE,
- [ ] zdarzenia bezpieczeństwa logowane przez `audit.py`, bez haseł i tokenów w logach,
- [ ] brak sekretów w kodzie,
- [ ] review drugiej osoby z zespołu.

---

## 12. Historia zmian planu

- **v1 (2026-10-22):** pierwsza wersja.
- **v2 (2026-10-22):** poprawki po przeglądzie planu:
  - kolor użytkownika z palety zamiast atrybutu `style`, zgodnie z CSP (D-6),
  - zadania cykliczne jako szablon i wystąpienia wyliczane z numeru (sekcja 3.1),
  - limiter liczy tylko nieudane próby, do tego blokada konta i `ProxyFix`,
  - unieważnianie sesji przez `session_token` (D-13),
  - walidacja ID z formularzy względem mieszkania,
  - `PRAGMA foreign_keys` i kaskady w SQLite,
  - ochrona parametru `next`, warunkowe UPDATE, logi bezpieczeństwa,
  - zabezpieczenia awatarów przed „bombą dekompresyjną”,
  - 403 dla członka na trasach admina (D-5),
  - nowe decyzje D-8 … D-17: przypisywanie, pula, odejście członka, ostatni członek, zaproszenia, enumeracja, migracje, wdrożenie, czas,
  - nowy podział pracy z wspólnym etapem 3 i dwiema równoległymi ścieżkami,
  - ZAP z logowaniem i kontrola szablonów w CI.
- **v3 (2026-10-22):** szkielet aplikacji (etap 2):
  - PostgreSQL w Dockerze zamiast SQLite, migracje Alembica zamiast `init-db` (D-15, D-16),
  - uv z `pyproject.toml` i `uv.lock` zamiast `requirements*.txt` (D-18),
  - warstwy MVC: kontrolery, serwisy, repozytoria, modele (D-19),
  - frontend z własnym motywem i biblioteką komponentów (D-20),
  - poprawka CSP: `img-src 'self' data:`, bo bez tego nie działają ikony SVG z CSS Bootstrapa,
  - CI oparte na uv, z testami na PostgreSQL i budową obrazu Dockera.
- **v4 (2026-10-23):** porządek we frontendzie: cały widok w `frontend/` (szablony `layouts/`, `components/`, `pages/`; CSS i JS podzielone na komponenty), zasady w `frontend/README.md`, testy struktury w `tests/frontend/test_structure.py` (D-20).
- **v5 (2026-10-23):** porządek w backendzie: pakiet `app/` → `backend/`, konfiguracja, rozszerzenia i stałe w `backend/core/`, migracje w `backend/migrations/`, dane makiet w `backend/demo_data.py`, `error_controller.py`; testy podzielone na `tests/backend/`, `tests/frontend/`, `tests/scripts/`; zasady warstw w `backend/README.md` (D-19).
- **v6 (2026-10-23):** etap 3 zrobiony: modele, pierwsza migracja z typami globalnymi, job CI dla migracji, hasła i tokeny, ładowanie sesji po `session_token`, repozytoria, dekoratory dostępu, dziennik zdarzeń bezpieczeństwa, `release_member_tasks`, `flask seed-demo`, diagram Mermaid; decyzje D-21–D-25.
- **v7 (2026-10-23):** testy wyłącznie na PostgreSQL (D-26): baza `db-test` dostępna lokalnie, usunięte obejścia dla SQLite z kodu i migracji.
- **v8 (2026-10-23):** etap 4 zrobiony: rejestracja, logowanie z limitem na IP i blokadą konta, wylogowanie z rotacją tokenu, bezpieczne `next`, profil (nazwa, kolor, hasło, awatar), lista mieszkań, menu użytkownika; decyzje D-27–D-30.
- **v9 (2026-10-28):** uproszczenie interfejsu: krótsze teksty na stronie głównej, w logowaniu, rejestracji, profilu i liście mieszkań, bez sekcji o bezpieczeństwie na stronie głównej; punkty i ranking usunięte z aplikacji (D-31), w bibliotece komponentów ranking zastąpiła lista członków; pliki awatarów zapisywane z prawami 0644.
- **v10 (2026-12-04):** etapy 6–8 zrobione według [PLAN_KALENDARZ_I_ZADANIA.md](PLAN_KALENDARZ_I_ZADANIA.md): „Biorę”, „Wykonane” i przypisanie przez admina (warunkowe UPDATE), serie z rotacją, stałą osobą albo pulą (`services/recurrence.py`, `RecurrenceService`, pełne `release_member_tasks`), kalendarz miesiąca i strona mieszkania z licznikami i listą zadań, dane demo z seriami; decyzje D-32–D-34; CI na każdy push i pull request.
