"""Documents du catalogue : visibilité, droits et enregistrement.

Toute lecture passe par `_visibles()` ou `lire()`. CouchDB ne sait pas cacher un
document : c'est ici, et seulement ici, qu'un document privé est protégé.
"""

import logging
import math
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from flask import current_app, g

from .acces import ErreurAcces
from .couchdb import BaseAbsente, Conflit, Document, Introuvable, client
from .fiches import texte_de_recherche
from .journal import evenement
from .saisie import SaisieInvalide
from .schema import VUES

PREFIXE = "document:"
TRI = [{"type": "asc"}, {"titre": "asc"}]


class DocumentIntrouvable(Introuvable):
    """Document absent, ou privé et à quelqu'un d'autre : rien ne les distingue."""

    message = "Ce document est introuvable."


class DroitInsuffisant(ErreurAcces):
    """Document visible, mais ajouté par quelqu'un d'autre."""

    code = 403
    message = (
        "Seules la personne qui a ajouté ce document et l'administrateur "
        "peuvent le modifier ou le supprimer."
    )


@dataclass(frozen=True)
class Page:
    """Partie du catalogue."""

    documents: list[Document]
    total: int
    page: int
    taille: int

    @property
    def pages(self) -> int:
        """Nombre de pages, au moins une."""
        return max(1, math.ceil(self.total / self.taille))


def _base() -> str:
    return current_app.config["COUCHDB_DB"]


def _maintenant() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _visibles(**criteres: Any) -> dict[str, Any]:
    """Sélecteur Mango des documents que la personne connectée peut voir."""
    return {
        "type": "document",
        "$or": [{"prive": False}, {"proprietaire": g.utilisateur.nom}],
        **criteres,
    }


def _vue(nom: str, **parametres: Any) -> list[dict[str, Any]]:
    try:
        return client().vue(_base(), VUES, nom, **parametres)
    except Introuvable as erreur:
        raise BaseAbsente(str(erreur)) from erreur


def identifiant(document: Document) -> str:
    """Identifiant public, sans le préfixe de l'`_id`."""
    return document["_id"].removeprefix(PREFIXE)


def peut_modifier(document: Document) -> bool:
    """Indique si la personne connectée peut modifier ce document visible."""
    return g.utilisateur.administrateur or est_proprietaire(document)


def est_proprietaire(document: Document) -> bool:
    """Indique si la personne connectée a ajouté ce document."""
    return document["proprietaire"] == g.utilisateur.nom


def compter() -> int:
    """Nombre de documents visibles."""
    lignes = _vue("visibles", keys=[None, g.utilisateur.nom], group=True)
    return sum(ligne["value"] for ligne in lignes)


def genres() -> list[str]:
    """Genres des documents visibles, du plus utilisé au moins utilisé."""
    nombres: Counter[str] = Counter()
    for proprietaire in (None, g.utilisateur.nom):
        lignes = _vue(
            "genres", startkey=[proprietaire], endkey=[proprietaire, {}], group=True
        )
        for ligne in lignes:
            nombres[ligne["key"][1]] += ligne["value"]
    return [genre for genre, _ in nombres.most_common()]


def lister(page: int, taille: int) -> Page:
    """Documents visibles, classés par titre."""
    documents, _ = client().chercher(
        _base(),
        _visibles(titre={"$gt": None}),
        tri=TRI,
        limite=taille,
        saut=(page - 1) * taille,
    )
    return Page(documents, compter(), page, taille)


def _signaler_refus(cle: str, raison: str) -> None:
    evenement(
        "document.refuse",
        "Document protégé",
        logging.WARNING,
        document=cle,
        raison=raison,
    )


def lire(cle: str) -> Document:
    """Lit un document visible. Lève `DocumentIntrouvable` sinon."""
    try:
        document = client().lire(_base(), PREFIXE + cle)
    except Introuvable as erreur:
        raise DocumentIntrouvable(str(erreur)) from erreur
    if document["prive"] and not est_proprietaire(document):
        # Le journal garde la trace du refus, que la réponse ne distingue pas.
        _signaler_refus(cle, "privé")
        raise DocumentIntrouvable(f"Document {cle} : privé")
    return document


def lire_pour_modifier(cle: str) -> Document:
    """Lit un document que la personne connectée a le droit de changer."""
    document = lire(cle)
    if not peut_modifier(document):
        _signaler_refus(cle, "ajouté par quelqu'un d'autre")
        raise DroitInsuffisant
    return document


def _enregistrer(document: Document) -> Document:
    document["modifie_le"] = _maintenant()
    document["recherche"] = texte_de_recherche(document)
    return client().ecrire(_base(), document)


def ajouter(champs: dict[str, Any]) -> Document:
    """Ajoute un document, à partir d'une saisie contrôlée."""
    document = _enregistrer(
        {
            "_id": PREFIXE + uuid.uuid4().hex,
            "type": "document",
            **champs,
            "proprietaire": g.utilisateur.nom,
            "cree_le": _maintenant(),
        }
    )
    evenement("document.ajoute", "Document ajouté", document=identifiant(document))
    return document


def modifier(cle: str, champs: dict[str, Any], rev: str) -> Document:
    """Remplace les champs d'un document. Lève `Conflit` si `rev` est périmé."""
    document = lire_pour_modifier(cle)
    nature = (document["support"], document["details"].get("contenu"))
    if (champs["support"], champs["details"].get("contenu")) != nature:
        raise SaisieInvalide(
            {"support": ["Le support d'un document ne peut pas être changé."]}
        )
    if champs["prive"] != document["prive"] and not est_proprietaire(document):
        raise SaisieInvalide(
            {"prive": ["Seule la personne qui l'a ajouté peut changer sa visibilité."]}
        )
    if document["_rev"] != rev:
        raise Conflit(f"Document {cle} : révision périmée")
    # Partir du document lu conserve ses pièces jointes et ses dates.
    document = _enregistrer({**document, **champs})
    evenement("document.modifie", "Document modifié", document=cle)
    return document


def supprimer(cle: str, rev: str) -> None:
    """Supprime un document. Lève `Conflit` si `rev` est périmé."""
    document = lire_pour_modifier(cle)
    client().supprimer(_base(), document["_id"], rev)
    evenement("document.supprime", "Document supprimé", document=cle)


def doublons(document: Document) -> list[Document]:
    """Autres documents visibles qui portent le même code."""
    if not document["code"]:
        return []
    trouves, _ = client().chercher(_base(), _visibles(code=document["code"]), limite=10)
    return [autre for autre in trouves if autre["_id"] != document["_id"]]
