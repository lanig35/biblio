"""Initiales et préparation des photos."""

import io
from xml.etree import ElementTree

import pytest
from PIL import Image

from biblio.avatars import PASTELS, PhotoInvalide, dessiner, initiales, preparer


def fichier(image, format_, **options):
    sortie = io.BytesIO()
    image.save(sortie, format_, **options)
    return sortie.getvalue()


@pytest.mark.parametrize(
    ("nom", "attendu"),
    [
        ("Alice Martin", "AM"),
        ("alice", "A"),
        ("Jean-Paul de La Tour", "JT"),
        ("Élodie Œuvrard", "ÉŒ"),
        ("(Alice) 2", "A2"),
        ("", "Z"),
        ("!!! ???", "Z"),
    ],
)
def test_initiales(nom, attendu):
    assert initiales(nom, "zoe") == attendu


def test_couleur_propre_a_la_personne():
    assert dessiner("Alice", "a1") != dessiner("Alice", "a2") or len(PASTELS) == 1
    fond = [f for f, _ in PASTELS if f in dessiner("Alice Martin", "alice")]
    assert fond == [f for f, _ in PASTELS if f in dessiner("Autre Nom", "alice")]


def test_dessin_valide_quel_que_soit_le_nom():
    ElementTree.fromstring(dessiner("<script> &", "<"))
    ElementTree.fromstring(dessiner("", "&"))


@pytest.mark.parametrize("format_", ["PNG", "JPEG", "WEBP"])
def test_photo_recadree(format_):
    photo = Image.open(
        io.BytesIO(preparer(fichier(Image.new("RGB", (900, 300)), format_)))
    )
    assert (photo.format, photo.size) == ("WEBP", (256, 256))


def test_photo_redressee_et_sans_metadonnees():
    image = Image.new("RGB", (200, 200), "blue")
    image.paste("red", (0, 0, 200, 100))
    exif = Image.Exif()
    exif[0x0112] = 3  # photo prise à l'envers
    exif[0x010E] = "description privée"
    resultat = preparer(fichier(image, "JPEG", exif=exif))
    photo = Image.open(io.BytesIO(resultat))
    assert b"description" not in resultat
    assert not photo.getexif()
    rouge, _, bleu = photo.convert("RGB").getpixel((128, 20))
    assert bleu > 200 > rouge


def test_transparence_conservee():
    image = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
    photo = Image.open(io.BytesIO(preparer(fichier(image, "PNG"))))
    assert photo.convert("RGBA").getpixel((10, 10))[3] == 0


@pytest.mark.parametrize(
    "contenu",
    [
        b"pas une image",
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        fichier(Image.new("RGB", (9, 9)), "GIF"),
        fichier(Image.effect_noise((400, 400), 50), "PNG")[:5000],
        fichier(Image.new("1", (8000, 8000)), "PNG"),
    ],
    ids=["texte", "svg", "gif", "tronquee", "immense"],
)
def test_photo_refusee(contenu):
    with pytest.raises(PhotoInvalide):
        preparer(contenu)
