#!/bin/bash
# Portfolio Manager – Startskript
set -e

cd "$(dirname "$0")"

echo "=== Portfolio Manager ==="
echo ""

# Python pruefen
if ! command -v python3 &>/dev/null; then
  echo "FEHLER: Python3 nicht gefunden. Bitte installieren."
  exit 1
fi

# Virtuelle Umgebung anlegen (falls nicht vorhanden)
if [ ! -d "venv" ]; then
  echo "Erstelle virtuelle Python-Umgebung..."
  python3 -m venv venv
fi

# Aktivieren
source venv/bin/activate

# Abhaengigkeiten installieren
echo "Installiere/pruefe Abhaengigkeiten..."
pip install -q -r requirements.txt

echo ""
echo "Starte Portfolio Manager..."
echo "Browser oeffnen:  http://localhost:5000"
echo "Beenden:          Strg+C"
echo ""

python3 app.py
