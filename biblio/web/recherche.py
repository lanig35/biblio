"""Recherche avancée, et adresses des pages de résultats."""

import json
from typing import Any

from flask import render_template, request, url_for
from flask.typing import ResponseReturnValue
from webargs.multidictproxy import MultiDictProxy
from werkzeug.datastructures import MultiDict

from .. import documents
from ..fiches import simplifier
from ..recherche import AU_REPOS, ROLES, Criteres, RechercheSchema
from ..saisie import SaisieInvalide, controler
from ..supports import SORTES
from . import bp, formulaire

# Noms des supports. Un DVD regroupe les films et les séries.
SUPPORTS = {sorte.support: sorte.etiquette for sorte in SORTES.values()}
TEXTES = {
    "q": "Titre ou personne",
    "titre": "Titre",
    "titre_sans": "Titre sans",
    "editeur": "Éditeur ou label",
    "serie": "Série",
    "piste": "Piste",
    "code": "Code",
    "langue": "Langue d'origine",
}
PORTEES = {
    "tous": "Tous les documents",
    "miens": "Mes documents",
    "prives": "Mes documents privés",
    "communs": "Documents communs",
}
SANS = {
    "annee": "Sans année",
    "code": "Sans code",
    "genre": "Sans genre",
    "personne": "Sans personne",
}
TRIS = {
    "titre": "Titre, de A à Z",
    "annee_desc": "Année, récente d'abord",
    "annee": "Année, ancienne d'abord",
    "ajout": "Ajout, récent d'abord",
}
CLASSEMENTS = {
    "titre": "par titre",
    "annee_desc": "par année, récente d'abord",
    "annee": "par année, ancienne d'abord",
    "ajout": "par date d'ajout, récente d'abord",
}
UNITES = {"pages": "pages", "duree": "minutes"}
GENRES_VISIBLES = 12  # les autres se déplient
DETAILS = (
    *(
        f"{nom}_{borne}"
        for nom in ("pages", "tome", "duree")
        for borne in ("min", "max")
    ),
    *("langue", "format", "zone", "sans"),
)

Parametres = list[tuple[str, str]]


def parametres_utiles() -> Parametres:
    """Critères de l'adresse, sans la page, les champs vides ni les choix par défaut."""
    return [
        (nom, valeur)
        for nom, valeur in request.args.items(multi=True)
        if nom in AU_REPOS and valeur.strip() and valeur != AU_REPOS[nom]
    ]


def adresse(
    parametres: Parametres, route: str = "web.accueil", page: int | None = None
) -> str:
    """Adresse d'une page qui garde ces critères."""
    valeurs: dict[str, Any] = MultiDict(parametres).to_dict(flat=False)
    if page and page > 1:
        valeurs["page"] = page
    return url_for(route, **valeurs)


def lire(parametres: Parametres) -> Criteres:
    """Contrôle les critères. Lève `SaisieInvalide`."""
    schema = RechercheSchema()
    return controler(schema, MultiDictProxy(MultiDict(parametres), schema))


def _intervalle(mini: int | None, maxi: int | None) -> str:
    if maxi is None:
        return f"au moins {mini}"
    return f"au plus {maxi}" if mini is None else f"{mini} à {maxi}"


def _periode(mini: int | None, maxi: int | None) -> str:
    if maxi is None:
        return f"Depuis {mini}"
    return f"Jusqu'en {maxi}" if mini is None else f"{mini} à {maxi}"


