"""Formulaire d'un document : lecture, réaffichage et comparaison."""

from typing import Any

from werkzeug.datastructures import MultiDict

from ..supports import Sorte

# Champs simples propres à chaque sorte. Pistes et saisons sont traitées à part.
DETAILS = {
    "livre": ("pages", "langue_origine", "resume"),
    "bd": ("serie", "tome"),
    "cd": (),
    "disque": ("format",),
    "film": ("synopsis", "duree", "zone"),
    "serie": ("synopsis", "zone"),
}
SAISON = ("numero", "annee", "episodes")

Saisie = dict[str, Any]


def lire(formulaire: MultiDict[str, str], sorte: Sorte) -> Saisie:
    """Traduit le formulaire dans la forme attendue par `DocumentSchema`.

    Une ligne de créateur sans nom et une ligne de saison vide sont ignorées.
    """
    details: Saisie = {
        nom: formulaire.get(f"details-{nom}", "") for nom in DETAILS[sorte.cle]
    }
    if "format" in details:
        details["format"] = details["format"] or None
    if sorte.contenu:
        details["contenu"] = sorte.contenu
    if sorte.cle in ("cd", "disque"):
        lignes = formulaire.get("details-pistes", "").splitlines()
        details["pistes"] = [ligne for ligne in lignes if ligne.strip()]
    if sorte.cle == "serie":
        colonnes = (formulaire.getlist(f"saison-{nom}") for nom in SAISON)
        details["saisons"] = [
            dict(zip(SAISON, valeurs, strict=True))
            for valeurs in zip(*colonnes, strict=False)
            if any(valeur.strip() for valeur in valeurs)
        ]
    createurs = zip(
        formulaire.getlist("createur-nom"),
        formulaire.getlist("createur-role"),
        strict=False,
    )
    return {
        "support": sorte.support,
        "titre": formulaire.get("titre", ""),
        "createurs": [
            {"nom": nom, "role": role} for nom, role in createurs if nom.strip()
        ],
        "annee": formulaire.get("annee", ""),
        "editeur": formulaire.get("editeur", ""),
        "code": formulaire.get("code", ""),
        "genres": [
            g.strip() for g in formulaire.get("genres", "").split(",") if g.strip()
        ],
        "prive": "prive" in formulaire,
        "details": details,
    }


def depuis(document: dict[str, Any]) -> Saisie:
    """Saisie correspondant à un document enregistré."""
    champs = (
        "support",
        "titre",
        "createurs",
        "annee",
        "editeur",
        "code",
        "genres",
        "prive",
        "details",
    )
    return {champ: document[champ] for champ in champs}


def _messages(erreurs: Any) -> list[str]:
    """Messages sans leur position, chacun une seule fois."""
    if isinstance(erreurs, str):
        return [erreurs]
    suite = erreurs.values() if isinstance(erreurs, dict) else erreurs
    trouves = (message for element in suite for message in _messages(element))
    return list(dict.fromkeys(trouves))


def aplatir(erreurs: dict[str, Any]) -> dict[str, list[str]]:
    """Messages par champ de la page : `titre`, `details-pages`…"""
    resultat = {}
    for champ, contenu in erreurs.items():
        if champ == "details" and isinstance(contenu, dict):
            for nom, messages in contenu.items():
                resultat[f"details-{nom}"] = _messages(messages)
        else:
            resultat[champ] = _messages(contenu)
    return resultat


def libelles(sorte: Sorte) -> dict[str, str]:
    """Nom de chaque champ, pour la liste des corrections."""
    return {
        "titre": "titre",
        "createurs": "créateurs",
        "annee": "année",
        "editeur": sorte.editeur.lower(),
        "code": sorte.code if sorte.code == "ISBN" else sorte.code.lower(),
        "genres": "genres",
        "prive": "visibilité",
        "details-pages": "pages",
        "details-langue_origine": "langue d'origine",
        "details-resume": "résumé",
        "details-serie": "série",
        "details-tome": "tome",
        "details-pistes": "pistes",
        "details-format": "format",
        "details-synopsis": "synopsis",
        "details-duree": "durée",
        "details-zone": "zone",
        "details-saisons": "saisons",
    }


def _textes(champs: dict[str, Any]) -> dict[str, str]:
    """Valeur lisible de chaque champ."""
    textes = {
        "titre": champs["titre"],
        "annee": str(champs["annee"] or ""),
        "editeur": champs["editeur"],
        "code": champs["code"],
        "genres": ", ".join(champs["genres"]),
        "prive": "privé" if champs["prive"] else "visible par tous",
        "createurs": ", ".join(
            f"{c['nom']} ({c['role']})" for c in champs["createurs"]
        ),
    }
    for nom, valeur in champs["details"].items():
        if nom == "pistes":
            valeur = " / ".join(valeur)
        elif nom == "saisons":
            valeur = ", ".join(
                f"saison {s['numero']}"
                f" ({s['annee'] or 'sans année'}, {s['episodes'] or '?'} épisodes)"
                for s in valeur
            )
        textes[f"details-{nom}"] = str(valeur)
    return textes


def ecarts(champs: dict[str, Any], document: dict[str, Any]) -> dict[str, str]:
    """Valeurs enregistrées qui diffèrent de la saisie, pour un conflit."""
    saisie, enregistre = _textes(champs), _textes(document)
    return {
        nom: enregistre.get(nom) or "aucune"
        for nom in saisie.keys() | enregistre.keys()
        if saisie.get(nom, "") != enregistre.get(nom, "")
    }
