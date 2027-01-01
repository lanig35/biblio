"""Biblio : catalogue partagé de livres, BD, CD et DVD."""

from collections.abc import Mapping
from typing import Any

from flask import Flask

from . import acces, api, commandes, couchdb, erreurs, web
from .config import lire_environnement, verifier
from .version import __version__

__all__ = ["__version__", "create_app"]


def create_app(config: Mapping[str, Any] | None = None) -> Flask:
    """Crée l'application. `config` remplace les valeurs de l'environnement."""
    app = Flask(__name__)
    app.config.from_mapping(lire_environnement())
    app.config.from_mapping(config or {})
    verifier(app.config)

    couchdb.init_app(app)
    acces.init_app(app)
    api.init_app(app)
    erreurs.init_app(app)
    app.register_blueprint(web.bp)
    commandes.init_app(app)
    return app
