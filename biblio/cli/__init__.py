"""Commande `biblio`."""

import argparse
import logging
import os
import sys
from collections.abc import Sequence

from .. import journal
from ..config import Configuration, ConfigurationInvalide
from ..version import __version__
from . import admin, completion, compte, config, serve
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
    completion.ajouter(commandes)
    return principal


def main(arguments: Sequence[str] | None = None) -> int:
    """Point d'entrée. Codes : 0 succès, 1 échec, 2 arguments invalides."""
    options = analyseur().parse_args(arguments)
    verifier_options(options)
    journal.configurer(Configuration(), journal.contexte_commande)
    code = 1
    try:
        code = _executer(options)
        return code
    except SystemExit as fin:  # argument refusé par la commande elle-même
        code = fin.code
        raise
    except Exception:
        logging.getLogger(journal.NOM).exception("Erreur imprévue de la commande")
        raise
    finally:
        _journaliser(options, code)


def _journaliser(options: argparse.Namespace, code: int) -> None:
    """Trace l'appel, sans ses arguments : l'un d'eux peut être un secret.

    Une commande qui ne fait que lire reste au niveau debug, sauf si elle échoue.
    """
    niveau = logging.DEBUG if getattr(options, "lecture", False) else logging.INFO
    action = getattr(options, "action", None)
    journal.evenement(
        "cli.appel",
        "Commande exécutée",
        logging.WARNING if code else niveau,
        commande=f"{options.commande} {action}" if action else options.commande,
        code=code,
        erreur=getattr(options, "erreur", None),
    )


def _executer(options: argparse.Namespace) -> int:
    try:
        code = options.executer(options)
        sys.stdout.flush()
        return code
    except (ConfigurationInvalide, Echec) as erreur:
        message(f"biblio : {erreur}")
        options.erreur = str(erreur)
        return 1
    except KeyboardInterrupt:
        message("")
        return 130
    except BrokenPipeError:
        # « biblio … | head » : la suite de la sortie n'intéresse plus personne.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
