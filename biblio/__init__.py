"""Biblio : catalogue partagé de livres, BD, CD, disques et DVD."""

from typing import TYPE_CHECKING

from .version import __version__

if TYPE_CHECKING:
    from flask import Flask

    from .config import Configuration

__all__ = ["__version__", "create_app"]


def create_app(configuration: "Configuration | None" = None) -> "Flask":
    """Crée l'application."""
    # Imports faits ici pour que la commande « biblio » démarre sans charger Flask.
    from flask import Flask

    from . import acces, api, commandes, couchdb, erreurs, web
    from .config import Configuration

    configuration = configuration or Configuration()
    configuration.verifier()
    configuration.creer_cle_secrete()
    valeur = configuration.valeur

    app = Flask(__name__)
    app.extensions["configuration"] = configuration
    app.config.update(
        SECRET_KEY=valeur("serveur.cle_secrete"),
        COUCHDB_DB=valeur("couchdb.base"),
        # Les cookies ne dépendent pas du port : un nom propre à Biblio évite
        # d'écraser la session d'une autre application Flask du même serveur.
        SESSION_COOKIE_NAME="biblio_session",
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=valeur("serveur.https"),
    )
    app.logger.setLevel(valeur("general.niveau_journal").upper())
    for message in configuration.avertissements():
        app.logger.warning("Configuration : %s", message)

    couchdb.init_app(app)
    acces.init_app(app)
    api.init_app(app)
    erreurs.init_app(app)
    app.register_blueprint(web.bp)
    commandes.init_app(app)
    return app
