# Raport kontroli bezpieczeństwa – Etap 5

**Projekt:** FlatMate  
**Data skanów:** 2026-12-08  
**Analizowany kod:** gałąź robocza i historia aktualnego repozytorium  
**Zakres:** katalog `backend/`, zależności produkcyjne z `uv.lock`, sekretów repozytorium

## Wersje narzędzi

| Narzędzie | Wersja | Przeznaczenie |
| --- | --- | --- |
| Bandit | 1.9.4 | statyczna analiza bezpieczeństwa kodu Python |
| pip-audit | 2.10.1 | analiza znanych podatności zależności Python |
| gitleaks | zintegrowane przez `gitleaks/gitleaks-action` w CI | skanowanie sekretów w repozytorium i historii Git |

## Wyniki

| Narzędzie | Identyfikator | Miejsce występowania | Opis ryzyka | Podjęta decyzja | Weryfikacja |
| --- | --- | --- | --- | --- | --- |
| Bandit | B105 | `backend/core/constants.py:17` — `PASSWORD_CHANGE_RATE_LIMIT = "10 per hour"` | Bandit potraktował nazwę stałej i wartość jako możliwie zakodowane hasło. Wartość opisuje limit zmiany hasła Flask-Limiter i nie jest tajnym sekretem. | Uzasadnione wyciszenie pojedynczego zgłoszenia za pomocą `# nosec B105`. Globalne wyciszenia nie zostały zastosowane. | Ponowny skan po dodaniu `nosec B105`; wynik po wyciszeniu 0 pozycji; skanowany zakres pozostaje bez zmiany. |
| pip-audit | brak zgłoszeń CVE | zależności produkcyjne z `uv.lock` | Nie wykryto znanej podatności w sprawdzonych wersjach bibliotek. | Brak aktualizacji – wszystkie sprawdzone zależności są wolne od zgłoszeń w bazie pip-audit. | Ponowny audyt poleceniem eksportującym produkcyjne zależności z `uv.lock` i uruchamiającym `pip-audit --strict --require-hashes --disable-pip`; wynik 0 podatnych pakietów. |
| gitleaks | brak potwierdzonych nowych sekretów | repozytorium i historia Git | Niepotwierdzony wyciek sekreta może prowadzić do przejęcia sesji, bazy lub kont zewnętrznych. | Sekrety pozostają poza repozytorium; istniejący `.gitleaksignore` został ograniczony do jednego testowego fałszywego alarmu w starej wersji testu. | Job `gitleaks` uruchamiany w CI po pełnym pobraniu historii (`fetch-depth: 0`). |

## Zgłoszone ostrzeżenia i decyzje

Wynik Bandit zawierał jedno fałszywe alarmowe zgłoszenie B105, które zostało wyciszone tylko w jednej wskazanej linii i opisane w tabeli.
Nie zastosowano globalnego wyciszania wyników Bandit ani pomijania podatnych pakietów przez pip-audit.

## Podział zadań Etapu 5

| Zadanie | Odpowiedzialność |
| --- | --- |
| Konfiguracja i uruchomienie Bandit, interpretacja wyników | Patryk Czakon |
| Konfiguracja i uruchomienie pip-audit, aktualizacja zależności przy przyszłym zgłoszeniu | Błażej Sztefka |
| Integracja skanów z CI i uzupełnienie raportu | Patryk Czakon i Błażej Sztefka |

## Raport i artefakty CI

- konfiguracja skanów: [`.github/workflows/ci.yml`](../.github/workflows/ci.yml),
- wynik JSON Bandit może być pobrany jako artefakt joba `Bandit (SAST)`,
- lista narzędzi: [`requirements-security.txt`](../requirements-security.txt),
- wynik pip-audit nie powinien być traktowany jako poprawny przy braku aktualizacji bazy podatności lub błędzie narzędzia; pipeline używa trybu `--strict`.