def filtres(criteres: Criteres, parametres: Parametres) -> list[tuple[str, str]]:
    """Libellé de chaque filtre actif, et adresse qui le retire."""
    c = criteres
    actifs: list[tuple[str, str]] = []

    def ajouter(libelle: str, *noms: str, valeur: str | None = None) -> None:
        reste = [
            (nom, v)
            for nom, v in parametres
            if nom not in noms or (valeur is not None and v != valeur)
        ]
        actifs.append((libelle, adresse(reste)))

    for nom, libelle in TEXTES.items():
        if c[nom]:
            ajouter(f"{libelle} : {c[nom]}", nom)
    if c["personne"] or c["role"]:
        role = f" ({c['role']})" if c["role"] else ""
        libelle = f"Personne : {c['personne']}{role}"
        ajouter(libelle if c["personne"] else f"Rôle : {c['role']}", "personne", "role")
    for support in c["support"]:
        ajouter(SUPPORTS[support], "support", valeur=support)
    for genre in c["genre"]:
        ajouter(f"Genre : {genre}", "genre", valeur=genre)
    for genre in c["genre_sans"]:
        ajouter(f"Sauf le genre : {genre}", "genre_sans", valeur=genre)
    for nom in ("annee", "pages", "duree", "tome"):
        bornes = c[f"{nom}_min"], c[f"{nom}_max"]
        if bornes == (None, None):
            continue
        texte = _periode(*bornes) if nom == "annee" else _intervalle(*bornes)
        if nom == "tome":
            texte = f"Tome : {texte}"
        elif nom in UNITES:
            texte = f"{texte} {UNITES[nom]}".capitalize()
        ajouter(texte, f"{nom}_min", f"{nom}_max")
    if c["format"]:
        ajouter(f"{c['format']} tours", "format")
    if c["zone"]:
        zone = c["zone"]
        ajouter("Toutes zones" if zone == "toutes" else f"Zone {zone}", "zone")
    for manque in c["sans"]:
        ajouter(SANS[manque], "sans", valeur=manque)
    if c["portee"] != "tous":
        ajouter(PORTEES[c["portee"]], "portee")
    return actifs


def requete_lisible(requete: dict[str, Any] | None) -> str:
    """Requête Mango, mise en forme pour être copiée dans Fauxton."""
    return json.dumps(requete, ensure_ascii=False, indent=2) if requete else ""


def repartir(genres: list[str], choisis: list[str]) -> tuple[list[str], list[str]]:
    """Genres toujours visibles, puis genres à déplier, par ordre alphabétique.

    Les plus utilisés sont visibles, avec ceux que la personne a déjà choisis :
    un choix caché dans un bloc replié passerait inaperçu.
    """
    visibles = [
        genre
        for rang, genre in enumerate(genres)
        if rang < GENRES_VISIBLES or genre in choisis
    ]
    autres = [genre for genre in genres if genre not in visibles]
    return visibles, sorted(autres, key=simplifier)


def page_de_recherche(
    parametres: Parametres, erreurs: dict[str, Any] | None = None
) -> ResponseReturnValue:
    """Formulaire de recherche avancée, avec les critères déjà choisis."""
    saisie = MultiDict(parametres)
    messages = formulaire.aplatir(erreurs or {})
    genres = [nom for nom, _ in documents.genres()]
    page = render_template(
        "web/recherche.html",
        page_active="catalogue",
        saisie=saisie,
        erreurs=messages,
        genres={
            champ: [
                [(nom, nom) for nom in groupe]
                for groupe in repartir(genres, saisie.getlist(champ))
            ]
            for champ in ("genre", "genre_sans")
        },
        details_ouverts=any(nom in saisie or nom in messages for nom in DETAILS),
        roles=[("", "Tous"), *((role, role) for role in ROLES)],
        supports=SUPPORTS,
        portees=PORTEES,
        manques=SANS,
        tris=TRIS,
    )
    return page, 400 if erreurs else 200


@bp.get("/recherche")
def recherche_avancee() -> ResponseReturnValue:
    """Recherche avancée. Les résultats s'affichent sur le catalogue."""
    parametres = parametres_utiles()
    try:
        lire(parametres)
    except SaisieInvalide as erreur:
        return page_de_recherche(parametres, erreur.erreurs)
    return page_de_recherche(parametres)
