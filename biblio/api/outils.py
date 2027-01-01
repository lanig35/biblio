"""Réglages communs aux ressources de l'API."""

from flask_smorest import Blueprint as BlueprintSmorest
from marshmallow import fields
from webargs.flaskparser import FlaskParser

fields.Field.default_error_messages |= {
    "required": "Ce champ est obligatoire.",
    "null": "Ce champ ne peut pas être vide.",
}
fields.String.default_error_messages |= {"invalid": "Texte attendu."}


class Lecteur(FlaskParser):
    """Répond 400, et non 422, à une saisie invalide."""

    DEFAULT_VALIDATION_STATUS = 400


class Blueprint(BlueprintSmorest):
    """Blueprint des ressources de Biblio."""

    ARGUMENTS_PARSER = Lecteur()
