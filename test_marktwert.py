#!/usr/bin/env python3
"""
Verbindungstest fuer die Kickbase-API.

Was das Skript macht:
  1. Zugangsdaten aus .env / Umgebungsvariablen lesen
  2. Bei Kickbase einloggen (Token holen)
  3. Ligen des Users auflisten
  4. Marktwerte ausgeben - entweder fuer einen gesuchten Spieler
     (--player "Musiala" oder --player-id 237) oder fuer den eigenen Kader

Aufruf:
    python3 test_marktwert.py
    python3 test_marktwert.py --player "Musiala"
    python3 test_marktwert.py --player-id 237 --history 3m
    python3 test_marktwert.py --debug --raw
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from kickbase import KickbaseAuthError, KickbaseClient, KickbaseError
from kickbase.client import format_euro, normalize_player, _as_list, _first

ENV_FILE = Path(__file__).with_name(".env")


def load_env_file(path: Path = ENV_FILE) -> None:
    """Liest KEY=VALUE-Zeilen aus .env, ohne bestehende Umgebungsvariablen zu ueberschreiben."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def credentials() -> tuple[str, str]:
    email = os.environ.get("KICKBASE_EMAIL", "").strip()
    password = os.environ.get("KICKBASE_PASSWORD", "").strip()
    if not email or not password:
        sys.exit(
            "Fehler: KICKBASE_EMAIL und KICKBASE_PASSWORD fehlen.\n"
            "Lege eine .env an (siehe .env.example) oder setze die Variablen:\n"
            '  export KICKBASE_EMAIL="du@example.com"\n'
            '  export KICKBASE_PASSWORD="dein-passwort"'
        )
    return email, password


def league_label(league: dict) -> str:
    name = _first(league, "n", "name", default="?")
    league_id = _first(league, "i", "id", default="?")
    return f"{name} (id={league_id})"


def print_player(player: dict, show_raw: bool = False) -> None:
    name = player.get("name") or f"Spieler {player.get('id')}"
    line = f"  {name:<28} Marktwert: {format_euro(player.get('market_value')):>16}"
    trend = player.get("market_value_trend")
    if trend is not None:
        arrow = {0: "=", 1: "steigend", 2: "fallend"}.get(trend, str(trend))
        line += f"   Trend: {arrow}"
    if player.get("points") is not None:
        line += f"   Punkte: {player['points']}"
    print(line)
    if show_raw:
        print("    raw:", json.dumps(player.get("raw", {}), ensure_ascii=False))


def main() -> int:
    parser = argparse.ArgumentParser(description="Kickbase-API Verbindungstest")
    parser.add_argument("--player", help="Spielername, nach dem gesucht wird")
    parser.add_argument("--player-id", help="Kickbase-Spieler-ID fuer die Detailabfrage")
    parser.add_argument("--league-id", help="Liga-ID (Standard: erste Liga des Users)")
    parser.add_argument("--history", help="Marktwert-Verlauf abfragen, z.B. 1m, 3m, 6m, max")
    parser.add_argument("--limit", type=int, default=10, help="Max. Anzahl Spieler in der Ausgabe")
    parser.add_argument("--raw", action="store_true", help="Rohes JSON mit ausgeben")
    parser.add_argument("--debug", action="store_true", help="Alle Requests mitloggen")
    args = parser.parse_args()

    load_env_file()
    email, password = credentials()

    client = KickbaseClient(debug=args.debug)

    print("== 1. Login ==")
    try:
        client.login(email, password)
    except KickbaseAuthError as exc:
        print(f"Login fehlgeschlagen: {exc}", file=sys.stderr)
        return 2
    except KickbaseError as exc:
        print(f"Verbindung zur API fehlgeschlagen: {exc}", file=sys.stderr)
        return 1
    print(f"OK - eingeloggt als {client.user_name or email}")
    print(f"     Token erhalten (Laenge {len(client.token or '')})")

    print("\n== 2. Ligen ==")
    try:
        leagues = client.get_leagues()
    except KickbaseError as exc:
        print(f"Ligen konnten nicht geladen werden: {exc}", file=sys.stderr)
        return 1
    if not leagues:
        print("Keine Ligen gefunden - hast du eine Liga in der App?", file=sys.stderr)
        return 1
    for league in leagues:
        print(f"  - {league_label(league)}")

    league_id = args.league_id or str(_first(leagues[0], "i", "id"))
    print(f"  benutze Liga: {league_id}")

    print("\n== 3. Marktwerte ==")
    try:
        if args.player_id:
            data = client.get_player(args.player_id, league_id=league_id)
            print_player(normalize_player(data), show_raw=args.raw)
        elif args.player:
            matches = client.find_player(args.player, league_id)
            if not matches:
                print(
                    f"  Keine Treffer fuer '{args.player}' in Kader und Transfermarkt.\n"
                    "  Tipp: mit --player-id <id> laesst sich jeder Spieler direkt abfragen."
                )
            for player in matches[: args.limit]:
                print_player(player, show_raw=args.raw)
        else:
            squad = client.get_squad(league_id)
            print(f"  Eigener Kader: {len(squad)} Spieler")
            players = [normalize_player(entry) for entry in squad]
            players.sort(key=lambda p: p.get("market_value") or 0, reverse=True)
            for player in players[: args.limit]:
                print_player(player, show_raw=args.raw)
    except KickbaseError as exc:
        print(f"Abfrage fehlgeschlagen: {exc}", file=sys.stderr)
        return 1

    if args.history and args.player_id:
        print(f"\n== 4. Marktwert-Verlauf ({args.history}) ==")
        try:
            history = client.get_market_value_history(
                args.player_id, league_id=league_id, timeframe=args.history
            )
        except KickbaseError as exc:
            print(f"Verlauf konnte nicht geladen werden: {exc}", file=sys.stderr)
        else:
            points = _as_list(history)
            print(f"  {len(points)} Datenpunkte")
            for point in points[-10:]:
                day = _first(point, "dt", "d", "day", default="?")
                value = _first(point, "mv", "v", "marketValue")
                print(f"    {day}: {format_euro(value)}")
            if args.raw:
                print("  raw:", json.dumps(history, ensure_ascii=False)[:2000])

    print("\nFertig - die API-Anbindung funktioniert.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
