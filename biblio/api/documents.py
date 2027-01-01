"""Documents du catalogue."""

from typing import Any

from flask import url_for
from flask.views import MethodView
from marshmallow import Schema, fields, validate

from .. import documents, fiches, profils
from ..reglages import reglage
from ..saisie import SchemaStrict
from .outils import Blueprint

bp = Blueprint("documents", __name__, description="Documents du catalogue")


class ResumeSchema(Schema):
    """Document, dans une liste."""

    id = fields.Function(documents.identifiant, metadata={"type": "string"})
    rev = fields.String(attribute="_rev", data_key="_rev")
    support = fields.String()
    titre = fields.String()
    createurs = fields.List(fields.Nested(fiches.CreateurSchema))
    annee = fields.Integer(allow_none=True)
    editeur = fields.String()
    code = fields.String()
    genres = fields.List(fields.String())
    prive = fields.Boolean()
    details = fields.Dict()
    proprietaire = fields.String(metadata={"description": "Identifiant"})
    cree_le = fields.String(metadata={"example": "2027-01-01T15:00:00Z"})
    modifie_le = fields.String()
    modifiable = fields.Function(
        documents.peut_modifier,
        metadata={"type": "boolean", "description": "Par la personne connectée"},
    )


class DoublonSchema(Schema):
    """Autre document avec le même code."""

    id = fields.Function(documents.identifiant, metadata={"type": "string"})
    titre = fields.String()


class DocumentLuSchema(ResumeSchema):
    """Document complet."""

    proprietaire_nom = fields.Function(
        lambda document: profils.nom_affiche(document["proprietaire"]),
        metadata={"type": "string", "description": "Nom affiché"},
    )
    doublons = fields.Function(
        lambda document: DoublonSchema(many=True).dump(documents.doublons(document)),
        metadata={
            "type": "array",
            "items": {"type": "object"},
            "description": "Documents visibles qui ont le même code : `id` et `titre`",
        },
    )


class PageSchema(Schema):
    """Partie du catalogue."""

    documents = fields.List(fields.Nested(ResumeSchema))
    total = fields.Integer(metadata={"description": "Documents visibles"})
    page = fields.Integer()
    pages = fields.Integer()
    taille = fields.Integer()


class PaginationSchema(SchemaStrict):
    """Choix de la page."""

    page = fields.Integer(load_default=1, validate=validate.Range(1, 100_000))
    taille = fields.Integer(
        load_default=None,
        validate=validate.Range(1, 100),
        metadata={"description": "Par défaut, `catalogue.documents_par_page`"},
    )


class RevisionSchema(SchemaStrict):
    """Révision à supprimer."""

    rev = fields.String(required=True, data_key="_rev")


@bp.route("")
class Documents(MethodView):
    """Catalogue."""

    @bp.arguments(PaginationSchema, location="query")
    @bp.response(200, PageSchema)
    def get(self, choix: dict[str, Any]):
        """Liste les documents visibles, classés par titre"""
        taille = choix["taille"] or reglage("catalogue.documents_par_page")
        return documents.lister(choix["page"], taille)

    @bp.arguments(fiches.DocumentSchema)
    @bp.response(201, DocumentLuSchema)
    def post(self, champs: dict[str, Any]):
        """Ajoute un document"""
        document = documents.ajouter(champs)
        adresse = url_for("documents.Document", cle=documents.identifiant(document))
        return document, 201, {"Location": adresse}


@bp.route("/<cle>")
class Document(MethodView):
    """Document. Celui qui est privé et à quelqu'un d'autre répond 404."""

    @bp.response(200, DocumentLuSchema)
    @bp.alt_response(404, description="Document introuvable")
    def get(self, cle: str):
        """Lit un document"""
        return documents.lire(cle)

    @bp.arguments(fiches.DocumentModifieSchema)
    @bp.response(200, DocumentLuSchema)
    @bp.alt_response(403, description="Document ajouté par quelqu'un d'autre")
    @bp.alt_response(404, description="Document introuvable")
    @bp.alt_response(409, description="Document modifié entre-temps")
    def put(self, champs: dict[str, Any], cle: str):
        """Remplace un document

        Un champ absent reprend sa valeur par défaut. Le support ne change pas.
        """
        return documents.modifier(cle, champs, champs.pop("rev"))

    @bp.arguments(RevisionSchema, location="query")
    @bp.response(204)
    @bp.alt_response(403, description="Document ajouté par quelqu'un d'autre")
    @bp.alt_response(404, description="Document introuvable")
    @bp.alt_response(409, description="Document modifié entre-temps")
    def delete(self, parametres: dict[str, str], cle: str):
        """Supprime un document"""
        documents.supprimer(cle, parametres["rev"])
