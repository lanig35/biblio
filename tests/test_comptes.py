"""Commandes `biblio compte`."""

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


def envoye(appel):
    return json.loads(appel.calls[0].request.body)


@pytest.mark.parametrize(
    ("options", "roles"),
    [([], ["todo", "biblio"]), (["--admin"], ["todo", "biblio", "biblio_admin"])],
)
def test_ouvrir_un_compte_existant(lancer, serveur, options, roles):
    serveur.get(ADRESSE, json=COMPTE)
    appel = serveur.put(ADRESSE, json={"ok": True, "rev": "5-e"}, status=201)
    code, sortie, _ = lancer("compte", "ajouter", "alice", *options)
    assert code == 0
    assert "mot de passe est inchangé" in sortie
    # Seuls les rôles changent : le reste appartient aux autres applications.
    assert envoye(appel) == {**COMPTE, "roles": roles}


def test_ajouter_ne_retire_pas_les_droits_d_administrateur(lancer, serveur):
    serveur.get(ADRESSE, json={**COMPTE, "roles": ["biblio", "biblio_admin"]})
    _, sortie, _ = lancer("compte", "ajouter", "alice", "--format", "json")
    assert json.loads(sortie) == {
        "nom": "alice",
        "administrateur": True,
        "resultat": "inchangé",
    }


def test_creer_un_compte(lancer, serveur):
    serveur.get(ADRESSE, json={"error": "not_found"}, status=404)
    appel = serveur.put(ADRESSE, json={"ok": True, "rev": "1-a"}, status=201)
    code, sortie, erreur = lancer(
        "compte", "ajouter", "alice", "--format", "plain", saisie="secret-alice\n"
    )
    assert (code, sortie) == (0, "alice\tfalse\tcréé\n")
    assert "secret-alice" not in erreur
    assert envoye(appel) == {
        "_id": "org.couchdb.user:alice",
        "type": "user",
        "name": "alice",
        "roles": ["biblio"],
        "password": "secret-alice",
    }


def test_longueur_du_mot_de_passe_reglable(lancer, serveur, monkeypatch):
    monkeypatch.setenv("BIBLIO_COMPTES_LONGUEUR_MOT_DE_PASSE", "13")
    serveur.get(ADRESSE, json={"error": "not_found"}, status=404)
    code, _, erreur = lancer("compte", "ajouter", "alice", saisie="secret-alice\n")
    assert code == 1
    assert "13 caractères" in erreur


def test_nom_invalide(lancer, serveur):
    serveur.get(f"{URL}/_users/org.couchdb.user%3Aa%3Ab", json={}, status=404)
    code, _, erreur = lancer("compte", "ajouter", "a:b", saisie="secret-long\n")
    assert code == 1
    assert "Le nom commence" in erreur


def test_retirer_conserve_le_compte(lancer, serveur):
    roles = ["biblio", "todo", "biblio_admin"]
    serveur.get(ADRESSE, json={**COMPTE, "roles": roles})
    appel = serveur.put(ADRESSE, json={"ok": True, "rev": "5-e"}, status=201)
    assert lancer("compte", "retirer", "alice")[0] == 0
    assert envoye(appel) == {**COMPTE, "roles": ["todo"]}


def test_retirer_un_compte_absent(lancer, serveur):
    serveur.get(ADRESSE, json={"error": "not_found"}, status=404)
    code, sortie, erreur = lancer("compte", "retirer", "alice")
    assert (code, sortie) == (1, "")
    assert "n'existe pas" in erreur


def test_lister(lancer, serveur, caplog):
    docs = [
        {"name": "bob", "roles": ["biblio"]},
        {"name": "Alain", "roles": ["biblio", "biblio_admin"]},
    ]
    reponse = {"docs": docs, "bookmark": "x", "warning": "No matching index found"}
    serveur.post(f"{URL}/_users/_find", json=reponse)
    attendu = (0, "Alain (administrateur)\nbob\n", "")
    assert lancer("compte", "lister") == attendu
    _, sortie, _ = lancer("compte", "lister", "--format", "table", "--columns", "nom")
    assert sortie == "NOM\n-----\nAlain\nbob\n"
    assert not caplog.records


def test_lister_sans_compte(lancer, serveur):
    serveur.post(f"{URL}/_users/_find", json={"docs": [], "bookmark": "nil"})
    code, sortie, erreur = lancer("compte", "lister", "--format", "json")
    assert (code, json.loads(sortie)) == (0, [])
    assert "biblio compte ajouter" in erreur
