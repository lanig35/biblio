"""Éléments communs aux tests unitaires. Aucun appel réseau réel."""

import pytest
import responses

from biblio import create_app

URL = "http://couchdb.test:5984"


@pytest.fixture
def biblio():
    """Application configurée pour un CouchDB simulé."""
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test",
            "COUCHDB_URL": URL,
            "COUCHDB_USER": "service",
            "COUCHDB_PASSWORD": "secret",
            "COUCHDB_DB": "biblio",
        }
    )


@pytest.fixture
def couchdb(biblio):
    """Client CouchDB de l'application, dans son contexte."""
    with biblio.app_context():
        yield biblio.extensions["couchdb"]


@pytest.fixture
def serveur():
    """Réponses HTTP simulées ; toute autre requête échoue."""
    with responses.RequestsMock() as simulation:
        yield simulation


@pytest.fixture
def navigateur(biblio):
    """Navigateur sans session."""
    return biblio.test_client()


@pytest.fixture
def connecte(navigateur, serveur):
    """Navigateur avec une session ouverte au nom d'alice."""
    serveur.get(f"{URL}/_session", json=session_couchdb("alice", "biblio"))
    with navigateur.session_transaction() as session:
        session["couchdb"] = "cookie"
        session["jeton"] = "jeton"
    return navigateur


def session_couchdb(nom, *roles):
    """Réponse de GET /_session."""
    return {"ok": True, "userCtx": {"name": nom, "roles": list(roles)}}
