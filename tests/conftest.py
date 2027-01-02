"""Éléments communs aux tests unitaires. Aucun appel réseau réel."""

import io
import os
import sys

import pytest
import responses

from biblio import create_app, journal
from biblio.cli import main
from biblio.config import Configuration

from .faux_couchdb import FauxCouchDB

URL = "http://couchdb.test:5984"


ENVIRONNEMENT = {
    "BIBLIO_SERVEUR_CLE_SECRETE": "test",
    "BIBLIO_COUCHDB_URL": "http://couchdb.test",
    "BIBLIO_COUCHDB_UTILISATEUR": "service",
    "BIBLIO_COUCHDB_MOT_DE_PASSE": "secret",
}


@pytest.fixture(autouse=True)
def fichier_config(monkeypatch, tmp_path):
    """Isole les tests de la configuration de la machine."""
    for nom in [nom for nom in os.environ if nom.startswith("BIBLIO_")]:
        monkeypatch.delenv(nom)
    # Les tests ne doivent rien écrire dans le journal de la machine.
    monkeypatch.setattr(journal, "SOCKET_JOURNALD", tmp_path / "absent")
    chemin = tmp_path / "config" / "config.ini"
    monkeypatch.setenv("BIBLIO_CONFIG", str(chemin))
    return chemin


@pytest.fixture
def biblio(fichier_config):
    """Application configurée pour un CouchDB simulé."""
    app = create_app(Configuration(ENVIRONNEMENT, fichier_config))
    app.testing = True
    return app


@pytest.fixture
def lancer(capsys, monkeypatch):
    """Exécute `biblio`. Renvoie le code, la sortie et les messages."""
    for nom, valeur in ENVIRONNEMENT.items():
        monkeypatch.setenv(nom, valeur)

    def executer(*arguments, saisie=""):
        monkeypatch.setattr(sys, "stdin", io.StringIO(saisie))
        try:
            code = main(arguments)
        except SystemExit as fin:
            code = fin.code
        sortie = capsys.readouterr()
        return code, sortie.out, sortie.err

    return executer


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


@pytest.fixture
def base(serveur):
    return FauxCouchDB(serveur, URL)


@pytest.fixture
def en_tant_que(base, navigateur):
    """Change la personne connectée."""

    def changer(nom, *roles):
        base.personne = (nom, ["biblio", *roles])
        with navigateur.session_transaction() as session:
            session.update(couchdb="cookie", jeton="jeton", nom=nom)
        return navigateur

    return changer


@pytest.fixture
def alice(en_tant_que):
    return en_tant_que("alice")


def session_couchdb(nom, *roles):
    """Réponse de GET /_session."""
    return {"ok": True, "userCtx": {"name": nom, "roles": list(roles)}}
