"""Biblio : catalogue partagé de livres, BD, CD, disques et DVD."""

import logging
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

    from . import acces, api, couchdb, erreurs, journal, trace, web
    from .config import Configuration

    configuration = configuration or Configuration()
    journal.configurer(configuration, journal.contexte_requete, console=True)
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
    if valeur("serveur.proxy"):
        from werkzeug.middleware.proxy_fix import ProxyFix

        # Un seul intermédiaire. Sans lui, n'importe qui pourrait choisir
        # l'adresse IP notée dans le journal : d'où le paramètre.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=0)
    for message in configuration.avertissements():
        journal.evenement(
            "configuration.douteuse",
            "Configuration à vérifier",
            logging.WARNING,
            detail=message,
        )

    couchdb.init_app(app)
    trace.init_app(app)
    acces.init_app(app)
    api.init_app(app)
    erreurs.init_app(app)
    app.register_blueprint(web.bp)
    journal.evenement("application.demarree", "Biblio démarre", version=__version__)
    return app
