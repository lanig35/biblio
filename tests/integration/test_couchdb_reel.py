"""Essais sur un vrai CouchDB, dans une base temporaire supprimée à la fin.

Ignorés si TEST_COUCHDB_URL, TEST_COUCHDB_USER et TEST_COUCHDB_PASSWORD
ne sont pas définies. La base `_users` n'est pas touchée.
"""

import os
import uuid

import pytest
import requests

from biblio import create_app, schema
from biblio.couchdb import Conflit, Introuvable

REGLAGES = {
    f"COUCHDB_{nom}": os.environ.get(f"TEST_COUCHDB_{nom}")
    for nom in ("URL", "USER", "PASSWORD")
}

pytestmark = pytest.mark.skipif(
    not all(REGLAGES.values()), reason="aucun CouchDB de test configuré"
)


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
def client(base):
    """Client relié à la base temporaire, initialisée."""
    app = create_app({**REGLAGES, "SECRET_KEY": "test", "COUCHDB_DB": base})
    with app.app_context():
        couchdb = app.extensions["couchdb"]
        assert len(schema.initialiser(couchdb, base)) == 1 + len(schema.INDEX)
        yield couchdb


def test_initialisation_repetee(client, base):
    assert schema.initialiser(client, base) == []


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
