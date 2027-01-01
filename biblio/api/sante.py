"""État de l'application."""

from flask import current_app
from flask.views import MethodView
from marshmallow import Schema, fields

from .. import schema
from ..couchdb import client
from .outils import Blueprint

bp = Blueprint("sante", __name__, description="État de l'application")


class SanteSchema(Schema):
    """État de l'application."""

    statut = fields.String(required=True, metadata={"example": "ok"})


@bp.route("")
class Sante(MethodView):
    """Contrôle de l'accès à la base."""

    @bp.doc(security=[])
    @bp.response(200, SanteSchema)
    @bp.alt_response(503, description="Base injoignable ou non initialisée")
    def get(self):
        """Vérifie que l'application accède à sa base"""
        schema.verifier(client(), current_app.config["COUCHDB_DB"])
        return {"statut": "ok"}
