"""Supports du catalogue, et ce qui change de l'un à l'autre."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Sorte:
    """Support, avec un DVD séparé en film ou série.

    Les textes servent à écrire des phrases correctes : « Cette BD est ajoutée ».
    """

    cle: str
    support: str
    nom: str
    etiquette: str
    article: str
    defini: str
    demonstratif: str
    couleur: str
    roles: tuple[str, ...]
    exemple_genres: str
    contenu: str | None = None
    feminin: bool = False
    editeur: str = "Éditeur"
    code: str = "Code-barres"

    @property
    def dessin(self) -> str:
        """Fichier de l'illustration."""
        suffixe = f"-{self.contenu}" if self.contenu else ""
        return f"illustrations/support-{self.support}{suffixe}.svg"

    @property
    def accord(self) -> str:
        """Terminaison d'un participe."""
        return "e" if self.feminin else ""


MUSIQUE = ("interprète", "compositeur", "auteur", "chef d'orchestre")

SORTES = {
    sorte.cle: sorte
    for sorte in (
        Sorte(
            "livre",
            "livre",
            "Livre",
            "Livre",
            "un livre",
            "le livre",
            "ce livre",
            "primary",
            ("auteur", "illustrateur", "traducteur", "préfacier"),
            "roman, policier",
            code="ISBN",
        ),
        Sorte(
            "bd",
            "bd",
            "BD",
            "BD",
            "une BD",
            "la BD",
            "cette BD",
            "success",
            ("scénariste", "dessinateur", "coloriste", "traducteur"),
            "aventure, humour",
            feminin=True,
            code="ISBN",
        ),
        Sorte(
            "cd",
            "cd",
            "CD",
            "CD",
            "un CD",
            "le CD",
            "ce CD",
            "warning",
            MUSIQUE,
            "jazz, chanson",
            editeur="Label",
        ),
        Sorte(
            "disque",
            "disque",
            "Disque",
            "Disque",
            "un disque",
            "le disque",
            "ce disque",
            "info",
            MUSIQUE,
            "rock, chanson",
            editeur="Label",
        ),
        Sorte(
            "film",
            "dvd",
            "Film en DVD",
            "DVD",
            "un film en DVD",
            "le film",
            "ce film",
            "danger",
            ("réalisateur", "scénariste", "acteur", "compositeur"),
            "comédie, documentaire",
            contenu="film",
        ),
        Sorte(
            "serie",
            "dvd",
            "Série en DVD",
            "DVD",
            "une série en DVD",
            "la série",
            "cette série",
            "danger",
            ("créateur", "réalisateur", "scénariste", "acteur"),
            "policier, comédie",
            contenu="serie",
            feminin=True,
        ),
    )
}
SUPPORTS = tuple(dict.fromkeys(sorte.support for sorte in SORTES.values()))


def trouver(support: str | None, contenu: str | None) -> Sorte | None:
    """Sorte d'un document, ou None si `contenu` ne convient pas au support."""
    for sorte in SORTES.values():
        if (sorte.support, sorte.contenu) == (support, contenu):
            return sorte
    return None


def sorte_de(document: dict) -> Sorte:
    """Sorte d'un document enregistré."""
    return trouver(document["support"], document["details"].get("contenu"))
