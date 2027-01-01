"""Commande `biblio`."""

import json
import subprocess
import sys

import pytest

from biblio.config import PARAMETRES

from .conftest import ENVIRONNEMENT


@pytest.fixture(autouse=True)
def sans_reglages(lancer, monkeypatch):
    """Retire les réglages de CouchDB donnés aux autres commandes."""
    for nom in ENVIRONNEMENT:
        monkeypatch.delenv(nom)


@pytest.fixture
def mot_de_passe(lancer):
    """Enregistre un mot de passe par l'entrée standard."""
    commande = ("config", "set", "couchdb.mot_de_passe")
    assert lancer(*commande, saisie="tres-secret\n")[0] == 0


def test_show_text(lancer):
    code, sortie, _ = lancer("config", "show")
    assert code == 0
    assert "Fichier : " in sortie
    assert "[couchdb]" in sortie
    assert "port = 5984  (défaut)" in sortie


def test_show_une_famille(lancer):
    _, sortie, _ = lancer("config", "show", "comptes", "--format", "plain")
    assert sortie.splitlines() == [
        "comptes.longueur_mot_de_passe\t8\tdéfaut",
        "comptes.taille_photo\t5\tdéfaut",
    ]


def test_show_json(lancer):
    _, sortie, _ = lancer("config", "show", "--format", "json")
    lignes = {ligne["cle"]: ligne for ligne in json.loads(sortie)}
    assert set(lignes) == set(PARAMETRES)
    assert lignes["couchdb.port"]["valeur"] == 5984
    assert lignes["serveur.https"]["valeur"] is False
    assert lignes["couchdb.utilisateur"]["valeur"] is None


def test_show_table(lancer):
    _, sortie, _ = lancer("config", "show", "serveur", "--format", "table")
    lignes = sortie.splitlines()
    assert lignes[0].split() == ["CLE", "VALEUR", "SOURCE", "EFFET"]
    debut = lignes[0].index("VALEUR")
    assert lignes[3][debut:].startswith("8770")


def test_colonnes_dans_l_ordre_demande(lancer):
    _, sortie, _ = lancer(
        "config", "show", "comptes", "--format", "table", "--columns", "valeur,nom"
    )
    assert [ligne.split() for ligne in sortie.splitlines()] == [
        ["VALEUR", "NOM"],
        ["------", "---------------------"],
        ["8", "longueur_mot_de_passe"],
        ["5", "taille_photo"],
    ]


@pytest.mark.parametrize(
    "options",
    [
        ["--format", "xml"],
        ["--columns", "cle"],
        ["--format", "json", "--columns", "cle"],
        ["--format", "table", "--columns", "inconnue"],
        ["--format", "table", "--columns", ""],
    ],
)
def test_options_invalides(lancer, options):
    code, sortie, erreur = lancer("config", "show", *options)
    assert code == 2
    assert sortie == ""
    assert erreur


def test_option_column_acceptee_au_singulier(lancer):
    options = ["--format", "table", "--column", "nom"]
    assert lancer("config", "show", "comptes", *options)[0] == 0


def test_set_get_unset(lancer):
    code, sortie, erreur = lancer("config", "set", "couchdb.port", "6000")
    assert code == 0
    assert "est enregistré" in sortie
    assert "Redémarrez" in erreur
    assert lancer("config", "get", "couchdb.port") == (0, "6000\n", "")
    _, sortie, _ = lancer("config", "get", "couchdb.port", "--format", "json")
    assert json.loads(sortie)["source"] == "fichier"
    lancer("config", "unset", "couchdb.port")
    assert lancer("config", "get", "couchdb.port", "--format", "plain")[1] == "5984\n"


def test_effet_immediat_sans_message(lancer):
    _, _, erreur = lancer("config", "set", "comptes.longueur_mot_de_passe", "10")
    assert erreur == ""


def test_set_masque_par_l_environnement(lancer, monkeypatch):
    monkeypatch.setenv("BIBLIO_COUCHDB_PORT", "7000")
    _, sortie, erreur = lancer("config", "set", "couchdb.port", "6000")
    assert "7000  (environnement)" in sortie
    assert "reste prioritaire" in erreur


@pytest.mark.parametrize("format_", ["text", "plain", "json", "table"])
@pytest.mark.parametrize("action", [["show"], ["get", "couchdb.mot_de_passe"]])
def test_secret_masque(lancer, mot_de_passe, fichier_config, action, format_):
    assert "mot_de_passe = tres-secret" in fichier_config.read_text(encoding="utf-8")
    _, sortie, erreur = lancer("config", *action, "--format", format_)
    assert "********" in sortie
    assert "tres-secret" not in sortie + erreur


def test_secret_refuse_sur_la_ligne_de_commande(lancer, fichier_config):
    code, sortie, erreur = lancer("config", "set", "couchdb.mot_de_passe", "secret")
    assert code == 2
    assert "sera demandée" in erreur
    assert not fichier_config.exists()


def test_get_sans_valeur(lancer):
    code, sortie, erreur = lancer("config", "get", "couchdb.utilisateur")
    assert (code, sortie.strip()) == (1, "")
    assert "n'est pas défini" in erreur


def test_erreurs_sans_trace(lancer):
    code, sortie, erreur = lancer("config", "get", "couchdb.prot")
    assert (code, sortie) == (1, "")
    assert "Paramètre inconnu" in erreur
    assert lancer("serve")[0] == 1
    assert lancer("admin", "check-db")[0] == 1


def test_demarrage_sans_charger_flask():
    """La commande doit rester rapide sur le Raspberry."""
    programme = (
        "import sys, biblio.cli; biblio.cli.analyseur(); "
        "sys.exit('flask' in sys.modules)"
    )
    assert subprocess.run([sys.executable, "-c", programme]).returncode == 0
