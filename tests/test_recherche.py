"""Recherche simple et avancée : critères, visibilité, API et pages."""

import json
import re

import pytest

from biblio import recherche
from biblio.couchdb import ClientCouchDB
from biblio.saisie import SaisieInvalide, controler

API = "/api/v1/documents"


def criteres(**choisis):
    return controler(recherche.RechercheSchema(), choisis)


def personne(nom, role):
    return {"nom": nom, "role": role}


CATALOGUE = (
    {
        "support": "livre",
        "titre": "La Peste",
        "createurs": [personne("Albert Camus", "auteur")],
        "annee": 1947,
        "editeur": "Gallimard",
        "code": "9782070360420",
        "genres": ["roman"],
        "details": {"pages": 280, "langue_origine": "français"},
    },
    {
        "support": "livre",
        "titre": "Caligula",
        "createurs": [personne("Albert Camus", "auteur")],
        "annee": 1944,
        "genres": ["théâtre"],
    },
    {
        "support": "livre",
        "titre": "Stardust",
        "createurs": [personne("Neil Gaiman", "auteur")],
        "genres": ["roman", "fantastique"],
        "details": {"pages": 90, "langue_origine": "anglais"},
    },
    {
        "support": "bd",
        "titre": "L'Étoile mystérieuse",
        "createurs": [personne("Hergé", "scénariste")],
        "annee": 1942,
        "details": {"serie": "Tintin", "tome": 10},
    },
    {
        "support": "cd",
        "titre": "Moon Safari",
        "createurs": [personne("Air", "interprète")],
        "annee": 1998,
        "details": {"pistes": ["Kelly Watch the Stars", "New Star in the Sky"]},
    },
    {
        "support": "disque",
        "titre": "Comic Strip",
        "createurs": [
            personne("Brigitte Bardot", "interprète"),
            personne("Serge Gainsbourg", "compositeur"),
        ],
        "annee": 1968,
        "genres": ["chanson"],
        "details": {"format": 45},
    },
    {
        "support": "dvd",
        "titre": "Gainsbourg, vie héroïque",
        "createurs": [personne("Joann Sfar", "réalisateur")],
        "annee": 2010,
        "details": {"contenu": "film", "duree": 130, "zone": "2"},
    },
)


# Critères, et titres attendus. Rejoués sur un vrai CouchDB dans tests/integration.
CAS = [
    ({"q": "camus"}, ["Caligula", "La Peste"]),
    ({"q": "CAMUS peste"}, ["La Peste"]),
    ({"q": "star"}, ["Stardust"]),
    ({"q": "dust"}, []),
    ({"q": "etoile"}, ["L'Étoile mystérieuse"]),
    ({"q": "l’étoile"}, ["L'Étoile mystérieuse"]),
    ({"q": "gainsbourg"}, ["Comic Strip", "Gainsbourg, vie héroïque"]),
    ({"titre": "gainsbourg"}, ["Gainsbourg, vie héroïque"]),
    ({"personne": "gainsbourg", "role": "compositeur"}, ["Comic Strip"]),
    ({"personne": "gainsbourg", "role": "interprète"}, []),
    ({"role": "réalisateur"}, ["Gainsbourg, vie héroïque"]),
    ({"piste": "star sky"}, ["Moon Safari"]),
    ({"piste": "kelly sky"}, []),
    ({"editeur": "galli"}, ["La Peste"]),
    ({"serie": "tintin", "tome_min": 10, "tome_max": 10}, ["L'Étoile mystérieuse"]),
    ({"code": "2-07-036042-3"}, ["La Peste"]),
    ({"support": ["cd", "disque"]}, ["Comic Strip", "Moon Safari"]),
    ({"genre": ["Roman", "théâtre"]}, ["Caligula", "La Peste", "Stardust"]),
    ({"genre": ["roman", "fantastique"], "genre_accord": "tous"}, ["Stardust"]),
    ({"support": "livre", "genre_sans": "roman"}, ["Caligula"]),
    ({"support": "livre", "titre_sans": "peste cali"}, ["Stardust"]),
    ({"annee_max": 1944}, ["Caligula", "L'Étoile mystérieuse"]),
    ({"annee_min": 1998}, ["Gainsbourg, vie héroïque", "Moon Safari"]),
    ({"pages_min": 100}, ["La Peste"]),
    ({"duree_min": 100, "zone": "2"}, ["Gainsbourg, vie héroïque"]),
    ({"format": "45"}, ["Comic Strip"]),
    ({"langue": "ang"}, ["Stardust"]),
    ({"sans": "annee"}, ["Stardust"]),
    ({"sans": ["code", "genre"], "support": "cd"}, ["Moon Safari"]),
    ({"titre": "star", "piste": "star"}, []),
    (
        {"titre": "star", "piste": "star", "accord": "un"},
        ["Moon Safari", "Stardust"],
    ),
    (
        {"q": "camus peste", "piste": "star", "accord": "un", "titre_sans": "moon"},
        ["La Peste"],
    ),
]


