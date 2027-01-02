"""Genres du catalogue."""

from flask.views import MethodView
from marshmallow import Schema, fields

from .. import documents
from .outils import Blueprint

bp = Blueprint("genres", __name__, description="Genres du catalogue")


class GenreSchema(Schema):
    """Genre et nombre de documents visibles qui le portent."""

    nom = fields.String()
    nombre = fields.Integer()


@bp.route("")
class Genres(MethodView):
    """Genres des documents visibles."""

    @bp.response(200, GenreSchema(many=True))
    def get(self):
        """Liste les genres, du plus utilisé au moins utilisé"""
        return [{"nom": nom, "nombre": nombre} for nom, nombre in documents.genres()]
