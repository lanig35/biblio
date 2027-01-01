"""Paramètres qui prennent effet sans redémarrer l'application."""

from flask import current_app

from .config import Valeur


def reglage(cle: str) -> Valeur | None:
    """Valeur actuelle d'un paramètre `immediat`."""
    return current_app.extensions["configuration"].valeur_sure(cle)
