"""Contrôle de la saisie d'un document, commun au web et à l'API."""

import unicodedata
from typing import Any

from marshmallow import (
    Schema,
    ValidationError,
    fields,
    post_load,
    validate,
    validates_schema,
)

from . import codes
from .saisie import Ligne, Nombre, SchemaStrict, Texte, longueur
from .supports import SUPPORTS, Sorte, trouver

ZONES = ("toutes", "1", "2", "3", "4", "5", "6")
FORMATS = (33, 45, 78)
ANNEE = "Écrivez l'année avec quatre chiffres, par exemple 1972."


def _annee() -> Nombre:
    return Nombre(1000, 2100, ANNEE, metadata={"example": 1972})


def _ligne(maximum: int, **options: Any) -> Ligne:
    return Ligne(load_default="", validate=longueur(maximum), **options)


def _texte() -> Texte:
    return Texte(load_default="", validate=longueur(5000))


def _liste(element: fields.Field, maximum: int) -> fields.List:
    return fields.List(
        element,
        load_default=list,
        validate=validate.Length(max=maximum, error="{max} éléments au maximum."),
    )


class CreateurSchema(SchemaStrict):
    """Personne ou groupe à l'origine de l'œuvre."""

    nom = Ligne(
        required=True,
        validate=[validate.Length(min=1, error="Indiquez un nom."), longueur(200)],
        metadata={"example": "Albert Camus"},
    )
    role = _ligne(50, metadata={"description": "Par défaut, le premier du support"})


class LivreSchema(SchemaStrict):
    """Détails d'un livre."""

    pages = Nombre(1, 99_999)
    langue_origine = _ligne(50)
    resume = _texte()


class BDSchema(SchemaStrict):
    """Détails d'une BD."""

    serie = _ligne(200)
    tome = Nombre(0, 9_999)


class CDSchema(SchemaStrict):
    """Détails d'un CD."""

    pistes = _liste(Ligne(validate=longueur(300)), 500)


class DisqueSchema(CDSchema):
    """Détails d'un disque vinyle."""

    format = fields.Integer(
        load_default=None,
        allow_none=True,
        validate=validate.OneOf(FORMATS, error="Format attendu : 33, 45 ou 78."),
    )


class _DVDSchema(SchemaStrict):
    contenu = fields.String(required=True, validate=validate.OneOf(("film", "serie")))
    synopsis = _texte()
    zone = fields.String(
        load_default="",
        validate=validate.OneOf(
            ("", *ZONES), error="Zone attendue : toutes, ou 1 à 6."
        ),
    )


class FilmSchema(_DVDSchema):
    """Détails d'un film en DVD."""

    duree = Nombre(1, 2_000, metadata={"description": "En minutes"})


class SaisonSchema(SchemaStrict):
    """Saison d'une série."""

    numero = Nombre(0, 999, "Écrivez le numéro de la saison, par exemple 1.")
    annee = _annee()
    episodes = Nombre(1, 9_999)

    @validates_schema
    def _numero_obligatoire(self, donnees: dict, **_: Any) -> None:
        if donnees["numero"] is None:
            raise ValidationError("Indiquez le numéro de la saison.", "numero")


class SerieSchema(_DVDSchema):
    """Détails d'une série en DVD."""

    saisons = _liste(fields.Nested(SaisonSchema), 200)

    @validates_schema
    def _saisons_distinctes(self, donnees: dict, **_: Any) -> None:
        numeros = [saison["numero"] for saison in donnees["saisons"]]
        if len(numeros) != len(set(numeros)):
            raise ValidationError("Une saison est indiquée deux fois.", "saisons")

    @post_load
    def _trier(self, donnees: dict, **_: Any) -> dict:
        donnees["saisons"].sort(key=lambda saison: saison["numero"])
        return donnees


DETAILS: dict[str, type[Schema]] = {
    "livre": LivreSchema,
    "bd": BDSchema,
    "cd": CDSchema,
    "disque": DisqueSchema,
    "film": FilmSchema,
    "serie": SerieSchema,
}


def _sorte(donnees: dict) -> Sorte | None:
    support = donnees.get("support")
    contenu = donnees.get("details", {}).get("contenu") if support == "dvd" else None
    return trouver(support, contenu) if isinstance(contenu, str | None) else None


def _controler_code(sorte: Sorte, code: str) -> str:
    if not code:
        return ""
    return codes.isbn(code) if sorte.code == "ISBN" else codes.code_barres(code)


