"""Documents : visibilité, droits, API et pages."""

import re

import pytest

from biblio.documents import PREFIXE

from .conftest import URL

API = "/api/v1/documents"
JETON = {"jeton": "jeton"}
ENREGISTRER = {**JETON, "action": "enregistrer"}


def ajouter(client, **champs):
    corps = {"support": "livre", "titre": "La Peste", **champs}
    reponse = client.post(API, json=corps)
    assert reponse.status_code == 201, reponse.text
    return reponse.json


@pytest.fixture
def commun(alice):
    return ajouter(alice, genres=["roman"], code="9782070360420")


@pytest.fixture
def prive(alice):
    return ajouter(
        alice,
        titre="Journal intime",
        prive=True,
        genres=["secret"],
        code="9782070360420",
    )


def corps_de(document, **champs):
    cles = ("support", "titre", "code", "genres", "prive", "details", "_rev")
    return {**{cle: document[cle] for cle in cles}, **champs}


# Visibilité


@pytest.mark.parametrize("roles", [(), ("biblio_admin",)])
def test_document_prive_invisible_partout(en_tant_que, commun, prive, base, roles):
    """Critère de fin de l'étape : rien ne trahit un document privé."""
    client, cle = en_tant_que("bob", *roles), prive["id"]
    reponses = [
        client.get(f"{API}/{cle}"),
        client.put(f"{API}/{cle}", json=corps_de(prive)),
        client.delete(f"{API}/{cle}?_rev={prive['_rev']}"),
        client.get(f"/documents/{cle}"),
        client.get(f"/documents/{cle}/modifier"),
        client.post(f"/documents/{cle}/modifier", data=ENREGISTRER),
        client.get(f"/documents/{cle}/supprimer"),
        client.post(f"/documents/{cle}/supprimer", data=JETON),
    ]
    assert [reponse.status_code for reponse in reponses] == [404] * 8

    absent = client.get(f"/documents/{'0' * 32}")
    assert absent.text == client.get(f"/documents/{cle}").text

    liste = client.get(API).json
    assert (liste["total"], len(liste["documents"])) == (1, 1)
    # Ni dans les doublons, ni dans les genres, ni sur la page.
    assert client.get(f"{API}/{commun['id']}").json["doublons"] == []
    pages = client.get("/").text + client.get("/documents/ajouter/livre").text
    assert "Journal intime" not in pages
    assert "secret" not in pages
    assert PREFIXE + cle in base.documents


def test_document_prive_visible_pour_soi(alice, commun, prive):
    assert alice.get(API).json["total"] == 2
    page = alice.get(f"/documents/{prive['id']}").text
    assert "vous êtes la seule personne à le voir" in page
    assert [d["id"] for d in prive["doublons"]] == [commun["id"]]


def test_journal_sans_titre(alice, prive, caplog):
    alice.get(f"{API}/{prive['id']}")
    ajouter(alice, titre="Titre confidentiel", prive=True)
    assert "Document ajouté" in caplog.text
    assert "confidentiel" not in caplog.text


def test_refus_journalises(en_tant_que, commun, prive, caplog):
    bob = en_tant_que("bob")
    bob.get(f"{API}/{'0' * 32}")
    assert not caplog.records
    bob.get(f"{API}/{prive['id']}")
    bob.get(f"/documents/{commun['id']}/modifier")
    refus = [(r.evenement, r.levelname, r.champs["document"]) for r in caplog.records]
    assert refus == [
        ("document.refuse", "WARNING", prive["id"]),
        ("document.refuse", "WARNING", commun["id"]),
    ]


# Droits


def test_document_d_autrui_protege(en_tant_que, commun, base):
    bob = en_tant_que("bob")
    lu = bob.get(f"{API}/{commun['id']}").json
    assert lu["modifiable"] is False
    assert bob.put(f"{API}/{commun['id']}", json=corps_de(commun)).status_code == 403
    suppression = f"{API}/{commun['id']}?_rev={commun['_rev']}"
    assert bob.delete(suppression).status_code == 403
    fiche = bob.get(f"/documents/{commun['id']}").text
    assert ">Modifier<" not in fiche
    assert bob.get(f"/documents/{commun['id']}/modifier").status_code == 403


