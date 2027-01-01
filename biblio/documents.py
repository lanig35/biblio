"""Documents du catalogue : visibilité, droits et enregistrement.

Toute lecture passe par `_visibles()` ou `lire()`. CouchDB ne sait pas cacher un
document : c'est ici, et seulement ici, qu'un document privé est protégé.
"""

import logging
import math
import time
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from flask import current_app, g

from . import recherche
from .acces import ErreurAcces
from .couchdb import BaseAbsente, Conflit, Document, Introuvable, client
from .fiches import mots, texte_de_recherche
from .journal import evenement
from .saisie import SaisieInvalide
from .schema import VUES

PREFIXE = "document:"
TRI = [{"type": "asc"}, {"titre": "asc"}]
RESULTATS_MAXIMUM = 50_000
POUR_TRIER = ["_id", "annee", "cree_le", "recherche.titre"]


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
    """Partie du catalogue, et requête Mango qui l'a trouvée."""

    documents: list[Document]
    total: int
    page: int
    taille: int
    requete: dict[str, Any] | None = None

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


def genres() -> list[tuple[str, int]]:
    """Genres des documents visibles et leur nombre, du plus utilisé au moins utilisé.

    Un genre qui ne sert que dans les documents privés d'autrui n'y est pas.
    """
    nombres: Counter[str] = Counter()
    for proprietaire in (None, g.utilisateur.nom):
        lignes = _vue(
            "genres", startkey=[proprietaire], endkey=[proprietaire, {}], group=True
        )
        for ligne in lignes:
            nombres[ligne["key"][1]] += ligne["value"]
    return nombres.most_common()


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


def _par_mots(texte: str) -> list[str]:
    """`_id` des documents dont le titre ou les personnes ont tous ces mots."""
    trouves: dict[str, str] | None = None
    # Les mots longs d'abord : ils laissent moins de documents à comparer.
    for mot in sorted(set(mots(texte).split()), key=len, reverse=True):
        avec_ce_mot = {
            ligne["id"]: ligne["value"]
            for proprietaire in (None, g.utilisateur.nom)
            for ligne in _vue(
                "mots",
                startkey=[proprietaire, mot],
                endkey=[proprietaire, mot + "\ufff0"],
            )
        }
        if trouves is not None:
            avec_ce_mot = {c: t for c, t in avec_ce_mot.items() if c in trouves}
        trouves = avec_ce_mot
        if not trouves:
            return []
    return sorted(trouves or {}, key=(trouves or {}).__getitem__)


def _par_criteres(criteres: recherche.Criteres) -> tuple[list[str], dict[str, Any]]:
    """`_id` des documents trouvés par Mango, et la requête envoyée."""
    index = recherche.index(criteres)
    selecteur = {
        # `titre` permet d'employer l'index des titres, qui sert par défaut.
        **_visibles(titre={"$gt": None}),
        **recherche.selecteur(criteres, g.utilisateur.nom),
    }
    trouves, _ = client().chercher(
        _base(),
        selecteur,
        champs=POUR_TRIER,
        limite=RESULTATS_MAXIMUM,
        index=index,
        # Un texte ou « au moins un » oblige à parcourir : ce n'est pas une anomalie.
        sans_index=True,
    )
    recherche.trier(trouves, criteres["tri"])
    requete = {
        "selector": selecteur,
        "fields": POUR_TRIER,
        "use_index": [index, index],
        "limit": RESULTATS_MAXIMUM,
    }
    return [document["_id"] for document in trouves], requete


def rechercher(criteres: recherche.Criteres, page: int, taille: int) -> Page:
    """Documents visibles qui répondent aux critères."""
    actifs = recherche.actifs(criteres)
    if not actifs:
        return lister(page, taille)
    debut = time.monotonic()
    requete = None
    if recherche.est_simple(criteres):
        cles = _par_mots(criteres["q"])
    else:
        cles, requete = _par_criteres(criteres)
    choisies = cles[(page - 1) * taille : page * taille]
    lus = client().lire_plusieurs(_base(), choisies) if choisies else []
    # Un document a pu devenir privé depuis la recherche.
    documents = [d for d in lus if not d["prive"] or est_proprietaire(d)]
    evenement(
        "catalogue.cherche",
        "Recherche dans le catalogue",
        logging.DEBUG,
        # Le nom des critères, jamais leur valeur.
        criteres=",".join(actifs),
        trouves=len(cles),
        duree_ms=round((time.monotonic() - debut) * 1000),
    )
    return Page(documents, len(cles), page, taille, requete)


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
