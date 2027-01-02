"""Pages HTML."""

from flask import (
    Blueprint,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)
from flask.typing import ResponseReturnValue

from .. import acces
from ..couchdb import Injoignable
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


@bp.app_template_global()
def premiere_erreur() -> bool:
    """Vrai une seule fois par page : pour le premier champ en erreur.

    Ce champ reçoit `autofocus`. Sans cela, la page refusée revient en haut et
    l'erreur peut rester hors de l'écran.
    """
    premiere = not g.get("erreur_ciblee")
    g.erreur_ciblee = True
    return premiere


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


# Importés à la fin : ces modules ajoutent leurs routes à `bp`.
from . import documents, profil, recherche  # noqa: E402, F401
