#!/usr/bin/env bash
# BSC-Kit · einrichten.sh
# Richtet das Kit in einer frischen Umgebung ein und prüft es vollständig.
# Aufruf im Kit-Ordner:  bash einrichten.sh
set -euo pipefail
cd "$(dirname "$0")"
echo "BSC-Kit v$(cat VERSION)"
python3 versionspruefung.py || true
echo "BSC-Kit: Systemwerkzeuge"
# Vorabprüfung (3.5): Die PDF-Prüfungen brauchen poppler-utils, die Symbolschrift DejaVu Sans.
fehlt=""
for w in pdftotext pdffonts pdfimages pdftoppm; do command -v "$w" >/dev/null 2>&1 || fehlt="$fehlt $w"; done
[ -f /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf ] || fehlt="$fehlt DejaVuSans"
if [ -n "$fehlt" ]; then
  echo "Es fehlt:$fehlt; Installation wird versucht (poppler-utils, fonts-dejavu-core)"
  SUDO=""; if [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1; then SUDO="sudo"; fi
  { $SUDO apt-get update -q && $SUDO apt-get install -y -q poppler-utils fonts-dejavu-core; } >/tmp/bsc-apt.log 2>&1 || true
  for w in pdftotext pdffonts pdfimages pdftoppm; do
    command -v "$w" >/dev/null 2>&1 || { echo "FEHLER: $w fehlt und ließ sich nicht installieren:"; tail -5 /tmp/bsc-apt.log; exit 1; }
  done
  [ -f /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf ] || { echo "FEHLER: DejaVu Sans fehlt (fonts-dejavu-core)"; exit 1; }
fi
echo "BSC-Kit: Python-Abhängigkeiten"
if ! pip install -q -r requirements.txt --break-system-packages 2>/tmp/bsc-pip.log; then
  pip install -q -r requirements.txt 2>>/tmp/bsc-pip.log || { echo "FEHLER: pip-Installation gescheitert:"; tail -5 /tmp/bsc-pip.log; exit 1; }
fi
echo "BSC-Kit: Schriften und Formelsatz (fest versioniert)"
npm ci --silent --no-audit --no-fund 2>/tmp/bsc-npm.log || npm install --silent --no-audit --no-fund 2>>/tmp/bsc-npm.log || { echo "FEHLER: npm gescheitert:"; tail -5 /tmp/bsc-npm.log; exit 1; }
echo "BSC-Kit: Browser für den Buchsatz"
python3 -c "from playwright.sync_api import sync_playwright as s; p = s().start(); p.chromium.launch().close(); p.stop()" 2>/dev/null \
  || python3 -m playwright install chromium >/tmp/bsc-pw.log 2>&1 || { echo "FEHLER: Chromium fehlt (python3 -m playwright install chromium)"; exit 1; }
echo "BSC-Kit: Testreihe (Validator, Umsetzer, Anki, Werkzeuge)"
python3 tests/run_tests.py > /tmp/bsc-tests.log 2>&1 || { grep "✗" /tmp/bsc-tests.log; tail -1 /tmp/bsc-tests.log; exit 1; }
tail -1 /tmp/bsc-tests.log
echo "BSC-Kit: Testreihe Buchsatz (Paged.js in Chromium, einige Minuten)"
python3 tests/buch_test.py > /tmp/bsc-buch.log 2>&1 || { grep "✗" /tmp/bsc-buch.log; tail -1 /tmp/bsc-buch.log; exit 1; }
tail -1 /tmp/bsc-buch.log
echo "BSC-Kit: Referenzwerk setzen"
python3 skript.py referenzwerk.json --aus /tmp/bsc-pruefung > /tmp/bsc-satz.log 2>&1 || { grep "FEHLER" /tmp/bsc-satz.log; exit 1; }
tail -1 /tmp/bsc-satz.log
grep -q "Ergebnis: 0 Fehler, 0 Warnungen" /tmp/bsc-satz.log || { echo "FEHLER: Referenzwerk nicht sauber gesetzt"; exit 1; }
echo "BSC-Kit bereit."
