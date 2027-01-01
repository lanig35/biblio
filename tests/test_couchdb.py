"""Client CouchDB."""

import json

import pytest
import requests

from biblio.couchdb import Conflit, ErreurCouchDB, Injoignable, Introuvable

from .conftest import URL


def test_lire_encode_l_identifiant_et_s_authentifie(couchdb, serveur):
    document = {"_id": "org.couchdb.user:a/b", "_rev": "1-a"}
    appel = serveur.get(f"{URL}/_users/org.couchdb.user%3Aa%2Fb", json=document)
    assert couchdb.lire("_users", "org.couchdb.user:a/b") == document
    assert appel.calls[0].request.headers["Authorization"].startswith("Basic ")


def test_delai_sur_chaque_appel(couchdb, serveur):
    appel = serveur.get(f"{URL}/biblio", json={})
    couchdb.infos_base("biblio")
    assert appel.calls[0].request.req_kwargs["timeout"] == 10


def test_ecrire_renvoie_la_nouvelle_revision(couchdb, serveur):
    appel = serveur.put(f"{URL}/biblio/d1", json={"ok": True, "rev": "2-b"}, status=201)
    document = {"_id": "d1", "_rev": "1-a", "titre": "T"}
    assert couchdb.ecrire("biblio", document) == {**document, "_rev": "2-b"}
    assert json.loads(appel.calls[0].request.body)["_rev"] == "1-a"
    assert document["_rev"] == "1-a"


def test_supprimer_transmet_la_revision(couchdb, serveur):
    appel = serveur.delete(f"{URL}/biblio/d1", json={"ok": True})
    couchdb.supprimer("biblio", "d1", "3-c")
    assert appel.calls[0].request.url.endswith("?rev=3-c")


@pytest.mark.parametrize(
    ("statut", "classe"),
    [(404, Introuvable), (409, Conflit), (401, ErreurCouchDB), (500, ErreurCouchDB)],
)
def test_statuts_d_erreur(couchdb, serveur, statut, classe):
    serveur.get(f"{URL}/biblio/d1", json={"error": "x"}, status=statut)
    with pytest.raises(ErreurCouchDB) as erreur:
        couchdb.lire("biblio", "d1")
    assert type(erreur.value) is classe


@pytest.mark.parametrize("panne", [requests.ConnectionError(), requests.Timeout()])
def test_serveur_injoignable(couchdb, serveur, panne):
    serveur.get(f"{URL}/biblio/d1", body=panne)
    with pytest.raises(Injoignable):
        couchdb.lire("biblio", "d1")


def test_reponse_illisible(couchdb, serveur):
    serveur.get(f"{URL}/biblio/d1", body="<html>")
    with pytest.raises(ErreurCouchDB):
        couchdb.lire("biblio", "d1")


def test_chercher(couchdb, serveur):
    appel = serveur.post(
        f"{URL}/biblio/_find", json={"docs": [{"_id": "d1"}], "bookmark": "suite"}
    )
    tri = [{"type": "asc"}, {"titre": "asc"}]
    page = couchdb.chercher(
        "biblio", {"type": "document"}, tri=tri, limite=5, signet="debut"
    )
    assert page == ([{"_id": "d1"}], "suite")
    assert json.loads(appel.calls[0].request.body) == {
        "selector": {"type": "document"},
        "limit": 5,
        "sort": tri,
        "bookmark": "debut",
    }


def test_cookie_du_serveur_ignore(couchdb, serveur):
    entetes = {"Set-Cookie": "AuthSession=abc; Path=/"}
    appel = serveur.get(f"{URL}/biblio", json={}, headers=entetes)
    couchdb.infos_base("biblio")
    couchdb.infos_base("biblio")
    assert "Cookie" not in appel.calls[1].request.headers


def test_requete_sans_index_signalee(couchdb, serveur, caplog):
    reponse = {"docs": [], "bookmark": "nil", "warning": "No matching index found"}
    serveur.post(f"{URL}/biblio/_find", json=reponse)
    couchdb.chercher("biblio", {"titre": "T"})
    assert caplog.records[0].champs["detail"] == "No matching index found"
