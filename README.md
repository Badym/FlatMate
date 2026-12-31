# FlatMate – menedżer mieszkania współdzielonego

Aplikacja webowa do podziału obowiązków w mieszkaniu współdzielonym: zadania domowe jednorazowe i cykliczne z rotacją osób, pula zadań do wzięcia i wspólny kalendarz. Każde mieszkanie to osobna, odizolowana grupa.

Projekt realizowany w ramach przedmiotu **Projektowanie, Bezpieczeństwo i Operacje (DevSecOps)**, Politechnika Śląska.

## Członkowie zespołu

| Imię i nazwisko | 
| --- | 
| Patryk Czakon | 
| Błażej Sztefka | 

## Wybrany język i technologie

- **Backend:** katalog `backend/` – Python 3.13 + Flask, architektura warstwowa MVC (kontrolery, serwisy, repozytoria, modele) ([zasady](backend/README.md))
- **Frontend:** katalog `frontend/` – szablony Jinja2 podzielone na layouty, komponenty i strony, Bootstrap 5.3, Bootstrap Icons, własny motyw z trybem jasnym i ciemnym ([zasady](frontend/README.md))
- **Baza danych:** PostgreSQL 17 w Dockerze, migracje Alembic (Flask-Migrate)
- **Biblioteki:** Flask-SQLAlchemy, Flask-Login, Flask-WTF, Flask-Limiter, Pillow
- **Narzędzia:** uv (zależności), Docker Compose, GitHub Actions (pytest, Bandit, pip-audit, gitleaks, Trivy, OWASP ZAP)

## Krótki opis

**Jaki problem rozwiązuje?** W mieszkaniach współdzielonych obowiązki domowe są dzielone nierówno, ustalenia giną w czatach, a nikt nie pamięta, czyja jest kolej na sprzątanie łazienki ani kto ostatnio kupował środki czystości.

**Kto będzie z niej korzystał?** Osoby mieszkające razem: studenci w akademikach i wynajmowanych mieszkaniach, współlokatorzy, pary i rodziny.

**Dlaczego jest potrzebna?** Daje jedno wspólne miejsce z jasnym podziałem obowiązków. Zadania cykliczne same przechodzą na kolejną osobę. Każde mieszkanie widzi wyłącznie własne dane.

**Jaką podstawową czynność umożliwia?** Zalogowany użytkownik tworzy mieszkanie lub do niego dołącza, a następnie dodaje, przypisuje, przejmuje i oznacza jako wykonane zadania domowe swojego mieszkania.

## Główne funkcje

- rejestracja, logowanie i edycja profilu,
- mieszkania z rolą admina; dołączanie przez link zaproszenia z akceptacją admina,
- zadania jednorazowe i cykliczne (codziennie, co tydzień, co miesiąc) z typem i terminem; rotacja, stała osoba lub pula „do wzięcia”; przyciski „Biorę” i „Wykonane”,
- strona mieszkania: kalendarz miesiąca z zadaniami w kolorach osób, liczniki (moje, do wzięcia, zaległe) i zwijana lista zadań z filtrami: wszystkie, moje, pula, zaległe i wykonane.

Wszystkie funkcje z listy działają. „Dziś” i „zaległe” liczone są w strefie Europe/Warsaw (ustawienie `APP_TIMEZONE`).

## Struktura projektu

- `backend/` – kod aplikacji, `frontend/` – szablony, style i skrypty,
- `tests/` – testy (pytest),
- `pyproject.toml` – zależności z wersjami (dokładne wersje w `uv.lock`),
- `.env.example` – wzór konfiguracji; lokalny `.env` z sekretami tworzy `start.ps1`, a `.gitignore` wyklucza go z repozytorium,
- `Dockerfile`, `compose.yaml` – obraz aplikacji i kontenery, `compose.dev.yaml` – tryb deweloperski,
- `start.ps1` – uruchomienie jednym poleceniem.

## Baza danych

