"""`biblio admin seed` : remplir une base de démonstration."""

import argparse
import secrets
from typing import TYPE_CHECKING

from ..config import Configuration
from .commun import Echec, avec_couchdb
from .sorties import Colonnes, afficher, ajouter_options, message

if TYPE_CHECKING:
    from ..couchdb import ClientCouchDB

BASE = "biblio_demo"
MAXIMUM = 50_000
SEED = Colonnes(*[("base", "documents", "graine")] * 3)


def _entier(mini: int, maxi: int):
    def convertir(texte: str) -> int:
        try:
            nombre = int(texte)
        except ValueError:
            nombre = mini - 1
        if not mini <= nombre <= maxi:
            raise argparse.ArgumentTypeError(
                f"un nombre de {mini} à {maxi} est attendu"
            )
        return nombre

    return convertir


def ajouter(actions: argparse._SubParsersAction) -> None:
    """Déclare `seed`."""
    seed = actions.add_parser(
        "seed",
        help="créer une base de démonstration avec des documents fictifs",
        description="Crée la base si elle manque. Les documents sont répartis entre "
        "les comptes de Biblio et des propriétaires fictifs ; aucun compte n'est créé.",
    )
    seed.add_argument(
        "--base",
        default=BASE,
        metavar="BASE",
        help=f"base à remplir, dont le nom commence par {BASE} (défaut : {BASE})",
    ).candidats = (BASE,)
    seed.add_argument(
        "--nombre",
        type=_entier(1, MAXIMUM),
        default=200,
        metavar="N",
        help="nombre de documents (défaut : 200)",
    )
    seed.add_argument(
        "--graine",
        type=_entier(0, 2**32 - 1),
        metavar="N",
        help="redonne les mêmes documents (défaut : au hasard)",
    )
    seed.add_argument(
        "--ajouter",
        action="store_true",
        help="compléter une base qui contient déjà des documents",
    )
    seed.set_defaults(executer=remplir)
    ajouter_options(seed, SEED)


@avec_couchdb
def remplir(
    options: argparse.Namespace, configuration: Configuration, client: "ClientCouchDB"
) -> int:
    """`seed` : prépare la base, puis la remplit."""
    try:
        from .. import demo
    except ModuleNotFoundError as erreur:
        if erreur.name != "faker":
            raise
        raise Echec("Faker n'est pas installé. Lancez : pip install faker") from erreur
    from .. import comptes, schema

    base = options.base
    if not demo.NOM_BASE.fullmatch(base):
        raise Echec(
            f"Le nom de la base doit commencer par {BASE}, et ne contenir que des "
            "minuscules sans accent, des chiffres et le signe _"
        )
    if base == configuration.valeur("couchdb.base"):
        raise Echec(f"{base} est la base configurée dans couchdb.base : refusé.")

    schema.initialiser(client, base)
    presents, _ = client.chercher(base, {"type": "document"}, champs=["_id"], limite=1)
    if presents and not options.ajouter:
        raise Echec(
            f"La base {base} contient déjà des documents. Pour la compléter, ajoutez "
            f"--ajouter. Pour repartir de zéro : biblio admin drop {base}"
        )
    graine = secrets.randbelow(2**32) if options.graine is None else options.graine
    noms = [nom for nom, _ in comptes.lister(client)]
    refuses = demo.remplir(client, base, options.nombre, graine, noms)
    ajoutes = options.nombre - refuses
    ligne = {"base": base, "documents": ajoutes, "graine": graine}
    afficher(
        options,
        ligne,
        lambda: f"Base {base} : {ajoutes} documents ajoutés (graine {graine}).",
    )
    if refuses:
        raise Echec(
            f"{refuses} documents existaient déjà et n'ont pas changé. "
            "Choisissez une autre --graine."
        )
    message(
        "Pour l'essayer : "
        f"BIBLIO_COUCHDB_BASE={base} BIBLIO_SERVEUR_PORT=8771 biblio serve"
    )
    return 0
