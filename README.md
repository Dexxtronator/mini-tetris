# Kickbase API – Verbindungstest

Kleiner Python-Client für die **inoffizielle** Kickbase-API plus ein Testskript,
das prüft, ob die Anbindung steht: Login → Ligen → Marktwerte.

## Setup

```bash
pip install -r requirements.txt          # nur "requests"
cp .env.example .env                     # Zugangsdaten eintragen
```

`.env`:

```
KICKBASE_EMAIL=du@example.com
KICKBASE_PASSWORD=dein-passwort
```

Die Zugangsdaten sind dieselben wie in der Kickbase-App. `.env` ist per
`.gitignore` ausgeschlossen; alternativ gehen auch Umgebungsvariablen
(`export KICKBASE_EMAIL=...`).

## Test starten

```bash
python3 test_marktwert.py                       # Login + eigener Kader mit Marktwerten
python3 test_marktwert.py --player "Musiala"    # Marktwert eines bestimmten Spielers
python3 test_marktwert.py --player-id 237 --history 3m
python3 test_marktwert.py --debug --raw         # alle Requests + rohes JSON
```

Beispielausgabe:

```
== 1. Login ==
OK - eingeloggt als Daniel
     Token erhalten (Laenge 512)

== 2. Ligen ==
  - Meine Liga (id=77)
  benutze Liga: 77

== 3. Marktwerte ==
  Eigener Kader: 12 Spieler
  Jamal Musiala                Marktwert:   28.500.000 EUR   Trend: steigend   Punkte: 412
  ...

Fertig - die API-Anbindung funktioniert.
```

### Optionen

| Option | Bedeutung |
| --- | --- |
| `--player NAME` | sucht den Namen im eigenen Kader und auf dem Transfermarkt |
| `--player-id ID` | fragt einen Spieler direkt per Kickbase-ID ab |
| `--league-id ID` | feste Liga statt der ersten Liga des Accounts |
| `--history 1m\|3m\|6m\|max` | Marktwert-Verlauf (zusammen mit `--player-id`) |
| `--limit N` | wie viele Spieler ausgegeben werden (Standard 10) |
| `--raw` | rohes JSON der API mit ausgeben |
| `--debug` | jede angefragte URL und ihren Statuscode loggen |

## Code

- `kickbase/client.py` – `KickbaseClient`: `login()`, `get_leagues()`, `get_squad()`,
  `get_market()`, `get_player()`, `get_market_value_history()`, `find_player()`
- `test_marktwert.py` – das Testskript / CLI

Als Bibliothek benutzt:

```python
from kickbase import KickbaseClient
from kickbase.client import normalize_player, format_euro

client = KickbaseClient()
client.login("du@example.com", "passwort")
league_id = client.get_leagues()[0]["i"]

for entry in client.get_squad(league_id):
    p = normalize_player(entry)
    print(p["name"], format_euro(p["market_value"]))
```

## Hinweise zur API

- Kickbase hat **keine offizielle, dokumentierte API**. Die Endpunkte stammen aus
  der App bzw. aus Community-Projekten und können sich jederzeit ändern.
- Deshalb probiert der Client pro Aktion mehrere bekannte Pfad-Varianten durch
  (z. B. `/v4/user/login` und `/v4/base/login`) und meldet mit `--debug`, welche
  funktioniert hat. Wenn ein Aufruf mit „Kein bekannter Endpunkt hat funktioniert"
  scheitert, hat sich die API vermutlich geändert – der Pfad lässt sich oben in
  `kickbase/client.py` in den `*_PATHS`-Konstanten anpassen.
- Die API antwortet mit stark abgekürzten JSON-Keys (`mv` = Marktwert,
  `mvt` = Trend, `i` = ID, `fn`/`ln` = Vor-/Nachname). `normalize_player()`
  übersetzt die gängigen Keys und hängt die Rohdaten unter `raw` an.
- Bitte sparsam abfragen – es gibt keine zugesicherten Rate-Limits.

## Status

Der Verbindungstest ist noch nicht gegen die echte API gelaufen: die Sandbox, in
der der Code entstanden ist, hat ausgehende Verbindungen zu `api.kickbase.com`
blockiert (HTTP 403 vom Proxy). Die Logik ist gegen eine nachgebaute API mit
realistischen Antworten getestet. Der erste echte Lauf muss also lokal passieren –
am besten gleich mit `--debug --raw`, dann sieht man die tatsächlichen Feldnamen
und kann den Client bei Abweichungen schnell nachziehen.
