"""Commande `flask init-db`."""

import json

from biblio.schema import INDEX

from .conftest import URL


def lancer(biblio):
    return biblio.test_cli_runner().invoke(args=["init-db"])


def test_premiere_initialisation(biblio, serveur):
    serveur.get(f"{URL}/_all_dbs", json=["_users", "todo"])
    serveur.put(f"{URL}/biblio", json={"ok": True}, status=201)
    securite = serveur.put(f"{URL}/biblio/_security", json={"ok": True})
    index = serveur.post(f"{URL}/biblio/_index", json={"result": "created"})
    resultat = lancer(biblio)
    assert resultat.exit_code == 0, resultat.output
    assert "Créé : base biblio" in resultat.output
    assert index.call_count == len(INDEX)
    droits = json.loads(securite.calls[0].request.body)
    assert droits["members"] == {"names": [], "roles": ["_admin"]}


def test_relance_sans_rien_recreer(biblio, serveur):
    serveur.get(f"{URL}/_all_dbs", json=["biblio"])
    serveur.put(f"{URL}/biblio/_security", json={"ok": True})
    serveur.post(f"{URL}/biblio/_index", json={"result": "exists"})
    resultat = lancer(biblio)
    assert resultat.exit_code == 0
    assert "Créé" not in resultat.output


def test_echec(biblio, serveur):
    serveur.get(f"{URL}/_all_dbs", json={"error": "unauthorized"}, status=401)
    resultat = lancer(biblio)
    assert resultat.exit_code == 1
    assert "401" in resultat.output
    assert "secret" not in resultat.output
