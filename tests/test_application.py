"""API, documentation, pages et erreurs."""

import re

import pytest
import requests

from .conftest import URL


@pytest.fixture
def navigateur(biblio):
    return biblio.test_client()


def test_sante(navigateur, serveur):
    serveur.get(f"{URL}/biblio", json={"db_name": "biblio"})
    reponse = navigateur.get("/api/v1/sante")
    assert reponse.status_code == 200
    assert reponse.json == {"statut": "ok"}


def test_accueil(navigateur, serveur):
    serveur.get(f"{URL}/biblio", json={"db_name": "biblio"})
    reponse = navigateur.get("/")
    assert reponse.status_code == 200
    assert reponse.text.count("btn-primary") == 1


def test_couchdb_eteint(navigateur, serveur):
    serveur.get(f"{URL}/biblio", body=requests.ConnectionError("détail interne"))
    api = navigateur.get("/api/v1/sante")
    page = navigateur.get("/")
    assert api.status_code == page.status_code == 503
    assert api.json["code"] == 503
    assert "ne répond pas" in api.json["message"]
    assert page.mimetype == "text/html"
    assert "ne répond pas" in page.text
    assert "détail interne" not in api.text + page.text


def test_base_non_initialisee(navigateur, serveur):
    serveur.get(f"{URL}/biblio", json={"error": "not_found"}, status=404)
    reponse = navigateur.get("/api/v1/sante")
    assert reponse.status_code == 503
    assert "flask init-db" in reponse.json["message"]


def test_adresse_inconnue(navigateur):
    api = navigateur.get("/api/v1/inconnue")
    page = navigateur.get("/inconnue")
    assert api.status_code == page.status_code == 404
    assert api.json["status"] == "Not Found"
    assert "Page introuvable" in page.text


def test_exception_imprevue(biblio):
    biblio.config["PROPAGATE_EXCEPTIONS"] = False
    biblio.add_url_rule("/api/v1/panne", view_func=lambda: 1 / 0)
    reponse = biblio.test_client().get("/api/v1/panne")
    assert reponse.status_code == 500
    assert reponse.json["code"] == 500


def test_openapi(navigateur):
    description = navigateur.get("/api/openapi.json").json
    assert description["openapi"] == "3.1.0"
    assert set(description["paths"]["/api/v1/sante"]["get"]["responses"]) >= {
        "200",
        "503",
    }


def test_swagger_servi_localement(navigateur):
    page = navigateur.get("/api/docs")
    assert page.status_code == 200
    fichiers = re.findall(r'(?:href|src)="([^"]+)"', page.text)
    assert len(fichiers) == 3
    for fichier in fichiers:
        assert fichier.startswith("/static/")
        assert navigateur.get(fichier).status_code == 200, fichier
