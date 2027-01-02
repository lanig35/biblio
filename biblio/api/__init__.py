"""API REST, décrite par OpenAPI. Documentation : /api/docs."""

from flask import Flask
from flask_smorest import Api

from .. import fiches
from ..version import __version__
from . import documents, genres, profil, sante, session

PREFIXE = "/api/v1"

CONFIGURATION = {
    "API_TITLE": "Biblio",
    "API_VERSION": __version__,
    "OPENAPI_VERSION": "3.1.0",
    "OPENAPI_URL_PREFIX": "/api",
    "OPENAPI_JSON_PATH": "openapi.json",
    "OPENAPI_SWAGGER_UI_PATH": "docs",
    "OPENAPI_SWAGGER_UI_URL": "/static/vendor/swagger-ui/",
    # Toutes les opérations demandent une session, sauf mention contraire.
    "API_SPEC_OPTIONS": {"security": [{"session": []}]},
}


def init_app(app: Flask) -> None:
    """Enregistre l'API et sa documentation."""
    app.config.from_mapping(CONFIGURATION)
    api = Api(app)
    api.spec.components.security_scheme(
        "session",
        {"type": "apiKey", "in": "cookie", "name": app.config["SESSION_COOKIE_NAME"]},
    )
    for cle, schema in fiches.DETAILS.items():
        api.spec.components.schema(f"Details{cle.capitalize()}", schema=schema)
    api.register_blueprint(sante.bp, url_prefix=f"{PREFIXE}/sante")
    api.register_blueprint(session.bp, url_prefix=f"{PREFIXE}/session")
    api.register_blueprint(documents.bp, url_prefix=f"{PREFIXE}/documents")
    api.register_blueprint(genres.bp, url_prefix=f"{PREFIXE}/genres")
    api.register_blueprint(profil.bp, url_prefix=f"{PREFIXE}/profil")
    api.register_blueprint(profil.bp_utilisateurs, url_prefix=f"{PREFIXE}/utilisateurs")
