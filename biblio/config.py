"""Configuration lue dans l'environnement."""

import os
from collections.abc import Mapping
from typing import Any

OBLIGATOIRES = ("SECRET_KEY", "COUCHDB_URL", "COUCHDB_USER", "COUCHDB_PASSWORD")


class ConfigurationInvalide(RuntimeError):
    """Un réglage indispensable manque."""


def lire_environnement() -> dict[str, Any]:
    """Lit les réglages au moment de l'appel, et non à l'import du module."""
    return {
        **{nom: os.environ.get(nom) for nom in OBLIGATOIRES},
        "COUCHDB_DB": os.environ.get("COUCHDB_DB") or "biblio",
        # Les cookies ne dépendent pas du port : un nom propre à Biblio évite
        # d'écraser la session d'une autre application Flask du même serveur.
        "SESSION_COOKIE_NAME": "biblio_session",
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": os.environ.get("SESSION_COOKIE_SECURE") == "1",
    }


def verifier(config: Mapping[str, Any]) -> None:
    """Refuse de démarrer avec une configuration incomplète."""
    manquants = [nom for nom in OBLIGATOIRES if not config.get(nom)]
    if manquants:
        raise ConfigurationInvalide(
            f"Variables d'environnement manquantes : {', '.join(manquants)}. "
            "Voir .env.example."
        )
