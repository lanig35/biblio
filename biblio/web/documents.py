"""Pages du catalogue et des documents."""

from datetime import datetime
from functools import partial
from typing import Any

from flask import abort, flash, redirect, render_template, request, url_for
from flask.typing import ResponseReturnValue

from .. import documents, profils
from ..couchdb import Conflit
from ..fiches import DocumentSchema
from ..recherche import actifs, est_simple, pistes_trouvees
from ..reglages import reglage
from ..saisie import SaisieInvalide, controler
from ..supports import SORTES, Sorte, sorte_de
from . import bp, formulaire, recherche

MOIS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)
GENRES_SUGGERES = 15


@bp.app_template_filter("date_longue")
def date_longue(date: str) -> str:
    """« 1er janvier 2027 », à l'heure du serveur."""
    jour = datetime.fromisoformat(date).astimezone()
    numero = "1er" if jour.day == 1 else jour.day
    return f"{numero} {MOIS[jour.month - 1]} {jour.year}"


bp.add_app_template_global(sorte_de)
bp.add_app_template_global(documents.identifiant, "cle_de")


def _numeros(page: int, pages: int) -> list[int | None]:
    """Pages proposées. None marque un saut."""
    gardes = [n for n in range(1, pages + 1) if n in (1, pages) or abs(n - page) <= 1]
    numeros: list[int | None] = []
    for numero in gardes:
        if numeros and numero - (numeros[-1] or 0) > 1:
            numeros.append(None)
        numeros.append(numero)
    return numeros


@bp.get("/")
def accueil() -> ResponseReturnValue:
    """Catalogue."""
    parametres = recherche.parametres_utiles()
    numero = max(1, min(request.args.get("page", 1, type=int), 100_000))
    recus = [(n, v) for n, v in request.args.items(multi=True) if n != "page"]
    if recus != parametres:
        # Un formulaire envoie aussi ses champs vides : garder une adresse courte.
        return redirect(recherche.adresse(parametres))
    try:
        criteres = recherche.lire(parametres)
    except SaisieInvalide as erreur:
        return recherche.page_de_recherche(parametres, erreur.erreurs)
    taille = reglage("catalogue.documents_par_page")
    page = documents.rechercher(criteres, numero, taille)
    if numero > page.pages:
        return redirect(recherche.adresse(parametres, page=page.pages))
    return render_template(
        "web/catalogue.html",
        page_active="catalogue",
        page=page,
        numeros=_numeros(numero, page.pages),
        sortes=SORTES.values(),
        criteres=criteres,
        cherche=bool(actifs(criteres)),
        simple=est_simple(criteres),
        filtres=recherche.filtres(criteres, parametres),
        classement=recherche.CLASSEMENTS[criteres["tri"]],
        adresse=partial(recherche.adresse, parametres),
        pistes=partial(pistes_trouvees, texte=criteres["piste"]),
        requete=recherche.requete_lisible(page.requete),
    )


@bp.get("/documents/ajouter")
def choisir_support() -> ResponseReturnValue:
    """Choix du support."""
    return render_template(
        "web/ajouter.html", page_active="catalogue", sortes=SORTES.values()
    )


def _formulaire(
    sorte: Sorte,
    saisie: formulaire.Saisie,
    *,
    document: dict[str, Any] | None = None,
    erreurs: dict[str, Any] | None = None,
    ecarts: dict[str, str] | None = None,
    code: int = 200,
) -> ResponseReturnValue:
    """Affiche le formulaire, pour un ajout ou pour modifier `document`."""
    action = request.form.get("action")
    page = render_template(
        "web/formulaire.html",
        page_active="catalogue",
        sorte=sorte,
        saisie=saisie,
        document=document,
        erreurs=formulaire.aplatir(erreurs or {}),
        ecarts=ecarts or {},
        libelles=formulaire.libelles(sorte),
        genres=[nom for nom, _ in documents.genres()[:GENRES_SUGGERES]],
        ligne_createur=action == "createur" or not saisie["createurs"],
        ligne_saison=action == "saison" or not saisie["details"].get("saisons"),
        visibilite=document is None or documents.est_proprietaire(document),
    )
    return page, code


def _signaler_doublons(document: dict[str, Any]) -> None:
    for autre in documents.doublons(document):
        titre = autre["titre"]
        flash(f"Un autre document porte le même code : « {titre} ».", "warning")


