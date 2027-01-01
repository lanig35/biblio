"""ISBN et codes-barres."""

import pytest

from biblio.codes import code_barres, isbn


@pytest.mark.parametrize(
    "code",
    ["9782070360420", "978-2-07-036042-0", "978 2 07 036042 0", "2-07-036042-3"],
)
def test_isbn_ecrit_d_une_seule_facon(code):
    assert isbn(code) == "9782070360420"


def test_isbn_termine_par_x():
    assert isbn("080442957x") == "9780804429573"


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ("978207036042", "Celui-ci en a 12"),
        ("9782070360421", "contient une erreur"),
        ("2070360421", "contient une erreur"),
        ("5099706493525", "commence par 978 ou 979"),
        ("97820703604X0", "que des chiffres"),
        ("٩782070360420", "que des chiffres"),
    ],
)
def test_isbn_refuse(code, message):
    with pytest.raises(ValueError, match=message):
        isbn(code)


def test_code_barres():
    assert code_barres("4006381333931") == "4006381333931"
    assert code_barres("0 36000 29145 2") == "0036000291452"
    assert code_barres("96385074") == "96385074"


@pytest.mark.parametrize("code", ["4006381333930", "12345", "abc", "400638133393X"])
def test_code_barres_refuse(code):
    with pytest.raises(ValueError, match="code-barres"):
        code_barres(code)