@pytest.fixture
def catalogue(alice):
    for corps in CATALOGUE:
        assert alice.post(API, json=corps).status_code == 201
    return alice


def titres(client, **parametres):
    reponse = client.get(API, query_string=parametres)
    assert reponse.status_code == 200, reponse.text
    return [document["titre"] for document in reponse.json["documents"]]


# Critères


@pytest.mark.parametrize(("parametres", "attendus"), CAS)
def test_criteres(catalogue, parametres, attendus):
    assert titres(catalogue, **parametres) == attendus


@pytest.mark.parametrize("texte", ["camus", "gainsbourg", "l etoile", "a", "peste zz"])
def test_vue_et_mango_trouvent_la_meme_chose(catalogue, base, texte):
    """`q` seul passe par la vue ; avec un autre critère, par Mango."""
    avant = len(base.requetes)
    par_la_vue = titres(catalogue, q=texte)
    assert len(base.requetes) == avant
    assert titres(catalogue, q=texte, annee_max=2100, sans="annee", accord="un")
    par_mango = titres(
        catalogue, q=texte, support=["livre", "bd", "cd", "disque", "dvd"]
    )
    assert par_mango == par_la_vue


def test_tris(catalogue, base):
    for rang, document in enumerate(base.documents.values()):
        document["cree_le"] = f"2027-01-0{rang + 1}T00:00:00Z"
    croissant = titres(catalogue, tri="annee")
    assert croissant[:2] == ["L'Étoile mystérieuse", "Caligula"]
    decroissant = titres(catalogue, tri="annee_desc")
    assert decroissant[:2] == ["Gainsbourg, vie héroïque", "Moon Safari"]
    # Sans année : à la fin dans les deux sens.
    assert croissant[-1] == decroissant[-1] == "Stardust"
    assert titres(catalogue, tri="ajout")[0] == "Gainsbourg, vie héroïque"


@pytest.mark.parametrize(
    "parametres",
    [
        {"annee_min": "1990", "annee_max": "1980"},
        {"annee_min": "hier"},
        {"code": "123"},
        {"titre": "!?"},
        {"q": "a b c d e f g h i j k"},
        {"support": ["livre", "vhs"]},
        {"role": "pilote"},
        {"tri": "note"},
        {"titree": "peste"},
    ],
)
def test_criteres_refuses(alice, parametres):
    reponse = alice.get(API, query_string=parametres)
    assert reponse.status_code == 400
    assert set(reponse.json["errors"]["query"]) <= set(parametres)


@pytest.mark.parametrize("texte", [".*", "a|b", "x)(", "\\", "$ne"])
def test_aucun_caractere_actif_dans_le_motif(texte):
    """Le texte saisi ne peut pas ajouter d'expression régulière."""
    assert re.fullmatch(r"\^?((\(\?=\.\*)?\(\^\| \)\w+\)?)*", recherche.motif(texte))


@pytest.mark.parametrize(
    ("choix", "index"),
    [
        ({"support": "livre"}, "type-support"),
        ({"support": "livre", "portee": "miens"}, "type-proprietaire"),
        ({"support": ["livre", "bd"], "annee_min": 1990}, "type-annee"),
        ({"support": "livre", "titre": "a", "accord": "un"}, "type-titre"),
        ({"titre": "a"}, "type-titre"),
    ],
)
def test_index_choisi(choix, index):
    if isinstance(choix.get("support"), str):
        choix = {**choix, "support": [choix["support"]]}
    assert recherche.index(criteres(**choix)) == index


