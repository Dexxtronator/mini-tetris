"""
Minimaler Client für die inoffizielle Kickbase-API (v4).

Es gibt keine offiziell dokumentierte Kickbase-API. Die hier benutzten Endpunkte
stammen aus der Kickbase-App bzw. aus Community-Projekten und koennen sich
jederzeit aendern. Deshalb probiert der Client fuer jede Aktion mehrere bekannte
Pfad-Varianten durch und meldet, welche funktioniert hat (siehe `debug=True`).

Die API antwortet mit stark abgekuerzten JSON-Keys (z.B. "mv" fuer market value).
`normalize_player()` uebersetzt die gaengigen Keys in lesbare Feldnamen und haengt
die Rohdaten unter "raw" an, damit nichts verloren geht.
"""

from __future__ import annotations

import json
from typing import Any, Iterable, Optional

import requests

BASE_URL = "https://api.kickbase.com"
DEFAULT_USER_AGENT = "kickbase/iOS 6.9.0"
DEFAULT_TIMEOUT = 20

# Bekannte Pfad-Varianten. Der Client probiert sie der Reihe nach durch.
LOGIN_PATHS = ("/v4/user/login", "/v4/base/login")
LEAGUES_PATHS = ("/v4/leagues/selection",)
SQUAD_PATHS = ("/v4/leagues/{league_id}/squad", "/v4/leagues/{league_id}/me/squad")
PLAYER_PATHS = (
    "/v4/leagues/{league_id}/players/{player_id}",
    "/v4/competitions/{competition_id}/players/{player_id}",
)
MARKETVALUE_PATHS = (
    "/v4/leagues/{league_id}/players/{player_id}/marketvalue/{timeframe}",
    "/v4/competitions/{competition_id}/players/{player_id}/marketvalue/{timeframe}",
)
MARKET_PATHS = ("/v4/leagues/{league_id}/market",)

# Wettbewerbs-ID der 1. Bundesliga in der Kickbase-App.
DEFAULT_COMPETITION_ID = "1"


class KickbaseError(Exception):
    """Basisklasse fuer alle Fehler dieses Clients."""


class KickbaseAuthError(KickbaseError):
    """Login fehlgeschlagen oder Token abgelaufen/ungueltig."""


class KickbaseHTTPError(KickbaseError):
    """Die API hat mit einem Fehlerstatus geantwortet."""

    def __init__(self, method: str, url: str, status: int, body: str):
        self.method = method
        self.url = url
        self.status = status
        self.body = body
        super().__init__(f"{method} {url} -> HTTP {status}: {body[:300]}")


def _first(data: Any, *keys: str, default: Any = None) -> Any:
    """Gibt den ersten vorhandenen Key aus einem Dict zurueck."""
    if not isinstance(data, dict):
        return default
    for key in keys:
        if key in data and data[key] not in (None, ""):
            return data[key]
    return default


