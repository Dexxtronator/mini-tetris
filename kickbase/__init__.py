"""Kleiner, abhängigkeitsarmer Client für die (inoffizielle) Kickbase-API."""

from .client import KickbaseClient, KickbaseError, KickbaseAuthError, KickbaseHTTPError

__all__ = [
    "KickbaseClient",
    "KickbaseError",
    "KickbaseAuthError",
    "KickbaseHTTPError",
]
