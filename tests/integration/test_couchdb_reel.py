"""Essais sur un vrai CouchDB, dans une base temporaire supprimée à la fin.

Ignorés si TEST_COUCHDB_URL, TEST_COUCHDB_USER et TEST_COUCHDB_PASSWORD
ne sont pas définies. Des comptes `test_biblio_...` sont créés puis supprimés.
"""

import io
import os
import uuid
from urllib.parse import urlsplit

import pytest
import requests
from flask import current_app
from PIL import Image

from biblio import comptes, create_app, demo, fiches, schema
from biblio.config import Configuration
from biblio.couchdb import Conflit, Introuvable
from biblio.supports import SUPPORTS

from ..test_recherche import CAS, CATALOGUE

REGLAGES = {
    f"COUCHDB_{nom}": os.environ.get(f"TEST_COUCHDB_{nom}")
    for nom in ("URL", "USER", "PASSWORD")
}

pytestmark = pytest.mark.skipif(
    not all(REGLAGES.values()), reason="aucun CouchDB de test configuré"
)


def environnement(base):
    """Variables de Biblio pour la base temporaire."""
    url = urlsplit(REGLAGES["COUCHDB_URL"])
    return {
        "BIBLIO_SERVEUR_CLE_SECRETE": "test",
        "BIBLIO_COUCHDB_URL": f"{url.scheme}://{url.hostname}",
        "BIBLIO_COUCHDB_PORT": str(url.port or (443 if url.scheme == "https" else 80)),
        "BIBLIO_COUCHDB_UTILISATEUR": REGLAGES["COUCHDB_USER"],
        "BIBLIO_COUCHDB_MOT_DE_PASSE": REGLAGES["COUCHDB_PASSWORD"],
        "BIBLIO_COUCHDB_BASE": base,
    }


@pytest.fixture
def base():
    """Nom d'une base temporaire."""
    nom = f"biblio_test_{uuid.uuid4().hex}"
    yield nom
    requests.delete(
        f"{REGLAGES['COUCHDB_URL'].rstrip('/')}/{nom}",
        auth=(REGLAGES["COUCHDB_USER"], REGLAGES["COUCHDB_PASSWORD"]),
        timeout=10,
    )


@pytest.fixture
def client(base, tmp_path):
    """Client relié à la base temporaire, initialisée."""
    app = create_app(Configuration(environnement(base), tmp_path / "config.ini"))
    with app.app_context():
        couchdb = app.extensions["couchdb"]
        elements = schema.initialiser(couchdb, base)
        assert len(elements) == 3 + len(schema.INDEX)
        assert all(cree for type_, _, cree in elements if type_ != "textes")
        yield couchdb


def test_initialisation_repetee(client, base):
    assert not any(cree for _, _, cree in schema.initialiser(client, base))


def test_controle_de_la_base(client, base):
    assert "_admin" in client.roles_service()
    assert client.version()
    assert schema.manquants(client, base) == []


def test_base_fermee_aux_anonymes(client, base):
    reponse = requests.get(f"{REGLAGES['COUCHDB_URL']}/{base}", timeout=10)
    assert reponse.status_code in (401, 403)


def test_cycle_de_vie_d_un_document(client, base):
    cree = client.ecrire(base, {"_id": "document:é/1", "type": "document"})
    modifie = client.ecrire(base, {**cree, "titre": "Été"})
    assert client.lire(base, "document:é/1") == modifie
    with pytest.raises(Conflit):
        client.ecrire(base, cree)
    with pytest.raises(Conflit):
        client.supprimer(base, cree["_id"], cree["_rev"])
    client.supprimer(base, modifie["_id"], modifie["_rev"])
    with pytest.raises(Introuvable):
        client.lire(base, "document:é/1")


def test_recherche_triee_et_paginee(client, base):
    for titre in ("C", "A", "B"):
        document = {"_id": f"document:{titre}", "type": "document", "titre": titre}
        client.ecrire(base, document)
    tri = [{"type": "asc"}, {"titre": "asc"}]
    selecteur = {"type": "document", "titre": {"$gt": None}}
    page, signet = client.chercher(base, selecteur, tri=tri, limite=2)
    suite, _ = client.chercher(base, selecteur, tri=tri, limite=2, signet=signet)
    assert [d["titre"] for d in page + suite] == ["A", "B", "C"]


@pytest.fixture
def nom(client):
    """Nom d'un compte temporaire, supprimé de `_users` à la fin."""
    nom = f"test_biblio_{uuid.uuid4().hex}"
    yield nom
    try:
        document = client.lire(comptes.BASE, comptes.PREFIXE + nom)
    except Introuvable:
        return
    client.supprimer(comptes.BASE, document["_id"], document["_rev"])


