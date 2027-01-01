"""Création et contrôle de la base de l'application."""

import logging
from typing import Any

from .couchdb import BaseAbsente, ClientCouchDB, Introuvable
from .fiches import texte_de_recherche
from .journal import evenement

INDEX = {
    "type-titre": ["type", "titre"],
    "type-document": ["type", "document"],
    "type-auteur": ["type", "auteur"],
    "type-code": ["type", "code"],
    "type-support": ["type", "support"],
    "type-annee": ["type", "annee"],
    "type-proprietaire": ["type", "proprietaire"],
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
        # Mots du titre et des personnes, pour la recherche simple. Une vue est
        # classée : on y lit d'un coup tous les mots qui commencent de la même façon.
        "mots": {
            "map": (
                "function (doc) { if (doc.type !== 'document' || "
                "typeof doc.recherche !== 'object') { return; } "
                "var vus = {}; "
                "doc.recherche.personnes.map(function (p) { return p.nom; })"
                ".concat(doc.recherche.titre).join(' ').split(' ')"
                ".forEach(function (mot) { if (mot && !vus['$' + mot]) { "
                "vus['$' + mot] = true; "
                "emit([doc.prive ? doc.proprietaire : null, mot], "
                "doc.recherche.titre); } }); }"
            ),
        },
    },
}
TAILLE_LOT = 500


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


def _textes_perimes(
    client: ClientCouchDB, base: str, limite: int
) -> list[dict[str, Any]]:
    """Documents enregistrés avant la 0.5.0 : `recherche` y est un simple texte."""
    perimes, _ = client.chercher(
        base,
        {"type": "document", "recherche": {"$type": "string"}},
        limite=limite,
        sans_index=True,
    )
    return perimes


def _actualiser_textes(client: ClientCouchDB, base: str) -> bool:
    """Recalcule les textes de recherche. Renvoie False s'ils étaient à jour."""
    change = False
    while perimes := _textes_perimes(client, base, TAILLE_LOT):
        for document in perimes:
            document["recherche"] = texte_de_recherche(document)
        refuses = client.ecrire_lot(base, perimes)
        change = True
        if len(refuses) == len(perimes):
            # Modifiés en même temps par l'application, qui a fait ce travail.
            break
    return change


def manquants(client: ClientCouchDB, base: str) -> list[str]:
    """Index et vues absents, ou d'une version précédente de Biblio."""
    noms = sorted(set(INDEX) - client.noms_index(base))
    if not _vues_a_jour(_vues_enregistrees(client, base)):
        noms.append(f"vues {VUES}")
    if _textes_perimes(client, base, 1):
        noms.append("textes de recherche")
    return noms


def initialiser(client: ClientCouchDB, base: str) -> list[tuple[str, str, bool]]:
    """Crée ce qui manque. Renvoie le type, le nom, et si l'élément a été créé.

    Peut être relancée sans risque : des documents existants, seul le
    texte de recherche est recalculé quand il date d'une version précédente.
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
        # Avant les vues, qui ne sont ainsi calculées qu'une fois.
        ("textes", "recherche", _actualiser_textes(client, base)),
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
