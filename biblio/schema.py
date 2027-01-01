"""Création et contrôle de la base de l'application."""

from .couchdb import BaseAbsente, ClientCouchDB, Introuvable

INDEX = {
    "type-titre": ["type", "titre"],
    "type-document": ["type", "document"],
    "type-auteur": ["type", "auteur"],
}


def initialiser(client: ClientCouchDB, base: str) -> list[str]:
    """Crée ce qui manque et renvoie la liste de ce qui a été créé.

    Peut être relancée sans risque : les documents existants ne sont pas touchés.
    """
    crees = []
    if base not in client.bases():
        client.creer_base(base)
        crees.append(f"base {base}")
    # CouchDB ne protège pas les documents privés : la base doit rester fermée.
    client.fermer_base(base)
    crees += [
        f"index {nom}"
        for nom, champs in INDEX.items()
        if client.creer_index(base, nom, champs)
    ]
    return crees


def verifier(client: ClientCouchDB, base: str) -> None:
    """Lève une erreur si la base est injoignable ou absente."""
    try:
        client.infos_base(base)
    except Introuvable as erreur:
        raise BaseAbsente(str(erreur)) from erreur
