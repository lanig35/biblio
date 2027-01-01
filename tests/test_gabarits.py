"""Rendu du gabarit commun et des macros, sans dépendre de create_app()."""

import re
from pathlib import Path
from xml.etree import ElementTree

import pytest
from flask import Flask, flash, render_template_string

PAQUET = Path(__file__).resolve().parent.parent / "biblio"
PAGE = (
    '{% extends "base.html" %}{% block titre %}Essai{% endblock %}'
    "{% block contenu %}<p>Bonjour</p>{% endblock %}"
)


@pytest.fixture
def app():
    """Application minimale qui sert les gabarits du paquet."""
    application = Flask(
        __name__,
        template_folder=PAQUET / "templates",
        static_folder=PAQUET / "static",
    )
    application.config.update(TESTING=True, SECRET_KEY="test")
    return application


def rendre(app, source, **contexte):
    with app.test_request_context("/"):
        return render_template_string(source, **contexte)


def test_page_sans_javascript_ni_ressource_externe(app):
    html = rendre(app, PAGE)
    assert "<title>Essai | Biblio</title>" in html
    assert "<p>Bonjour</p>" in html
    assert "<script" not in html
    assert not re.search(r'(?:href|src)="(?:https?:)?//', html)


def test_fichiers_statiques_servis(app):
    client = app.test_client()
    liens = re.findall(r'(?:href|src)="(/static/[^"]+)"', rendre(app, PAGE))
    assert liens
    for lien in liens:
        assert client.get(lien).status_code == 200, lien


def test_ressources_du_theme_presentes():
    css = (PAQUET / "static" / "theme.css").read_text(encoding="utf-8")
    chemins = re.findall(r'url\("([^"]+)"\)', css)
    assert chemins
    for chemin in chemins:
        assert (PAQUET / "static" / chemin).is_file(), chemin


def test_lien_actif(app):
    navigation = [
        {"cle": "catalogue", "libelle": "Catalogue", "url": "/"},
        {"cle": "profil", "libelle": "Mon profil", "url": "/profil"},
    ]
    html = rendre(app, PAGE, navigation=navigation, page_active="profil")
    assert html.count('aria-current="page"') == 1
    assert re.search(r'href="/profil"[^>]*aria-current="page"', html)


def test_message_flash_echappe(app):
    with app.test_request_context("/"):
        flash("<b>Raté</b>", "danger")
        flash("Bienvenue")
        html = render_template_string(PAGE)
    assert "&lt;b&gt;Raté&lt;/b&gt;" in html
    assert "alert-danger" in html
    assert "alert-primary" in html


@pytest.mark.parametrize("avec_action", [True, False])
def test_etat_vide(app, avec_action):
    action = ', "/documents/nouveau", "Ajouter un document"' if avec_action else ""
    html = rendre(
        app,
        '{% from "macros/etats.html" import vide %}'
        '{{ vide("Catalogue vide", "Aucun document."' + action + ") }}",
    )
    assert "Catalogue vide" in html
    assert ("btn-primary" in html) is avec_action


@pytest.mark.parametrize(
    "nom", ["livre", "bd", "cd", "disque", "dvd-film", "dvd-serie"]
)
def test_dessin_du_support(app, nom):
    reponse = app.test_client().get(f"/static/illustrations/support-{nom}.svg")
    assert reponse.status_code == 200
    assert reponse.mimetype == "image/svg+xml"
    assert ElementTree.fromstring(reponse.data).tag.endswith("svg")


@pytest.mark.parametrize(
    ("note", "texte", "eteintes"),
    [
        (4, "4 sur 5", 1),
        (4.3, "4,3 sur 5", 1),
        (4.5, "4,5 sur 5", 0),
        (1, "1 sur 5", 4),
    ],
)
def test_note_sur_cinq(app, note, texte, eteintes):
    html = rendre(
        app,
        '{% from "macros/avis.html" import note_sur_cinq %}{{ note_sur_cinq(note) }}',
        note=note,
    )
    assert f"<span>{texte}</span>" in html
    assert html.count("<svg") == html.count('aria-hidden="true"') == 5
    assert html.count("opacity-25") == eteintes


def test_coup_de_coeur(app):
    html = rendre(
        app,
        '{% from "macros/avis.html" import coup_de_coeur %}{{ coup_de_coeur() }}',
    )
    assert "Coup de cœur" in html
    assert html.count("<svg") == 1
