#!/bin/sh
# Skan systemu plików działającego kontenera (usługa `scan` w compose.yaml).
# Wejście: /scan/container.tar z `docker export`. Pełny wynik: /scan/trivy-report.json.
# Kod wyjścia 1, gdy jest podatność HIGH albo CRITICAL lub sekret w plikach.
set -eu

if [ ! -s /scan/container.tar ]; then
    echo "Brak .scan/container.tar. Najpierw: docker export -o .scan/container.tar flatmate-web-1" >&2
    exit 2
fi

mkdir -p /tmp/rootfs
tar -xf /scan/container.tar -C /tmp/rootfs

trivy rootfs --quiet --scanners vuln,secret --list-all-pkgs \
    --format json --output /scan/trivy-report.json /tmp/rootfs

# Skan, który nie rozpoznał systemu albo bibliotek Pythona, wyglądałby jak czysty wynik.
for expected in '"Type": "alpine"' '"Type": "python-pkg"'; do
    if ! grep -q "$expected" /scan/trivy-report.json; then
        echo "Skaner nie rozpoznał zawartości kontenera (brak $expected)." >&2
        exit 2
    fi
done

echo "Podatności wszystkich poziomów (informacyjnie):"
trivy convert --quiet --format table --report summary /scan/trivy-report.json

echo "Podatności HIGH i CRITICAL (zatrzymują pipeline):"
trivy convert --quiet --format table --severity HIGH,CRITICAL --exit-code 1 /scan/trivy-report.json
echo "Brak poważnych podatności."
