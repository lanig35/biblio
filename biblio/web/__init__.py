"""Pages HTML."""

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask.typing import ResponseReturnValue

from .. import acces, schema
from ..couchdb import Injoignable, client

bp = Blueprint("web", __name__)


@bp.get("/")
def accueil() -> str:
    """Page d'accueil provisoire, remplacée par le catalogue."""
    schema.verifier(client(), current_app.config["COUCHDB_DB"])
    return render_template("web/accueil.html")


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
        current_app.logger.error("CouchDB : %s", erreur)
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
