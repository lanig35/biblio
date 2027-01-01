"""Documents fictifs mais crédibles, pour une base de démonstration.

Faker fournit les noms, les dates, les codes et les textes. Ses titres n'ont pas
de sens : ils sont composés ici. Chaque fiche passe par le même contrôle qu'une saisie.
"""

import re
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from faker import Faker

from .couchdb import ClientCouchDB, Document
from .documents import PREFIXE
from .fiches import DocumentSchema, texte_de_recherche
from .journal import evenement
from .supports import SORTES, Sorte

NOM_BASE = re.compile(r"biblio_demo[a-z0-9_]*")
PROPRIETAIRES = ("demo_camille", "demo_karim", "demo_lea")
TAILLE_LOT = 500

# Part de chaque sorte dans le catalogue, en pourcentage.
PARTS = {"livre": 35, "bd": 20, "cd": 15, "disque": 10, "film": 14, "serie": 6}
PART_PRIVES = 10
PART_DOUBLONS = 3

DEBUTS = (
    "Le Secret",
    "La Mémoire",
    "L'Ombre",
    "Le Silence",
    "La Promesse",
    "Le Jardin",
    "Les Carnets",
    "La Maison",
    "Le Voyage",
    "Les Héritiers",
    "La Nuit",
    "L'Été",
    "Le Dernier Hiver",
    "La Lettre",
    "L'Affaire",
    "Le Cœur",
    "Les Fantômes",
    "L'Énigme",
    "La Chanson",
    "Les Enfants",
    "Le Temps",
    "La Traversée",
    "L'Éveil",
    "Les Saisons",
)
SUITES = (
    "du phare",
    "de la rivière",
    "des collines",
    "de minuit",
    "du vieux port",
    "des oubliés",
    "de verre",
    "sous la neige",
    "du marais",
    "des étoiles",
    "de l'île",
    "au bord du monde",
    "des forêts",
    "du naufrage",
    "de la gare",
    "sans retour",
    "des hirondelles",
    "de l'aube",
    "du désert",
    "de la falaise",
    "en automne",
    "des marées",
    "du moulin",
    "de l'orage",
)
GROUPES = (
    "Les Ardoises",
    "Nuit Blanche",
    "Les Frères Cobalt",
    "Marée Haute",
    "Quartier Nord",
    "Les Papillons de Fer",
    "Café Lunaire",
    "Ligne Douze",
    "Les Cousins d'Ailleurs",
    "Radio Brume",
)
GENRES = {
    "livre": ("roman", "policier", "science-fiction", "essai", "histoire", "poésie"),
    "bd": ("aventure", "humour", "fantastique", "historique", "manga", "jeunesse"),
    "cd": ("jazz", "chanson", "classique", "rock", "électro", "musique du monde"),
    "disque": ("rock", "chanson", "jazz", "blues", "soul", "classique"),
    "film": ("comédie", "drame", "documentaire", "thriller", "animation", "western"),
    "serie": ("policier", "comédie", "drame", "fantastique", "historique"),
}
# Première année possible : CD en 1982, et DVD de films plus anciens.
DEPUIS = {
    "livre": 1920,
    "bd": 1950,
    "cd": 1982,
    "disque": 1930,
    "film": 1935,
    "serie": 1965,
}
LANGUES = ("anglais", "espagnol", "italien", "allemand", "japonais", "russe")


def _de(nom: str) -> str:
    """« de Paul », mais « d'Élise »."""
    voyelle = nom[0].lower() in "aeiouyhéèêëàâîïôöûü"
    return f"d'{nom}" if voyelle else f"de {nom}"


