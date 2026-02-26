# Portfolio Manager

Investment Portfolio Manager für Aktien, Rohstoffe (Gold, Silber) und Krypto.

## Features
- Dashboard mit Charts (Allokation nach Typ & Broker)
- Live-Preise via Yahoo Finance
- Positionen verwalten (hinzufügen, bearbeiten, löschen)
- Export als Excel (.xlsx) und PDF
- Demo-Daten zum Testen

## Starten

```bash
bash start.sh
```

Browser öffnen: http://localhost:5000

## Ticker-Beispiele

| Asset  | Yahoo Finance Ticker |
|--------|----------------------|
| Gold   | `GC=F`               |
| Silber | `SI=F`               |
| Bitcoin | `BTC-USD`           |
| SAP    | `SAP.DE`             |
| Apple  | `AAPL`               |

## Voraussetzungen
- Python 3.9+
- Internet-Verbindung (für Live-Preise)
