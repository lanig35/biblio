"""Connexion, déconnexion et protection des routes."""

import json

import pytest
import requests
from responses import matchers

from biblio.acces import PUBLIQUES, adresse_interne

from .conftest import URL, session_couchdb

COOKIE = {"Set-Cookie": "AuthSession=abc; Path=/; HttpOnly"}


@pytest.fixture
def formulaire(navigateur):
    """Champs valables pour le formulaire de connexion."""
    with navigateur.session_transaction() as session:
        session["jeton"] = "jeton"
    return {"jeton": "jeton", "identifiant": "alice", "mot_de_passe": "secret-alice"}


def accepter(serveur, *roles, nom="alice"):
    """CouchDB accepte le mot de passe ; le compte a ces rôles."""
    serveur.get(
        f"{URL}/_session",
        json=session_couchdb(nom, *roles),
        match=[matchers.header_matcher({"Cookie": "AuthSession=abc"})],
    )
    return serveur.post(f"{URL}/_session", json={"ok": True}, headers=COOKIE)


def test_toutes_les_routes_sont_protegees(biblio, navigateur):
    """Une route ajoutée sans réfléchir à l'accès doit être fermée."""
    for route in biblio.url_map.iter_rules():
        for methode in route.methods - {"OPTIONS"}:
            if methode in PUBLIQUES.get(route.endpoint, ()):
                continue
            adresse = route.rule.replace("<", "").replace(">", "")
            reponse = navigateur.open(adresse, method=methode)
            assert reponse.status_code in (302, 400, 401), f"{methode} {route.rule}"


def test_redirection_vers_la_connexion(navigateur):
    reponse = navigateur.get("/?page=2")
    assert reponse.status_code == 302
    assert reponse.location == "/connexion?suite=/?page%3D2"


def test_swagger_renvoie_vers_la_connexion(navigateur):
    assert navigateur.get("/api/docs").status_code == 302


def test_connexion_web(navigateur, serveur, formulaire):
    appel = accepter(serveur, "todo", "biblio")
    reponse = navigateur.post("/connexion", data={**formulaire, "suite": "/?page=2"})
    assert reponse.status_code == 303
    assert reponse.location == "/?page=2"
    requete = appel.calls[0].request
    assert json.loads(requete.body) == {"name": "alice", "password": "secret-alice"}
    # Le compte de service ne doit pas servir à vérifier le mot de passe.
    assert "Authorization" not in requete.headers
    with navigateur.session_transaction() as session:
        assert dict(session) == {"couchdb": "abc", "nom": "alice"}


@pytest.mark.parametrize("statut", [401, 403])
def test_mot_de_passe_refuse(navigateur, serveur, formulaire, statut, caplog):
    serveur.post(f"{URL}/_session", json={"error": "unauthorized"}, status=statut)
    reponse = navigateur.post("/connexion", data=formulaire)
    assert reponse.status_code == 401
    assert "incorrect" in reponse.text
    assert 'value="alice"' in reponse.text
    assert "secret-alice" not in reponse.text + caplog.text


def test_champ_vide_sans_appel_a_couchdb(navigateur, serveur, formulaire):
    reponse = navigateur.post("/connexion", data={**formulaire, "mot_de_passe": ""})
    assert reponse.status_code == 401


@pytest.mark.parametrize("roles", [[], ["todo"], ["_admin"]])
def test_compte_sans_acces(navigateur, serveur, formulaire, roles):
    accepter(serveur, *roles)
    reponse = navigateur.post("/connexion", data=formulaire)
    assert reponse.status_code == 403
    assert "pas accès à Biblio" in reponse.text
    with navigateur.session_transaction() as session:
        assert "couchdb" not in session


def test_couchdb_eteint_a_la_connexion(navigateur, serveur, formulaire):
    serveur.post(f"{URL}/_session", body=requests.ConnectionError())
    reponse = navigateur.post("/connexion", data=formulaire)
    assert reponse.status_code == 503
    assert "Le catalogue ne répond pas" in reponse.text


def test_session_expiree(navigateur, serveur):
    serveur.get(f"{URL}/_session", json=session_couchdb(None))
    with navigateur.session_transaction() as session:
        session["couchdb"] = "vieux"
    reponse = navigateur.get("/", follow_redirects=True)
    assert "Votre connexion a expiré" in reponse.text
    with navigateur.session_transaction() as session:
        assert "couchdb" not in session


