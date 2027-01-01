"""ISBN et codes-barres : contrôle, et écriture unique pour repérer les doublons."""


def _cle_ean(chiffres: str) -> str:
    """Clé de contrôle d'un code EAN ou UPC, à partir des chiffres qui la précèdent."""
    poids = (3 if rang % 2 == 0 else 1 for rang in range(len(chiffres)))
    somme = sum(int(c) * p for c, p in zip(reversed(chiffres), poids, strict=True))
    return str(-somme % 10)


def _cle_isbn10(chiffres: str) -> str:
    somme = sum(int(c) * (10 - rang) for rang, c in enumerate(chiffres))
    return "0123456789X"[-somme % 11]


def _epurer(code: str) -> str:
    return "".join(c for c in code if c not in " -\u2010\u2011\u2013").upper()


def _chiffres(texte: str) -> bool:
    return texte.isascii() and texte.isdigit()


def isbn(code: str) -> str:
    """Contrôle un ISBN et le renvoie sur 13 chiffres. Lève ValueError."""
    code = _epurer(code)
    if len(code) not in (10, 13):
        raise ValueError(
            f"Un ISBN compte 10 ou 13 caractères. Celui-ci en a {len(code)}."
        )
    corps, cle = code[:-1], code[-1]
    if not _chiffres(corps) or not (_chiffres(cle) or cle == "X"):
        raise ValueError("Un ISBN ne contient que des chiffres, et parfois un X final.")
    if len(code) == 10:
        juste = cle == _cle_isbn10(corps)
        corps = "978" + corps
    else:
        if not corps.startswith(("978", "979")):
            raise ValueError("Un ISBN de 13 chiffres commence par 978 ou 979.")
        juste = cle == _cle_ean(corps)
    if not juste:
        raise ValueError("Cet ISBN contient une erreur. Vérifiez chaque chiffre.")
    return corps + _cle_ean(corps)


def code_barres(code: str) -> str:
    """Contrôle un code-barres de 8, 12 ou 13 chiffres. Lève ValueError."""
    code = _epurer(code)
    if not _chiffres(code):
        raise ValueError("Un code-barres ne contient que des chiffres.")
    if len(code) not in (8, 12, 13):
        raise ValueError(
            f"Un code-barres compte 8, 12 ou 13 chiffres. Celui-ci en a {len(code)}."
        )
    if code[-1] != _cle_ean(code[:-1]):
        raise ValueError("Ce code-barres contient une erreur. Vérifiez chaque chiffre.")
    # Un code américain de 12 chiffres est un code de 13 qui commence par 0.
    return code.zfill(13) if len(code) == 12 else code
