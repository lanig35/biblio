"""`biblio admin drop` : supprimer une base.

CouchDB est partagé avec d'autres applications et le compte de service peut tout
supprimer : les protections sont donc ici.
"""

import argparse
import sys
from typing import TYPE_CHECKING

from ..config import Configuration
from .commun import Echec, avec_couchdb
from .sorties import Colonnes, Ligne, afficher, ajouter_options, message

if TYPE_CHECKING:
    from ..couchdb import ClientCouchDB

DROP = Colonnes(
    *[("base", "serveur", "documents", "octets", "biblio", "etat", "raison")] * 3
)


def ajouter(actions: argparse._SubParsersAction) -> None:
    """Déclare `drop`."""
    drop = actions.add_parser(
        "drop",
        help="supprimer une base, après confirmation",
        description="Suppression définitive. Une base système est toujours refusée.",
    )
    drop.add_argument("base", metavar="BASE")
    drop.add_argument(
        "--dry-run",
        action="store_true",
        help="faire les contrôles sans rien supprimer ; code 1 en cas de refus",
    )
    choix = drop.add_mutually_exclusive_group()
    choix.add_argument(
        "--yes", action="store_true", help="ne pas demander de confirmation"
    )
    choix.add_argument(
        "--force",
        action="store_true",
        help="accepter la base configurée, ou celle d'une autre application ; "
        "la confirmation reste demandée",
    )
    drop.set_defaults(executer=supprimer)
    ajouter_options(drop, DROP)


def _refus(base: str, configuree: str, biblio: bool, force: bool) -> str | None:
    """Raison de refuser la suppression, ou None."""
    if base.startswith("_"):
        return "base système de CouchDB, jamais supprimée"
    if force:
        return None
    if base == configuree:
        return "base configurée dans couchdb.base (--force pour accepter)"
    if not biblio:
        return "base d'une autre application, sans doute (--force pour accepter)"
    return None


def _taille(octets: int | None) -> str:
    if octets is None:
        return "taille inconnue"
    valeur = float(octets)
    for unite in ("octets", "Ko", "Mo"):
        if valeur < 1024:
            return f"{valeur:.0f} {unite}"
        valeur /= 1024
    return f"{valeur:.1f} Go"


def _decrire(ligne: Ligne) -> str:
    nature = "base de Biblio" if ligne["biblio"] else "base non reconnue par Biblio"
    return (
        f"Base     : {ligne['base']} ({nature})\n"
        f"Serveur  : {ligne['serveur']}\n"
        f"Contenu  : {ligne['documents']} documents, index et vues compris, "
        f"{_taille(ligne['octets'])}"
    )


def _confirmer(base: str) -> None:
    """Demande de retaper le nom de la base. Lève `Echec` sinon."""
    if not sys.stdin.isatty():
        raise Echec(
            "Confirmation impossible sans terminal. Rien n'a été supprimé. "
            "Dans un script, utilisez --yes (sans effet sur une base protégée)."
        )
    message("Cette suppression est définitive.")
    sys.stderr.write("Retapez le nom de la base pour confirmer : ")
    sys.stderr.flush()
    if sys.stdin.readline().strip() != base:
        raise Echec("Le nom ne correspond pas. Rien n'a été supprimé.")


@avec_couchdb
def supprimer(
    options: argparse.Namespace, configuration: Configuration, client: "ClientCouchDB"
) -> int:
    """`drop` : contrôle, demande confirmation, puis supprime."""
    from .. import schema

    base = options.base
    if base not in client.bases():
        raise Echec(f"La base {base} n'existe pas sur {client.url}.")
    infos = client.infos_base(base)
    biblio = schema.est_biblio(client, base)
    raison = _refus(base, configuration.valeur("couchdb.base"), biblio, options.force)
    ligne: Ligne = {
        "base": base,
        "serveur": client.url,
        "documents": infos["doc_count"],
        "octets": infos.get("sizes", {}).get("file"),
        "biblio": biblio,
        "etat": "refusée" if raison else "supprimable",
        "raison": raison,
    }
    if options.dry_run:
        conclusion = (
            f"Suppression refusée : {raison}." if raison else "Suppression possible."
        )
        afficher(
            options,
            ligne,
            lambda: f"{_decrire(ligne)}\n{conclusion} Rien n'a été supprimé.",
        )
        return 1 if raison else 0

    message(_decrire(ligne))
    if raison:
        raise Echec(f"Suppression refusée : {raison}.")
    if not options.yes:
        _confirmer(base)
    schema.supprimer(client, base)
    ligne["etat"] = "supprimée"
    afficher(options, ligne, lambda: f"La base {base} est supprimée.")
    return 0
