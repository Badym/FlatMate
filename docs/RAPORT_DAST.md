# Raport DAST: OWASP ZAP

**Data skanów:** 2026-12-30 i 2026-12-31
**Narzędzie:** OWASP ZAP 2.17.1 (obraz `zaproxy/zap-stable` przypięty skrótem SHA-256)
**Zakres:** działająca kopia aplikacji z kontami demo ([`compose.dast.yaml`](../compose.dast.yaml)), strony publiczne i strony po zalogowaniu jako admin mieszkania
**Uruchomienie:** [README, sekcja „Testy dynamiczne (DAST)”](../README.md#testy-dynamiczne-dast)

## Wynik

Skan nie znalazł potwierdzonej podatności. Wykrył jeden błąd obsługi danych, który został poprawiony.

| Znalezisko | Opis | Decyzja | Weryfikacja |
| --- | --- | --- | --- |
| Odpowiedzi 500 na nietypowe dane | Znak zerowy (`%00`) w nazwie, tytule lub opisie oraz numer w adresie spoza zakresu bazy (np. `/flats/99999999999`) kończyły się błędem serwera. Rejestrację można było tak wywołać bez logowania. Strona błędu nie pokazywała szczegółów serwera. | Poprawione: znak zerowy daje błąd formularza, za duży numer 404, a strona błędu działa także po nieudanym zapisie do bazy. | Testy w `tests/backend/security/test_malformed_input.py`; ponowny skan bez odpowiedzi 5xx. |

Ostatni pełny skan (2026-12-31, lokalnie): ponad 176 tysięcy żądań w 20 minut, bez odpowiedzi 5xx i bez znalezisk Medium i High. Zostało 10 zgłoszeń reguły 40018 obniżonych do Low; nie były sprawdzane ręcznie po kolei.

Jak działa skan, krok po kroku: [`DAST_JAK_TO_DZIALA.md`](DAST_JAK_TO_DZIALA.md).

## Fałszywe alarmy i wyjątki

Wyjątki są w [`.zap/automation.yaml`](../.zap/automation.yaml), każdy z uzasadnieniem.

| Reguła | Zgłoszenie | Dlaczego to nie podatność | Decyzja |
| --- | --- | --- | --- |
| 40018 | SQL Injection w formularzach zadań i przy awatarze | Reguła porównuje treść stron, a te zmieniają się w trakcie skanu, więc alarmy są za każdym razem w innych polach. Cztery pierwsze zgłoszenia odtworzono ręcznie przy pełnym logu bazy: żaden atak nie dotarł do SQL. Zapytania idą przez ORM z parametrami. | Ryzyko obniżone do Low: alarm zostaje w raporcie do sprawdzenia, ale nie zatrzymuje pipeline'u. |
| 6-5 | Path Traversal w nazwie mieszkania | Wariant zgaduje, że ostatni człon adresu to plik na serwerze. Nazwa mieszkania jest tylko tekstem w bazie. | Obniżone do Low tylko dla wariantu 6-5; pozostałe warianty blokują. |
| 100000-1 | Odpowiedzi 4xx | Odrzucenie złych danych to poprawna reakcja. | Oznaczone jako fałszywy alarm. |
| 10106 | HTTP Only Site | Skan działa po `http` w sieci Dockera. W produkcji ciasteczko sesji wymaga HTTPS i jest włączony nagłówek HSTS. | Reguła wyłączona. |

## Czy skan zatrzymuje pipeline

Sprawdzone na celowo zepsutych kopiach aplikacji, poza repozytorium:

| Zmiana | Tryb | Wynik |
| --- | --- | --- |
| Usunięty nagłówek CSP | szybki | zatrzymany: Medium |
| Złe hasło konta demo | szybki | zatrzymany: skan niepełny |
| XSS w tytule zadania | pełny | zatrzymany: High |
| Cofnięta poprawka numerów w adresie | pełny | zatrzymany: odpowiedź 5xx |
| SQL sklejany z tekstu przy dodawaniu zadania | pełny | zatrzymany: odpowiedź 5xx |
| Limit 1 minuty na regułę | pełny | zatrzymany: skan niepełny |

## Ograniczenia

- **Szybki tryb nie wysyła ataków.** XSS i podobne luki wykrywa dopiero pełny skan.
- **Ukryty SQL injection.** Lukę, która przechwytuje własne błędy bazy, ZAP przeoczył. Wykrywa ją Bandit (B608), który działa przy każdym pushu.
- **Kontrola dostępu.** ZAP używa jednego konta, więc nie sprawdza dostępu do cudzego mieszkania. Robią to testy `pytest -m security`.
- **Poza skanem aktywnym:** logowanie, rejestracja, zmiana hasła, wylogowanie, usuwanie i opuszczanie mieszkania oraz zarządzanie członkami. Ataki zablokowałyby konto albo skasowały dane w trakcie skanu.
- **Log4Shell** jest pomijany, bo wymaga dodatkowej usługi; dotyczy Javy, której aplikacja nie używa.

## Wnioski

- Skan z limitem 1 minuty na regułę wyglądał na czysty tylko dlatego, że nie dokończył ataków. Dlatego niepełny skan jest teraz błędem.
- Kod wyjścia ZAP-a pomijał alert o odpowiedzi 5xx, więc o wyniku decyduje [`docker/dast.sh`](../docker/dast.sh) na podstawie raportu.
- Alarm skanera trzeba potwierdzić ręcznie: wszystkie zgłoszenia o ryzyku High z ataków okazały się fałszywe.
