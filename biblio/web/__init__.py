"""Pages HTML."""

from flask import (
    Blueprint,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)
from flask.typing import ResponseReturnValue

from .. import acces, schema
from ..couchdb import Injoignable, client
from ..erreurs import signaler_couchdb

bp = Blueprint("web", __name__)

LIENS = (
    ("catalogue", "Catalogue", "web.accueil"),
    ("profil", "Mon profil", "web.profil"),
)


@bp.app_context_processor
def navigation() -> dict[str, list[dict[str, str]]]:
    """Liens de l'en-tête, pour une personne connectée."""
    if not g.get("utilisateur"):
        return {}
    return {
        "navigation": [
            {"cle": cle, "libelle": libelle, "url": url_for(route)}
            for cle, libelle, route in LIENS
        ]
    }


@bp.get("/")
def accueil() -> str:
    """Page d'accueil provisoire, remplacée par le catalogue."""
    schema.verifier(client(), current_app.config["COUCHDB_DB"])
    return render_template("web/accueil.html", page_active="catalogue")


@bp.route("/connexion", methods=["GET", "POST"])
def connexion() -> ResponseReturnValue:
    """Formulaire de connexion."""
    if request.method == "GET":
        return render_template("web/connexion.html", suite=request.args.get("suite"))
    suite = request.form.get("suite")
    identifiant = request.form.get("identifiant", "").strip()
    try:
        acces.connecter(identifiant, request.form.get("mot_de_passe", ""))
    except acces.ErreurAcces as erreur:
        code, message = erreur.code, erreur.message
    except Injoignable as erreur:
        signaler_couchdb(erreur)
        code = erreur.code
        message = (
            "Vos identifiants ne sont pas en cause. Réessayez dans quelques minutes."
        )
    else:
        return redirect(acces.adresse_interne(suite), 303)
    page = render_template(
        "web/connexion.html",
        suite=suite,
        identifiant=identifiant,
        erreur=message,
        code=code,
    )
    return page, code


@bp.post("/deconnexion")
def deconnexion() -> ResponseReturnValue:
    """Ferme la session."""
    acces.deconnecter()
    flash("Vous êtes déconnecté.", "success")
    return redirect(url_for("web.connexion"), 303)


# Importé à la fin : ce module ajoute ses routes à `bp`.
from . import profil  # noqa: E402, F401