def test_acces_a_un_compte_partage(client, nom):
    client.ecrire(
        comptes.BASE,
        {
            "_id": comptes.PREFIXE + nom,
            "type": "user",
            "name": nom,
            "roles": ["autre_application"],
            "password": "mot-de-passe-test",
            "autre_champ": {"a": 1},
        },
    )
    assert comptes.ouvrir_acces(client, nom, admin=True)
    assert (nom, True) in comptes.lister(client)

    # Le mot de passe fonctionne toujours, et les rôles sont visibles.
    assert client.ouvrir_session(nom, "mauvais") is None
    cookie = client.ouvrir_session(nom, "mot-de-passe-test")
    titulaire, roles, _ = client.lire_session(cookie)
    assert titulaire == nom
    assert set(roles) == {"autre_application", "biblio", "biblio_admin"}

    assert comptes.retirer_acces(client, nom)
    document = client.lire(comptes.BASE, comptes.PREFIXE + nom)
    assert document["roles"] == ["autre_application"]
    assert document["autre_champ"] == {"a": 1}
    assert client.ouvrir_session(nom, "mot-de-passe-test")


def test_session_invalide(client):
    assert client.lire_session("faux")[0] is None


def test_connexion_complete(client, nom):
    comptes.creer(client, nom, "mot-de-passe-test", longueur_minimale=8)
    navigateur = current_app.test_client()
    corps = {"identifiant": nom, "mot_de_passe": "mot-de-passe-test"}
    assert navigateur.post("/api/v1/session", json=corps).status_code == 201
    attendu = {"identifiant": nom, "administrateur": False}
    assert navigateur.get("/api/v1/session").json == attendu
    assert navigateur.get("/").status_code == 200


def test_profil_complet(client, nom):
    """Photo, nom et mot de passe, sans rien perdre de ce que gèrent les autres."""
    comptes.creer(client, nom, "mot-de-passe-test", longueur_minimale=8)
    document = client.lire(comptes.BASE, comptes.PREFIXE + nom)
    client.ecrire(comptes.BASE, {**document, "autre_champ": {"a": 1}})
    navigateur = current_app.test_client()
    corps = {"identifiant": nom, "mot_de_passe": "mot-de-passe-test"}
    assert navigateur.post("/api/v1/session", json=corps).status_code == 201

    image = io.BytesIO()
    Image.new("RGB", (400, 300), "red").save(image, "PNG")
    reponse = navigateur.put("/api/v1/profil/avatar", data=image.getvalue())
    assert reponse.json["photo"] is True

    corps = {"nom": "Élodie Test", "mail": "", "_rev": reponse.json["_rev"]}
    assert navigateur.put("/api/v1/profil", json=corps).status_code == 200
    assert navigateur.put("/api/v1/profil", json=corps).status_code == 409

    corps = {"actuel": "mot-de-passe-test", "nouveau": "autre-mot-de-passe"}
    reponse = navigateur.put("/api/v1/profil/mot-de-passe", json=corps)
    assert reponse.status_code == 204, reponse.text
    profil = navigateur.get("/api/v1/profil").json
    assert (profil["nom"], profil["photo"]) == ("Élodie Test", True)
    assert navigateur.get(profil["avatar"]).mimetype == "image/webp"
    assert client.ouvrir_session(nom, "mot-de-passe-test") is None
    document = client.lire(comptes.BASE, comptes.PREFIXE + nom)
    assert document["autre_champ"] == {"a": 1}

    profil = navigateur.delete("/api/v1/profil/avatar").json
    assert profil["photo"] is False
    assert navigateur.get(profil["avatar"]).mimetype == "image/svg+xml"