# Visibilité


@pytest.mark.parametrize("roles", [(), ("biblio_admin",)])
def test_document_prive_jamais_trouve(en_tant_que, roles):
    """Ni « au moins un », ni une exclusion, ni la portée ne le révèlent."""
    alice = en_tant_que("alice")
    corps = {"support": "livre", "titre": "Journal intime", "prive": True}
    corps |= {"genres": ["secret"], "createurs": [personne("Alice", "auteur")]}
    alice.post(API, json=corps)
    assert titres(alice, q="journal") == ["Journal intime"]
    assert titres(alice, portee="prives") == ["Journal intime"]

    client = en_tant_que("bob", *roles)
    for parametres in (
        {"q": "journal"},
        {"q": "alice"},
        {"titre": "journal"},
        {"titre": "journal", "support": "livre", "accord": "un"},
        {"titre_sans": "zzz"},
        {"genre": "secret"},
        {"portee": "prives"},
        {"portee": "miens"},
        {"portee": "communs"},
        {"sans": "annee"},
        {"tri": "ajout"},
    ):
        reponse = client.get(API, query_string=parametres).json
        assert (reponse["total"], reponse["documents"]) == (0, []), parametres
        page = client.get("/", query_string=parametres).text
        assert "Journal intime" not in page
    assert client.get("/api/v1/genres").json == []
    assert "secret" not in client.get("/recherche").text


def test_document_devenu_prive_entre_temps(en_tant_que, base, monkeypatch):
    """Entre la recherche et la lecture des documents de la page."""
    en_tant_que("alice").post(API, json={"support": "livre", "titre": "Commun"})
    bob = en_tant_que("bob")
    (document,) = base.documents.values()
    lire = ClientCouchDB.lire_plusieurs

    def cacher(*arguments):
        document["prive"] = True
        return lire(*arguments)

    monkeypatch.setattr(ClientCouchDB, "lire_plusieurs", cacher)
    assert bob.get(API, query_string={"q": "commun"}).json["documents"] == []


def test_recherche_journalisee_sans_le_texte(catalogue, caplog):
    caplog.set_level("DEBUG", logger="biblio")
    titres(catalogue, titre="confidentiel", genre="roman")
    (trace,) = [r for r in caplog.records if r.evenement == "catalogue.cherche"]
    assert trace.champs["criteres"] == "titre,genre"
    assert "confidentiel" not in caplog.text
    assert "roman" not in str(trace.champs)


# API


def test_parcourir_par_les_liens(catalogue):
    adresse, vus = f"{API}?support=livre&support=bd&taille=3&titre_sans=xyz", []
    nombre = 0
    while adresse:
        page = catalogue.get(adresse).json
        vus += [document["titre"] for document in page["documents"]]
        adresse, nombre = page["suivante"], nombre + 1
    assert (len(vus), len(set(vus)), nombre, page["total"]) == (4, 4, 2, 4)
    precedente = catalogue.get(page["precedente"]).json
    assert precedente["precedente"] is None
    assert len(precedente["documents"]) == 3
    # Au-delà de la dernière page : une liste vide, et un lien pour revenir.
    loin = catalogue.get(f"{API}?page=50&taille=5").json
    assert (loin["documents"], loin["suivante"]) == ([], None)
    assert "page=2" in loin["precedente"]


def test_taille_maximale_reglable(alice, monkeypatch):
    assert alice.get(f"{API}?taille=100").status_code == 200
    reglages = {"catalogue.taille_max_api": 10, "catalogue.documents_par_page": 12}
    monkeypatch.setattr("biblio.api.documents.reglage", reglages.__getitem__)
    reponse = alice.get(f"{API}?taille=11")
    assert reponse.status_code == 400
    assert "1 à 10" in reponse.json["errors"]["query"]["taille"][0]
    assert alice.get(API).json["taille"] == 10