def test_administrateur(en_tant_que, commun):
    admin = en_tant_que("alain", "biblio_admin")
    adresse = f"{API}/{commun['id']}"
    modifie = admin.put(adresse, json=corps_de(commun, titre="Peste")).json
    assert (modifie["titre"], modifie["proprietaire"]) == ("Peste", "alice")
    # Cacher le document le retirerait aussi de la vue de l'administrateur.
    refus = admin.put(adresse, json=corps_de(modifie, prive=True))
    assert list(refus.json["errors"]["json"]) == ["prive"]
    assert 'name="prive"' not in admin.get(f"/documents/{commun['id']}/modifier").text
    assert admin.delete(f"{adresse}?_rev={modifie['_rev']}").status_code == 204


# API


def test_ajouter_par_l_api(alice, base):
    reponse = alice.post(API, json={"support": "cd", "titre": "Kind of Blue"})
    document = reponse.json
    assert reponse.headers["Location"] == f"{API}/{document['id']}"
    enregistre = base.documents[PREFIXE + document["id"]]
    assert enregistre["proprietaire"] == "alice"
    assert enregistre["recherche"]["titre"] == "kind of blue"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT[\d:]{8}Z", enregistre["cree_le"])
    assert "recherche" not in document


def test_modifier_conserve_le_reste(alice, commun, base):
    enregistre = base.documents[PREFIXE + commun["id"]]
    enregistre["_attachments"] = {"image": {"stub": True}}
    corps = corps_de(commun, titre="Été", genres=[])
    alice.put(f"{API}/{commun['id']}", json=corps)
    apres = base.documents[PREFIXE + commun["id"]]
    assert apres["_attachments"] == {"image": {"stub": True}}
    assert apres["cree_le"] == commun["cree_le"]
    assert (apres["genres"], apres["recherche"]["titre"]) == ([], "ete")


def test_support_fige(alice, commun):
    corps = corps_de(commun, support="bd")
    reponse = alice.put(f"{API}/{commun['id']}", json=corps)
    assert list(reponse.json["errors"]["json"]) == ["support"]


def test_conflit_par_l_api(alice, commun):
    adresse = f"{API}/{commun['id']}"
    assert alice.put(adresse, json=corps_de(commun)).status_code == 200
    assert alice.put(adresse, json=corps_de(commun)).status_code == 409
    assert alice.delete(f"{adresse}?_rev={commun['_rev']}").status_code == 409
    assert alice.delete(adresse).status_code == 400


@pytest.mark.parametrize("requete", ["page=0", "page=x", "taille=101"])
def test_pagination_refusee(alice, requete):
    assert alice.get(f"{API}?{requete}").status_code == 400


def test_pagination(alice, base):
    for numero in range(1, 31):
        ajouter(alice, titre=f"Titre {numero:02}")
    page = alice.get(f"{API}?page=3&taille=14").json
    assert (page["total"], page["pages"]) == (30, 3)
    assert [d["titre"] for d in page["documents"]] == ["Titre 29", "Titre 30"]
    html = alice.get("/?page=2").text
    assert "Documents 13 à 24 sur 30" in html
    assert html.count('aria-current="page"') == 2
    assert alice.get("/?page=9").location == "/?page=3"


# Pages


def test_catalogue_vide(alice):
    page = alice.get("/").text
    assert "L'étagère est vide" in page
    assert page.count("btn-primary") == 1


SORTES = ["livre", "bd", "cd", "disque", "film", "serie"]


@pytest.mark.parametrize("sorte", SORTES)
def test_ajouter_par_la_page(alice, sorte):
    assert f"/documents/ajouter/{sorte}" in alice.get("/documents/ajouter").text
    adresse = f"/documents/ajouter/{sorte}"
    formulaire = alice.get(adresse)
    assert formulaire.status_code == 200
    assert formulaire.text.count("btn-primary") == 1
    assert "<script" not in formulaire.text
    champs = set(re.findall(r'name="(details-[\w-]+)"', formulaire.text))
    donnees = {**ENREGISTRER, **dict.fromkeys(champs, ""), "titre": "Un <titre>"}
    fiche = alice.post(adresse, data=donnees, follow_redirects=True)
    assert "au catalogue" in fiche.text
    assert "Un &lt;titre&gt;" in fiche.text
    assert "par vous le" in fiche.text