def _as_list(data: Any) -> list:
    """Kickbase verpackt Listen mal direkt, mal unter 'it'/'items'/'players'."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("it", "items", "players", "p", "d", "data"):
            value = data.get(key)
            if isinstance(value, list):
                return value
    return []


def normalize_player(player: dict) -> dict:
    """Uebersetzt die Kurz-Keys der API in lesbare Feldnamen."""
    first_name = _first(player, "fn", "firstName", default="")
    last_name = _first(player, "ln", "n", "lastName", "name", default="")
    full_name = " ".join(part for part in (first_name, last_name) if part).strip()
    return {
        "id": _first(player, "i", "id", "pi"),
        "first_name": first_name,
        "last_name": last_name,
        "name": full_name or None,
        "team_id": _first(player, "tid", "teamId"),
        "team": _first(player, "tn", "teamName"),
        "position": _first(player, "pos", "position"),
        "status": _first(player, "st", "status"),
        "market_value": _first(player, "mv", "marketValue"),
        "market_value_trend": _first(player, "mvt", "marketValueTrend"),
        "points": _first(player, "p", "tp", "totalPoints", "points"),
        "average_points": _first(player, "ap", "averagePoints"),
        "raw": player,
    }


def format_euro(value: Any) -> str:
    """Formatiert einen Marktwert als Euro-Betrag mit Tausenderpunkten."""
    if value is None:
        return "n/a"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f"{number:,.0f} EUR".replace(",", ".")


class KickbaseClient:
    """Sehr schlanker Wrapper um die Kickbase-HTTP-API."""

    def __init__(
        self,
        base_url: str = BASE_URL,
        timeout: int = DEFAULT_TIMEOUT,
        user_agent: str = DEFAULT_USER_AGENT,
        debug: bool = False,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.debug = debug
        self.token: Optional[str] = None
        self.user: dict = {}
        self.leagues: list = []
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/json",
                "Content-Type": "application/json",
                "User-Agent": user_agent,
            }
        )

    # ------------------------------------------------------------------ HTTP

    def _log(self, message: str) -> None:
        if self.debug:
            print(f"[kickbase] {message}")

    def request(self, method: str, path: str, **kwargs) -> Any:
        """Einzelner API-Aufruf. Wirft KickbaseHTTPError bei Fehlerstatus."""
        url = f"{self.base_url}{path}"
        self._log(f"{method} {url}")
        try:
            response = self.session.request(method, url, timeout=self.timeout, **kwargs)
        except requests.RequestException as exc:
            raise KickbaseError(f"Netzwerkfehler bei {method} {url}: {exc}") from exc

        self._log(f"  -> HTTP {response.status_code} ({len(response.content)} bytes)")
        if response.status_code in (401, 403):
            raise KickbaseAuthError(
                f"Nicht autorisiert ({response.status_code}) bei {path}. "
                "Token fehlt, ist abgelaufen oder die Zugangsdaten stimmen nicht."
            )
        if response.status_code >= 400:
            raise KickbaseHTTPError(method, url, response.status_code, response.text)

        if not response.content:
            return {}
        try:
            return response.json()
        except json.JSONDecodeError as exc:
            raise KickbaseError(
                f"Antwort von {url} ist kein JSON: {response.text[:300]}"
            ) from exc

    def _try_paths(self, method: str, paths: Iterable[str], **kwargs) -> Any:
        """Probiert mehrere Pfad-Varianten, bis eine funktioniert."""
        errors: list[str] = []
        for path in paths:
            try:
                return self.request(method, path, **kwargs)
            except KickbaseAuthError:
                raise  # Auth-Fehler bringt ein anderer Pfad nicht in Ordnung.
            except (KickbaseHTTPError, KickbaseError) as exc:
                self._log(f"  Pfad {path} fehlgeschlagen: {exc}")
                errors.append(f"{path}: {exc}")
        raise KickbaseError(
            "Kein bekannter Endpunkt hat funktioniert:\n  " + "\n  ".join(errors)
        )

    # ------------------------------------------------------------------ Auth

    def login(self, email: str, password: str) -> dict:
        """Meldet sich an und merkt sich das Bearer-Token in der Session."""
        payload = {"em": email, "pass": password, "loy": False, "rep": {}}
        data = self._try_paths("POST", LOGIN_PATHS, json=payload)

        token = _first(data, "tkn", "token", "accessToken")
        if not token:
            raise KickbaseAuthError(
                "Login-Antwort enthaelt kein Token. Antwort: "
                f"{json.dumps(data, ensure_ascii=False)[:300]}"
            )

        self.token = token
        self.session.headers["Authorization"] = f"Bearer {token}"
        self.user = _first(data, "u", "user", default={}) or {}
        # Manche Login-Antworten liefern die Ligen gleich mit ("srvl").
        self.leagues = _as_list(_first(data, "srvl", "leagues", default=[]))
        self._log(f"Login ok, Token laenge {len(token)}")
        return data

    @property
    def user_name(self) -> Optional[str]:
        return _first(self.user, "name", "n", "email", "em")

    # --------------------------------------------------------------- Abfragen

    def get_leagues(self) -> list:
        """Liefert die Ligen des angemeldeten Users."""
        try:
            data = self._try_paths("GET", LEAGUES_PATHS)
            leagues = _as_list(data)
            if leagues:
                self.leagues = leagues
        except KickbaseError:
            if not self.leagues:
                raise
        return self.leagues

    def get_squad(self, league_id: str) -> list:
        """Liefert die eigene Mannschaft in einer Liga (inkl. Marktwerten)."""
        paths = [p.format(league_id=league_id) for p in SQUAD_PATHS]
        return _as_list(self._try_paths("GET", paths))

    def get_market(self, league_id: str) -> list:
        """Liefert die aktuell auf dem Transfermarkt angebotenen Spieler."""
        paths = [p.format(league_id=league_id) for p in MARKET_PATHS]
        return _as_list(self._try_paths("GET", paths))

    def get_player(
        self,
        player_id: str,
        league_id: Optional[str] = None,
        competition_id: str = DEFAULT_COMPETITION_ID,
    ) -> dict:
        """Liefert die Detaildaten eines Spielers (inkl. aktuellem Marktwert)."""
        paths = [
            p.format(
                league_id=league_id, player_id=player_id, competition_id=competition_id
            )
            for p in PLAYER_PATHS
            if league_id is not None or "{league_id}" not in p
        ]
        data = self._try_paths("GET", paths)
        return data if isinstance(data, dict) else {"raw": data}

    def get_market_value_history(
        self,
        player_id: str,
        league_id: Optional[str] = None,
        timeframe: str = "3m",
        competition_id: str = DEFAULT_COMPETITION_ID,
    ) -> Any:
        """Marktwert-Verlauf eines Spielers ('1m', '3m', '6m', 'max')."""
        paths = [
            p.format(
                league_id=league_id,
                player_id=player_id,
                competition_id=competition_id,
                timeframe=timeframe,
            )
            for p in MARKETVALUE_PATHS
            if league_id is not None or "{league_id}" not in p
        ]
        return self._try_paths("GET", paths)

    def find_player(self, name: str, league_id: str) -> list:
        """
        Sucht einen Spieler per Namen im eigenen Kader und auf dem Transfermarkt.

        Die API hat keinen (bekannten) offenen Suchendpunkt, deshalb wird lokal
        ueber die Listen gefiltert, die uns die API ohnehin liefert.
        """
        needle = name.strip().lower()
        candidates: list[dict] = []
        for source, getter in (("squad", self.get_squad), ("market", self.get_market)):
            try:
                entries = getter(league_id)
            except KickbaseError as exc:
                self._log(f"Suche in {source} nicht moeglich: {exc}")
                continue
            for entry in entries:
                # Transfermarkt-Eintraege verpacken den Spieler manchmal separat.
                raw = entry.get("pl") if isinstance(entry, dict) and "pl" in entry else entry
                player = normalize_player(raw if isinstance(raw, dict) else {})
                haystack = " ".join(
                    str(value).lower()
                    for value in (player["name"], player["first_name"], player["last_name"])
                    if value
                )
                if needle and needle in haystack:
                    player["source"] = source
                    candidates.append(player)
        return candidates
