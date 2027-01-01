"""Le README décrit tous les paramètres de configuration."""

from pathlib import Path

from biblio.config import PARAMETRES, Parametre, en_texte

README = Path(__file__).parent.parent / "README.md"
ENTETE = "| Paramètre | Variable d'environnement | Défaut | Rôle |"


def ligne(param: Parametre) -> str:
    """Ligne attendue dans le tableau du README."""
    defaut = f"`{en_texte(param.defaut)}`" if param.defaut is not None else "–"
    return f"| `{param.cle}` | `{param.variable}` | {defaut} | {param.description} |"


def test_tableau_des_parametres():
    """En cas d'échec, copier le tableau attendu dans le README."""
    attendu = "\n".join([ENTETE, "|---|---|---|---|", *map(ligne, PARAMETRES.values())])
    _, _, suite = README.read_text(encoding="utf-8").partition(ENTETE)
    tableau = (ENTETE + suite).partition("\n\n")[0]
    assert tableau == attendu, f"Tableau attendu dans le README :\n\n{attendu}\n"