def test_fiche_d_une_serie(alice):
    donnees = {
        **ENREGISTRER,
        "titre": "Le Bureau des légendes",
        "createur-nom": ["Éric Rochant", " "],
        "createur-role": ["créateur", "acteur"],
        "saison-numero": ["2", "1", ""],
        "saison-annee": ["2016", "", ""],
        "saison-episodes": ["10", "", ""],
        "details-zone": "toutes",
        "genres": "Espionnage, , espionnage",
    }
    adresse = "/documents/ajouter/serie"
    page = alice.post(adresse, data=donnees, follow_redirects=True).text
    assert "La série est ajoutée au catalogue" in page
    for texte in ("Éric Rochant", "2016, 10 épisodes", "Toutes zones", "espionnage"):
        assert texte in page
    assert page.index("Saison 1") < page.index("Saison 2")
    assert "Éric Rochant, 2 saisons" in alice.get("/").text


def test_corrections_demandees(alice, base):
    donnees = {
        **ENREGISTRER,
        "titre": "",
        "annee": "19722",
        "code": "978207036042",
        "editeur": "Gallimard",
        "createur-nom": "Albert Camus",
        "createur-role": "traducteur",
        "prive": "on",
    }
    reponse = alice.post("/documents/ajouter/livre", data=donnees)
    page = reponse.text
    assert reponse.status_code == 400
    assert "3 champs sont à corriger" in page
    for champ in ("titre", "annee", "code"):
        assert f'href="#{champ}"' in page
        assert f'id="erreur-{champ}"' in page
    for conserve in ('value="Gallimard"', 'value="Albert Camus"', "checked"):
        assert conserve in page
    assert "<option selected>traducteur" in page
    assert not base.documents


@pytest.mark.parametrize(
    ("sorte", "action", "champ"),
    [("livre", "createur", "createur-nom"), ("serie", "saison", "saison-numero")],
)
def test_ligne_de_plus(alice, base, sorte, action, champ):
    donnees = {**JETON, "action": action, "titre": "T", champ: ["1", "2"]}
    donnees |= {"createur-role": ["acteur"] * 2}
    donnees |= {"saison-annee": ["", ""], "saison-episodes": ["", ""]}
    reponse = alice.post(f"/documents/ajouter/{sorte}", data=donnees)
    assert reponse.status_code == 200
    assert reponse.text.count(f'name="{champ}"') == 3
    assert 'value="T"' in reponse.text
    assert not base.documents


def test_modifier_par_la_page(alice, commun):
    adresse = f"/documents/{commun['id']}/modifier"
    page = alice.get(adresse).text
    assert 'value="La Peste"' in page
    assert 'value="9782070360420"' in page
    donnees = {**ENREGISTRER, "titre": "Autre", "_rev": commun["_rev"]}
    fiche = alice.post(adresse, data=donnees, follow_redirects=True).text
    assert "Les modifications sont enregistrées" in fiche
    assert "<h1" in fiche
    assert "9782070360420" not in fiche


def test_conflit_par_la_page(alice, commun, base):
    adresse = f"/documents/{commun['id']}/modifier"
    alice.put(f"{API}/{commun['id']}", json=corps_de(commun, titre="Version 2"))
    donnees = {
        **ENREGISTRER,
        "titre": "Version 3",
        "code": "978-2-07-036042-0",
        "genres": "roman",
        "_rev": commun["_rev"],
    }
    reponse = alice.post(adresse, data=donnees)
    page = reponse.text
    assert reponse.status_code == 409
    assert "Valeur enregistrée : Version 2" in page
    assert 'value="Version 3"' in page
    assert page.count("Valeur enregistrée") == 1
    rev = re.search(r'name="_rev" value="([^"]+)"', page)[1]
    alice.post(adresse, data={**donnees, "_rev": rev})
    assert base.documents[PREFIXE + commun["id"]]["titre"] == "Version 3"