@bp.route("/documents/ajouter/<cle_sorte>", methods=["GET", "POST"])
def ajouter_document(cle_sorte: str) -> ResponseReturnValue:
    """Formulaire d'ajout."""
    sorte = SORTES.get(cle_sorte) or abort(404)
    saisie = formulaire.lire(request.form, sorte)
    # « Ajouter un créateur » et « Ajouter une saison » ne font que réafficher.
    if request.method == "GET" or request.form.get("action") != "enregistrer":
        return _formulaire(sorte, saisie)
    try:
        document = documents.ajouter(controler(DocumentSchema(), saisie))
    except SaisieInvalide as erreur:
        return _formulaire(sorte, saisie, erreurs=erreur.erreurs, code=400)
    defini = sorte.defini.capitalize()
    flash(f"{defini} est ajouté{sorte.accord} au catalogue.", "success")
    _signaler_doublons(document)
    return redirect(url_for("web.fiche", cle=documents.identifiant(document)), 303)


@bp.get("/documents/<cle>")
def fiche(cle: str) -> ResponseReturnValue:
    """Fiche d'un document."""
    document = documents.lire(cle)
    a_moi = documents.est_proprietaire(document)
    return render_template(
        "web/fiche.html",
        page_active="catalogue",
        document=document,
        sorte=sorte_de(document),
        infos=_infos(document),
        auteur="vous" if a_moi else profils.nom_affiche(document["proprietaire"]),
        modifiable=documents.peut_modifier(document),
    )


def _infos(document: dict[str, Any]) -> list[tuple[str, str]]:
    """Lignes de la fiche, sans celles qui sont vides."""
    sorte, details = sorte_de(document), document["details"]
    duree = details.get("duree")
    heures, minutes = divmod(duree or 0, 60)
    zone = details.get("zone", "")
    lignes = (
        (sorte.editeur, document["editeur"]),
        ("Année", document["annee"]),
        ("Pages", details.get("pages")),
        ("Format", f"{details['format']} tours" if "format" in details else None),
        ("Durée", f"{heures} h {minutes:02}" if heures else duree and f"{duree} min"),
        ("Zone", "Toutes zones" if zone == "toutes" else zone),
        ("Genres", ", ".join(document["genres"])),
        ("Langue d'origine", details.get("langue_origine")),
        (sorte.code, document["code"]),
    )
    return [(nom, str(valeur)) for nom, valeur in lignes if valeur]


@bp.route("/documents/<cle>/modifier", methods=["GET", "POST"])
def modifier_document(cle: str) -> ResponseReturnValue:
    """Formulaire de modification."""
    document = documents.lire_pour_modifier(cle)
    sorte = sorte_de(document)
    if request.method == "GET":
        return _formulaire(sorte, formulaire.depuis(document), document=document)
    saisie = formulaire.lire(request.form, sorte)
    if not documents.est_proprietaire(document):
        saisie["prive"] = document["prive"]
    rev = request.form.get("_rev", "")
    if request.form.get("action") != "enregistrer":
        # Garder la révision du départ : elle sert à détecter un conflit.
        return _formulaire(sorte, saisie, document={**document, "_rev": rev})
    try:
        champs = controler(DocumentSchema(), saisie)
        documents.modifier(cle, champs, rev)
    except SaisieInvalide as erreur:
        return _formulaire(
            sorte,
            saisie,
            document={**document, "_rev": rev},
            erreurs=erreur.erreurs,
            code=400,
        )
    except Conflit:
        document = documents.lire_pour_modifier(cle)
        ecarts = formulaire.ecarts(champs, document)
        if not ecarts:
            flash("Ces modifications sont déjà enregistrées.", "info")
            return redirect(url_for("web.fiche", cle=cle), 303)
        return _formulaire(sorte, saisie, document=document, ecarts=ecarts, code=409)
    flash("Les modifications sont enregistrées.", "success")
    if champs["code"] != document["code"]:
        _signaler_doublons({**document, **champs})
    return redirect(url_for("web.fiche", cle=cle), 303)


@bp.route("/documents/<cle>/supprimer", methods=["GET", "POST"])
def supprimer_document(cle: str) -> ResponseReturnValue:
    """Confirmation, puis suppression."""
    document = documents.lire_pour_modifier(cle)
    sorte = sorte_de(document)
    conflit = False
    if request.method == "POST":
        try:
            documents.supprimer(cle, request.form.get("_rev", ""))
        except Conflit:
            # Montrer le document tel qu'il est devenu avant de le supprimer.
            document, conflit = documents.lire_pour_modifier(cle), True
        else:
            defini = sorte.defini.capitalize()
            flash(f"{defini} est supprimé{sorte.accord}.", "success")
            return redirect(url_for("web.accueil"), 303)
    page = render_template(
        "web/supprimer.html",
        page_active="catalogue",
        document=document,
        sorte=sorte,
        conflit=conflit,
    )
    return page, 409 if conflit else 200
