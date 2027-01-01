"""API, documentation, pages et erreurs."""

import re

import requests

from .conftest import URL


def test_sante(navigateur, serveur):
    serveur.get(f"{URL}/biblio", json={"db_name": "biblio"})
    reponse = navigateur.get("/api/v1/sante")
    assert reponse.status_code == 200
    assert reponse.json == {"statut": "ok"}


def test_accueil(connecte, serveur):
    serveur.get(f"{URL}/biblio", json={"db_name": "biblio"})
    reponse = connecte.get("/")
    assert reponse.status_code == 200
    assert reponse.text.count("btn-primary") == 1
    assert "Se déconnecter" in reponse.text


def test_couchdb_eteint(connecte, serveur):
    serveur.get(f"{URL}/biblio", body=requests.ConnectionError("détail interne"))
    api = connecte.get("/api/v1/sante")
    page = connecte.get("/")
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
    assert "biblio admin init-db" in reponse.json["message"]


def test_adresse_inconnue(navigateur):
    api = navigateur.get("/api/v1/inconnue")
    page = navigateur.get("/inconnue")
    assert api.status_code == page.status_code == 404
    assert api.json["status"] == "Not Found"
    assert "Page introuvable" in page.text


def test_exception_imprevue(biblio, connecte):
    biblio.config["PROPAGATE_EXCEPTIONS"] = False
    biblio.add_url_rule("/api/v1/panne", view_func=lambda: 1 / 0)
    reponse = connecte.get("/api/v1/panne")
    assert reponse.status_code == 500
    assert reponse.json["code"] == 500


def test_openapi(connecte):
    description = connecte.get("/api/openapi.json").json
    assert description["openapi"] == "3.1.0"
    assert set(description["paths"]["/api/v1/sante"]["get"]["responses"]) >= {
        "200",
        "503",
    }
    assert description["security"] == [{"session": []}]
    assert description["paths"]["/api/v1/session"]["post"]["security"] == []


def test_swagger_servi_localement(connecte):
    page = connecte.get("/api/docs")
    assert page.status_code == 200
    fichiers = re.findall(r'(?:href|src)="([^"]+)"', page.text)
    assert len(fichiers) == 3
    for fichier in fichiers:
        assert fichier.startswith("/static/")
        assert connecte.get(fichier).status_code == 200, fichier
