"""Réglages communs aux ressources de l'API."""

from typing import ClassVar

from flask_smorest import Blueprint as BlueprintSmorest
from webargs.flaskparser import FlaskParser


class Lecteur(FlaskParser):
    """Répond 400, et non 422, à une saisie invalide ou à un paramètre inconnu."""

    DEFAULT_VALIDATION_STATUS = 400
    # None : le schéma décide. Sans cela, une faute de frappe dans un critère
    # renverrait tout le catalogue.
    DEFAULT_UNKNOWN_BY_LOCATION: ClassVar = {
        **FlaskParser.DEFAULT_UNKNOWN_BY_LOCATION,
        "query": None,
    }


class Blueprint(BlueprintSmorest):
    """Blueprint des ressources de Biblio."""

    ARGUMENTS_PARSER = Lecteur()
