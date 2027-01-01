"""Complétion bash, essayée avec un vrai bash."""

import shlex
import shutil
import subprocess

import pytest

from biblio.cli import analyseur
from biblio.cli.completion import reponses, script
from biblio.config import PARAMETRES

BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(not BASH, reason="bash est absent")


def completer(*mots):
    """Réponses proposées quand on appuie sur Tab après `mots`."""
    ligne = " ".join(map(shlex.quote, ("biblio", *mots)))
    programme = (
        f"{script(analyseur())}\n"
        f"COMP_WORDS=({ligne}); COMP_CWORD={len(mots)}; _biblio\n"
        'printf "%s\\n" "${COMPREPLY[@]}"'
    )
    resultat = subprocess.run(
        [BASH, "--norc", "-c", programme], capture_output=True, text=True, timeout=10
    )
    assert resultat.stderr == ""
    return resultat.stdout.split()


def test_commande(lancer):
    code, sortie, erreur = lancer("completion", "bash")
    assert (code, erreur) == (0, "")
    assert sortie == script(analyseur())
    assert lancer("completion", "zsh")[0] == 2


def test_syntaxe_du_script():
    subprocess.run([BASH, "-n"], input=script(analyseur()), text=True, check=True)


@pytest.mark.parametrize(
    ("mots", "attendu"),
    [
        (["co"], ["config", "compte", "completion"]),
        (["--v"], ["--version"]),
        (["admin", ""], ["init-db", "check-db", "seed", "drop"]),
        (["admin", "drop", "x", "--d"], ["--dry-run"]),
        (["admin", "drop", ""], []),
        (["admin", "seed", "--base", ""], ["biblio_demo"]),
        (["admin", "seed", "--nombre", ""], []),
        (["admin", "seed", "--nombre", "5", "--gr"], ["--graine"]),
        (["config", "show", "c"], ["couchdb", "comptes", "catalogue"]),
        (["config", "get", "couchdb.p"], ["couchdb.port"]),
        (["config", "set", "serveur.https", ""], ["true", "false"]),
        (["config", "set", "journal.format", "j"], ["json"]),
        (["config", "set", "--format", "json", "journal.format", "j"], ["json"]),
        (["config", "set", "couchdb.port", ""], []),
        (["config", "get", "couchdb.port", "--format", "t"], ["text", "table"]),
        (["config", "show", "--format", "="], ["text", "plain", "json", "table"]),
        (["config", "show", "--format", "=", "js"], ["json"]),
        (["config", "show", "--format", "=", "json", "co"], ["couchdb", "comptes"]),
        (["compte", "lister", "--columns", ""], ["nom", "administrateur"]),
        (["compte", "lister", "--columns", "nom,"], ["nom,administrateur"]),
        (["compte", "lister", "--columns", "nom,nom,x"], []),
        (["completion", ""], ["bash"]),
        (["inconnue", "--f"], []),
    ],
)
def test_reponses(mots, attendu):
    assert completer(*mots) == attendu


def test_parametres():
    assert completer("config", "unset", "") == list(PARAMETRES)


def test_options_sans_argument_attendu():
    options = completer("admin", "seed", "")
    assert {"--nombre", "--graine", "--format"} <= set(options)


def test_cles_uniques():
    cles = [cle for cle, _ in reponses(analyseur())]
    assert len(cles) == len(set(cles))
