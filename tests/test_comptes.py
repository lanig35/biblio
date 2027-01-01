"""Commandes `flask compte`."""

import json

import pytest

from .conftest import URL

ADRESSE = f"{URL}/_users/org.couchdb.user%3Aalice"
COMPTE = {
    "_id": "org.couchdb.user:alice",
    "_rev": "4-d",
    "_attachments": {"avatar": {"stub": True, "revpos": 2}},
    "type": "user",
    "name": "alice",
    "roles": ["todo"],
    "derived_key": "empreinte",
    "salt": "sel",
    "todo_reglages": {"theme": "sombre"},
}


def lancer(biblio, *arguments, saisie=None):
    return biblio.test_cli_runner().invoke(args=["compte", *arguments], input=saisie)


def envoye(appel):
    return json.loads(appel.calls[0].request.body)


@pytest.mark.parametrize(
    ("options", "roles"),
    [([], ["todo", "biblio"]), (["--admin"], ["todo", "biblio", "biblio_admin"])],
)
def test_ouvrir_un_compte_existant(biblio, serveur, options, roles):
    serveur.get(ADRESSE, json=COMPTE)
    appel = serveur.put(ADRESSE, json={"ok": True, "rev": "5-e"}, status=201)
    resultat = lancer(biblio, "ajouter", "alice", *options)
    assert resultat.exit_code == 0, resultat.output
    # Seuls les rôles changent : le reste appartient aux autres applications.
    assert envoye(appel) == {**COMPTE, "roles": roles}


def test_ajouter_ne_retire_pas_les_droits_d_administrateur(biblio, serveur):
    serveur.get(ADRESSE, json={**COMPTE, "roles": ["biblio", "biblio_admin"]})
    resultat = lancer(biblio, "ajouter", "alice")
    assert resultat.exit_code == 0
    assert "déjà" in resultat.output


def test_creer_un_compte(biblio, serveur):
    serveur.get(ADRESSE, json={"error": "not_found"}, status=404)
    appel = serveur.put(ADRESSE, json={"ok": True, "rev": "1-a"}, status=201)
    resultat = lancer(biblio, "ajouter", "alice", saisie="secret-alice\nsecret-alice\n")
    assert resultat.exit_code == 0, resultat.output
    assert "secret-alice" not in resultat.output
    assert envoye(appel) == {
        "_id": "org.couchdb.user:alice",
        "type": "user",
        "name": "alice",
        "roles": ["biblio"],
        "password": "secret-alice",
    }


def test_mot_de_passe_trop_court(biblio, serveur):
    serveur.get(ADRESSE, json={"error": "not_found"}, status=404)
    resultat = lancer(biblio, "ajouter", "alice", saisie="court\ncourt\n")
    assert resultat.exit_code == 1
    assert "8 caractères" in resultat.output


def test_nom_invalide(biblio, serveur):
    serveur.get(f"{URL}/_users/org.couchdb.user%3Aa%3Ab", json={}, status=404)
    resultat = lancer(biblio, "ajouter", "a:b", saisie="secret-long\nsecret-long\n")
    assert resultat.exit_code == 1


def test_retirer_conserve_le_compte(biblio, serveur):
    roles = ["biblio", "todo", "biblio_admin"]
    serveur.get(ADRESSE, json={**COMPTE, "roles": roles})
    appel = serveur.put(ADRESSE, json={"ok": True, "rev": "5-e"}, status=201)
    assert lancer(biblio, "retirer", "alice").exit_code == 0
    assert envoye(appel) == {**COMPTE, "roles": ["todo"]}


def test_retirer_un_compte_absent(biblio, serveur):
    serveur.get(ADRESSE, json={"error": "not_found"}, status=404)
    resultat = lancer(biblio, "retirer", "alice")
    assert resultat.exit_code == 1
    assert "n'existe pas" in resultat.output


def test_lister(biblio, serveur, caplog):
    docs = [
        {"name": "bob", "roles": ["biblio"]},
        {"name": "Alain", "roles": ["biblio", "biblio_admin"]},
    ]
    serveur.post(
        f"{URL}/_users/_find",
        json={"docs": docs, "bookmark": "x", "warning": "No matching index found"},
    )
    assert lancer(biblio, "lister").output == "Alain (administrateur)\nbob\n"
    assert not caplog.records
