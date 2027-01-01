"""Critères de recherche, et leur traduction en requête Mango.

La visibilité des documents n'est pas traitée ici : `biblio/documents.py` ajoute
toujours sa propre condition, que ces critères ne peuvent pas contourner.
"""

import re
from typing import Any

from marshmallow import (
    ValidationError,
    fields,
    pre_load,
    validate,
    validates_schema,
)

from . import codes
from .fiches import ANNEE, FORMATS, ZONES, mots
from .saisie import Ligne, Nombre, SchemaStrict, longueur
from .supports import SORTES, SUPPORTS

Selecteur = dict[str, Any]
Criteres = dict[str, Any]

ROLES = tuple(dict.fromkeys(role for s in SORTES.values() for role in s.roles))
MANQUES = {
    "annee": {"annee": None},
    "code": {"code": ""},
    "genre": {"genres": {"$size": 0}},
    "personne": {"createurs": {"$size": 0}},
}
PORTEES = ("tous", "miens", "prives", "communs")
TRIS = ("titre", "annee", "annee_desc", "ajout")
TEXTES = (
    "q",
    "titre",
    "titre_sans",
    "personne",
    "editeur",
    "serie",
    "piste",
    "langue",
)
MOTS_MAXIMUM = 10
INTERVALLES = {
    "annee": "annee",
    "pages": "details.pages",
    "duree": "details.duree",
    "tome": "details.tome",
}


def _mots() -> Ligne:
    return Ligne(load_default="", validate=longueur(200))


def _parmi(valeurs: tuple, defaut: Any, **options: Any) -> fields.String:
    attendues = ", ".join(map(str, valeurs))
    return fields.String(
        load_default=defaut,
        validate=validate.OneOf(valeurs, error=f"Valeur attendue : {attendues}."),
        **options,
    )


def _plusieurs(element: fields.Field, **options: Any) -> fields.List:
    return fields.List(
        element,
        load_default=list,
        validate=validate.Length(max=50, error="{max} valeurs au maximum."),
        **options,
    )


def _note(description: str) -> dict[str, str]:
    return {"description": description}


class RechercheSchema(SchemaStrict):
    """Critères de recherche. Un critère vide est ignoré."""

    q = Ligne(
        load_default="",
        validate=longueur(200),
        metadata=_note("Mots du titre ou du nom des personnes, tous présents"),
    )
    titre = _mots()
    titre_sans = Ligne(
        load_default="",
        validate=longueur(200),
        metadata=_note("Exclut les titres qui contiennent l'un de ces mots"),
    )
    personne = _mots()
    role = _parmi(ROLES, "", metadata=_note("Rôle de cette même personne"))
    editeur = _mots()
    serie = _mots()
    piste = Ligne(
        load_default="",
        validate=longueur(200),
        metadata=_note("Mots présents dans une même piste"),
    )
    code = _mots()
    support = _plusieurs(_parmi(SUPPORTS, ""), metadata=_note("L'un de ces supports"))
    genre = _plusieurs(Ligne(validate=longueur(50)))
    genre_accord = _parmi(
        ("un", "tous"), "un", metadata=_note("Un de ces genres, ou tous à la fois")
    )
    genre_sans = _plusieurs(Ligne(validate=longueur(50)))
    annee_min = Nombre(1000, 2100, ANNEE)
    annee_max = Nombre(1000, 2100, ANNEE)
    pages_min = Nombre(1, 99_999)
    pages_max = Nombre(1, 99_999)
    duree_min = Nombre(1, 2_000, metadata=_note("Durée d'un film, en minutes"))
    duree_max = Nombre(1, 2_000)
    tome_min = Nombre(0, 9_999)
    tome_max = Nombre(0, 9_999)
    langue = _mots()
    format = _parmi(tuple(map(str, FORMATS)), "", metadata=_note("Disque, en tours"))
    zone = _parmi(ZONES, "", metadata=_note("Zone d'un DVD"))
    sans = _plusieurs(
        _parmi(tuple(MANQUES), ""), metadata=_note("Information qui manque")
    )
    portee = _parmi(PORTEES, "tous", metadata=_note("Par rapport à soi"))
    accord = _parmi(
        ("tous", "un"),
        "tous",
        metadata=_note(
            "Tous les critères, ou au moins un. Les exclusions et `portee` "
            "s'appliquent toujours"
        ),
    )
    tri = _parmi(TRIS, "titre", metadata=_note("Sans année : toujours à la fin"))

    @pre_load
    def _ignorer_les_vides(self, donnees: Any, **_: Any) -> dict[str, Any]:
        """Un formulaire envoie aussi les champs laissés vides."""
        recues = {}
        for cle in donnees:
            valeur = donnees[cle]
            if isinstance(valeur, list | tuple):
                valeur = [v for v in valeur if str(v).strip()]
            elif isinstance(valeur, str):
                valeur = valeur.strip()
            if valeur not in ("", [], None):
                recues[cle] = valeur
        return recues

    @validates_schema(skip_on_field_errors=True)
    def _intervalles(self, donnees: dict, **_: Any) -> None:
        erreurs = {}
        for nom in INTERVALLES:
            mini, maxi = donnees[f"{nom}_min"], donnees[f"{nom}_max"]
            if None not in (mini, maxi) and mini > maxi:
                message = "L'intervalle est inversé : le plus petit nombre vient avant."
                if nom == "annee":
                    message = (
                        "La période est inversée : la première année doit être "
                        "la plus ancienne."
                    )
                erreurs[f"{nom}_min"] = [message]
        for nom in TEXTES:
            nombre = len(mots(donnees[nom]).split())
            if donnees[nom] and not nombre:
                erreurs[nom] = ["Écrivez au moins une lettre ou un chiffre."]
            elif nombre > MOTS_MAXIMUM:
                erreurs[nom] = [f"{MOTS_MAXIMUM} mots au maximum."]
        if donnees["code"] and not _code(donnees["code"]):
            erreurs["code"] = [
                "Écrivez un ISBN ou un code-barres complet et sans erreur."
            ]
        if erreurs:
            raise ValidationError(erreurs)