def test_genres_par_l_api(catalogue):
    genres = catalogue.get("/api/v1/genres").json
    assert genres[0] == {"nom": "roman", "nombre": 2}
    assert len(genres) == 4


# Pages


def test_page_de_resultats(catalogue):
    page = catalogue.get("/?q=Camus").text
    assert "2 documents pour « Camus »" in page
    assert 'value="Camus"' in page
    assert 'href="/recherche?q=Camus"' in page
    assert page.count("btn-primary") == 1
    assert "<script" not in page
    rien = catalogue.get("/", query_string={"q": "<zz>"}).text
    assert "Aucun document pour « &lt;zz&gt; »" in rien


def test_filtres_actifs_et_retrait(catalogue):
    adresse = "/?support=cd&support=disque&annee_min=1960&piste=star&accord=un"
    page = catalogue.get(adresse).text
    assert "Pistes : Kelly Watch the Stars, New Star in the Sky" in page
    retraits = re.findall(
        r'href="([^"]+)"[^>]*aria-label="Retirer le filtre ([^"]+)"', page
    )
    liens = {libelle: lien.replace("&amp;", "&") for lien, libelle in retraits}
    assert set(liens) == {"CD", "Disque", "Depuis 1960", "Piste : star"}
    assert liens["CD"] == "/?support=disque&annee_min=1960&piste=star&accord=un"
    assert "avec au moins un de ces critères" in page


def test_adresse_courte(catalogue):
    """Le formulaire envoie tous ses champs : seuls les utiles restent."""
    longue = "/?q=&titre=peste&annee_min=&accord=tous&portee=tous&tri=titre&inconnu=1"
    assert catalogue.get(longue).location == "/?titre=peste"
    assert catalogue.get("/?q=camus&page=7").location == "/?q=camus"


def test_formulaire_avance(catalogue):
    page = catalogue.get("/recherche?titre=peste&genre=roman&genre_sans=chanson").text
    assert 'value="peste"' in page
    assert re.search(r'name="genre" value="roman" checked', page)
    assert "<details open>" in page
    assert page.count("btn-primary") == 1
    assert "<script" not in page
    identifiants = re.findall(r'\bid="([^"]+)"', page)
    assert len(identifiants) == len(set(identifiants))
    # Chaque champ a son étiquette.
    etiquettes = set(re.findall(r'<label[^>]* for="([^"]+)"', page))
    champs = re.findall(r"<(?:input|select)[^>]*>", page)
    sans = [c for c in champs if 'type="hidden"' not in c]
    assert {re.search(r'\bid="([^"]+)"', c)[1] for c in sans} <= etiquettes
    # Chaque champ est un critère connu.
    noms = set(re.findall(r'\bname="([^"]+)"', page)) - {"viewport", "jeton"}
    assert noms == set(recherche.AU_REPOS)


def details_ouverts(page):
    """Le bloc « Chercher par détails » est-il déplié ?"""
    return bool(re.search(r"<details open>\s*<summary[^>]*>Chercher par détails", page))


@pytest.mark.parametrize(
    ("adresse", "ouvert"),
    [
        ("", False),
        ("?titre=peste&genre=roman&annee_min=1940", False),
        ("?pages_min=&zone=", False),
        ("?pages_min=100", True),
        ("?format=45", True),
        ("?sans=code", True),
        ("?tome_max=abc", True),
    ],
)
def test_details_ouverts_si_utiles(catalogue, adresse, ouvert):
    page = catalogue.get(f"/recherche{adresse}").text
    assert "Chercher par détails" in page
    assert details_ouverts(page) is ouvert


def test_erreur_dans_les_details(catalogue):
    page = catalogue.get("/?tome_min=12&tome_max=3").text
    assert details_ouverts(page)
    (cible,) = re.findall(r"<input[^>]* autofocus[^>]*>", page)
    assert 'id="tome_min"' in cible


def proposes(page, champ):
    """Genres visibles, genres repliés et genres cochés d'un champ."""
    cases = re.findall(
        rf'id="{champ}(-autre)?-\d+" name="{champ}" value="([^"]+)"( checked)?', page
    )
    return (
        [genre for autre, genre, _ in cases if not autre],
        [genre for autre, genre, _ in cases if autre],
        [genre for _, genre, coche in cases if coche],
    )


