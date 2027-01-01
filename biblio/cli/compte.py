"""`biblio compte` : gérer les accès à Biblio."""

import argparse
from typing import TYPE_CHECKING

from ..config import Configuration
from .commun import Echec, avec_couchdb, demander_secret
from .sorties import Colonnes, Ligne, afficher, ajouter_options, message

if TYPE_CHECKING:
    from ..couchdb import ClientCouchDB

LISTE = Colonnes(*[("nom", "administrateur")] * 3)
CHANGEMENT = Colonnes(*[("nom", "administrateur", "resultat")] * 3)


def ajouter(commandes: argparse._SubParsersAction) -> None:
    """Déclare `biblio compte` et ses sous-commandes."""
    compte = commandes.add_parser(
        "compte",
        help="gérer les accès à Biblio",
        description="Les comptes sont ceux de CouchDB, communs à plusieurs "
        "applications. Seuls les droits sur Biblio sont modifiés.",
    )
    actions = compte.add_subparsers(dest="action", required=True, metavar="ACTION")

    lister_ = actions.add_parser("lister", help="afficher les comptes qui ont accès")
    lister_.set_defaults(executer=lister, lecture=True)
    ajouter_options(lister_, LISTE)

    ouvrir_ = actions.add_parser(
        "ajouter",
        help="donner l'accès à un compte",
        description="Le mot de passe d'un compte existant ne change pas. "
        "Un compte absent est créé, et son mot de passe demandé.",
    )
    ouvrir_.add_argument("nom", metavar="NOM")
    ouvrir_.add_argument(
        "--admin", action="store_true", help="donner aussi les droits d'administrateur"
    )
    ouvrir_.set_defaults(executer=ouvrir)
    ajouter_options(ouvrir_, CHANGEMENT)

    retirer_ = actions.add_parser(
        "retirer",
        help="retirer l'accès à un compte",
        description="Retire aussi les droits d'administrateur. "
        "Le compte CouchDB est conservé.",
    )
    retirer_.add_argument("nom", metavar="NOM")
    retirer_.set_defaults(executer=retirer)
    ajouter_options(retirer_, CHANGEMENT)


@avec_couchdb
def lister(
    options: argparse.Namespace, configuration: Configuration, client: "ClientCouchDB"
) -> int:
    """`lister` : comptes qui ont accès à Biblio."""
    from .. import comptes

    lignes: list[Ligne] = [
        {"nom": nom, "administrateur": admin} for nom, admin in comptes.lister(client)
    ]
    afficher(
        options,
        lignes,
        lambda: "\n".join(
            li["nom"] + (" (administrateur)" if li["administrateur"] else "")
            for li in lignes
        ),
    )
    if not lignes:
        message("Aucun compte. Commencez par : biblio compte ajouter NOM --admin")
    return 0


@avec_couchdb
def ouvrir(
    options: argparse.Namespace, configuration: Configuration, client: "ClientCouchDB"
) -> int:
    """`ajouter` : ouvre l'accès, et crée le compte s'il n'existe pas."""
    from .. import comptes
    from ..couchdb import Introuvable

    nom = options.nom
    try:
        change, admin = comptes.ouvrir_acces(client, nom, admin=options.admin)
    except Introuvable:
        try:
            comptes.verifier_nom(nom)
            comptes.creer(
                client,
                nom,
                demander_secret(f"Mot de passe de {nom}"),
                admin=options.admin,
                longueur_minimale=configuration.valeur("comptes.longueur_mot_de_passe"),
            )
        except comptes.CompteInvalide as erreur:
            raise Echec(str(erreur)) from erreur
        admin, resultat, phrase = options.admin, "créé", f"Le compte {nom} est créé."
    else:
        resultat = "ouvert" if change else "inchangé"
        phrase = (
            f"Accès ouvert au compte existant {nom}. Son mot de passe est inchangé."
            if change
            else f"{nom} a déjà cet accès."
        )
    ligne = {"nom": nom, "administrateur": admin, "resultat": resultat}
    afficher(options, ligne, lambda: phrase)
    return 0


@avec_couchdb
def retirer(
    options: argparse.Namespace, configuration: Configuration, client: "ClientCouchDB"
) -> int:
    """`retirer` : ferme l'accès et conserve le compte."""
    from .. import comptes
    from ..couchdb import Introuvable

    nom = options.nom
    try:
        change = comptes.retirer_acces(client, nom)
    except Introuvable as erreur:
        raise Echec(f"Le compte {nom} n'existe pas.") from erreur
    resultat = "retiré" if change else "inchangé"
    phrase = (
        f"{nom} n'a plus accès à Biblio. Son compte CouchDB est conservé."
        if change
        else f"{nom} n'avait pas accès à Biblio."
    )
    ligne = {"nom": nom, "administrateur": False, "resultat": resultat}
    afficher(options, ligne, lambda: phrase)
    return 0
