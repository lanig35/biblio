"""Connexion des utilisateurs et protection de toutes les routes.

Tout demande une connexion, sauf les adresses de `PUBLIQUES`.
"""

import logging
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from flask import (
    Flask,
    Response,
    flash,
    g,
    redirect,
    request,
    session,
    url_for,
)
from flask.typing import ResponseReturnValue

from .couchdb import client
from .journal import evenement
from .reglages import reglage

ROLE = "biblio"
ROLE_ADMIN = "biblio_admin"

# Point d'entrée Flask -> méthodes accessibles sans connexion.
PUBLIQUES = {
    "static": {"GET", "HEAD"},
    "web.connexion": {"GET", "HEAD", "POST"},
    "web.deconnexion": {"POST"},
    "sante.Sante": {"GET", "HEAD"},
    "session.Session": {"POST", "DELETE"},
}
PAGE_SWAGGER = "api-docs.openapi_swagger_ui"
# Seules ces routes acceptent un envoi de plus de 1 Mo.
PHOTOS = {"web.changer_photo", "profil.Photo"}
MEGAOCTET = 1_000_000
SANS_EFFET = {"GET", "HEAD", "OPTIONS"}


class ErreurAcces(Exception):
    """Connexion absente, refusée ou sans droit."""

    code = 401
    message = "Connectez-vous pour continuer."


class IdentifiantsInvalides(ErreurAcces):
    """Nom ou mot de passe incorrect."""

    message = (
        "Identifiant ou mot de passe incorrect. Vérifiez votre saisie, puis réessayez."
    )


class SansAcces(ErreurAcces):
    """Compte CouchDB valable, mais sans rôle Biblio."""

    code = 403
    message = (
        "Votre compte n'a pas accès à Biblio. "
        "Demandez à l'administrateur de vous l'ouvrir."
    )


class RequeteSuspecte(ErreurAcces):
    """Requête qui ne vient pas d'une page de Biblio."""

    code = 400
    message = "Ce formulaire n'est plus valable. Rechargez la page puis recommencez."


@dataclass(frozen=True)
class Utilisateur:
    """Personne connectée."""

    nom: str
    administrateur: bool


def _utilisateur(nom: str | None, roles: list[str]) -> Utilisateur | None:
    if nom is None or not {ROLE, ROLE_ADMIN} & set(roles):
        return None
    return Utilisateur(nom, ROLE_ADMIN in roles)


def connecter(nom: str, mot_de_passe: str) -> Utilisateur:
    """Ouvre la session, ou lève une `ErreurAcces`."""
    cookie = client().ouvrir_session(nom, mot_de_passe) if nom and mot_de_passe else ""
    if not cookie:
        # Le nom n'est pas journalisé : on y tape parfois son mot de passe.
        evenement("connexion.refusee", "Connexion refusée", logging.WARNING)
        raise IdentifiantsInvalides
    nom_reel, roles, cookie = client().lire_session(cookie)
    utilisateur = _utilisateur(nom_reel, roles)
    if utilisateur is None:
        evenement(
            "connexion.sans_acces",
            "Connexion d'un compte sans accès à Biblio",
            logging.WARNING,
            compte=nom_reel,
        )
        raise SansAcces
    session.clear()
    session["couchdb"] = cookie
    # Sert au journal quand CouchDB ne reconnaît plus le cookie.
    session["nom"] = utilisateur.nom
    g.utilisateur = utilisateur
    evenement("connexion.reussie", "Connexion")
    return utilisateur


def rouvrir(mot_de_passe: str) -> None:
    """Garde la personne connectée après un changement de mot de passe.

    Ce changement périme le cookie de CouchDB. CouchDB garde les comptes en mémoire
    et peut mettre un instant à connaître le nouveau mot de passe.
    """
    nom = g.utilisateur.nom
    for essai in range(5):
        if essai:
            time.sleep(0.2)
        if cookie := client().ouvrir_session(nom, mot_de_passe):
            session["couchdb"] = cookie
            return
    raise ErreurAcces


def deconnecter() -> None:
    """Ferme la session."""
    if "couchdb" in session:
        evenement("connexion.fermee", "Déconnexion", compte=session.get("nom"))
    session.clear()
    g.utilisateur = None


def _reconnaitre() -> Utilisateur | None:
    """Utilisateur de la session. Les rôles sont relus à chaque requête."""
    cookie = session.get("couchdb")
    if not cookie:
        return None
    nom, roles, nouveau = client().lire_session(cookie)
    utilisateur = _utilisateur(nom, roles)
    if utilisateur is None:
        evenement(
            "connexion.expiree",
            "Session expirée" if nom is None else "Session fermée : accès retiré",
            compte=nom or session.get("nom"),
        )
        session.clear()
        if not est_api():
            flash("Votre connexion a expiré. Reconnectez-vous.", "info")
    elif nouveau != cookie:
        session["couchdb"] = nouveau
    return utilisateur


def est_api() -> bool:
    """Indique si la requête vise l'API."""
    return request.path == "/api" or request.path.startswith("/api/")


def adresse_interne(adresse: str | None) -> str:
    """Renvoie `adresse` si elle reste dans Biblio, sinon l'accueil."""
    if (
        adresse
        and adresse.startswith("/")
        and not adresse.startswith("//")
        and "\\" not in adresse
        and adresse.isprintable()
    ):
        return adresse
    return url_for("web.accueil")


def jeton_csrf() -> str:
    """Jeton à placer dans chaque formulaire POST."""
    return session.setdefault("jeton", secrets.token_urlsafe(32))


def _signaler(raison: str) -> None:
    evenement("requete.suspecte", "Requête refusée", logging.WARNING, raison=raison)


def _verifier_origine() -> None:
    """Refuse les envois faits depuis un autre site ou une autre application.

    SameSite ne suffit pas : un autre port du même serveur est le même site.
    Les clients sans navigateur n'envoient pas d'en-tête Origin.
    """
    if request.method in SANS_EFFET:
        return
    origine = request.headers.get("Origin")
    if origine is not None and urlsplit(origine).netloc != request.host:
        _signaler("origine")
        raise RequeteSuspecte
    if not est_api():
        attendu = session.get("jeton", "")
        recu = request.form.get("jeton", "")
        if not attendu or not secrets.compare_digest(recu.encode(), attendu.encode()):
            _signaler("jeton")
            raise RequeteSuspecte


def controler() -> ResponseReturnValue | None:
    """Avant chaque requête : vérifie son origine, puis la connexion."""
    g.utilisateur = None
    limite = 1
    if request.endpoint in PHOTOS:
        # Large, pour répondre par un message clair aux photos un peu trop lourdes.
        limite += 4 * reglage("comptes.taille_photo")
    request.max_content_length = limite * MEGAOCTET
    if request.endpoint is None:  # adresse inconnue : 404
        return None
    _verifier_origine()
    if request.method in PUBLIQUES.get(request.endpoint, ()):
        return None
    g.utilisateur = _reconnaitre()
    if g.utilisateur:
        return None
    if est_api() and request.endpoint != PAGE_SWAGGER:
        raise ErreurAcces
    suite = request.full_path.rstrip("?") if request.method == "GET" else None
    return redirect(url_for("web.connexion", suite=suite))


def sans_cache(reponse: Response) -> Response:
    """Empêche de revoir une page avec « Précédent » après la déconnexion."""
    if request.endpoint != "static":
        reponse.headers.setdefault("Cache-Control", "no-store")
    return reponse


def init_app(app: Flask) -> None:
    """Protège l'application."""
    app.before_request(controler)
    app.after_request(sans_cache)
    app.add_template_global(jeton_csrf)
