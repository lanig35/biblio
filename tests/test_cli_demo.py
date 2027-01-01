"""Commandes `biblio admin seed` et `biblio admin drop`."""

import io
import json
import re
import sys
from collections import Counter
from datetime import UTC, datetime

import pytest

from biblio import demo
from biblio.fiches import DocumentSchema
from biblio.schema import DEFINITION_VUES, INDEX

from .conftest import URL
from .faux_couchdb import FauxCouchDB

JOUR = datetime(2027, 1, 1, tzinfo=UTC)


def inventer(nombre=400, graine=1, comptes=("alain",)):
    return list(demo.Generateur(graine, comptes, JOUR).documents(nombre))


# Documents inventés


def test_documents_varies():
    documents = inventer()
    assert len({d["_id"] for d in documents}) == 400
    sortes = Counter((d["support"], d["details"].get("contenu")) for d in documents)
    assert len(sortes) == 6
    assert {d["proprietaire"] for d in documents} == {"alain", *demo.PROPRIETAIRES}
    assert 10 < sum(d["prive"] for d in documents) < 80
    codes = Counter(d["code"] for d in documents if d["code"])
    assert codes.most_common(1)[0][1] > 1
    assert any(not d["code"] for d in documents)


def test_documents_valides_et_dates_coherentes():
    champs = DocumentSchema().fields
    for document in inventer():
        saisie = {nom: document[nom] for nom in champs}
        assert DocumentSchema().load(saisie) == saisie
        assert document["cree_le"] <= document["modifie_le"] <= "2027-01-01T00:00:00Z"
        assert (document["annee"] or 0) <= 2027
        for saison in document["details"].get("saisons", []):
            assert saison["annee"] <= 2027


def test_meme_graine_memes_documents():
    assert inventer(50) == inventer(50)
    assert inventer(50) != inventer(50, graine=2)


def test_memes_champs_qu_un_document_ajoute(connecte, serveur):
    """Un champ ajouté au modèle doit aussi l'être ici."""
    faux = FauxCouchDB(serveur, URL)
    faux.personne = ("alice", ["biblio"])
    corps = {"support": "livre", "titre": "La Peste"}
    assert connecte.post("/api/v1/documents", json=corps).status_code == 201
    (reel,) = faux.documents.values()
    assert set(inventer(1)[0]) == set(reel) - {"_rev"}


@pytest.mark.parametrize(
    ("nom", "attendu"), [("Paul", "de Paul"), ("Élise", "d'Élise")]
)
def test_elision(nom, attendu):
    assert demo._de(nom) == attendu


# biblio admin seed


@pytest.fixture
def base_demo(serveur):
    """Base `biblio_demo` prête à être remplie. Renvoie les lots reçus."""
    racine = f"{URL}/biblio_demo"
    lots = []

    def recevoir(requete):
        documents = json.loads(requete.body)["docs"]
        lots.append(documents)
        return 201, {}, json.dumps([{"id": d["_id"], "rev": "1-a"} for d in documents])

    serveur.assert_all_requests_are_fired = False
    serveur.get(f"{URL}/_all_dbs", json=["_users", "biblio"])
    serveur.put(racine, json={"ok": True}, status=201)
    serveur.put(f"{racine}/_security", json={"ok": True})
    serveur.post(f"{racine}/_index", json={"result": "created"})
    vues = f"{racine}/_design%2Fcatalogue"
    serveur.get(vues, json={"error": "not_found"}, status=404)
    serveur.put(vues, json={"ok": True, "rev": "1-a"}, status=201)
    serveur.post(f"{racine}/_find", json={"docs": []})
    compte = {"name": "alain", "roles": ["biblio_admin"]}
    serveur.post(f"{URL}/_users/_find", json={"docs": [compte]})
    serveur.add_callback("POST", f"{racine}/_bulk_docs", recevoir)
    return lots


