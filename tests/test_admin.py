"""Commandes `biblio admin`."""

import json

import pytest
import requests

from biblio.schema import DEFINITION_VUES, INDEX

from .conftest import URL

VUES = f"{URL}/biblio/_design%2Fcatalogue"
ADMIN = {"userCtx": {"name": "service", "roles": ["_admin"]}}


def controles(sortie):
    return {li["controle"]: (li["etat"], li["detail"]) for li in json.loads(sortie)}


def test_premiere_initialisation(lancer, serveur):
    serveur.post(f"{URL}/biblio/_find", json={"docs": []})
    serveur.get(f"{URL}/_all_dbs", json=["_users", "todo"])
    serveur.put(f"{URL}/biblio", json={"ok": True}, status=201)
    securite = serveur.put(f"{URL}/biblio/_security", json={"ok": True})
    index = serveur.post(f"{URL}/biblio/_index", json={"result": "created"})
    serveur.get(VUES, json={"error": "not_found"}, status=404)
    vues = serveur.put(VUES, json={"ok": True, "rev": "1-a"}, status=201)
    code, sortie, _ = lancer("admin", "init-db")
    assert code == 0
    assert "Créé : vues catalogue" in sortie
    assert set(json.loads(vues.calls[0].request.body)["views"]) == {
        "visibles",
        "genres",
        "mots",
    }
    assert "Créé : base biblio" in sortie
    assert index.call_count == len(INDEX)
    droits = json.loads(securite.calls[0].request.body)
    assert droits["members"] == {"names": [], "roles": ["_admin"]}


def test_relance_sans_rien_recreer(lancer, serveur):
    serveur.post(f"{URL}/biblio/_find", json={"docs": []})
    serveur.get(f"{URL}/_all_dbs", json=["biblio"])
    serveur.put(f"{URL}/biblio/_security", json={"ok": True})
    serveur.post(f"{URL}/biblio/_index", json={"result": "exists"})
    serveur.get(VUES, json={"_rev": "1-a", **DEFINITION_VUES})
    assert lancer("admin", "init-db") == (0, "La base biblio est prête.\n", "")
    _, sortie, _ = lancer("admin", "init-db", "--format", "plain")
    assert sortie.splitlines()[0] == "base\tbiblio\tdéjà présent"
    assert len(sortie.splitlines()) == 3 + len(INDEX)


def test_init_avec_un_compte_refuse(lancer, serveur):
    serveur.get(f"{URL}/_all_dbs", json={"error": "unauthorized"}, status=401)
    code, sortie, erreur = lancer("admin", "init-db")
    assert (code, sortie) == (1, "")
    assert "couchdb.mot_de_passe" in erreur
    assert "secret" not in erreur


def test_check_tout_va_bien(lancer, serveur):
    serveur.post(f"{URL}/biblio/_find", json={"docs": []})
    serveur.get(URL, json={"version": "3.2.2"})
    serveur.get(f"{URL}/_session", json=ADMIN)
    serveur.get(f"{URL}/biblio", json={"doc_count": 7})
    index = [{"name": nom} for nom in ("_all_docs", *INDEX)]
    serveur.get(f"{URL}/biblio/_index", json={"indexes": index})
    serveur.get(VUES, json={"_rev": "1-a", **DEFINITION_VUES})
    code, sortie, _ = lancer("admin", "check-db", "--format", "json")
    assert code == 0
    resultat = controles(sortie)
    assert [etat for etat, _ in resultat.values()] == ["ok"] * 4
    assert "3.2.2" in resultat["serveur"][1]
    assert "est présente" in resultat["base"][1]


def test_check_serveur_eteint(lancer, serveur):
    serveur.get(URL, body=requests.ConnectionError())
    code, sortie, _ = lancer("admin", "check-db", "--format", "json")
    assert code == 1
    etats = [etat for etat, _ in controles(sortie).values()]
    assert etats == ["échec"] + ["non vérifié"] * 3


@pytest.mark.parametrize(
    "reponse",
    [
        {"json": {"error": "unauthorized"}, "status": 401},
        {"json": {"userCtx": {"name": "service", "roles": []}}},
    ],
)
def test_check_compte_de_service(lancer, serveur, reponse):
    serveur.get(URL, json={"version": "3.2.2"})
    serveur.get(f"{URL}/_session", **reponse)
    code, sortie, _ = lancer("admin", "check-db", "--format", "json")
    assert code == 1
    assert controles(sortie)["compte"][0] == "échec"


def test_check_base_absente(lancer, serveur):
    serveur.get(URL, json={"version": "3.2.2"})
    serveur.get(f"{URL}/_session", json=ADMIN)
    serveur.get(f"{URL}/biblio", json={"error": "not_found"}, status=404)
    code, sortie, _ = lancer("admin", "check-db")
    assert code == 1
    assert "biblio admin init-db" in sortie


def test_check_index_absent(lancer, serveur):
    serveur.post(f"{URL}/biblio/_find", json={"docs": []})
    serveur.get(URL, json={"version": "3.2.2"})
    serveur.get(f"{URL}/_session", json=ADMIN)
    serveur.get(f"{URL}/biblio", json={"doc_count": 0})
    serveur.get(f"{URL}/biblio/_index", json={"indexes": [{"name": "type-titre"}]})
    serveur.get(VUES, json={"_rev": "1-a", "views": {}})
    code, sortie, _ = lancer("admin", "check-db", "--format", "json")
    assert code == 1
    detail = controles(sortie)["index"][1]
    assert "type-annee, type-auteur, type-code, type-document" in detail
    assert "vues catalogue" in detail


def test_textes_de_recherche_recalcules(lancer, serveur):
    """Un document d'avant la 0.5.0 est mis à jour, et rien d'autre n'y change."""
    ancien = {
        "_id": "document:a",
        "_rev": "1-a",
        "type": "document",
        "titre": "L'Été",
        "createurs": [{"nom": "Zoé", "role": "auteur"}],
        "editeur": "",
        "details": {},
        "recherche": "l'ete zoe",
    }
    lots = [[ancien], []]
    serveur.get(f"{URL}/_all_dbs", json=["biblio"])
    serveur.put(f"{URL}/biblio/_security", json={"ok": True})
    serveur.post(f"{URL}/biblio/_index", json={"result": "exists"})
    serveur.get(VUES, json={"_rev": "1-a", **DEFINITION_VUES})
    for lot in lots:
        serveur.post(f"{URL}/biblio/_find", json={"docs": lot})
    ecriture = serveur.post(
        f"{URL}/biblio/_bulk_docs", json=[{"id": "document:a", "rev": "2-a"}]
    )
    code, sortie, _ = lancer("admin", "init-db")
    assert code == 0
    assert "Créé : textes recherche" in sortie
    (ecrit,) = json.loads(ecriture.calls[0].request.body)["docs"]
    assert ecrit.pop("recherche")["titre"] == "l ete"
    assert ecrit == {cle: v for cle, v in ancien.items() if cle != "recherche"}
