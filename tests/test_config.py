"""Configuration et création de l'application."""

import pytest

from biblio import create_app
from biblio.config import OBLIGATOIRES, ConfigurationInvalide


def test_configuration_incomplete(monkeypatch):
    for nom in OBLIGATOIRES:
        monkeypatch.setenv(nom, "x")
    monkeypatch.delenv("COUCHDB_PASSWORD")
    with pytest.raises(ConfigurationInvalide, match="COUCHDB_PASSWORD"):
        create_app()


def test_lecture_de_l_environnement(monkeypatch):
    for nom in OBLIGATOIRES:
        monkeypatch.setenv(nom, "x")
    monkeypatch.delenv("COUCHDB_DB", raising=False)
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "1")
    config = create_app().config
    assert config["COUCHDB_DB"] == "biblio"
    assert config["SESSION_COOKIE_SECURE"] is True
