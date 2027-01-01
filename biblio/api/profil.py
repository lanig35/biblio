"""Profil de la personne connectée, et avatars."""

from flask import g, make_response, request, url_for
from flask.views import MethodView
from marshmallow import Schema, fields

from .. import acces, avatars, profils
from .outils import Blueprint

bp = Blueprint("profil", __name__, description="Profil de la personne connectée")
bp_utilisateurs = Blueprint(
    "utilisateurs", __name__, description="Utilisateurs de Biblio"
)

IMAGE = {"schema": {"type": "string", "format": "binary"}}


def adresse_avatar(profil: profils.Profil) -> str:
    """Adresse de l'avatar. Elle change avec l'image, que le navigateur peut garder."""
    return url_for(
        "utilisateurs.Avatar",
        identifiant=profil.identifiant,
        v=profil.version_avatar,
    )


class ProfilLuSchema(Schema):
    """Profil complet."""

    identifiant = fields.String(metadata={"example": "alice"})
    nom = fields.String(metadata={"description": "Nom affiché, parfois vide"})
    mail = fields.String()
    photo = fields.Boolean(
        metadata={"description": "Faux si l'avatar montre les initiales"}
    )
    avatar = fields.Function(adresse_avatar, metadata={"type": "string"})
    rev = fields.String(data_key="_rev")


class MotDePasseSchema(Schema):
    """Changement de mot de passe."""

    actuel = fields.String(required=True, metadata={"format": "password"})
    nouveau = fields.String(required=True, metadata={"format": "password"})


@bp.route("")
class Profil(MethodView):
    """Nom affiché et mail."""

    @bp.response(200, ProfilLuSchema)
    def get(self):
        """Lit son profil"""
        return profils.lire(g.utilisateur.nom)

    @bp.arguments(profils.ProfilSchema)
    @bp.response(200, ProfilLuSchema)
    @bp.alt_response(409, description="Profil modifié entre-temps")
    def put(self, donnees):
        """Modifie son nom affiché et son mail"""
        return profils.modifier(g.utilisateur.nom, **donnees)


@bp.route("/mot-de-passe")
class MotDePasse(MethodView):
    """Mot de passe."""

    @bp.arguments(MotDePasseSchema)
    @bp.response(204)
    def put(self, donnees):
        """Change son mot de passe

        Il change aussi pour les autres applications qui utilisent ce compte CouchDB.
        """
        profils.changer_mot_de_passe(g.utilisateur.nom, **donnees)
        acces.rouvrir(donnees["nouveau"])


@bp.route("/avatar")
class Photo(MethodView):
    """Photo choisie."""

    @bp.doc(
        requestBody={
            "required": True,
            "content": dict.fromkeys(("image/png", "image/jpeg", "image/webp"), IMAGE),
        }
    )
    @bp.response(200, ProfilLuSchema)
    def put(self):
        """Remplace son avatar par une photo

        La photo est recadrée au carré et réduite à 256 pixels.
        """
        return profils.enregistrer_photo(g.utilisateur.nom, request.get_data())

    @bp.response(200, ProfilLuSchema)
    def delete(self):
        """Retire sa photo et revient aux initiales"""
        return profils.retirer_photo(g.utilisateur.nom)


@bp_utilisateurs.route("/<identifiant>/avatar")
class Avatar(MethodView):
    """Avatar d'un utilisateur."""

    @bp_utilisateurs.doc(
        responses={
            "200": {
                "description": "Photo, ou initiales sur un fond pastel",
                "content": {avatars.TYPE_PHOTO: IMAGE, "image/svg+xml": IMAGE},
            }
        }
    )
    @bp_utilisateurs.alt_response(404, description="Utilisateur inconnu de Biblio")
    def get(self, identifiant):
        """Renvoie l'image d'un utilisateur"""
        contenu, type_ = profils.avatar(identifiant)
        reponse = make_response(contenu)
        reponse.content_type = type_
        reponse.headers["Cache-Control"] = "private, max-age=3600"
        reponse.headers["Content-Security-Policy"] = "default-src 'none'"
        reponse.headers["X-Content-Type-Options"] = "nosniff"
        return reponse
