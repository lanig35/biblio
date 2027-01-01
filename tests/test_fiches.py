"""Contrôle de la saisie d'un document."""

import pytest

from biblio.fiches import DocumentSchema, mots, simplifier, texte_de_recherche

SERIE = {"support": "dvd", "titre": "S", "details": {"contenu": "serie"}}


def charger(**champs):
    return DocumentSchema().load({"support": "livre", "titre": "T", **champs})


def erreurs(**champs):
    return DocumentSchema().validate({"support": "livre", "titre": "T", **champs})


@pytest.mark.parametrize(
    ("support", "details"),
    [
        ("livre", {"pages": 280, "langue_origine": "français", "resume": "Un\ndeux"}),
        ("bd", {"serie": "Persepolis", "tome": 0}),
        ("cd", {"pistes": ["So What", "All Blues"]}),
        ("disque", {"format": 33, "pistes": ["A"]}),
        ("dvd", {"contenu": "film", "duree": 83, "zone": "2", "synopsis": "S"}),
        (
            "dvd",
            {
                "contenu": "serie",
                "saisons": [{"numero": 1, "annee": 2015, "episodes": 10}],
            },
        ),
    ],
)
def test_details_de_chaque_support(support, details):
    assert charger(support=support, details=details)["details"] == details


def test_seul_le_titre_est_obligatoire():
    assert charger(titre=" La  Peste ") == {
        "support": "livre",
        "titre": "La Peste",
        "createurs": [],
        "annee": None,
        "editeur": "",
        "code": "",
        "genres": [],
        "prive": False,
        "details": {},
    }


def test_normalisation():
    document = charger(
        createurs=[{"nom": "Albert Camus"}, {"nom": "X", "role": "traducteur"}],
        genres=["Roman", "roman", " Conte "],
        details={"pages": "", "resume": " "},
    )
    assert [c["role"] for c in document["createurs"]] == ["auteur", "traducteur"]
    assert document["genres"] == ["roman", "conte"]
    assert document["details"] == {}


@pytest.mark.parametrize(
    ("champs", "attendu"),
    [
        ({"titre": " "}, {"titre"}),
        ({"support": "vhs"}, {"support"}),
        ({"annee": 19722}, {"annee"}),
        ({"annee": 1972.5}, {"annee"}),
        ({"code": "123"}, {"code"}),
        ({"createurs": [{"nom": "A", "role": "acteur"}]}, {"createurs"}),
        ({"createurs": [{"role": "auteur"}, 3]}, {"createurs"}),
        ({"genres": ["x"] * 21}, {"genres"}),
        ({"details": {"tome": 1}}, {"details"}),
        ({"details": {"pages": 0}}, {"details"}),
        ({"details": []}, {"details"}),
        ({"proprietaire": "bob"}, {"proprietaire"}),
        ({"support": "dvd"}, {"details"}),
        ({"support": "disque", "details": {"format": 16}}, {"details"}),
    ],
)
def test_refus(champs, attendu):
    assert set(erreurs(**champs)) == attendu


def test_toutes_les_erreurs_d_un_coup():
    trouvees = erreurs(titre="", annee="72", code="1", details={"pages": "x"})
    assert set(trouvees) == {"titre", "annee", "code", "details"}


def test_saisons():
    saisons = [{"numero": 2}, {"numero": "1", "annee": ""}]
    details = {"contenu": "serie", "saisons": saisons}
    triees = charger(support="dvd", details=details)["details"]["saisons"]
    assert [saison["numero"] for saison in triees] == [1, 2]
    for refusees in ([{"numero": 1}, {"numero": 1}], [{"numero": "", "annee": 2015}]):
        details["saisons"] = refusees
        assert "saisons" in erreurs(support="dvd", details=details)["details"]


def test_simplifier():
    assert simplifier("  L’Œuvre  ÉTÉ\n") == "l'oeuvre ete"


def test_mots():
    assert mots("L’Après-guerre : nº 2 (.*)") == "l apres guerre no 2"


def test_recherche_sans_resume_ni_synopsis():
    cd = charger(
        support="cd",
        titre="Été",
        createurs=[{"nom": "Zoé"}],
        genres=["Jazz"],
        details={"pistes": ["Piste Un"]},
    )
    assert texte_de_recherche(cd) == {
        "titre": "ete",
        "personnes": [{"nom": "zoe", "role": "interprète"}],
        "editeur": "",
        "serie": "",
        "pistes": ["piste un"],
        "langue": "",
    }
    livre = charger(details={"resume": "secret"})
    assert "secret" not in str(texte_de_recherche(livre))
