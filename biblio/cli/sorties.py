"""Formats de sortie communs à toutes les commandes.

- text : pour lire ;
- plain : une ligne par élément, champs séparés par une tabulation, sans titre ;
- json : pour jq ;
- table : colonnes alignées, au choix avec --columns.

Seul le résultat va sur la sortie standard. Les messages vont sur la sortie
d'erreur, pour ne pas gêner un script.
"""

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

FORMATS = ("text", "plain", "json", "table")

Ligne = dict[str, Any]


@dataclass(frozen=True)
class Colonnes:
    """Champs d'une commande : tous, affichés en table, affichés en plain."""

    toutes: tuple[str, ...]
    table: tuple[str, ...]
    plain: tuple[str, ...]


def ajouter_options(analyseur: argparse.ArgumentParser, colonnes: Colonnes) -> None:
    """Ajoute --format et --columns à une commande."""

    def choisir(texte: str) -> tuple[str, ...]:
        choix = tuple(nom.strip() for nom in texte.split(",") if nom.strip())
        inconnues = [nom for nom in choix if nom not in colonnes.toutes]
        if inconnues or not choix:
            raise argparse.ArgumentTypeError(
                f"colonne inconnue : {', '.join(inconnues) or 'aucune'} "
                f"(possibles : {', '.join(colonnes.toutes)})"
            )
        return choix

    groupe = analyseur.add_argument_group("sortie")
    groupe.add_argument(
        "--format", choices=FORMATS, default="text", help="format (défaut : text)"
    )
    groupe.add_argument(
        "--columns",
        type=choisir,
        metavar="COL,COL",
        help=f"colonnes de --format table, parmi : {', '.join(colonnes.toutes)}",
    )
    analyseur.set_defaults(colonnes=colonnes, analyseur=analyseur)


def verifier_options(options: argparse.Namespace) -> None:
    """Refuse --columns sans --format table."""
    if getattr(options, "columns", None) and options.format != "table":
        options.analyseur.error("--columns s'utilise avec --format table")


def afficher(
    options: argparse.Namespace,
    donnees: Ligne | Sequence[Ligne],
    texte: Callable[[], str],
) -> None:
    """Affiche un élément, ou une liste, dans le format demandé."""
    lignes = [donnees] if isinstance(donnees, dict) else donnees
    match options.format:
        case "json":
            resultat = json.dumps(donnees, ensure_ascii=False, indent=2)
        case "plain":
            resultat = "\n".join(
                "\t".join(_echapper(ligne[nom]) for nom in options.colonnes.plain)
                for ligne in lignes
            )
        case "table":
            resultat = _table(lignes, options.columns or options.colonnes.table)
        case _:
            resultat = texte()
    if resultat:
        sys.stdout.write(resultat + "\n")


def message(texte: str) -> None:
    """Écrit un message destiné à la personne, hors du résultat."""
    sys.stderr.write(texte + "\n")


def en_chaine(valeur: Any) -> str:
    """Texte d'une valeur : vide pour None, true ou false pour un booléen."""
    if valeur is None:
        return ""
    return str(valeur).lower() if isinstance(valeur, bool) else str(valeur)


def _echapper(valeur: Any) -> str:
    """Garde un élément par ligne et un champ par tabulation."""
    texte = en_chaine(valeur).replace("\\", "\\\\")
    return texte.replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


def _table(lignes: Sequence[Ligne], colonnes: Sequence[str]) -> str:
    titres = [nom.upper() for nom in colonnes]
    cellules = [
        [" ".join(en_chaine(ligne[nom]).split()) for nom in colonnes]
        for ligne in lignes
    ]
    rangees = [titres, *cellules]
    largeurs = [max(map(len, colonne)) for colonne in zip(*rangees, strict=True)]
    rangees.insert(1, ["-" * largeur for largeur in largeurs])
    return "\n".join(
        "  ".join(
            cellule.ljust(largeur)
            for cellule, largeur in zip(rangee, largeurs, strict=True)
        ).rstrip()
        for rangee in rangees
    )
