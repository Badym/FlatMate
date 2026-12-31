# DAST w FlatMate: jak to działa

Ten dokument opisuje prostym językiem, co zostało zrobione w temacie **„Automatyzacja testów bezpieczeństwa aplikacji webowych (DAST) w pipeline CI/CD”**, kiedy co się uruchamia, po co i co sprawdza. Wyniki skanów i decyzje o alarmach są osobno, w [raporcie DAST](RAPORT_DAST.md).

## 1. Najkrócej

Po każdej zmianie w kodzie GitHub sam uruchamia kopię FlatMate i wpuszcza do niej skaner bezpieczeństwa **OWASP ZAP**. Skaner loguje się jak zwykły użytkownik, chodzi po stronach i sprawdza, czy aplikacja jest bezpieczna. Raz w tygodniu robi to samo, ale dodatkowo **naprawdę próbuje się włamać**. Jeśli znajdzie coś poważnego, wynik jest czerwony.

| | Szybki skan | Pełny skan |
| --- | --- | --- |
| **Kiedy** | przy każdym pushu i pull requeście | w każdy poniedziałek w nocy i ręcznie |
| **Co robi** | loguje się, ogląda strony, ocenia odpowiedzi | to samo i dodatkowo wysyła ataki |
| **Po co** | szybko wyłapać błąd przed scaleniem | znaleźć luki, które widać dopiero przy ataku |
| **Ile trwa lokalnie** | ok. 40 sekund | ok. 20 minut |

W CI dochodzi do tego pobranie skanera (ok. 3,5 GB) i zbudowanie aplikacji.

## 2. Co to jest DAST

**DAST** (Dynamic Application Security Testing) to testowanie **działającej** aplikacji od zewnątrz. Skaner nie widzi kodu. Widzi to samo co atakujący: adresy, formularze i odpowiedzi serwera.

Porównanie z domem: SAST czyta projekt budynku, a DAST chodzi dookoła i szarpie za klamki.

| Narzędzie w projekcie | Co sprawdza | Rodzaj |
| --- | --- | --- |
| Bandit | kod źródłowy | SAST |
| pip-audit | biblioteki, których używamy | skan zależności |
| gitleaks | hasła i klucze w repozytorium | skan sekretów |
| Trivy | uruchomiony kontener: system i pakiety | skan kontenera |
| **OWASP ZAP** | **działającą aplikację** | **DAST** |

Żadne z nich nie zastępuje pozostałych. Każde widzi inny rodzaj błędów.

## 3. Kiedy co się uruchamia

| Zdarzenie | Co rusza | Tryb ZAP |
| --- | --- | --- |
| Push na dowolną gałąź (oprócz gałęzi Dependabota) | całe CI, na końcu DAST | szybki |
| Otwarcie pull requesta i każdy nowy commit w nim | całe CI, na końcu DAST | szybki |
| Pull request Dependabota | całe CI, na końcu DAST | szybki |
| Scalenie do `develop` albo `main` | całe CI (scalenie to też push) | szybki |
| Poniedziałek, 2:23 UTC (w Polsce 3:23 zimą, 4:23 latem) | tylko DAST, na gałęzi `main` | **pełny** |
| Ręcznie: Actions → „DAST (OWASP ZAP)” → Run workflow | tylko DAST, na wybranej gałęzi | pełny albo szybki, do wyboru |
| Ręcznie na swoim komputerze | tylko DAST | szybki albo pełny |

**Warto wiedzieć**

- Skan cotygodniowy i przycisk „Run workflow” pojawią się dopiero, gdy plik `dast.yml` trafi na gałąź `main`. Tak działa GitHub.
- Push na gałąź z otwartym pull requestem uruchamia CI dwa razy: raz dla pusha, raz dla pull requesta. To normalne.
- GitHub może opóźnić skan z harmonogramu, a w publicznym repozytorium wyłącza harmonogram po 60 dniach bez aktywności.

## 4. Miejsce DAST w pipeline

```mermaid
flowchart LR
    A[Push albo pull request] --> B[6 zadań naraz:<br/>testy, migracje, Bandit,<br/>pip-audit, gitleaks, szablony]
    B -->|wszystkie zielone| C[Kontener:<br/>budowa i skan Trivy]
    C -->|zielony| D[DAST:<br/>szybki skan ZAP]
    D -->|brak poważnych znalezisk| E[CI zielone]
    B -->|błąd| X[CI czerwone]
    C -->|błąd| X
    D -->|błąd| X
```

DAST jest ostatni celowo. Potrzebuje działającej aplikacji, więc nie ma sensu go uruchamiać, gdy nie przechodzą testy albo nie buduje się kontener.

## 5. Skan krok po kroku

### Przygotowanie (oba tryby)

| Krok | Co się dzieje | Po co |
| --- | --- | --- |
| 1 | CI losuje hasła i klucze tylko na ten przebieg | w repozytorium nie ma żadnych haseł |
| 2 | Startuje osobna baza danych, trzymana w pamięci | ataki nie dotkną prawdziwych danych, a po skanie nic nie zostaje |
| 3 | Buduje się i startuje kopia FlatMate | skanujemy dokładnie ten kod, który jest w commicie |
| 4 | Powstają konta demo z mieszkaniem i zadaniami | skaner ma co oglądać |
| 5 | Startuje ZAP i dostaje plan skanu | plan mówi, co odwiedzić i co pominąć |

