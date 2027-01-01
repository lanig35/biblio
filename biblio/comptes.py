"""Accès à Biblio, portés par les documents de la base partagée `_users`.

D'autres applications utilisent ces documents : on part toujours du document lu,
et on ne change que les rôles de Biblio.
"""

import re
from typing import Any

from .acces import ROLE, ROLE_ADMIN
from .couchdb import ClientCouchDB
from .journal import evenement

BASE = "_users"
PREFIXE = "org.couchdb.user:"
NOM_VALIDE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class CompteInvalide(ValueError):
    """Nom ou mot de passe inutilisable."""


def verifier_nom(nom: str) -> None:
    """Contrôle le nom d'un compte à créer."""
    if not NOM_VALIDE.fullmatch(nom):
        raise CompteInvalide(
            "Le nom commence par une lettre ou un chiffre, et ne contient que "
            "des lettres sans accent, des chiffres, et les signes . _ -"
        )


def verifier_mot_de_passe(mot_de_passe: str, longueur_minimale: int) -> None:
    """Contrôle un nouveau mot de passe."""
    if len(mot_de_passe) < longueur_minimale:
        raise CompteInvalide(
            f"Le mot de passe doit avoir au moins {longueur_minimale} caractères."
        )


def creer(
    client: ClientCouchDB,
    nom: str,
    mot_de_passe: str,
    *,
    admin: bool = False,
    longueur_minimale: int,
) -> None:
    """Crée un compte CouchDB qui a accès à Biblio."""
    verifier_nom(nom)
    verifier_mot_de_passe(mot_de_passe, longueur_minimale)
    document = {
        "_id": PREFIXE + nom,
        "type": "user",
        "name": nom,
        "roles": [ROLE, ROLE_ADMIN] if admin else [ROLE],
        "password": mot_de_passe,
    }
    client.ecrire(BASE, document)
    evenement("compte.cree", "Compte créé", compte=nom, administrateur=admin)


def _changer_roles(
    client: ClientCouchDB, nom: str, *, ajouter: set[str], retirer: set[str]
) -> tuple[bool, list[str]]:
    """Modifie les rôles d'un compte. Renvoie s'ils ont changé, et les rôles."""
    document = client.lire(BASE, PREFIXE + nom)
    actuels = document["roles"]
    roles = [role for role in actuels if role not in retirer]
    roles += sorted(ajouter - set(roles))
    if roles == actuels:
        return False, roles
    client.ecrire(BASE, {**document, "roles": roles})
    return True, roles


def ouvrir_acces(
    client: ClientCouchDB, nom: str, *, admin: bool = False
) -> tuple[bool, bool]:
    """Donne l'accès à un compte existant, sans toucher à son mot de passe.

    Renvoie si l'accès a changé, et si le compte est administrateur.
    """
    voulus = {ROLE, ROLE_ADMIN} if admin else {ROLE}
    change, roles = _changer_roles(client, nom, ajouter=voulus, retirer=set())
    administrateur = ROLE_ADMIN in roles
    if change:
        evenement(
            "compte.ouvert", "Accès ouvert", compte=nom, administrateur=administrateur
        )
    return change, administrateur


def retirer_acces(client: ClientCouchDB, nom: str) -> bool:
    """Retire l'accès à Biblio. Le compte CouchDB est conservé."""
    change, _ = _changer_roles(client, nom, ajouter=set(), retirer={ROLE, ROLE_ADMIN})
    if change:
        evenement("compte.retire", "Accès retiré", compte=nom)
    return change


def lister(client: ClientCouchDB) -> list[tuple[str, bool]]:
    """Comptes ayant accès à Biblio, triés par nom, et s'ils sont administrateurs."""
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
            break
    return sorted(
        ((compte["name"], ROLE_ADMIN in compte["roles"]) for compte in comptes),
        key=lambda compte: compte[0].lower(),
    )
