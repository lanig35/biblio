"""Création et contrôle de la base de l'application."""

from .couchdb import BaseAbsente, ClientCouchDB, Introuvable
from .journal import evenement

INDEX = {
    "type-titre": ["type", "titre"],
    "type-document": ["type", "document"],
    "type-auteur": ["type", "auteur"],
}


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
