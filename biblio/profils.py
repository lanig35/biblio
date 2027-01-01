"""Profil des utilisateurs, porté par leur document de la base `_users`."""

import hashlib
import logging
from dataclasses import dataclass
from typing import Any

from marshmallow import Schema, fields, validate

from . import avatars
from .acces import ROLE, ROLE_ADMIN
from .comptes import BASE, PREFIXE, verifier_mot_de_passe
from .couchdb import Conflit, Introuvable, client
from .journal import evenement
from .reglages import reglage
from .saisie import Ligne, SaisieInvalide, longueur

CHAMP = "biblio_profil"
PIECE = "avatar"


class ProfilSchema(Schema):
    """Champs modifiables du profil."""

    nom = Ligne(
        load_default="",
        validate=longueur(80),
        metadata={"description": "Nom affiché", "example": "Alice Martin"},
    )
    mail = Ligne(
        load_default="",
        validate=[
            longueur(254),
            # Le mail est facultatif.
            lambda mail: (
                mail == "" or validate.Email(error="Adresse mail incorrecte.")(mail)
            ),
        ],
        metadata={"example": "alice@example.org"},
    )
    rev = fields.String(
        required=True,
        data_key="_rev",
        metadata={"description": "Révision lue, pour détecter un conflit"},
    )


@dataclass(frozen=True)
class Profil:
    """Profil d'une personne."""

    identifiant: str
    nom: str
    mail: str
    photo: bool
    version_avatar: str
    rev: str


def _document(identifiant: str) -> dict[str, Any]:
    """Document d'un utilisateur de Biblio.

    Un compte d'une autre application est traité comme absent.
    """
    document = client().lire(BASE, PREFIXE + identifiant)
    if not {ROLE, ROLE_ADMIN} & set(document["roles"]):
        raise Introuvable(f"{identifiant} n'a pas accès à Biblio")
    return document


def _profil(document: dict[str, Any]) -> Profil:
    champs = document.get(CHAMP, {})
    nom = champs.get("nom", "")
    piece = document.get("_attachments", {}).get(PIECE)
    origine = piece["digest"] if piece else f"initiales:{nom}"
    return Profil(
        identifiant=document["name"],
        nom=nom,
        mail=champs.get("mail", ""),
        photo=piece is not None,
        version_avatar=hashlib.sha256(origine.encode()).hexdigest()[:12],
        rev=document["_rev"],
    )


def lire(identifiant: str) -> Profil:
    """Profil d'un utilisateur de Biblio."""
    return _profil(_document(identifiant))


def nom_affiche(identifiant: str) -> str:
    """Nom à montrer aux autres, même si la personne n'a plus accès à Biblio."""
    try:
        document = client().lire(BASE, PREFIXE + identifiant)
    except Introuvable:
        return identifiant
    return document.get(CHAMP, {}).get("nom") or identifiant


def modifier(identifiant: str, *, nom: str, mail: str, rev: str) -> Profil:
    """Change le nom et le mail. Lève `Conflit` si `rev` est périmé."""
    document = _document(identifiant)
    if document["_rev"] != rev:
        raise Conflit(f"Profil de {identifiant} : révision périmée")
    # Tout le reste du document appartient à CouchDB ou à d'autres applications.
    document[CHAMP] = {**document.get(CHAMP, {}), "nom": nom, "mail": mail}
    profil = _profil(client().ecrire(BASE, document))
    evenement("profil.modifie", "Profil modifié", compte=identifiant)
    return profil


def changer_mot_de_passe(identifiant: str, actuel: str, nouveau: str) -> None:
    """Change le mot de passe, commun à toutes les applications."""
    erreurs = {}
    cookie = client().ouvrir_session(identifiant, actuel) if actuel else None
    if cookie is None:
        evenement(
            "mot_de_passe.refuse",
            "Mot de passe actuel incorrect",
            logging.WARNING,
            compte=identifiant,
        )
        erreurs["actuel"] = ["Ce n'est pas votre mot de passe actuel."]
    try:
        verifier_mot_de_passe(nouveau, reglage("comptes.longueur_mot_de_passe"))
    except ValueError as erreur:
        erreurs["nouveau"] = [str(erreur)]
    if not erreurs and "_admin" in client().lire_session(cookie)[1]:
        # Son mot de passe est dans la configuration de CouchDB, pas dans _users.
        erreurs["actuel"] = [
            "Ce compte est administrateur du serveur CouchDB : "
            "son mot de passe se change dans CouchDB."
        ]
    if erreurs:
        raise SaisieInvalide(erreurs)
    client().ecrire(BASE, {**_document(identifiant), "password": nouveau})
    evenement("mot_de_passe.change", "Mot de passe changé", compte=identifiant)


def enregistrer_photo(identifiant: str, contenu: bytes) -> Profil:
    """Remplace l'avatar par une photo."""
    maximum = reglage("comptes.taille_photo")
    if not contenu:
        raise SaisieInvalide({"photo": ["Choisissez une photo."]})
    if len(contenu) > maximum * 1_000_000:
        raise SaisieInvalide({"photo": [f"La photo dépasse {maximum} Mo."]})
    try:
        photo = avatars.preparer(contenu)
    except avatars.PhotoInvalide as erreur:
        raise SaisieInvalide({"photo": [str(erreur)]}) from erreur
    document = _document(identifiant)
    client().joindre(
        BASE, document["_id"], PIECE, photo, avatars.TYPE_PHOTO, document["_rev"]
    )
    evenement("photo.enregistree", "Photo enregistrée", compte=identifiant)
    return lire(identifiant)


def retirer_photo(identifiant: str) -> Profil:
    """Revient aux initiales."""
    document = _document(identifiant)
    if PIECE in document.get("_attachments", {}):
        client().detacher(BASE, document["_id"], PIECE, document["_rev"])
        evenement("photo.retiree", "Photo retirée", compte=identifiant)
    return lire(identifiant)


def avatar(identifiant: str) -> tuple[bytes, str]:
    """Image d'un utilisateur et son type."""
    document = _document(identifiant)
    if PIECE in document.get("_attachments", {}):
        photo = client().lire_piece(BASE, document["_id"], PIECE)
        return photo, avatars.TYPE_PHOTO
    nom = document.get(CHAMP, {}).get("nom", "")
    return avatars.dessiner(nom, identifiant).encode(), "image/svg+xml"
