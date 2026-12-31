"""API REST, décrite par OpenAPI. Documentation : /api/docs."""

from flask import Flask
from flask_smorest import Api

from ..version import __version__
from . import sante

PREFIXE = "/api/v1"

CONFIGURATION = {
    "API_TITLE": "Biblio",
    "API_VERSION": __version__,
    "OPENAPI_VERSION": "3.1.0",
    "OPENAPI_URL_PREFIX": "/api",
    "OPENAPI_JSON_PATH": "openapi.json",
    "OPENAPI_SWAGGER_UI_PATH": "docs",
    "OPENAPI_SWAGGER_UI_URL": "/static/vendor/swagger-ui/",
}


def init_app(app: Flask) -> None:
    """Enregistre l'API et sa documentation."""
    app.config.from_mapping(CONFIGURATION)
    api = Api(app)
    api.register_blueprint(sante.bp, url_prefix=f"{PREFIXE}/sante")
