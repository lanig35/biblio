"""Outils communs aux commandes."""

import argparse
import getpass
import sys
from collections.abc import Callable
from functools import wraps
from typing import TYPE_CHECKING

from ..config import Configuration

if TYPE_CHECKING:
    from ..couchdb import ClientCouchDB, ErreurCouchDB

    Commande = Callable[[argparse.Namespace, Configuration, ClientCouchDB], int]


class Echec(Exception):
    """Échec prévu, affiché sans trace d'exécution."""


def demander_secret(invite: str) -> str:
    """Lit un secret au clavier, deux fois, ou une ligne de l'entrée standard."""
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\r\n")
    saisie = getpass.getpass(f"{invite} : ")
    if saisie != getpass.getpass("Confirmation : "):
        raise Echec("Les deux saisies sont différentes.")
    return saisie


def expliquer(erreur: "ErreurCouchDB") -> str:
    """Phrase utile à la personne qui administre Biblio."""
    from ..couchdb import Injoignable

    if isinstance(erreur, Injoignable):
        return "CouchDB ne répond pas. Vérifiez couchdb.url et couchdb.port."
    if erreur.statut == 401:
        return (
            "CouchDB refuse le compte de service. "
            "Vérifiez couchdb.utilisateur et couchdb.mot_de_passe."
        )
    if erreur.statut == 403:
        return "Le compte de service n'est pas administrateur CouchDB."
    return str(erreur)


def avec_couchdb(commande: "Commande") -> Callable[[argparse.Namespace], int]:
    """Donne à la commande la configuration et un client CouchDB."""

    @wraps(commande)
    def executer(options: argparse.Namespace) -> int:
        # Import tardif : « biblio config » n'a besoin ni de Flask ni de requests.
        from ..couchdb import ErreurCouchDB, depuis_configuration

        configuration = Configuration()
        configuration.verifier()
        try:
            return commande(options, configuration, depuis_configuration(configuration))
        except ErreurCouchDB as erreur:
            raise Echec(expliquer(erreur)) from erreur

    return executer
