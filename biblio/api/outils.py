"""Réglages communs aux ressources de l'API."""

from flask_smorest import Blueprint as BlueprintSmorest
from webargs.flaskparser import FlaskParser


class Lecteur(FlaskParser):
    """Répond 400, et non 422, à une saisie invalide."""

    DEFAULT_VALIDATION_STATUS = 400


class Blueprint(BlueprintSmorest):
    """Blueprint des ressources de Biblio."""

    ARGUMENTS_PARSER = Lecteur()