class Generateur:
    """Invente des documents. Une même graine redonne les mêmes."""

    def __init__(
        self, graine: int, comptes: Sequence[str], maintenant: datetime | None = None
    ) -> None:
        self._faker = Faker("fr_FR")
        self._faker.seed_instance(graine)
        self._hasard = self._faker.random
        self._comptes = [*comptes, *PROPRIETAIRES]
        self._maintenant = maintenant or datetime.now(UTC)
        self._schema = DocumentSchema()
        self._personnes: list[str] = []
        self._series: list[dict[str, Any]] = []

    def documents(self, nombre: int) -> Iterator[Document]:
        """Documents prêts à être enregistrés."""
        fiches: list[dict[str, Any]] = []
        for _ in range(nombre):
            if fiches and self._chance(PART_DOUBLONS):
                # La même œuvre, possédée par deux personnes.
                fiche = self._hasard.choice(fiches)
            else:
                (cle,) = self._hasard.choices(list(PARTS), list(PARTS.values()))
                fiche = self._fiche(SORTES[cle])
                fiches.append(fiche)
            yield self._document({**fiche, "prive": self._chance(PART_PRIVES)})

    def _chance(self, pourcentage: int) -> bool:
        return self._hasard.randrange(100) < pourcentage

    def _document(self, fiche: dict[str, Any]) -> Document:
        ajout = self._maintenant - timedelta(
            seconds=self._hasard.randrange(3 * 365 * 86_400)
        )
        modification = ajout
        if self._chance(20):
            modification += (self._maintenant - ajout) * self._hasard.random()
        cle = f"{self._hasard.getrandbits(128):032x}"
        document = {
            "_id": PREFIXE + cle,
            "type": "document",
            **self._schema.load(fiche),
            "proprietaire": self._hasard.choice(self._comptes),
            "cree_le": f"{ajout:%Y-%m-%dT%H:%M:%SZ}",
            "modifie_le": f"{modification:%Y-%m-%dT%H:%M:%SZ}",
        }
        document["recherche"] = texte_de_recherche(document)
        return document

    def _fiche(self, sorte: Sorte) -> dict[str, Any]:
        """Saisie complète. Une partie des champs facultatifs reste vide."""
        annee = self._annee(sorte)
        fiche = {
            "support": sorte.support,
            "titre": self._titre(),
            "createurs": self._createurs(sorte),
            "annee": annee if self._chance(90) else None,
            "editeur": self._editeur(sorte) if self._chance(80) else "",
            "code": self._code(sorte, annee) if self._chance(75) else "",
            "genres": self._genres(sorte),
        }
        details = getattr(self, f"_details_{sorte.cle}")(fiche, annee)
        return {**fiche, "details": details}

    def _annee(self, sorte: Sorte) -> int:
        # La plus récente de deux années : un catalogue a peu d'œuvres très anciennes.
        derniere = self._maintenant.year
        tirages = [self._hasard.randint(DEPUIS[sorte.cle], derniere) for _ in range(2)]
        return max(tirages)

    def _titre(self) -> str:
        debut = self._hasard.choice(DEBUTS)
        if self._chance(25):
            return f"{debut} {_de(self._faker.first_name())}"
        return f"{debut} {self._hasard.choice(SUITES)}"

    def _personne(self) -> str:
        """Nom, parfois déjà utilisé : une même personne a plusieurs œuvres."""
        if self._personnes and self._chance(50):
            return self._hasard.choice(self._personnes)
        nom = f"{self._faker.first_name()} {self._faker.last_name()}"
        self._personnes.append(nom)
        return nom

    def _createurs(self, sorte: Sorte) -> list[dict[str, str]]:
        principal = self._personne()
        if sorte.support in ("cd", "disque") and self._chance(40):
            principal = self._hasard.choice(GROUPES)
        createurs = [{"nom": principal, "role": sorte.roles[0]}]
        # Le traducteur est ajouté avec la langue d'origine.
        autres = [role for role in sorte.roles[1:] if role != "traducteur"]
        for role in self._hasard.sample(autres, self._hasard.choice((0, 0, 1, 2))):
            createurs.append({"nom": self._personne(), "role": role})
        return createurs

    def _editeur(self, sorte: Sorte) -> str:
        debut = "Disques" if sorte.editeur == "Label" else "Éditions"
        return f"{debut} {self._faker.last_name()}"

    def _code(self, sorte: Sorte, annee: int) -> str:
        """Code à la clé juste, s'il existait déjà à cette date."""
        if sorte.code == "ISBN":
            return self._faker.isbn13() if annee >= 1970 else ""
        ancien = sorte.cle == "disque" and annee < 1980
        return "" if ancien else self._faker.ean13()

    def _genres(self, sorte: Sorte) -> list[str]:
        nombre = self._hasard.choice((0, 1, 1, 1, 2))
        return self._hasard.sample(GENRES[sorte.cle], nombre)

    def _texte(self) -> str:
        if self._chance(40):
            return ""
        return "\n".join(self._faker.paragraphs(self._hasard.randint(1, 3)))

    def _pistes(self, mini: int, maxi: int) -> list[str]:
        if self._chance(30):
            return []
        return [self._titre() for _ in range(self._hasard.randint(mini, maxi))]

    def _details_livre(self, fiche: dict[str, Any], _: int) -> dict[str, Any]:
        langue = "français" if self._chance(50) else ""
        if self._chance(30):
            langue = self._hasard.choice(LANGUES)
            fiche["createurs"].append({"nom": self._personne(), "role": "traducteur"})
        pages = self._hasard.randint(80, 900) if self._chance(80) else None
        return {"pages": pages, "langue_origine": langue, "resume": self._texte()}

    def _details_bd(self, fiche: dict[str, Any], _: int) -> dict[str, Any]:
        """Les tomes d'une série se suivent et gardent leurs créateurs."""
        if self._chance(25):
            return {}
        if self._series and self._chance(75):
            serie = self._hasard.choice(self._series)
        else:
            heros = self._faker.first_name()
            serie = {
                "nom": f"Les Aventures {_de(heros)}",
                "tome": 0,
                "createurs": fiche["createurs"],
                "editeur": fiche["editeur"],
                "genres": fiche["genres"],
            }
            self._series.append(serie)
        serie["tome"] += 1
        fiche.update({nom: serie[nom] for nom in ("createurs", "editeur", "genres")})
        return {"serie": serie["nom"], "tome": serie["tome"]}

    def _details_cd(self, _: dict[str, Any], __: int) -> dict[str, Any]:
        return {"pistes": self._pistes(8, 18)}

    def _details_disque(self, _: dict[str, Any], annee: int) -> dict[str, Any]:
        if annee < 1950:
            return {"format": 78, "pistes": self._pistes(2, 2)}
        if self._chance(30):
            return {"format": 45, "pistes": self._pistes(2, 4)}
        return {"format": 33, "pistes": self._pistes(8, 14)}

    def _zone(self) -> str:
        return self._hasard.choice(("", "toutes", "2", "2", "2", "1"))

    def _details_film(self, _: dict[str, Any], __: int) -> dict[str, Any]:
        return {
            "contenu": "film",
            "synopsis": self._texte(),
            "duree": self._hasard.randint(70, 200) if self._chance(80) else None,
            "zone": self._zone(),
        }

    def _details_serie(self, _: dict[str, Any], annee: int) -> dict[str, Any]:
        """Saisons possédées : il peut en manquer."""
        nombre = min(self._hasard.randint(1, 8), self._maintenant.year - annee + 1)
        saisons = [
            {
                "numero": rang + 1,
                "annee": annee + rang,
                "episodes": self._hasard.randint(6, 24),
            }
            for rang in range(nombre)
            if self._chance(85)
        ]
        return {
            "contenu": "serie",
            "synopsis": self._texte(),
            "zone": self._zone(),
            "saisons": saisons,
        }


def remplir(
    client: ClientCouchDB, base: str, nombre: int, graine: int, comptes: Sequence[str]
) -> int:
    """Ajoute `nombre` documents fictifs, par lots. Renvoie combien sont refusés.

    Un document est refusé s'il existe déjà : même graine utilisée deux fois.
    """
    refuses = 0
    lot: list[Document] = []
    for document in Generateur(graine, comptes).documents(nombre):
        lot.append(document)
        if len(lot) == TAILLE_LOT:
            refuses += len(client.ecrire_lot(base, lot))
            lot = []
    if lot:
        refuses += len(client.ecrire_lot(base, lot))
    evenement(
        "base.remplie",
        "Documents de démonstration ajoutés",
        base=base,
        documents=nombre - refuses,
    )
    return refuses