@pytest.fixture
def beaucoup_de_genres(alice):
    """Genre g01 le plus utilisé, puis g02, et trois genres rares."""
    frequents = [f"g{rang:02}" for rang in range(1, 13)]
    listes = [frequents[:nombre] for nombre in range(1, 13)]
    listes += [frequents, ["western"], ["Électro"], ["fable"]]
    for rang, genres in enumerate(listes):
        fiche = {"support": "livre", "titre": f"T{rang}", "genres": genres}
        assert alice.post(API, json=fiche).status_code == 201
    return frequents


def test_douze_genres_visibles(alice, beaucoup_de_genres):
    page = alice.get("/recherche").text
    for champ in ("genre", "genre_sans"):
        visibles, replies, coches = proposes(page, champ)
        assert visibles == beaucoup_de_genres
        # Les accents et les majuscules ne comptent pas dans le classement.
        assert [genre.lower() for genre in replies] == ["électro", "fable", "western"]
        assert coches == []
    assert page.count("Voir les 3 autres genres") == 2


def test_genre_choisi_toujours_visible(alice, beaucoup_de_genres):
    page = alice.get("/recherche?genre=western&genre=g02&genre_sans=fable").text
    visibles, replies, coches = proposes(page, "genre")
    assert visibles == [*beaucoup_de_genres, "western"]
    assert "western" not in replies
    assert coches == ["g02", "western"]
    visibles, _, coches = proposes(page, "genre_sans")
    assert visibles == [*beaucoup_de_genres, "fable"]
    assert coches == ["fable"]
    identifiants = re.findall(r'\bid="([^"]+)"', page)
    assert len(identifiants) == len(set(identifiants))


def test_peu_de_genres_rien_a_deplier(catalogue):
    page = catalogue.get("/recherche").text
    assert proposes(page, "genre")[0]
    assert "autres genres" not in page


def test_barre_du_catalogue_avec_des_filtres(catalogue):
    """Elle lance une recherche simple : elle ne montre pas un filtre avancé."""
    page = catalogue.get("/?q=camus&annee_min=1945").text
    assert '<label for="q">Nouvelle recherche</label>' in page
    (barre,) = re.findall(r'<input type="search"[^>]*>', page)
    assert 'value=""' in barre
    assert 'aria-describedby="aide-q"' in barre
    assert "sans les filtres ci-dessous" in page
    assert "Titre ou personne : camus" in page
    assert "Modifier la recherche avancée" in page


def test_barre_du_catalogue_recherche_simple(catalogue):
    for adresse, valeur in (("/", ""), ("/?q=camus", "camus")):
        page = catalogue.get(adresse).text
        assert '<label for="q">Titre ou personne</label>' in page
        assert f'value="{valeur}"' in page
        assert "aide-q" not in page


def test_periode_inversee(catalogue):
    reponse = catalogue.get("/?annee_min=1990&annee_max=1980&titre=peste")
    assert reponse.status_code == 400
    assert "La période est inversée" in reponse.text
    assert 'value="peste"' in reponse.text


def test_requete_mango_reservee_a_l_administrateur(catalogue, en_tant_que):
    assert "requête Mango" not in catalogue.get("/?support=livre").text
    page = en_tant_que("alain", "biblio_admin").get("/?support=livre").text
    bloc = re.search(r"<code>(.*?)</code>", page, re.DOTALL)[1]
    requete = json.loads(bloc.replace("&#34;", '"'))
    assert requete["use_index"] == ["type-support", "type-support"]
    assert {"prive": False} in requete["selector"]["$or"]


def test_liens_de_la_fiche(catalogue, base):
    cle = next(iter(base.documents)).partition(":")[2]
    page = catalogue.get(f"/documents/{cle}").text
    assert 'href="/?personne=Albert+Camus"' in page
    assert 'href="/?genre=roman"' in page


def test_schema_refuse_les_bornes_inversees():
    with pytest.raises(SaisieInvalide):
        criteres(pages_min=3, pages_max=2)
