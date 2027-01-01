"""Accès à Biblio, portés par les documents de la base partagée `_users`.

D'autres applications utilisent ces documents : on part toujours du document lu,
et on ne change que les rôles de Biblio.
"""

import re
from typing import Any

from .acces import ROLE, ROLE_ADMIN
from .couchdb import ClientCouchDB, Introuvable
from .reglages import reglage

BASE = "_users"
PREFIXE = "org.couchdb.user:"
NOM_VALIDE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class CompteInvalide(ValueError):
    """Nom ou mot de passe inutilisable."""


def existe(client: ClientCouchDB, nom: str) -> bool:
    """Indique si `_users` contient ce compte."""
    try:
        client.lire(BASE, PREFIXE + nom)
    except Introuvable:
        return False
    return True


def creer(
    client: ClientCouchDB, nom: str, mot_de_passe: str, *, admin: bool = False
) -> None:
    """Crée un compte CouchDB qui a accès à Biblio."""
    if not NOM_VALIDE.fullmatch(nom):
        raise CompteInvalide(
            "Le nom commence par une lettre ou un chiffre, et ne contient que "
            "des lettres sans accent, des chiffres, et les signes . _ -"
        )
    minimum = reglage("comptes.longueur_mot_de_passe")
    if len(mot_de_passe) < minimum:
        raise CompteInvalide(
            f"Le mot de passe doit avoir au moins {minimum} caractères."
        )
    document = {
        "_id": PREFIXE + nom,
        "type": "user",
        "name": nom,
        "roles": [ROLE, ROLE_ADMIN] if admin else [ROLE],
        "password": mot_de_passe,
    }
    client.ecrire(BASE, document)


def _changer_roles(
    client: ClientCouchDB, nom: str, *, ajouter: set[str], retirer: set[str]
) -> bool:
    """Modifie les rôles d'un compte. Renvoie False si rien ne change."""
    document = client.lire(BASE, PREFIXE + nom)
    actuels = document["roles"]
    roles = [role for role in actuels if role not in retirer]
    roles += sorted(ajouter - set(roles))
    if roles == actuels:
        return False
    client.ecrire(BASE, {**document, "roles": roles})
    return True


def ouvrir_acces(client: ClientCouchDB, nom: str, *, admin: bool = False) -> bool:
    """Donne l'accès à un compte existant, sans toucher à son mot de passe."""
    voulus = {ROLE, ROLE_ADMIN} if admin else {ROLE}
    return _changer_roles(client, nom, ajouter=voulus, retirer=set())


def retirer_acces(client: ClientCouchDB, nom: str) -> bool:
    """Retire l'accès à Biblio. Le compte CouchDB est conservé."""
    return _changer_roles(client, nom, ajouter=set(), retirer={ROLE, ROLE_ADMIN})


def lister(client: ClientCouchDB) -> list[dict[str, Any]]:
    """Comptes ayant accès à Biblio, triés par nom."""
    # La base est petite et partagée : la parcourir vaut mieux qu'y créer un index.
    selecteur = {
        "_id": {"$gt": PREFIXE},
        "roles": {"$elemMatch": {"$in": [ROLE, ROLE_ADMIN]}},
    }
    comptes: list[dict[str, Any]] = []
    signet = None
    while True:
        page, signet = client.chercher(
            BASE,
            selecteur,
            champs=["name", "roles"],
            limite=100,
            signet=signet,
            sans_index=True,
        )
        comptes += page
        if len(page) < 100:
            return sorted(comptes, key=lambda compte: compte["name"].lower())