AU_REPOS: Criteres = RechercheSchema().load({})
# Ce qui filtre. Le reste choisit le tri ou précise un autre critère.
REGLAGES = ("tri", "accord", "genre_accord")


def actifs(criteres: Criteres) -> Criteres:
    """Critères renseignés, sans ceux qui ont leur valeur par défaut."""
    return {
        nom: criteres[nom]
        for nom, repos in AU_REPOS.items()
        if criteres.get(nom, repos) != repos
    }


def est_simple(criteres: Criteres) -> bool:
    """Indique une recherche faite avec le seul champ du catalogue."""
    return set(actifs(criteres)) == {"q"}


def _code(code: str) -> str:
    """Code tel qu'il est enregistré, ou une chaîne vide."""
    for controle in (codes.isbn, codes.code_barres):
        try:
            return controle(code)
        except ValueError:
            continue
    return ""


def motif(texte: str) -> str:
    """Expression régulière : tous ces mots, ou leur début, dans un même champ.

    `mots()` ne laisse que des lettres et des chiffres : rien n'est à échapper.
    """
    debuts = [f"(^| ){mot}" for mot in mots(texte).split()]
    if len(debuts) == 1:
        return debuts[0]
    return "^" + "".join(f"(?=.*{debut})" for debut in debuts)


def _contient(champ: str, texte: str) -> Selecteur:
    return {champ: {"$regex": motif(texte)}}


def _personne(nom: str, role: str) -> Selecteur:
    cherchee: Selecteur = {}
    if nom:
        cherchee["nom"] = {"$regex": motif(nom)}
    if role:
        cherchee["role"] = role
    return {"recherche.personnes": {"$elemMatch": cherchee}}


def _titre_ou_personne(mot: str) -> Selecteur:
    return {"$or": [_contient("recherche.titre", mot), _personne(mot, "")]}


def _entre(champ: str, mini: int | None, maxi: int | None) -> Selecteur:
    # Dans CouchDB, null est plus petit que tout nombre : il faut l'écarter.
    bornes: Selecteur = {"$gt": None} if mini is None else {"$gte": mini}
    if maxi is not None:
        bornes["$lte"] = maxi
    return {champ: bornes}


