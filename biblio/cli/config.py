"""`biblio config` : consulter et modifier le fichier de configuration local."""

import argparse
import getpass
import sys

from ..config import (
    FAMILLES,
    MASQUE,
    PARAMETRES,
    Configuration,
    ConfigurationInvalide,
    Parametre,
    parametre,
)
from .sorties import Colonnes, Ligne, afficher, ajouter_options, en_chaine, message

COLONNES = Colonnes(
    toutes=(
        "cle",
        "famille",
        "nom",
        "valeur",
        "source",
        "defaut",
        "effet",
        "variable",
        "description",
    ),
    table=("cle", "valeur", "source", "effet"),
    plain=("cle", "valeur", "source"),
)


def ajouter(commandes: argparse._SubParsersAction) -> None:
    """Déclare `biblio config` et ses sous-commandes."""
    config = commandes.add_parser(
        "config",
        help="consulter et modifier la configuration",
        description="Agit sur le fichier de configuration de cette machine.",
    )
    actions = config.add_subparsers(dest="action", required=True, metavar="ACTION")

    show = actions.add_parser("show", help="afficher tous les paramètres")
    show.add_argument(
        "famille", nargs="?", choices=FAMILLES, help="n'afficher qu'une famille"
    )
    show.set_defaults(executer=montrer)

    get = actions.add_parser("get", help="afficher un paramètre")
    get.add_argument("cle", metavar="FAMILLE.NOM")
    get.set_defaults(executer=lire)

    set_ = actions.add_parser(
        "set",
        help="enregistrer un paramètre",
        description="Un mot de passe se saisit au clavier, ou arrive par l'entrée "
        "standard, mais jamais sur la ligne de commande.",
    )
    set_.add_argument("cle", metavar="FAMILLE.NOM")
    set_.add_argument("valeur", nargs="?")
    set_.set_defaults(executer=definir)

    unset = actions.add_parser("unset", help="revenir à la valeur par défaut")
    unset.add_argument("cle", metavar="FAMILLE.NOM")
    unset.set_defaults(executer=retirer)

    for action in (show, get, set_, unset):
        ajouter_options(action, COLONNES)
    # Une valeur seule est plus commode dans un script : port=$(biblio config get …)
    get.set_defaults(
        colonnes=Colonnes(COLONNES.toutes, COLONNES.table, plain=("valeur",))
    )


def _ligne(configuration: Configuration, param: Parametre) -> Ligne:
    valeur = configuration.valeur(param.cle)
    return {
        "cle": param.cle,
        "famille": param.famille,
        "nom": param.nom,
        "valeur": MASQUE if param.secret and valeur is not None else valeur,
        "source": configuration.source(param.cle),
        "defaut": param.defaut,
        "effet": "immédiat" if param.immediat else "redémarrage",
        "variable": param.variable,
        "description": param.description,
    }


def _resume(ligne: Ligne) -> str:
    valeur = "(non défini)" if ligne["valeur"] is None else en_chaine(ligne["valeur"])
    return f"{ligne['nom']} = {valeur}  ({ligne['source']})"


def _avertir(configuration: Configuration) -> None:
    for avertissement in configuration.avertissements():
        message(f"Attention : {avertissement}")


def montrer(options: argparse.Namespace) -> int:
    """`show` : tous les paramètres, ou une famille."""
    configuration = Configuration()
    lignes = [
        _ligne(configuration, param)
        for param in PARAMETRES.values()
        if options.famille in (None, param.famille)
    ]

    def texte() -> str:
        blocs = [f"Fichier : {configuration.chemin}"]
        for famille in FAMILLES:
            contenu = [f"  {_resume(li)}" for li in lignes if li["famille"] == famille]
            if contenu:
                blocs.append("\n".join([f"[{famille}]", *contenu]))
        return "\n\n".join(blocs)

    _avertir(configuration)
    afficher(options, lignes, texte)
    return 0


def lire(options: argparse.Namespace) -> int:
    """`get` : un paramètre. Renvoie 1 s'il n'a pas de valeur."""
    ligne = _ligne(Configuration(), parametre(options.cle))
    afficher(options, ligne, lambda: en_chaine(ligne["valeur"]))
    if ligne["valeur"] is None:
        message(f"{options.cle} n'est pas défini.")
        return 1
    return 0


def _saisir(options: argparse.Namespace, param: Parametre) -> str:
    if not param.secret:
        if options.valeur is None:
            options.analyseur.error("la valeur est obligatoire")
        return options.valeur
    if options.valeur is not None:
        options.analyseur.error(
            f"{param.cle} est secret : lancez la commande sans la valeur, "
            "elle vous sera demandée"
        )
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\r\n")
    saisie = getpass.getpass(f"{param.description} : ")
    if saisie != getpass.getpass("Confirmation : "):
        raise ConfigurationInvalide("Les deux saisies sont différentes.")
    return saisie


def definir(options: argparse.Namespace) -> int:
    """`set` : enregistre une valeur dans le fichier."""
    configuration = Configuration()
    param = parametre(options.cle)
    configuration.definir(param.cle, _saisir(options, param))
    _resultat(options, configuration, param, f"{param.cle} est enregistré.")
    return 0


def retirer(options: argparse.Namespace) -> int:
    """`unset` : retire une valeur du fichier."""
    configuration = Configuration()
    change = configuration.retirer(options.cle)
    if options.cle not in PARAMETRES:
        message(f"{options.cle}, inconnu de cette version, est retiré du fichier.")
        return 0
    param = parametre(options.cle)
    phrase = "n'est plus" if change else "n'était pas"
    _resultat(options, configuration, param, f"{param.cle} {phrase} dans le fichier.")
    return 0


def _resultat(
    options: argparse.Namespace,
    configuration: Configuration,
    param: Parametre,
    phrase: str,
) -> None:
    ligne = _ligne(configuration, param)
    afficher(options, ligne, lambda: f"{phrase}\n{_resume(ligne)}")
    if ligne["source"] == "environnement":
        message(f"Attention : {param.variable} est définie et reste prioritaire.")
    elif not param.immediat:
        message("Redémarrez Biblio pour appliquer ce changement.")