def test_supprimer_par_la_page(alice, commun, base):
    adresse = f"/documents/{commun['id']}/supprimer"
    assert "pour tout le monde" in alice.get(adresse).text
    perime = alice.post(adresse, data={**JETON, "_rev": "0-x"})
    assert perime.status_code == 409
    assert base.documents
    donnees = {**JETON, "_rev": commun["_rev"]}
    page = alice.post(adresse, data=donnees, follow_redirects=True).text
    assert "Le livre est supprimé" in page
    assert not base.documents


def test_doublon_signale_sans_bloquer(alice, commun):
    donnees = {**ENREGISTRER, "titre": "Double", "code": "2070360423"}
    page = alice.post(
        "/documents/ajouter/livre", data=donnees, follow_redirects=True
    ).text
    assert "porte le même code : « La Peste »" in page


def test_nom_de_la_personne_qui_a_ajoute(en_tant_que, commun, base):
    bob = en_tant_que("bob")
    assert "Ajouté par alice le" in bob.get(f"/documents/{commun['id']}").text
    base.comptes["alice"] = {"biblio_profil": {"nom": "Alice Martin"}}
    assert "Ajouté par Alice Martin le" in bob.get(f"/documents/{commun['id']}").text


# Connexion expirée pendant une saisie


@pytest.fixture
def expiree(alice, base, serveur):
    """Session périmée ; CouchDB accepte « bon » comme mot de passe d'alice."""
    personne, base.personne = base.personne, None

    def ouvrir(requete):
        if b'"bon"' not in requete.body:
            return 401, {}, "{}"
        base.personne = personne
        return 200, {"Set-Cookie": "AuthSession=neuf; Path=/"}, "{}"

    serveur.add_callback("POST", f"{URL}/_session", ouvrir)
    return alice


SAISIE = {
    **ENREGISTRER,
    "titre": "Longue saisie",
    "createur-nom": ["A", "B"],
    "createur-role": ["auteur", "traducteur"],
    "details-resume": "Une ligne\r\nUne <autre>",
}


def champs_caches(page):
    return re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)">', page)


def test_saisie_conservee_apres_expiration(expiree, base):
    adresse = "/documents/ajouter/livre"
    reponse = expiree.post(adresse, data=SAISIE)
    assert reponse.status_code == 401
    assert 'value="alice"' in reponse.text
    assert not base.documents

    def renvoyer(page, mot_de_passe):
        donnees = {"reprise-identifiant": "alice"}
        donnees["reprise-mot-de-passe"] = mot_de_passe
        for nom, valeur in champs_caches(page):
            valeur = valeur.replace("&lt;", "<").replace("&gt;", ">")
            donnees.setdefault(nom, []).append(valeur)
        return expiree.post(adresse, data=donnees)

    refus = renvoyer(reponse.text, "mauvais-secret")
    assert refus.status_code == 401
    assert "incorrect" in refus.text
    assert "mauvais-secret" not in refus.text
    assert renvoyer(refus.text, "bon").status_code == 303
    (document,) = base.documents.values()
    assert document["titre"] == "Longue saisie"
    assert [c["nom"] for c in document["createurs"]] == ["A", "B"]
    assert document["details"]["resume"] == "Une ligne\nUne <autre>"


def test_reprise_reservee_aux_saisies(expiree):
    reponse = expiree.post("/profil/mot-de-passe", data={**JETON, "actuel": "secret"})
    assert reponse.status_code == 302


@pytest.mark.parametrize(
    ("erreurs", "cible"),
    [
        ({"titre": "", "annee": "19722"}, "titre"),
        ({"titre": "T", "annee": "19722", "code": "123"}, "annee"),
        ({"titre": "T", "createur-nom": "x" * 201, "annee": "1"}, "createur-nom-1"),
        ({"titre": "T"}, None),
    ],
)
def test_curseur_sur_le_premier_champ_en_erreur(alice, erreurs, cible):
    donnees = {**ENREGISTRER, "createur-role": "auteur", **erreurs}
    page = alice.post("/documents/ajouter/livre", data=donnees).text
    champs = re.findall(r"<(?:input|select|textarea)[^>]* autofocus[^>]*>", page)
    trouves = [re.search(r'\bid="([^"]+)"', champ)[1] for champ in champs]
    assert trouves == ([cible] if cible else [])