def _voulus(criteres: Criteres) -> list[Selecteur]:
    """Conditions que `accord` combine."""
    c = criteres
    conditions: list[Selecteur] = []
    if c["q"]:
        par_mot = [_titre_ou_personne(mot) for mot in mots(c["q"]).split()]
        conditions.append(par_mot[0] if len(par_mot) == 1 else {"$and": par_mot})
    for nom in ("titre", "editeur", "serie", "langue"):
        if c[nom]:
            conditions.append(_contient(f"recherche.{nom}", c[nom]))
    if c["personne"] or c["role"]:
        conditions.append(_personne(c["personne"], c["role"]))
    if c["piste"]:
        element = {"$elemMatch": {"$regex": motif(c["piste"])}}
        conditions.append({"recherche.pistes": element})
    if c["code"]:
        conditions.append({"code": _code(c["code"])})
    if len(c["support"]) == 1:
        conditions.append({"support": c["support"][0]})
    elif c["support"]:
        conditions.append({"support": {"$in": c["support"]}})
    if genres := [genre.lower() for genre in c["genre"]]:
        tous = c["genre_accord"] == "tous"
        conditions.append(
            {"genres": {"$all": genres} if tous else {"$elemMatch": {"$in": genres}}}
        )
    for nom, champ in INTERVALLES.items():
        mini, maxi = c[f"{nom}_min"], c[f"{nom}_max"]
        if (mini, maxi) != (None, None):
            conditions.append(_entre(champ, mini, maxi))
    if c["format"]:
        conditions.append({"details.format": int(c["format"])})
    if c["zone"]:
        conditions.append({"details.zone": c["zone"]})
    conditions += [MANQUES[nom] for nom in c["sans"]]
    return conditions


def _exclus(criteres: Criteres) -> list[Selecteur]:
    """Conditions dont aucune ne doit être vraie."""
    exclus = [
        _contient("recherche.titre", mot)
        for mot in mots(criteres["titre_sans"]).split()
    ]
    if genres := [genre.lower() for genre in criteres["genre_sans"]]:
        exclus.append({"genres": {"$elemMatch": {"$in": genres}}})
    return exclus


def selecteur(criteres: Criteres, moi: str) -> Selecteur:
    """Sélecteur Mango des critères, pour la personne `moi`."""
    conditions = _voulus(criteres)
    if criteres["accord"] == "un" and len(conditions) > 1:
        conditions = [{"$or": conditions}]
    conditions += {
        "tous": [],
        "miens": [{"proprietaire": moi}],
        "prives": [{"proprietaire": moi}, {"prive": True}],
        "communs": [{"prive": False}],
    }[criteres["portee"]]
    if exclus := _exclus(criteres):
        conditions.append({"$nor": exclus})
    return {"$and": conditions} if conditions else {}


def index(criteres: Criteres) -> str:
    """Index le plus utile. Mango n'en emploie qu'un par requête."""
    if criteres["portee"] in ("miens", "prives"):
        return "type-proprietaire"
    if criteres["accord"] == "tous" or len(_voulus(criteres)) == 1:
        if criteres["code"]:
            return "type-code"
        if len(criteres["support"]) == 1:
            return "type-support"
        if (criteres["annee_min"], criteres["annee_max"]) != (None, None):
            return "type-annee"
    return "type-titre"


def trier(documents: list[dict[str, Any]], tri: str) -> None:
    """Trie sur place. À égalité, l'ordre des titres est gardé."""
    documents.sort(key=lambda document: document["recherche"]["titre"])
    if tri == "ajout":
        documents.sort(key=lambda document: document["cree_le"], reverse=True)
    elif tri != "titre":
        sens = -1 if tri == "annee_desc" else 1
        documents.sort(
            key=lambda d: (d["annee"] is None, sens * (d["annee"] or 0)),
        )


def pistes_trouvees(document: dict[str, Any], texte: str) -> list[str]:
    """Pistes qui répondent au critère, pour les citer dans les résultats."""
    if not texte:
        return []
    attendu = re.compile(motif(texte))
    return [p for p in document["details"].get("pistes", []) if attendu.search(mots(p))]
