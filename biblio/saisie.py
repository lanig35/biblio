"""Contrôle des saisies, commun aux formulaires et à l'API."""

from marshmallow import Schema, ValidationError, fields, validate

fields.Field.default_error_messages |= {
    "required": "Ce champ est obligatoire.",
    "null": "Ce champ ne peut pas être vide.",
}
fields.String.default_error_messages |= {"invalid": "Texte attendu."}
fields.Integer.default_error_messages |= {"invalid": "Écrivez un nombre entier."}
fields.Boolean.default_error_messages |= {"invalid": "Vrai ou faux attendu."}
fields.List.default_error_messages |= {"invalid": "Liste attendue."}
fields.Dict.default_error_messages |= {"invalid": "Objet attendu."}


class SchemaStrict(Schema):
    """Schéma qui refuse les champs inconnus, en français."""

    error_messages = {"unknown": "Champ inconnu.", "type": "Objet attendu."}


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


class Texte(fields.String):
    """Texte de plusieurs lignes."""

    def _deserialize(self, value, attr, data, **kwargs):
        lignes = super()._deserialize(value, attr, data, **kwargs).splitlines()
        if not all(ligne.replace("\t", " ").isprintable() for ligne in lignes):
            raise ValidationError("Ce texte contient un caractère non autorisé.")
        return "\n".join(ligne.rstrip() for ligne in lignes).strip()


class Bornes(validate.Range):
    """Limites d'un nombre facultatif."""

    def __call__(self, value):
        return value if value is None else super().__call__(value)


class Nombre(fields.Integer):
    """Nombre entier facultatif. Un champ de formulaire vide vaut None."""

    def __init__(self, mini: int, maxi: int, message: str | None = None, **options):
        message = message or f"Écrivez un nombre de {mini} à {maxi}."
        super().__init__(
            load_default=None,
            allow_none=True,
            validate=Bornes(mini, maxi, error=message),
            error_messages={"invalid": message},
            **options,
        )

    def _deserialize(self, value, attr, data, **kwargs):
        if isinstance(value, str) and not value.strip():
            return None
        if isinstance(value, bool | float):
            raise self.make_error("invalid", input=value)
        return super()._deserialize(value, attr, data, **kwargs)


def longueur(maximum: int) -> validate.Length:
    """Longueur maximale d'un texte."""
    return validate.Length(max=maximum, error="{max} caractères au maximum.")


def controler(schema: Schema, donnees: dict[str, str]) -> dict:
    """Contrôle un formulaire. Lève `SaisieInvalide`."""
    try:
        return schema.load(donnees)
    except ValidationError as erreur:
        raise SaisieInvalide(erreur.messages) from erreur
