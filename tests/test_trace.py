"""Trace des requêtes envoyées à CouchDB."""

import io
from types import SimpleNamespace

import pytest
import requests

from biblio import create_app
from biblio.config import Configuration
from biblio.couchdb import ClientCouchDB, Injoignable

from .conftest import ENVIRONNEMENT, URL


class Terminal(io.StringIO):
    def isatty(self):
        return True


@pytest.fixture
def ecran(monkeypatch):
    # pytest remplace sys.stderr entre la préparation et le test : viser le module.
    sortie = Terminal()
    monkeypatch.setattr("biblio.trace.sys", SimpleNamespace(stderr=sortie))
    return sortie


def client(mode):
    return ClientCouchDB(URL, "service", "mdp-du-service", trace_=mode)


def traces(caplog, nom="couchdb.requete"):
    return [r.champs for r in caplog.records if r.evenement == nom]


@pytest.fixture(autouse=True)
def niveau(biblio, caplog):
    caplog.set_level("INFO", logger="biblio")


def test_rien_par_defaut(serveur, caplog, ecran):
    serveur.get(f"{URL}/biblio", json={})
    ClientCouchDB(URL, "service", "x").infos_base("biblio")
    assert traces(caplog) == []
    assert ecran.getvalue() == ""


def test_resume_sans_le_contenu(serveur, caplog, ecran):
    serveur.post(f"{URL}/biblio/_find", json={"docs": []})
    client("resume").chercher("biblio", {"titre": "confidentiel"})
    (champs,) = traces(caplog)
    assert champs["requete"] == "POST /biblio/_find"
    assert (champs["statut"], champs["octets"]) == (200, 12)
    assert champs["duree_ms"] >= 0
    assert "confidentiel" not in ecran.getvalue() + str(champs)


def test_complet_dans_le_terminal_seulement(serveur, caplog, ecran):
    serveur.post(f"{URL}/biblio/_find", json={"docs": []})
    client("complet").chercher("biblio", {"titre": "été \x1b[2J"})
    assert '--> POST /biblio/_find\n{\n  "selector"' in ecran.getvalue()
    assert "été" in ecran.getvalue()
    assert "\x1b" not in ecran.getvalue()
    assert "été" not in str(traces(caplog))


def test_complet_sans_terminal(serveur, caplog, monkeypatch):
    """Sous systemd, la sortie d'erreur va à journald : rien n'y est écrit."""
    sortie = io.StringIO()
    monkeypatch.setattr("biblio.trace.sys", SimpleNamespace(stderr=sortie))
    serveur.post(f"{URL}/biblio/_find", json={"docs": []})
    client("complet").chercher("biblio", {"titre": "confidentiel"})
    assert "confidentiel" not in sortie.getvalue()
    assert len(traces(caplog)) == 1


def test_aucun_secret(serveur, caplog, ecran):
    serveur.post(f"{URL}/_session", json={}, headers={"Set-Cookie": "AuthSession=abc"})
    serveur.get(f"{URL}/_session", json={"userCtx": {"name": "alice", "roles": []}})
    serveur.put(f"{URL}/_users/org.couchdb.user%3Aalice", json={"rev": "1-a"})
    couchdb = client("complet")
    couchdb.ouvrir_session("alice", "mdp-de-alice")
    couchdb.lire_session("cookie-de-alice")
    couchdb.ecrire("_users", {"_id": "org.couchdb.user:alice", "password": "nouveau1"})
    tout = ecran.getvalue() + str(traces(caplog)) + caplog.text
    assert tout.count("(contenu masqué)") == 2
    for secret in ("mdp-de-alice", "cookie-de-alice", "nouveau1", "mdp-du-service"):
        assert secret not in tout
    assert "Basic" not in tout


def test_contenu_long_et_piece_jointe(serveur, ecran):
    serveur.post(f"{URL}/biblio/_bulk_docs", json=[])
    serveur.put(f"{URL}/biblio/d1/image", json={"ok": True})
    couchdb = client("complet")
    couchdb.ecrire_lot("biblio", [{"titre": "x" * 9_000}])
    couchdb.joindre("biblio", "d1", "image", b"1234", "image/png", "1-a")
    assert "caractères de plus" in ecran.getvalue()
    assert len(ecran.getvalue()) < 5_000
    assert "--> PUT /biblio/d1/image?rev=1-a\n(4 octets)" in ecran.getvalue()


def test_echecs_traces(serveur, caplog):
    serveur.get(f"{URL}/biblio", json={"error": "x"}, status=500)
    serveur.get(f"{URL}/_all_dbs", body=requests.ConnectionError())
    couchdb = client("resume")
    with pytest.raises(Exception, match="500"):
        couchdb.infos_base("biblio")
    with pytest.raises(Injoignable):
        couchdb.bases()
    assert [c["statut"] for c in traces(caplog)] == [500, "sans réponse"]


def test_total_par_page(serveur, caplog, fichier_config):
    reglages = {**ENVIRONNEMENT, "BIBLIO_COUCHDB_TRACE": "resume"}
    app = create_app(Configuration(reglages, fichier_config))
    serveur.get(f"{URL}/biblio", json={})
    assert app.test_client().get("/api/v1/sante?x=secret").status_code == 200
    (total,) = traces(caplog, "couchdb.total")
    assert total["page"] == "GET /api/v1/sante"
    assert total["nombre"] == len(traces(caplog)) == 1
    assert "secret" not in str(total)
