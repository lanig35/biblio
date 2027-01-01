"""Réponses d'erreur : JSON sous /api, page HTML ailleurs."""

import logging
from http import HTTPStatus

from flask import Flask, render_template
from flask.typing import ResponseReturnValue
from werkzeug.exceptions import HTTPException

from .acces import ErreurAcces, est_api
from .couchdb import ErreurCouchDB
from .documents import DocumentIntrouvable
from .journal import evenement
from .saisie import SaisieInvalide

MESSAGES = {
    400: "La demande est invalide.",
    401: "Connectez-vous pour continuer.",
    403: "Vous n'avez pas le droit de faire cette action.",
    404: "Cette page n'existe pas.",
    405: "Cette action n'est pas possible à cette adresse.",
    413: "Cet envoi est trop volumineux.",
    500: "Une erreur est survenue. Réessayez dans un instant.",
}


def repondre(
    code: int,
    message: str,
    erreurs: dict | None = None,
    gabarit: str = "erreur.html",
) -> ResponseReturnValue:
    """Réponse d'erreur au format attendu par l'appelant."""
    if not est_api():
        return render_template(gabarit, code=code, message=message), code
    corps = {"code": code, "status": HTTPStatus(code).phrase, "message": message}
    if erreurs:
        corps["errors"] = erreurs
    return corps, code


def erreur_http(erreur: HTTPException) -> ResponseReturnValue:
    """Erreur HTTP, levée par Flask ou par `abort`."""
    donnees = getattr(erreur, "data", None) or {}
    message = donnees.get("message") or MESSAGES.get(erreur.code, erreur.description)
    details = donnees.get("errors") or donnees.get("messages")
    return repondre(erreur.code, message, details)


def erreur_saisie(erreur: SaisieInvalide) -> ResponseReturnValue:
    """Saisie refusée par un service. Les pages l'affichent elles-mêmes."""
    return repondre(400, MESSAGES[400], {"json": erreur.erreurs})


def signaler_couchdb(erreur: ErreurCouchDB) -> None:
    """Journalise une panne ou une réponse inattendue de CouchDB."""
    evenement(
        "couchdb.erreur",
        "CouchDB ne répond pas comme prévu",
        logging.ERROR,
        statut=erreur.statut,
        detail=erreur,
    )


def erreur_couchdb(erreur: ErreurCouchDB) -> ResponseReturnValue:
    """Erreur du client CouchDB. Le détail va dans le journal, pas dans la réponse."""
    if erreur.code >= 500:
        signaler_couchdb(erreur)
    return repondre(erreur.code, erreur.message)


def erreur_introuvable(erreur: DocumentIntrouvable) -> ResponseReturnValue:
    """Document absent, ou privé et à quelqu'un d'autre."""
    return repondre(erreur.code, erreur.message, gabarit="web/introuvable.html")


def erreur_acces(erreur: ErreurAcces) -> ResponseReturnValue:
    """Connexion absente, refusée ou sans droit."""
    return repondre(erreur.code, erreur.message)


def init_app(app: Flask) -> None:
    """Enregistre les gestionnaires, à la place de ceux de flask-smorest."""
    app.register_error_handler(HTTPException, erreur_http)
    app.register_error_handler(ErreurAcces, erreur_acces)
    app.register_error_handler(SaisieInvalide, erreur_saisie)
    app.register_error_handler(DocumentIntrouvable, erreur_introuvable)
    app.register_error_handler(ErreurCouchDB, erreur_couchdb)
