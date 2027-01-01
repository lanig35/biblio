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

from biblio import comptes, create_app, schema
from biblio.config import Configuration
from biblio.couchdb import Conflit, Introuvable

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
        assert len(elements) == 1 + len(schema.INDEX)
        assert all(cree for _, _, cree in elements)
        yield couchdb


def test_initialisation_repetee(client, base):
    assert not any(cree for _, _, cree in schema.initialiser(client, base))


def test_controle_de_la_base(client, base):
    assert "_admin" in client.roles_service()
    assert client.version()
    assert client.noms_index(base) >= set(schema.INDEX)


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