PostgreSQL z 7 tabelami (`users`, `flats`, `memberships`, `invites`, `task_types`, `tasks`, `rotation_members`) powiązanymi przez id użytkownika, np. `memberships.user_id`, `tasks.assignee_id`. Hasła są zapisywane jako hash (scrypt). Tabele tworzą migracje automatycznie przy starcie aplikacji, bez ręcznej konfiguracji. Schemat: [docs/diagram_bazy_danych.md](docs/diagram_bazy_danych.md).

## Uruchomienie

Wymagania: Windows 10/11, Git, [Docker Desktop](https://docs.docker.com/get-docker/) z uruchomionym Docker Engine oraz PowerShell. Python, PostgreSQL ani `uv` nie są potrzebne do uruchomienia aplikacji.

Jeśli Git i Docker Desktop nie są zainstalowane, możesz zainstalować je przez `winget`:

```powershell
winget install --id Git.Git -e
winget install --id Docker.DockerDesktop -e
```

Po instalacji uruchom Docker Desktop i poczekaj, aż Docker Engine będzie działał.

Sklonuj repozytorium, przejdź do jego katalogu i uruchom aplikację:

```powershell
git clone https://github.com/Badym/FlatMate.git
cd FlatMate
git switch develop
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

`-ExecutionPolicy Bypass` jest potrzebne, bo Windows domyślnie blokuje uruchamianie skryptów PowerShella; działa tylko dla tego jednego uruchomienia.

Przy pierwszym uruchomieniu skrypt tworzy z `.env.example` lokalny plik `.env` z losowym kluczem aplikacji oraz hasłami bazy i kont demo (plik jest ignorowany przez Git). Przy kolejnych uruchomieniach zachowuje te hasła i synchronizuje hasło roli PostgreSQL z `.env`, bez usuwania danych. Migracje bazy wykonują się automatycznie. Domyślny adres aplikacji to http://localhost:8000; jeśli zmieniono `WEB_PORT`, użyj ustawionego portu.

### Sprawdzenie stanu

- `GET /health` — liveness aplikacji, publiczny i niezależny od bazy danych. Przykład:

  ```powershell
  Invoke-RestMethod http://localhost:8000/health
  ```

  Odpowiedź HTTP 200:

  ```json
  {"status": "ok"}
  ```

  Z kodem odpowiedzi: `curl.exe -i http://localhost:8000/health` (pierwsza linia: `HTTP/1.1 200 OK`).

- `GET /ready` — gotowość aplikacji do obsługi żądań, w tym dostępność bazy. Przykład:

  ```powershell
  Invoke-RestMethod http://localhost:8000/ready
  ```

  Przy działającej bazie zwraca HTTP 200 i `{"status":"ok","database":"ok"}`. Jeśli baza jest niedostępna, zwraca HTTP 503 i `{"status":"degraded","database":"error"}`.

### Dane demo i tryb deweloperski

Dane demonstracyjne (trzy konta, mieszkanie, zadania jednorazowe i serie z rotacją) można utworzyć poleceniem `docker compose exec web flask --app wsgi seed-demo`. Wygenerowane hasło znajduje się w `.env` w polu `DEMO_PASSWORD`; zaloguj się np. jako `ola@flatmate.example`. Polecenie seedowania jest wyłączone w środowisku produkcyjnym.

Tryb deweloperski z automatycznym przeładowaniem kodu i biblioteką komponentów pod `/_ui/`:

```powershell
docker compose -f compose.yaml -f compose.dev.yaml up --build
```

Porty można zmienić w `.env` (`WEB_PORT`, `POSTGRES_PORT`). Szczegółowa instrukcja instalacji Dockera, praca bez kontenera aplikacji (uv) i rozwiązywanie problemów: [docs/URUCHOMIENIE.md](docs/URUCHOMIENIE.md).

Szczegóły architektury i etapy prac: [docs/PLAN_IMPLEMENTACJI.md](docs/PLAN_IMPLEMENTACJI.md). Model danych: [docs/diagram_bazy_danych.md](docs/diagram_bazy_danych.md).

## Testy

Narzędzie: **pytest**, z pytest-cov (pokrycie kodu) i pytest-randomly (losowa kolejność testów). Testy są w katalogu `tests/` i działają w kontenerze na osobnej, tymczasowej bazie PostgreSQL. Nie korzystają z bazy aplikacji, zewnętrznych usług ani plików z komputera. Każdy test tworzy własne dane, a kolejność jest losowana przy każdym uruchomieniu.

Wszystkie testy jednym poleceniem (potrzebny tylko Docker):

```powershell
docker compose --profile test run --rm --build tests
```

Jedna kategoria, np. testy bezpieczeństwa:

```powershell
docker compose --profile test run --rm --build tests pytest -m security -v
```

| Kategoria | Marker | Testów | Zakres |
| --- | --- | --- | --- |
| Jednostkowe | `unit` | 342 | pojedyncze funkcje: rejestracja, logowanie, profil i awatar, mieszkania i zaproszenia, zadania i filtry, „Biorę” i „Wykonane”, terminy i rotacja serii, kalendarz, zwijane panele i grupy listy zadań, modele, repozytoria, konfiguracja |
| Integracyjne | `integration` | 8 | scenariusze użytkownika w `tests/integration/`: konto i profil, zmiana hasła, dołączenie przez zaproszenie, zadanie od dodania do usunięcia, przekazanie mieszkania, „Biorę” i „Wykonane”, rotacja serii, kalendarz strony mieszkania |
| Bezpieczeństwa | `security` | 170 | cudze mieszkania i zadania, wyścigi przy „Biorę” i „Wykonane”, rotacja tylko przez admina, zakres miesiąca w kalendarzu, prośby o dołączenie tylko dla admina, podrobione ciasteczko paneli, za krótkie hasło, blokada konta i limity prób, sesje, CSRF, XSS, nagłówki, przekierowania, złośliwe pliki, znak zerowy w tekście i za duże numery w adresie |
| Endpoint | `endpoint` | 4 | `/health` zwraca 200 i `{"status": "ok"}`, `/ready` sprawdza bazę |

Wynik zawiera pokrycie kodu (wymagane minimum 80%). Te same testy uruchamia automatycznie CI (niżej).

## Ciągła integracja

Narzędzie: **GitHub Actions**. Konfiguracja: [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

Pipeline uruchamia się sam po każdym pushu na dowolną gałąź i przy każdym pull requeście. Każde zadanie działa na świeżej maszynie Ubuntu od GitHuba i samo pobiera kod z repozytorium. Zadania wykonują się równolegle. Dwa ostatnie czekają na wcześniejsze: kontener rusza, gdy wszystkie pozostałe się powiodą, a DAST po kontenerze:

| Zadanie | Co robi |
| --- | --- |
| Testy (pytest + PostgreSQL) | instaluje zależności z `uv.lock`, uruchamia bazę PostgreSQL i wszystkie testy z pokryciem kodu (minimum 80%) |
| Migracje (Alembic + PostgreSQL) | migracje w górę, w dół i ponownie w górę oraz zgodność modeli z migracjami |
| Bandit (SAST) | statyczna analiza bezpieczeństwa kodu |
| pip-audit (zależności) | znane podatności w bibliotekach |
| gitleaks (sekrety) | hasła i klucze w historii repozytorium |
| Kontrola szablonów (CSP/XSS) | niebezpieczne konstrukcje w szablonach |
| Kontener (budowa i skan Trivy) | budowa obrazu, uruchomienie kontenera z bazą, sprawdzenie ograniczeń i skan uruchomionego kontenera |
| DAST (OWASP ZAP) | szybki skan działającej aplikacji po zalogowaniu; pełny skan z atakami działa osobno, co tydzień |

Wynik widać przy commicie i w pull requeście: zielony ptaszek, gdy wszystkie zadania przeszły, albo czerwony krzyżyk z nazwą zadania, które się nie powiodło. Logi są w zakładce Actions. Pull request z czerwonym wynikiem nie jest scalany.

## Kontrola bezpieczeństwa (Etap 5)

W projekcie zastosowano analizę statyczną kodu oraz SCA:

- **Bandit 1.9.4** — analizuje kod Python w katalogu `backend/` pod kątem niebezpiecznych konstrukcji i słabych ustawień.
- **pip-audit 2.10.1** — sprawdza zależności produkcyjne wyeksportowane z `uv.lock` względem znanych podatności CVE.
- **gitleaks** — skanuje repozytorium i historię Git pod kątem wycieków sekretów.

Wersje narzędzi Python są zapisane w [`requirements-security.txt`](requirements-security.txt).

### Uruchomienie lokalne

Zainstaluj narzędzia bezpieczeństwa i wykonaj skany:

```powershell
uv sync --locked
uv run bandit -c pyproject.toml -r backend -f json -o bandit-report.json
uv export --frozen --no-dev --no-emit-project --format requirements-txt -o $env:TEMP\flatmate-audit.txt
uv run pip-audit --strict --require-hashes --disable-pip --ignore-vuln CVE-2026-137940 -r $env:TEMP\flatmate-audit.txt -f json -o pip-audit-report.json
```

Analiza obejmuje:

- wszystkie pliki Python w `backend/`, z pominięciem katalogów wskazanych w sekcji `[tool.bandit]`,
- wszystkie zależności produkcyjne zapisane w `uv.lock`,
- historię Git i bieżący stan repozytorium w przypadku gitleaks.

### Uruchomienie w CI

Skany uruchamiają się automatycznie przy każdym `push` na dowolną gałąź oraz każdym pull requeście przez GitHub Actions. Joby `Bandit (SAST)`, `pip-audit (zależności)` i `gitleaks (sekrety)` działają równolegle z testami i migracjami.

- niepotwierdzony wynik Bandit lub pip-audit powoduje niezaliczenie pipeline'u,
- jedyny wyjątek pip-audit to `CVE-2026-137940` (Pillow, moduł `ImageMath`, którego aplikacja nie używa); usuwamy go po wydaniu wersji z poprawką, uzasadnienie jest w raporcie,
- wynik Bandit jest publikowany jako artefakt joba,
- raport końcowy znajduje się w [`docs/RAPORT_KONTROLI_BEZPIECZENSTWA.md`](docs/RAPORT_KONTROLI_BEZPIECZENSTWA.md).

## Konteneryzacja (Etap 6)

Aplikacja działa w dwóch kontenerach opisanych w [`compose.yaml`](compose.yaml):

| Kontener | Obraz | Zadanie |
| --- | --- | --- |
| `web` | budowany z [`Dockerfile`](Dockerfile) na bazie `python:3.13-alpine` | aplikacja FlatMate (gunicorn) |
| `db` | `postgres:17-alpine` | baza danych |

Dane są w wolumenach `pgdata` (baza) i `avatars` (zdjęcia), więc wymiana kontenera ich nie usuwa.

### Uruchomienie kontenera

Najprościej skryptem, który tworzy też plik `.env` z losowymi hasłami:

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

Gdy `.env` już istnieje, wystarczy Docker Compose:

```powershell
docker compose up -d --build
```

Stan kontenerów pokazuje `docker compose ps`, logi `docker compose logs -f web`, a zatrzymuje je `docker compose down`.

### Dostęp do aplikacji

Aplikacja w kontenerze nasłuchuje na porcie 8000, udostępnionym tylko na tym komputerze: **http://localhost:8000**. Inny port ustawia `WEB_PORT` w `.env`. Czy kontener jest gotowy, pokazuje http://localhost:8000/ready.

### Ograniczenia kontenerów

| Zabezpieczenie | `web` | `db` |
| --- | --- | --- |
| Użytkownik bez uprawnień administratora | `flatmate` (UID 999) | `postgres` (UID 70) |
| Bez dodatkowych uprawnień systemu (`cap_drop: ALL`, `no-new-privileges`) | tak | tak |
| System plików tylko do odczytu | tak, zapis tylko do `/tmp` i katalogu awatarów | nie, baza zapisuje dane |
| Limit pamięci | 768 MB | 512 MB |
| Limit procesora | 1 rdzeń | 1 rdzeń |
| Limit procesów | 100 | 150 |

Hasła są w `.env`, a nie w obrazie. Obraz produkcyjny nie zawiera `pip`, `uv` ani testów.

### Skaner bezpieczeństwa: Trivy

[Trivy](https://trivy.dev) 0.77.0 sprawdza system plików **uruchomionego** kontenera aplikacji: pakiety Alpine, biblioteki Pythona i pozostawione sekrety. Podatność `HIGH` lub `CRITICAL` albo znaleziony sekret zatrzymuje pipeline. Nie ma żadnych wyjątków. Pełny raport CI zapisuje jako artefakt `trivy-report`.

Ten sam skan lokalnie, przy działającej aplikacji:

```powershell
New-Item -ItemType Directory -Force .scan
docker export -o .scan/container.tar flatmate-web-1
docker compose --profile scan run --rm scan
```

Jeśli skan znajdzie podatności, najpierw zbuduj obraz od nowa z aktualnymi poprawkami i powtórz skan:

```powershell
docker compose build --pull --no-cache web
docker compose up -d
```

## Testy dynamiczne (DAST)

Bandit czyta kod, a Trivy sprawdza kontener. [OWASP ZAP](https://www.zaproxy.org) 2.17.1 testuje **działającą** aplikację od zewnątrz, tak jak atakujący: loguje się na konto demo, przechodzi strony, wysyła formularze i ocenia odpowiedzi. Opis prostym językiem, krok po kroku: [`docs/DAST_JAK_TO_DZIALA.md`](docs/DAST_JAK_TO_DZIALA.md).

| Tryb | Kiedy | Co robi |
| --- | --- | --- |
| Szybki | przy każdym pushu i pull requeście, zadanie „DAST (OWASP ZAP)” | przechodzi strony publiczne i strony po zalogowaniu, sprawdza nagłówki, ciasteczka i treść odpowiedzi; bez ataków |
| Pełny | w każdy poniedziałek w nocy (gałąź `main`) i ręcznie: Actions → DAST (OWASP ZAP) → Run workflow | dodatkowo prawdziwe ataki: XSS (także w przeglądarce), SQL injection, wstrzykiwanie poleceń i szablonów, dostęp do plików serwera |

Pipeline zatrzymują:

- znalezisko o ryzyku Medium albo High,
- odpowiedź 5xx, bo oznacza dane, których aplikacja nie umie obsłużyć,
- skan niepełny: nieudane logowanie albo reguła ucięta limitem czasu. Taki skan wyglądałby na czysty.

Raport HTML i JSON jest w artefakcie `zap-report`.

### Uruchomienie skanu lokalnie

Potrzebny jest Docker i plik `.env` (tworzy go `start.ps1`). Skan działa na osobnej kopii aplikacji z bazą w pamięci ([`compose.dast.yaml`](compose.dast.yaml)), więc nie zmienia Twoich danych:

```powershell
docker compose -f compose.dast.yaml run --rm --build zap
```

Pełny skan z atakami:

```powershell
docker compose -f compose.dast.yaml run --rm --build zap pelny
```

Po skanie usuń kopię:

```powershell
docker compose -f compose.dast.yaml down -v
```

Raport: `.scan/zap/zap-report.html`. Plan skanu z wyjątkami i ich uzasadnieniem jest w [`.zap/automation.yaml`](.zap/automation.yaml), a wyniki i decyzje w [`docs/RAPORT_DAST.md`](docs/RAPORT_DAST.md).

Skanować wolno tylko własną aplikację: pełny tryb wysyła prawdziwe ataki.