def test_seed(lancer, base_demo):
    code, sortie, erreur = lancer(
        *("admin", "seed", "--nombre", "501", "--graine", "7", "--format", "json")
    )
    assert code == 0
    assert json.loads(sortie) == {
        "base": "biblio_demo",
        "documents": 501,
        "graine": 7,
    }
    assert [len(lot) for lot in base_demo] == [500, 1]
    assert "alain" in {d["proprietaire"] for d in base_demo[0]}
    assert "BIBLIO_COUCHDB_BASE=biblio_demo" in erreur


def test_seed_n_ecrit_pas_dans_les_comptes(lancer, base_demo, serveur):
    assert lancer("admin", "seed", "--nombre", "5")[0] == 0
    appels = [a.request for a in serveur.calls if "/_users" in a.request.url]
    assert [a.url for a in appels] == [f"{URL}/_users/_find"]


def test_seed_base_deja_remplie(lancer, base_demo, serveur):
    def chercher(requete):
        # Un document est présent, et son texte de recherche est à jour.
        perime = "recherche" in json.loads(requete.body)["selector"]
        return 200, {}, json.dumps({"docs": [] if perime else [{"_id": "x"}]})

    serveur.remove("POST", f"{URL}/biblio_demo/_find")
    serveur.add_callback("POST", f"{URL}/biblio_demo/_find", chercher)
    code, _, erreur = lancer("admin", "seed")
    assert code == 1
    assert "--ajouter" in erreur
    assert not base_demo
    assert lancer("admin", "seed", "--nombre", "5", "--ajouter")[0] == 0
    assert len(base_demo[0]) == 5


def test_seed_meme_graine_deux_fois(lancer, base_demo, serveur):
    serveur.remove("POST", f"{URL}/biblio_demo/_bulk_docs")
    refus = [{"id": "a", "error": "conflict"}, {"id": "b", "rev": "1-a"}]
    serveur.post(f"{URL}/biblio_demo/_bulk_docs", json=refus, status=201)
    code, sortie, erreur = lancer("admin", "seed", "--nombre", "2")
    assert code == 1
    assert "1 documents ajoutés" in sortie
    assert "--graine" in erreur


@pytest.mark.parametrize("base", ["biblio", "todo", "_users", "biblio_demo/../todo"])
def test_seed_refuse_une_autre_base(lancer, serveur, base):
    code, _, erreur = lancer("admin", "seed", "--base", base)
    assert code == 1
    assert "biblio_demo" in erreur


def test_seed_refuse_la_base_configuree(lancer, serveur, monkeypatch):
    monkeypatch.setenv("BIBLIO_COUCHDB_BASE", "biblio_demo")
    code, _, erreur = lancer("admin", "seed")
    assert code == 1
    assert "couchdb.base" in erreur


@pytest.mark.parametrize("nombre", ["0", "-1", "abc", "50001"])
def test_seed_nombre_invalide(lancer, nombre):
    assert lancer("admin", "seed", "--nombre", nombre)[0] == 2


def test_seed_sans_faker(lancer, serveur, monkeypatch):
    monkeypatch.delitem(sys.modules, "biblio.demo")
    monkeypatch.delattr("biblio.demo")
    monkeypatch.setitem(sys.modules, "faker", None)
    code, _, erreur = lancer("admin", "seed")
    assert code == 1
    assert "pip install faker" in erreur


# biblio admin drop


class Terminal(io.StringIO):
    """Entrée standard d'un terminal."""

    def isatty(self):
        return True


