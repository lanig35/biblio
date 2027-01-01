"""Création et contrôle de la base de l'application."""

import logging
from typing import Any

from .couchdb import BaseAbsente, ClientCouchDB, Introuvable
from .journal import evenement

INDEX = {
    "type-titre": ["type", "titre"],
    "type-document": ["type", "document"],
    "type-auteur": ["type", "auteur"],
    "type-code": ["type", "code"],
}

# Clé des vues : None pour un document commun, sinon le seul qui peut le voir.
VUES = "catalogue"
DEFINITION_VUES = {
    "language": "javascript",
    "views": {
        "visibles": {
            "map": (
                "function (doc) { if (doc.type === 'document') { "
                "emit(doc.prive ? doc.proprietaire : null, null); } }"
            ),
            "reduce": "_count",
        },
        "genres": {
            "map": (
                "function (doc) { if (doc.type === 'document') { "
                "doc.genres.forEach(function (genre) { "
                "emit([doc.prive ? doc.proprietaire : null, genre], null); }); } }"
            ),
            "reduce": "_count",
        },
    },
}


def _vues_enregistrees(client: ClientCouchDB, base: str) -> dict[str, Any]:
    try:
        return client.lire(base, f"_design/{VUES}")
    except Introuvable:
        return {}


def _vues_a_jour(document: dict[str, Any]) -> bool:
    return all(document.get(cle) == val for cle, val in DEFINITION_VUES.items())


def _installer_vues(client: ClientCouchDB, base: str) -> bool:
    """Crée ou met à jour les vues. Renvoie False si elles étaient à jour."""
    document = _vues_enregistrees(client, base)
    if _vues_a_jour(document):
        return False
    client.ecrire(base, {**document, "_id": f"_design/{VUES}", **DEFINITION_VUES})
    return True


def est_biblio(client: ClientCouchDB, base: str) -> bool:
    """Indique si la base porte les vues de Biblio, quelle qu'en soit la version."""
    return "visibles" in _vues_enregistrees(client, base).get("views", {})


def supprimer(client: ClientCouchDB, base: str) -> None:
    """Supprime la base. Les contrôles et la confirmation reviennent à l'appelant."""
    client.supprimer_base(base)
    evenement("base.supprimee", "Base supprimée", logging.WARNING, base=base)


def manquants(client: ClientCouchDB, base: str) -> list[str]:
    """Index et vues absents, ou d'une version précédente de Biblio."""
    noms = sorted(set(INDEX) - client.noms_index(base))
    if not _vues_a_jour(_vues_enregistrees(client, base)):
        noms.append(f"vues {VUES}")
    return noms


def initialiser(client: ClientCouchDB, base: str) -> list[tuple[str, str, bool]]:
    """Crée ce qui manque. Renvoie le type, le nom, et si l'élément a été créé.

    Peut être relancée sans risque : les documents existants ne sont pas touchés.
    """
    absente = base not in client.bases()
    if absente:
        client.creer_base(base)
    # CouchDB ne protège pas les documents privés : la base doit rester fermée.
    client.fermer_base(base)
    elements = [
        ("base", base, absente),
        *(
            ("index", nom, client.creer_index(base, nom, champs))
            for nom, champs in INDEX.items()
        ),
        ("vues", VUES, _installer_vues(client, base)),
    ]
    evenement(
        "base.initialisee",
        "Base initialisée",
        base=base,
        elements_crees=sum(cree for *_, cree in elements),
    )
    return elements


def verifier(client: ClientCouchDB, base: str) -> None:
    """Lève une erreur si la base est injoignable ou absente."""
    try:
        client.infos_base(base)
    except Introuvable as erreur:
        raise BaseAbsente(str(erreur)) from erreur
