"""Avatars : photo choisie, ou initiales sur un fond pastel."""

import hashlib
import io

from markupsafe import escape
from PIL import Image, ImageOps, UnidentifiedImageError

COTE = 256
TYPE_PHOTO = "image/webp"
PIXELS_MAXIMUM = 50_000_000

# Fond et texte des couleurs du thème, à l'identique de theme.css.
PASTELS = (
    ("#d5daf6", "#333b70"),
    ("#c9e8da", "#1f4d3a"),
    ("#fbddc8", "#6b3a17"),
    ("#f3d0de", "#742744"),
    ("#f5e8b0", "#574510"),
)


class PhotoInvalide(ValueError):
    """Fichier inutilisable comme photo."""


def initiales(nom: str, identifiant: str) -> str:
    """Première lettre du premier et du dernier mot, sinon de l'identifiant."""
    lettres = [
        next((lettre for lettre in mot if lettre.isalnum()), "") for mot in nom.split()
    ]
    lettres = [lettre for lettre in lettres if lettre]
    if not lettres:
        return identifiant[:1].upper()
    return (lettres[0] + (lettres[-1] if len(lettres) > 1 else "")).upper()


def dessiner(nom: str, identifiant: str) -> str:
    """Image SVG des initiales. Chaque personne garde sa couleur."""
    empreinte = hashlib.sha256(identifiant.encode()).digest()
    fond, texte = PASTELS[empreinte[0] % len(PASTELS)]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {COTE} {COTE}">'
        f'<rect width="{COTE}" height="{COTE}" fill="{fond}"/>'
        f'<text x="50%" y="50%" dy=".35em" text-anchor="middle" fill="{texte}" '
        'font-family="system-ui, sans-serif" font-size="104" font-weight="600">'
        f"{escape(initiales(nom, identifiant))}</text></svg>"
    )


def preparer(contenu: bytes) -> bytes:
    """Recadre la photo au carré, la réduit et l'enregistre en WebP.

    Réenregistrer l'image retire aussi ses métadonnées, dont le lieu de prise de vue.
    """
    try:
        with Image.open(io.BytesIO(contenu), formats=("PNG", "JPEG", "WEBP")) as image:
            # Les dimensions sont connues avant de décoder : un petit fichier peut
            # contenir une image immense.
            if image.width * image.height > PIXELS_MAXIMUM:
                raise PhotoInvalide("Cette photo a trop de pixels. Réduisez-la.")
            image.draft("RGB", (COTE * 2, COTE * 2))
            transparente = image.has_transparency_data
            photo = ImageOps.exif_transpose(image)
            photo = photo.convert("RGBA" if transparente else "RGB")
            photo = ImageOps.fit(photo, (COTE, COTE))
    except PhotoInvalide:
        raise
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        SyntaxError,
        ValueError,
    ) as erreur:
        raise PhotoInvalide(
            "Ce fichier n'est pas une photo PNG, JPEG ou WebP lisible."
        ) from erreur
    sortie = io.BytesIO()
    photo.save(sortie, "WEBP", quality=85, exif=b"", icc_profile=b"", xmp=b"")
    return sortie.getvalue()