@pytest.fixture
def bases(serveur):
    """Serveur avec plusieurs bases. Renvoie les suppressions demandées."""
    serveur.assert_all_requests_are_fired = False
    vues = {
        "biblio": DEFINITION_VUES,
        "biblio_demo": DEFINITION_VUES,
        "todo": {"views": {"taches": {}}},
        "vide": None,
        "_users": None,
    }
    serveur.get(f"{URL}/_all_dbs", json=list(vues))
    for nom, definition in vues.items():
        infos = {"doc_count": 205, "sizes": {"file": 2_097_152}}
        serveur.get(f"{URL}/{nom}", json=infos)
        serveur.get(
            f"{URL}/{nom}/_design%2Fcatalogue",
            json=definition or {"error": "not_found"},
            status=200 if definition else 404,
        )
    supprimees = []

    def supprimer(requete):
        supprimees.append(requete.url.rpartition("/")[2])
        return 200, {}, '{"ok": true}'

    serveur.add_callback("DELETE", re.compile(f"{URL}/.*"), supprimer)
    return supprimees


@pytest.fixture
def repondre(lancer, monkeypatch):
    """Exécute `biblio admin drop` dans un terminal."""

    def executer(reponse, *arguments):
        monkeypatch.setattr(io, "StringIO", Terminal)
        return lancer("admin", "drop", *arguments, saisie=f"{reponse}\n")

    return executer


def test_drop_apres_confirmation(repondre, bases):
    code, sortie, erreur = repondre("biblio_demo", "biblio_demo")
    assert (code, sortie) == (0, "La base biblio_demo est supprimée.\n")
    assert "205 documents" in erreur
    assert "2 Mo" in erreur
    assert bases == ["biblio_demo"]


@pytest.mark.parametrize("reponse", ["", "o", "oui", "biblio"])
def test_drop_mal_confirme(repondre, bases, reponse):
    code, _, erreur = repondre(reponse, "biblio_demo")
    assert code == 1
    assert "Rien n'a été supprimé" in erreur
    assert not bases


def test_drop_dans_un_script(lancer, bases):
    assert lancer("admin", "drop", "biblio_demo", saisie="biblio_demo\n")[0] == 1
    assert not bases
    assert lancer("admin", "drop", "biblio_demo", "--yes")[0] == 0
    assert bases == ["biblio_demo"]


@pytest.mark.parametrize("base", ["biblio", "todo", "vide", "_users"])
def test_drop_base_protegee(repondre, lancer, bases, base):
    assert repondre(base, base)[0] == 1
    assert lancer("admin", "drop", base, "--yes")[0] == 1
    assert not bases


@pytest.mark.parametrize("base", ["biblio", "todo"])
def test_drop_force(repondre, lancer, bases, base):
    assert repondre("non", base, "--force")[0] == 1
    assert lancer("admin", "drop", base, "--force", "--yes")[0] == 2
    assert not bases
    assert repondre(base, base, "--force")[0] == 0
    assert bases == [base]


def test_drop_force_sur_une_base_systeme(repondre, bases):
    code, _, erreur = repondre("_users", "_users", "--force")
    assert code == 1
    assert "système" in erreur
    assert not bases


@pytest.mark.parametrize(
    ("arguments", "code", "etat"),
    [
        (("biblio_demo",), 0, "supprimable"),
        (("biblio_demo", "--yes"), 0, "supprimable"),
        (("todo",), 1, "refusée"),
        (("todo", "--force"), 0, "supprimable"),
        (("_users", "--force"), 1, "refusée"),
    ],
)
def test_drop_dry_run(lancer, bases, arguments, code, etat):
    obtenu, sortie, _ = lancer(
        "admin", "drop", *arguments, "--dry-run", "--format", "json"
    )
    assert obtenu == code
    assert json.loads(sortie)["etat"] == etat
    assert not bases


@pytest.mark.parametrize("base", ["absente", "", "..", "todo/../biblio"])
def test_drop_base_absente(lancer, bases, base):
    code, _, erreur = lancer("admin", "drop", base, "--yes")
    assert code == 1
    assert "n'existe pas" in erreur
    assert not bases


def test_index_crees_par_seed(lancer, base_demo, serveur):
    lancer("admin", "seed", "--nombre", "1")
    appels = [a for a in serveur.calls if a.request.url.endswith("/_index")]
    assert len(appels) == len(INDEX)
