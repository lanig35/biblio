"""`biblio admin` : préparer et contrôler la base de données."""

import argparse
from typing import TYPE_CHECKING

from ..config import Configuration
from . import drop, seed
from .commun import avec_couchdb, expliquer
from .sorties import Colonnes, Ligne, afficher, ajouter_options

if TYPE_CHECKING:
    from ..couchdb import ClientCouchDB

INIT = Colonnes(*[("type", "nom", "etat")] * 3)
CHECK = Colonnes(*[("controle", "etat", "detail")] * 3)


def ajouter(commandes: argparse._SubParsersAction) -> None:
    """Déclare `biblio admin` et ses sous-commandes."""
    admin = commandes.add_parser(
        "admin",
        help="préparer et contrôler la base de données",
        description="Agit sur CouchDB avec le compte de service.",
    )
    actions = admin.add_subparsers(dest="action", required=True, metavar="ACTION")

    init = actions.add_parser(
        "init-db",
        help="créer la base et les index manquants",
        description="Peut être relancée : les documents existants ne changent pas.",
    )
    init.set_defaults(executer=initialiser)
    ajouter_options(init, INIT)

    check = actions.add_parser(
        "check-db",
        help="vérifier l'accès à CouchDB et la base",
        description="Ne modifie rien. Renvoie 1 si un contrôle échoue.",
    )
    check.set_defaults(executer=controler, lecture=True)
    ajouter_options(check, CHECK)

    seed.ajouter(actions)
    drop.ajouter(actions)


@avec_couchdb
def initialiser(
    options: argparse.Namespace, configuration: Configuration, client: "ClientCouchDB"
) -> int:
    """`init-db` : crée ce qui manque."""
    from .. import schema

    base = configuration.valeur("couchdb.base")
    lignes = [
        {"type": type_, "nom": nom, "etat": "créé" if cree else "déjà présent"}
        for type_, nom, cree in schema.initialiser(client, base)
    ]

    def texte() -> str:
        crees = [
            f"Créé : {li['type']} {li['nom']}" for li in lignes if li["etat"] == "créé"
        ]
        return "\n".join([*crees, f"La base {base} est prête."])

    afficher(options, lignes, texte)
    return 0


@avec_couchdb
def controler(
    options: argparse.Namespace, configuration: Configuration, client: "ClientCouchDB"
) -> int:
    """`check-db` : serveur, compte de service, base, puis index."""
    from .. import schema
    from ..couchdb import ErreurCouchDB, Introuvable

    base = configuration.valeur("couchdb.base")
    conseil = "Lancez : biblio admin init-db"

    def serveur() -> tuple[bool, str]:
        return True, f"CouchDB {client.version()} sur {client.url}"

    def compte() -> tuple[bool, str]:
        nom = configuration.valeur("couchdb.utilisateur")
        if "_admin" in client.roles_service():
            return True, f"{nom} est administrateur CouchDB"
        return False, f"{nom} n'est pas administrateur CouchDB"

    def presence() -> tuple[bool, str]:
        try:
            client.infos_base(base)
        except Introuvable:
            return False, f"La base {base} n'existe pas. {conseil}"
        return True, f"La base {base} est présente"

    def index() -> tuple[bool, str]:
        manquants = schema.manquants(client, base)
        if manquants:
            return (
                False,
                f"À créer ou à mettre à jour : {', '.join(manquants)}. {conseil}",
            )
        return True, f"{len(schema.INDEX)} index et les vues"

    lignes: list[Ligne] = []
    correct = True
    for nom, controle in (
        ("serveur", serveur),
        ("compte", compte),
        ("base", presence),
        ("index", index),
    ):
        # Chaque contrôle dépend du précédent : inutile de continuer après un échec.
        if not correct:
            lignes.append({"controle": nom, "etat": "non vérifié", "detail": ""})
            continue
        try:
            correct, detail = controle()
        except ErreurCouchDB as erreur:
            correct, detail = False, expliquer(erreur)
        etat = "ok" if correct else "échec"
        lignes.append({"controle": nom, "etat": etat, "detail": detail})

    afficher(
        options,
        lignes,
        lambda: "\n".join(
            f"{li['controle']:<8} {li['etat']:<12} {li['detail']}".rstrip()
            for li in lignes
        ),
    )
    return 0 if correct else 1
