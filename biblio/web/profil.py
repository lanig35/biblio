"""Page « Mon profil »."""

import logging

from flask import flash, g, redirect, render_template, request, url_for
from flask.typing import ResponseReturnValue

from .. import acces, profils
from ..api.profil import adresse_avatar
from ..couchdb import Conflit
from ..journal import evenement
from ..reglages import reglage
from ..saisie import SaisieInvalide, controler
from . import bp


def _page(
    code: int = 200,
    *,
    saisie: dict[str, str] | None = None,
    erreurs: dict[str, list[str]] | None = None,
    conflit: bool = False,
) -> ResponseReturnValue:
    """Affiche la page, avec la saisie refusée s'il y en a une."""
    profil = profils.lire(g.utilisateur.nom)
    page = render_template(
        "web/profil.html",
        page_active="profil",
        profil=profil,
        avatar=adresse_avatar(profil),
        saisie=saisie or {"nom": profil.nom, "mail": profil.mail, "_rev": profil.rev},
        erreurs=erreurs or {},
        conflit=conflit,
        longueur_minimale=reglage("comptes.longueur_mot_de_passe"),
        taille_photo=reglage("comptes.taille_photo"),
    )
    return page, code


def _retour(message: str) -> ResponseReturnValue:
    flash(message, "success")
    return redirect(url_for("web.profil"), 303)


@bp.get("/profil")
def profil() -> ResponseReturnValue:
    """Affiche le profil."""
    return _page()


@bp.get("/profil/photo")
@bp.get("/profil/photo/retirer")
@bp.get("/profil/mot-de-passe")
def revenir_au_profil() -> ResponseReturnValue:
    """Après une erreur, l'adresse reste celle du formulaire : elle mène au profil."""
    return redirect(url_for("web.profil"))


@bp.post("/profil")
def modifier_profil() -> ResponseReturnValue:
    """Enregistre le nom et le mail."""
    saisie = {nom: request.form.get(nom, "") for nom in ("nom", "mail", "_rev")}
    try:
        donnees = controler(profils.ProfilSchema(), saisie)
        profils.modifier(g.utilisateur.nom, **donnees)
    except SaisieInvalide as erreur:
        return _page(400, saisie=saisie, erreurs=erreur.erreurs)
    except Conflit:
        return _page(409, saisie=saisie, conflit=True)
    return _retour("Votre profil est enregistré.")


@bp.post("/profil/photo")
def changer_photo() -> ResponseReturnValue:
    """Enregistre une photo."""
    fichier = request.files.get("photo")
    try:
        profils.enregistrer_photo(g.utilisateur.nom, fichier.read() if fichier else b"")
    except SaisieInvalide as erreur:
        return _page(400, erreurs=erreur.erreurs)
    return _retour("Votre photo est enregistrée.")


@bp.post("/profil/photo/retirer")
def retirer_photo() -> ResponseReturnValue:
    """Revient aux initiales."""
    profils.retirer_photo(g.utilisateur.nom)
    return _retour("Votre photo est retirée.")


@bp.post("/profil/mot-de-passe")
def changer_mot_de_passe() -> ResponseReturnValue:
    """Change le mot de passe."""
    actuel, nouveau, confirmation = (
        request.form.get(nom, "") for nom in ("actuel", "nouveau", "confirmation")
    )
    try:
        if nouveau != confirmation:
            raise SaisieInvalide(
                {"confirmation": ["Ce n'est pas le même mot de passe."]}
            )
        profils.changer_mot_de_passe(g.utilisateur.nom, actuel, nouveau)
    except SaisieInvalide as erreur:
        return _page(400, erreurs=erreur.erreurs)
    try:
        acces.rouvrir(nouveau)
    except acces.ErreurAcces:
        # Le changement est fait : il ne faut pas laisser croire le contraire.
        evenement(
            "connexion.non_rouverte",
            "Session non rouverte après un changement de mot de passe",
            logging.WARNING,
        )
        acces.deconnecter()
        flash("Votre mot de passe est changé. Reconnectez-vous.", "success")
        return redirect(url_for("web.connexion"), 303)
    return _retour("Votre mot de passe est changé, pour toutes vos applications.")