class DocumentSchema(SchemaStrict):
    """Document du catalogue."""

    support = fields.String(
        required=True,
        validate=validate.OneOf(
            SUPPORTS, error=f"Support attendu : {', '.join(SUPPORTS)}."
        ),
    )
    titre = Ligne(
        required=True,
        validate=[validate.Length(min=1, error="Indiquez un titre."), longueur(300)],
        metadata={"example": "La Peste"},
    )
    createurs = _liste(fields.Nested(CreateurSchema), 50)
    annee = _annee()
    editeur = _ligne(200, metadata={"description": "Éditeur ou label"})
    code = _ligne(
        40, metadata={"description": "ISBN pour un livre ou une BD, sinon code-barres"}
    )
    genres = _liste(Ligne(validate=longueur(50)), 20)
    prive = fields.Boolean(load_default=False)
    details = fields.Dict(
        load_default=dict,
        metadata={
            "description": "Dépend du support ; `contenu` est obligatoire pour un DVD",
            "anyOf": [
                {"$ref": f"#/components/schemas/Details{cle.capitalize()}"}
                for cle in DETAILS
            ],
        },
    )

    @validates_schema(skip_on_field_errors=False)
    def _selon_le_support(self, donnees: dict, **_: Any) -> None:
        """Contrôle ce qui dépend du support, sans attendre les autres corrections."""
        if "support" not in donnees or "details" not in donnees:
            return
        sorte = _sorte(donnees)
        if sorte is None:
            message = "Précisez « film » ou « serie »."
            raise ValidationError({"details": {"contenu": [message]}})
        erreurs: dict[str, Any] = {}
        if details := DETAILS[sorte.cle]().validate(donnees["details"]):
            erreurs["details"] = details
        try:
            _controler_code(sorte, donnees.get("code", ""))
        except ValueError as erreur:
            erreurs["code"] = [str(erreur)]
        attendus = f"Rôle attendu : {', '.join(sorte.roles)}."
        roles = {
            rang: {"role": [attendus]}
            for rang, createur in enumerate(donnees.get("createurs", []))
            if createur.get("role", "") not in ("", *sorte.roles)
        }
        if roles:
            erreurs["createurs"] = roles
        if erreurs:
            raise ValidationError(erreurs)

    @post_load
    def _normaliser(self, donnees: dict, **_: Any) -> dict:
        sorte = _sorte(donnees)
        donnees["code"] = _controler_code(sorte, donnees["code"])
        donnees["details"] = {
            nom: valeur
            for nom, valeur in DETAILS[sorte.cle]().load(donnees["details"]).items()
            if valeur not in (None, "", [])
        }
        if "pistes" in donnees["details"]:
            donnees["details"]["pistes"] = list(
                filter(None, donnees["details"]["pistes"])
            )
        for createur in donnees["createurs"]:
            createur["role"] = createur["role"] or sorte.roles[0]
        # En minuscules, « Roman » et « roman » restent un seul genre.
        genres = (genre.lower() for genre in donnees["genres"] if genre)
        donnees["genres"] = list(dict.fromkeys(genres))
        return donnees


class DocumentModifieSchema(DocumentSchema):
    """Document, avec la révision que l'on modifie."""

    rev = fields.String(
        required=True,
        data_key="_rev",
        metadata={"description": "Révision lue, pour détecter un conflit"},
    )


def simplifier(texte: str) -> str:
    """Texte sans accents, majuscules ni ligatures, pour comparer et chercher."""
    texte = texte.casefold().replace("œ", "oe").replace("æ", "ae").replace("’", "'")
    decompose = unicodedata.normalize("NFKD", texte)
    sans_accents = "".join(c for c in decompose if not unicodedata.combining(c))
    return " ".join(sans_accents.split())


def mots(texte: str) -> str:
    """Mots simplifiés, séparés par une espace : « L'Été » donne « l ete »."""
    return " ".join(
        "".join(c if c.isalnum() else " " for c in simplifier(texte)).split()
    )


def texte_de_recherche(document: dict) -> dict[str, Any]:
    """Contenu du champ `recherche`, un texte par critère. Ni résumé ni synopsis."""
    details = document["details"]
    return {
        "titre": mots(document["titre"]),
        "personnes": [
            {"nom": mots(createur["nom"]), "role": createur["role"]}
            for createur in document["createurs"]
        ],
        "editeur": mots(document["editeur"]),
        "serie": mots(details.get("serie", "")),
        "pistes": [mots(piste) for piste in details.get("pistes", [])],
        "langue": mots(details.get("langue_origine", "")),
    }