def test_acces_retire_en_cours_de_session(navigateur, serveur):
    serveur.get(f"{URL}/_session", json=session_couchdb("alice", "todo"))
    with navigateur.session_transaction() as session:
        session["couchdb"] = "cookie"
    assert navigateur.get("/api/v1/session").status_code == 401


def test_cookie_renouvele_par_couchdb(navigateur, serveur):
    serveur.get(
        f"{URL}/_session",
        json=session_couchdb("alice", "biblio"),
        headers={"Set-Cookie": "AuthSession=nouveau; Path=/"},
    )
    with navigateur.session_transaction() as session:
        session["couchdb"] = "ancien"
    assert navigateur.get("/api/v1/session").status_code == 200
    with navigateur.session_transaction() as session:
        assert session["couchdb"] == "nouveau"


def test_deconnexion_meme_si_couchdb_est_eteint(navigateur):
    with navigateur.session_transaction() as session:
        session.update(couchdb="cookie", jeton="jeton")
    reponse = navigateur.post(
        "/deconnexion", data={"jeton": "jeton"}, follow_redirects=True
    )
    assert "Vous êtes déconnecté" in reponse.text
    with navigateur.session_transaction() as session:
        assert "couchdb" not in session


@pytest.mark.parametrize("jeton", [None, "", "-", "é", "autre"])
@pytest.mark.parametrize("attendu", [None, "jeton"])
def test_jeton_csrf_obligatoire(navigateur, jeton, attendu):
    if attendu:
        with navigateur.session_transaction() as session:
            session["jeton"] = attendu
    donnees = {"identifiant": "alice", "mot_de_passe": "x", "jeton": jeton}
    donnees = {cle: valeur for cle, valeur in donnees.items() if valeur is not None}
    assert navigateur.post("/connexion", data=donnees).status_code == 400


@pytest.mark.parametrize(
    "origine", ["http://ailleurs.test", "http://localhost:8765", "null"]
)
def test_autre_origine_refusee(navigateur, origine):
    reponse = navigateur.delete("/api/v1/session", headers={"Origin": origine})
    assert reponse.status_code == 400


def test_meme_origine_acceptee(navigateur):
    reponse = navigateur.delete(
        "/api/v1/session", headers={"Origin": "http://localhost"}
    )
    assert reponse.status_code == 204


def test_pages_non_gardees_en_cache(navigateur):
    assert navigateur.get("/connexion").headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize(
    ("adresse", "attendue"),
    [
        ("/documents?page=2", "/documents?page=2"),
        (None, "/"),
        ("", "/"),
        ("https://ailleurs.test", "/"),
        ("//ailleurs.test", "/"),
        ("/\\ailleurs.test", "/"),
        ("/\t/ailleurs.test", "/"),
        ("javascript:alert(1)", "/"),
    ],
)
def test_retour_limite_a_biblio(biblio, adresse, attendue):
    with biblio.test_request_context():
        assert adresse_interne(adresse) == attendue


def test_api_cycle_complet(navigateur, serveur):
    accepter(serveur, "biblio", "biblio_admin")
    corps = {"identifiant": "alice", "mot_de_passe": "secret-alice"}
    creation = navigateur.post("/api/v1/session", json=corps)
    assert creation.status_code == 201
    assert creation.json == {"identifiant": "alice", "administrateur": True}
    assert navigateur.get("/api/v1/session").json == creation.json
    assert navigateur.delete("/api/v1/session").status_code == 204
    assert navigateur.get("/api/v1/session").status_code == 401


def test_api_mot_de_passe_refuse(navigateur, serveur):
    serveur.post(f"{URL}/_session", json={"error": "unauthorized"}, status=401)
    corps = {"identifiant": "alice", "mot_de_passe": "x"}
    reponse = navigateur.post("/api/v1/session", json=corps)
    assert reponse.status_code == 401
    assert "incorrect" in reponse.json["message"]


def test_api_saisie_invalide(navigateur):
    reponse = navigateur.post("/api/v1/session", json={"identifiant": "alice"})
    assert reponse.status_code == 400
    assert reponse.json["errors"] == {
        "json": {"mot_de_passe": ["Ce champ est obligatoire."]}
    }
