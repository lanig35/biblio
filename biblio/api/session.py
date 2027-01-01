"""Connexion et déconnexion."""

from flask import g
from flask.views import MethodView
from marshmallow import Schema, fields

from .. import acces
from .outils import Blueprint

bp = Blueprint("session", __name__, description="Connexion et déconnexion")


class IdentifiantsSchema(Schema):
    """Identifiants d'un compte CouchDB."""

    identifiant = fields.String(required=True, metadata={"example": "alice"})
    mot_de_passe = fields.String(
        required=True, load_only=True, metadata={"format": "password"}
    )


class UtilisateurSchema(Schema):
    """Personne connectée."""

    identifiant = fields.String(attribute="nom", metadata={"example": "alice"})
    administrateur = fields.Boolean()


@bp.route("")
class Session(MethodView):
    """Session de l'utilisateur, portée par un cookie."""

    @bp.doc(security=[])
    @bp.arguments(IdentifiantsSchema)
    @bp.response(201, UtilisateurSchema)
    @bp.alt_response(401, description="Identifiant ou mot de passe incorrect")
    @bp.alt_response(403, description="Compte sans accès à Biblio")
    def post(self, identifiants):
        """Ouvre une session"""
        return acces.connecter(
            identifiants["identifiant"], identifiants["mot_de_passe"]
        )

    @bp.response(200, UtilisateurSchema)
    @bp.alt_response(401, description="Session absente ou expirée")
    def get(self):
        """Renvoie la personne connectée"""
        return g.utilisateur

    @bp.doc(security=[])
    @bp.response(204)
    def delete(self):
        """Ferme la session"""
        acces.deconnecter()