Każdy krok czeka na poprzedni. Kopia nie wystawia żadnych portów, więc widzi ją tylko skaner.

### Szybki skan (oba tryby zaczynają od niego)

| Krok | Co robi ZAP | Co sprawdza |
| --- | --- | --- |
| 6 | Przechodzi strony dostępne bez konta | stronę główną, logowanie i rejestrację |
| 7 | Loguje się na konto demo i przechodzi resztę aplikacji, wysyłając też formularze | mieszkania, zadania, członków i profil |
| 8 | Sprawdza, czy logowanie naprawdę się udało | co najmniej jedno udane logowanie i co najmniej 100 znalezionych adresów |
| 9 | Ocenia wszystkie zebrane odpowiedzi | patrz niżej |

Ocena odpowiedzi to **skan pasywny**: ZAP tylko czyta to, co aplikacja odesłała. Szuka na przykład:

- brakujących nagłówków bezpieczeństwa (np. CSP, który utrudnia XSS),
- źle ustawionych ciasteczek,
- formularzy bez ochrony CSRF,
- komunikatów, które zdradzają szczegóły serwera,
- odpowiedzi 5xx, czyli sytuacji, w których aplikacja się wywróciła.

Krok 8 jest ważny. Bez logowania skaner widzi tylko 17 adresów, a po zalogowaniu ponad 200. Gdyby logowanie po cichu się nie udało, skan byłby zielony, choć nic by nie sprawdził.

### Ataki (tylko pełny skan)

| Krok | Co robi ZAP | Czego szuka |
| --- | --- | --- |
| 10 | Wpisuje w formularze fragmenty kodu i sprawdza, czy pojawią się na innych stronach | **trwały XSS**: złośliwy kod zapisany np. w tytule zadania, który uruchomi się u współlokatora |
| 11 | Otwiera najważniejsze strony w prawdziwej przeglądarce | **XSS w przeglądarce**, niewidoczny w samej odpowiedzi serwera |
| 12 | Wysyła pozostałe ataki do każdego formularza i adresu | **SQL injection** (czytanie lub zmiana bazy), **wstrzykiwanie poleceń i szablonów** (uruchomienie kodu na serwerze), **Path Traversal** (czytanie plików serwera), przekierowania na obce strony, ukryte pliki |

XSS idzie pierwszy, bo skaner dodaje setki zadań i mieszkań. Strona mieszkania rośnie, więc każda późniejsza próba trwa dłużej.

### Zakończenie (oba tryby)

| Krok | Co się dzieje | Po co |
| --- | --- | --- |
| 13 | ZAP zapisuje raport HTML i JSON | HTML czyta człowiek, JSON czyta nasz skrypt |
| 14 | Skrypt `dast.sh` czyta raport i decyduje: zielone czy czerwone | jedna, jasna reguła w jednym miejscu |
| 15 | GitHub zapisuje raport jako artefakt `zap-report` | można go pobrać także po nieudanym skanie |

## 6. Kiedy wynik jest czerwony

| Powód | Kod wyjścia | Dlaczego zatrzymuje |
| --- | --- | --- |
| Znalezisko o ryzyku **Medium** albo **High** | 1 | to może być prawdziwa luka |
| Odpowiedź **5xx** | 1 | aplikacja dostała dane, których nie umie obsłużyć |
| **Nieudane logowanie** albo za mało znalezionych stron | 2 | skaner nie zobaczył aplikacji |
| **Atak przerwany limitem czasu** | 2 (albo 1, gdy są też znaleziska) | niedokończony skan wygląda na czysty, choć nie jest |

Znaleziska **Low** i **Informational** są w raporcie, ale nie zatrzymują CI.

Czerwony wynik nie blokuje dziś przycisku scalania, bo gałęzie w repozytorium nie mają włączonej ochrony. Pilnujemy tego sami: pull requesta z czerwonym CI nie scalamy.

**Co zrobić, gdy DAST jest czerwony**

1. Otwórz zadanie „DAST (OWASP ZAP)” w zakładce Actions. Na końcu logu jest linia „DO POPRAWY” z nazwą problemu, adresem i polem.
2. Pobierz artefakt `zap-report` i przeczytaj opis w `zap-report.html`.
3. Sprawdź ręcznie, czy problem jest prawdziwy.
4. Prawdziwy: popraw kod i dodaj test. Fałszywy: dodaj wąski wyjątek w `.zap/automation.yaml` i opisz powód w raporcie.

## 7. Czego skaner celowo nie robi

| Pominięte | Powód |
| --- | --- |
| Ataki na logowanie i rejestrację | 10 błędnych prób blokuje konto na 15 minut, więc skaner zablokowałby sam siebie; te strony są tylko oglądane |
| Wylogowanie i zmiana hasła | skaner straciłby dostęp w połowie skanu |
| Usuwanie i opuszczanie mieszkania, zarządzanie członkami | zniknęłyby dane, na których działa skan |
| Ataki na bazy inne niż PostgreSQL | FlatMate ich nie używa |

