#!/bin/bash
# Skan DAST działającej kopii aplikacji (usługa `zap` w compose.dast.yaml).
#   szybki – skan pasywny po zalogowaniu; pelny – dodatkowo ataki (kilkadziesiąt minut).
# Wynik: .scan/zap/zap-report.html i zap-report.json.
# Kod wyjścia 1: znalezisko Medium albo High lub odpowiedź 5xx; 2: skan niepełny.
set -euo pipefail

MODE="${1:-szybki}"
PLAN=/tmp/plan.yaml
ZAP_LOG="$HOME/.ZAP/zap.log"

case "$MODE" in
    szybki) sed '/# >>> tylko pełny skan/,/# <<< tylko pełny skan/d' /dast/automation.yaml > "$PLAN" ;;
    pelny) cp /dast/automation.yaml "$PLAN" ;;
    *) echo "Nieznany tryb: $MODE. Dostępne: szybki, pelny." >&2; exit 2 ;;
esac

if ! touch /zap/wrk/.zapis 2>/dev/null; then
    echo "Brak prawa zapisu do .scan/zap. Na Linuksie: mkdir -p .scan/zap && chmod 777 .scan/zap" >&2
    exit 2
fi
rm -f /zap/wrk/.zapis /zap/wrk/zap-report.html /zap/wrk/zap-report.json

echo "Tryb: $MODE"
STATUS=0
# Reszta limitu pamięci kontenera zostaje dla przeglądarki.
zap.sh -Xmx2g -cmd -autorun "$PLAN" || STATUS=$?

if [ ! -s /zap/wrk/zap-report.json ]; then
    echo "Skan nie dobiegł do raportu (logowanie albo konfiguracja)." >&2
    exit 2
fi

# Reguła ucięta limitem czasu nie zgłasza alertu, więc bez tego skan wyglądałby na czysty.
if grep -E "stopped host/plugin|skipped plugin \[exceeded" "$ZAP_LOG"; then
    echo "Skan niepełny: powyższe reguły nie zmieściły się w limicie czasu." >&2
    [ "$STATUS" -ne 0 ] || STATUS=2
fi

# Znaleziska Medium i High zatrzymują pipeline; fałszywe alarmy opisuje .zap/automation.yaml.
python3 - /zap/wrk/zap-report.json <<'PYTHON' || STATUS=1
import json
import sys

with open(sys.argv[1], encoding="utf-8") as report:
    alerts = [alert for site in json.load(report)["site"] for alert in site["alerts"]]

serious = []
for alert in sorted(alerts, key=lambda item: -int(item["riskcode"])):
    false_positive = alert["confidence"] == "0"
    print(f"{alert['riskdesc']:32} {alert['alert']} (x{alert['count']})")
    if int(alert["riskcode"]) >= 2 and not false_positive:
        serious.append(alert)

for alert in serious:
    print(f"\nDO POPRAWY: {alert['alert']}")
    for instance in alert["instances"][:5]:
        print(f"  {instance['method']} {instance['uri']} {instance['param']}")
sys.exit(1 if serious else 0)
PYTHON

if [ "$STATUS" -eq 0 ]; then
    echo "Skan przeszedł: brak znalezisk Medium i High oraz odpowiedzi 5xx."
else
    echo "Skan nie przeszedł (kod $STATUS). Szczegóły: .scan/zap/zap-report.html" >&2
fi
exit "$STATUS"
