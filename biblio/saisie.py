"""Contrôle des saisies, commun aux formulaires et à l'API."""

from marshmallow import Schema, ValidationError, fields, validate

fields.Field.default_error_messages |= {
    "required": "Ce champ est obligatoire.",
    "null": "Ce champ ne peut pas être vide.",
}
fields.String.default_error_messages |= {"invalid": "Texte attendu."}


class SaisieInvalide(Exception):
    """Champs refusés, avec les messages de chacun."""

    def __init__(self, erreurs: dict[str, list[str]]) -> None:
        super().__init__("Saisie invalide.")
        self.erreurs = erreurs


class Ligne(fields.String):
    """Texte d'une seule ligne, sans espaces superflus."""

    def _deserialize(self, value, attr, data, **kwargs):
        texte = " ".join(super()._deserialize(value, attr, data, **kwargs).split())
        if not texte.isprintable():
            raise ValidationError("Ce texte contient un caractère non autorisé.")
        return texte


def longueur(maximum: int) -> validate.Length:
    """Longueur maximale d'un texte."""
    return validate.Length(max=maximum, error="{max} caractères au maximum.")


def controler(schema: Schema, donnees: dict[str, str]) -> dict:
    """Contrôle un formulaire. Lève `SaisieInvalide`."""
    try:
        return schema.load(donnees)
    except ValidationError as erreur:
        raise SaisieInvalide(erreur.messages) from erreur