def test_documents_complets(client, nom):
    """Catalogue, visibilité, doublons et conflits, avec deux personnes."""
    autre = f"{nom}_b"
    navigateurs = []
    try:
        for compte in (nom, autre):
            comptes.creer(client, compte, "mot-de-passe-test", longueur_minimale=8)
            navigateur = current_app.test_client()
            corps = {"identifiant": compte, "mot_de_passe": "mot-de-passe-test"}
            assert navigateur.post("/api/v1/session", json=corps).status_code == 201
            navigateurs.append(navigateur)
        moi, lui = navigateurs
        adresse = "/api/v1/documents"

        for titre, prive in (("étoile", False), ("Zoo", False), ("Ballon", True)):
            corps = {
                "support": "livre",
                "titre": titre,
                "prive": prive,
                "genres": ["Conte", titre],
                "code": "9782070360420",
            }
            reponse = moi.post(adresse, json=corps)
            assert reponse.status_code == 201, reponse.text
        prive = reponse.json

        page = moi.get(f"{adresse}?taille=2").json
        assert [d["titre"] for d in page["documents"]] == ["Ballon", "étoile"]
        assert (page["total"], page["pages"]) == (3, 2)
        page = moi.get(f"{adresse}?taille=2&page=2").json
        assert [d["titre"] for d in page["documents"]] == ["Zoo"]
        page = lui.get(adresse).json
        assert [d["titre"] for d in page["documents"]] == ["étoile", "Zoo"]
        assert page["total"] == 2
        assert lui.get(f"{adresse}/{prive['id']}").status_code == 404

        assert len(prive["doublons"]) == 2
        formulaire = lui.get("/documents/ajouter/livre").text
        assert "conte" in formulaire
        assert "ballon" not in formulaire

        champs = ("support", "titre", "code", "genres", "_rev")
        corps = {champ: prive[champ] for champ in champs}
        modifie = moi.put(f"{adresse}/{prive['id']}", json=corps)
        assert modifie.json["prive"] is False
        assert moi.put(f"{adresse}/{prive['id']}", json=corps).status_code == 409
        assert lui.get(adresse).json["total"] == 3
        rev = modifie.json["_rev"]
        suppression = f"{adresse}/{prive['id']}?_rev={rev}"
        assert lui.delete(suppression).status_code == 403
        assert moi.delete(suppression).status_code == 204
        assert moi.get(adresse).json["total"] == 2
    finally:
        document = client.lire(comptes.BASE, comptes.PREFIXE + autre)
        client.supprimer(comptes.BASE, document["_id"], document["_rev"])


def test_recherche(client, base, nom):
    """Les critères des tests unitaires, avec le vrai moteur de CouchDB."""
    comptes.creer(client, nom, "mot-de-passe-test", longueur_minimale=8)
    navigateur = current_app.test_client()
    corps = {"identifiant": nom, "mot_de_passe": "mot-de-passe-test"}
    assert navigateur.post("/api/v1/session", json=corps).status_code == 201
    adresse = "/api/v1/documents"
    for corps in CATALOGUE:
        assert navigateur.post(adresse, json=corps).status_code == 201

    def titres(**parametres):
        reponse = navigateur.get(adresse, query_string={"taille": 100, **parametres})
        assert reponse.status_code == 200, reponse.text
        return [document["titre"] for document in reponse.json["documents"]]

    trouves = {c: titres(**p) for c, (p, _) in enumerate(CAS)}
    assert trouves == {c: attendus for c, (_, attendus) in enumerate(CAS)}
    for texte in ("camus", "gainsbourg", "l etoile", "a", "peste zz"):
        assert titres(q=texte) == titres(q=texte, support=list(SUPPORTS)), texte
    assert titres(tri="annee")[-1] == titres(tri="annee_desc")[-1] == "Stardust"

    # Un document d'une autre personne, privé puis commun.
    autre = {
        "_id": "document:prive",
        "type": "document",
        **fiches.DocumentSchema().load({"support": "livre", "titre": "Camus secret"}),
        "prive": True,
        "proprietaire": "quelqu_un",
        "cree_le": "2027-01-01T00:00:00Z",
        "modifie_le": "2027-01-01T00:00:00Z",
        # Texte d'avant la 0.5.0 : init-db le remplace.
        "recherche": "camus secret",
    }
    autre = client.ecrire(base, autre)
    assert schema.manquants(client, base) == ["textes de recherche"]
    schema.initialiser(client, base)
    assert schema.manquants(client, base) == []
    for prive, attendu in ((True, []), (False, ["Camus secret"])):
        autre = client.lire(base, autre["_id"])
        client.ecrire(base, {**autre, "prive": prive})
        for parametres in (
            {"q": "secret"},
            {"titre": "secret"},
            {"titre": "secret", "piste": "zzz", "accord": "un"},
            {"titre": "secret", "titre_sans": "zzz"},
        ):
            assert titres(**parametres) == attendu, parametres


def test_base_de_demonstration(client, base):
    """Remplissage par lots, puis suppression de la base."""
    assert schema.est_biblio(client, base)
    assert demo.remplir(client, base, 600, 1, ["alain"]) == 0
    assert client.infos_base(base)["doc_count"] >= 600
    lignes = client.vue(base, schema.VUES, "visibles")
    assert lignes[0]["value"] == 600
    # Même graine : chaque document existe déjà.
    assert demo.remplir(client, base, 600, 1, ["alain"]) == 600
    schema.supprimer(client, base)
    assert base not in client.bases()
