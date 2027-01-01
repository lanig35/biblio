"""Commande `biblio`."""

import argparse
import os
import sys
from collections.abc import Sequence

from ..config import ConfigurationInvalide
from ..version import __version__
from . import admin, compte, config, serve
from .commun import Echec
from .sorties import message, verifier_options


def analyseur() -> argparse.ArgumentParser:
    """Construit l'analyseur des arguments."""
    principal = argparse.ArgumentParser(
        prog="biblio", description="Catalogue de livres, BD, CD, disques et DVD."
    )
    principal.add_argument("--version", action="version", version=__version__)
    commandes = principal.add_subparsers(
        dest="commande", required=True, metavar="COMMANDE"
    )
    serve.ajouter(commandes)
    config.ajouter(commandes)
    admin.ajouter(commandes)
    compte.ajouter(commandes)
    return principal


def main(arguments: Sequence[str] | None = None) -> int:
    """Point d'entrée. Codes : 0 succès, 1 échec, 2 arguments invalides."""
    options = analyseur().parse_args(arguments)
    verifier_options(options)
    try:
        code = options.executer(options)
        sys.stdout.flush()
        return code
    except (ConfigurationInvalide, Echec) as erreur:
        message(f"biblio : {erreur}")
        return 1
    except KeyboardInterrupt:
        message("")
        return 130
    except BrokenPipeError:
        # « biblio … | head » : la suite de la sortie n'intéresse plus personne.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