## 8. Co skan znalazł i co zostało poprawione

ZAP nie znalazł potwierdzonej luki, ale znalazł **prawdziwy błąd**: przy nietypowych danych aplikacja odpowiadała błędem 500.

| Sytuacja | Było | Jest |
| --- | --- | --- |
| Niewidoczny znak zerowy (`%00`) w nazwie, tytule lub opisie | błąd 500 | komunikat przy polu: „Usuń niedozwolony znak z tekstu.” |
| Za duży numer w adresie, np. `/flats/99999999999` | błąd 500 | zwykła strona 404 |
| Strona błędu po nieudanym zapisie do bazy | czasem pusta | normalna strona „Coś poszło nie tak” |

Pilnuje tego 14 nowych testów w `tests/backend/security/test_malformed_input.py`.

**Ostatni pełny skan (31 grudnia 2026, lokalnie):** ponad 176 tysięcy żądań, 20 minut, zero odpowiedzi 5xx, zero znalezisk Medium i High. Zostało 10 zgłoszeń SQL injection obniżonych do Low. Pochodzą z reguły, której wcześniejsze alarmy okazały się fałszywe, ale tych dziesięciu nie sprawdzano ręcznie po kolei.

## 9. Skąd wiemy, że to naprawdę działa

Zielony wynik nic nie znaczy, jeśli skaner nie umie być czerwony. Dlatego celowo zepsuliśmy lokalne kopie aplikacji:

| Co zostało zepsute | Tryb | Wynik |
| --- | --- | --- |
| Usunięty nagłówek CSP | szybki | czerwony |
| Złe hasło konta demo | szybki | czerwony |
| XSS w tytule zadania | pełny | czerwony |
| Cofnięta poprawka numerów w adresie | pełny | czerwony, przez odpowiedź 5xx |
| SQL injection przy dodawaniu zadania | pełny | czerwony, przez odpowiedź 5xx |
| Za krótki limit czasu | pełny | czerwony, skan niepełny |

## 10. Czego DAST nie wykryje

- **Szybki skan nie znajdzie XSS ani SQL injection**, bo nie wysyła ataków. Robi to dopiero pełny.
- **Dostęp do cudzego mieszkania.** Skaner ma jedno konto i nie wie, co komu wolno. Sprawdzają to nasze testy bezpieczeństwa (`pytest -m security`).
- **SQL injection, który ukrywa własne błędy.** W naszej próbie ZAP go przeoczył, a wykrył Bandit.
- **Błędów w logice**, np. źle policzonej kolejki sprzątania. Od tego są zwykłe testy.

## 11. Jak uruchomić skan u siebie

Potrzebny jest Docker i plik `.env` (tworzy go `start.ps1`).

Szybki skan:

```powershell
docker compose -f compose.dast.yaml run --rm --build zap
```

Pełny skan z atakami:

```powershell
docker compose -f compose.dast.yaml run --rm --build zap pelny
```

Sprzątanie po skanie:

```powershell
docker compose -f compose.dast.yaml down -v
```

Raport: `.scan/zap/zap-report.html`. Skan działa na osobnej kopii, więc Twoje dane są bezpieczne.

**Wolno skanować tylko własną aplikację.** Pełny tryb wysyła prawdziwe ataki, a robienie tego na cudzej stronie bez zgody jest nielegalne.

## 12. Który plik za co odpowiada

| Plik | Rola |
| --- | --- |
| [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) | główny pipeline; na końcu wywołuje szybki skan |
| [`.github/workflows/dast.yml`](../.github/workflows/dast.yml) | sam skan w CI: harmonogram, ręczne uruchomienie, zapis raportu |
| [`compose.dast.yaml`](../compose.dast.yaml) | osobna kopia aplikacji, baza w pamięci, konta demo i ZAP |
| [`.zap/automation.yaml`](../.zap/automation.yaml) | plan skanu: logowanie, zakres, ataki i wyjątki z uzasadnieniem |
| [`docker/dast.sh`](../docker/dast.sh) | wybór trybu i decyzja: zielone czy czerwone |
| [`docs/RAPORT_DAST.md`](RAPORT_DAST.md) | wyniki, fałszywe alarmy i ograniczenia |

## 13. Podsumowanie

1. **Każdy push i pull request:** po testach i skanie kontenera ZAP loguje się do kopii FlatMate i sprawdza strony bez atakowania. Cel: szybko złapać błąd przed scaleniem.
2. **Każdy poniedziałek w nocy:** ZAP robi to samo i dodatkowo atakuje aplikację na `main`. Cel: znaleźć luki, których nie widać bez ataku.
3. **Ręcznie:** ten sam skan na dowolnej gałęzi, np. przed oddaniem projektu.
4. **Czerwony wynik** oznacza poważne znalezisko, błąd serwera albo skan, który się nie dokończył.
5. **Efekt do tej pory:** jeden prawdziwy błąd znaleziony i poprawiony, 14 nowych testów, a ostatni pełny skan bez poważnych znalezisk.
