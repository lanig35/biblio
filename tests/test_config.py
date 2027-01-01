"""Paramètres : priorités, contrôles et fichier."""

import os
import stat
from concurrent.futures import ThreadPoolExecutor

import pytest

from biblio import create_app
from biblio.config import (
    PARAMETRES,
    Configuration,
    ConfigurationInvalide,
)

from .conftest import ENVIRONNEMENT


@pytest.fixture
def configuration(fichier_config):
    return Configuration({}, fichier_config)


def ecrire(chemin, texte):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte, encoding="utf-8")
    chemin.chmod(0o600)


def test_valeurs_par_defaut_valides():
    for param in PARAMETRES.values():
        if param.defaut is not None:
            assert param.convertir(str(param.defaut)) == param.defaut, param.cle


def test_ordre_de_priorite(fichier_config):
    environ = {}
    configuration = Configuration(environ, fichier_config)

    def lire():
        cle = "couchdb.port"
        return configuration.valeur(cle), configuration.source(cle)

    assert lire() == (5984, "défaut")
    configuration.definir("couchdb.port", "6000")
    assert lire() == (6000, "fichier")
    environ["BIBLIO_COUCHDB_PORT"] = "7000"
    assert lire() == (7000, "environnement")
    environ["BIBLIO_COUCHDB_PORT"] = ""
    assert lire() == (6000, "fichier")
    configuration.retirer("couchdb.port")
    assert lire() == (5984, "défaut")


def test_emplacement_par_defaut(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    attendu = tmp_path / ".config" / "biblio" / "config.ini"
    assert Configuration({}).chemin == attendu


@pytest.mark.parametrize(
    ("cle", "texte"),
    [
        ("couchdb.port", "abc"),
        ("couchdb.port", "0"),
        ("couchdb.port", "65536"),
        ("comptes.longueur_mot_de_passe", "5"),
        ("serveur.https", "peut-être"),
        ("journal.niveau", "bavard"),
        ("journal.fichier", "biblio.log"),
        ("journal.rsyslog_adresse", "tcp://serveur"),
        ("couchdb.url", "192.168.1.16"),
        ("couchdb.url", "ftp://serveur"),
        ("couchdb.url", "http://serveur:5984"),
        ("couchdb.url", "http://admin:secret@serveur"),
        ("couchdb.mot_de_passe", "a\nb"),
        ("couchdb.mot_de_passe", " a"),
        ("couchdb.base", ""),
        ("couchdb.inconnu", "x"),
    ],
)
def test_valeur_refusee(configuration, cle, texte):
    with pytest.raises(ConfigurationInvalide):
        configuration.definir(cle, texte)
    assert not configuration.chemin.exists()


@pytest.mark.parametrize("secret", ["50%", "%(x)s", "#a;b=c", "é=à:ù", "[x]", "a ; b"])
def test_secret_conserve_tel_quel(configuration, secret):
    configuration.definir("couchdb.mot_de_passe", secret)
    relue = Configuration({}, configuration.chemin)
    assert relue.valeur("couchdb.mot_de_passe") == secret


@pytest.mark.skipif(os.name != "posix", reason="droits POSIX")
def test_fichier_prive(configuration):
    configuration.definir("couchdb.port", "6000")
    assert stat.S_IMODE(configuration.chemin.stat().st_mode) == 0o600
    assert configuration.avertissements() == []
    configuration.chemin.chmod(0o644)
    assert "chmod 600" in configuration.avertissements()[0]


def test_seules_les_valeurs_choisies_sont_ecrites(configuration):
    configuration.definir("serveur.https", "oui")
    texte = configuration.chemin.read_text(encoding="utf-8")
    lignes = [li for li in texte.splitlines() if li and not li.startswith("#")]
    assert lignes == ["[serveur]", "https = true"]
    assert [f.name for f in configuration.chemin.parent.iterdir()] == ["config.ini"]


def test_noms_inconnus_signales_sans_bloquer(fichier_config):
    ecrire(fichier_config, "[couchdb]\nprot = 1\n")
    configuration = Configuration({"BIBLIO_COUCHDB_PROT": "1"}, fichier_config)
    assert configuration.valeur("couchdb.port") == 5984
    messages = " ".join(configuration.avertissements())
    assert "BIBLIO_COUCHDB_PROT" in messages
    assert "couchdb.prot" in messages
    assert configuration.retirer("couchdb.prot")
    assert "couchdb.prot" not in " ".join(configuration.avertissements())


@pytest.mark.parametrize(
    "texte",
    ["secret-sans-section\n", "[couchdb]\nsecret-seul\n", "[a]\n[a]\n"],
    ids=["sans-section", "sans-valeur", "en-double"],
)
def test_fichier_illisible(fichier_config, texte):
    ecrire(fichier_config, texte)
    with pytest.raises(ConfigurationInvalide, match="ligne [12]") as erreur:
        Configuration({}, fichier_config).valeur("couchdb.port")
    assert "secret" not in str(erreur.value)


def test_fichier_du_bloc_notes(fichier_config):
    ecrire(fichier_config, "\ufeff[couchdb]\nport = 6000\n")
    assert Configuration({}, fichier_config).valeur("couchdb.port") == 6000


def test_erreur_sans_citer_la_valeur(fichier_config):
    environ = {"BIBLIO_COUCHDB_URL": "http://admin:tres-secret@serveur"}
    with pytest.raises(ConfigurationInvalide) as erreur:
        Configuration(environ, fichier_config).valeur("couchdb.url")
    assert "BIBLIO_COUCHDB_URL" in str(erreur.value)
    assert "tres-secret" not in str(erreur.value)


def test_cle_secrete_commune_a_tous_les_processus(fichier_config):
    def demarrer(_):
        configuration = Configuration({}, fichier_config)
        configuration.creer_cle_secrete()
        return configuration.valeur("serveur.cle_secrete")

    with ThreadPoolExecutor(8) as taches:
        cles = set(taches.map(demarrer, range(8)))
    assert len(cles) == 1
    assert len(cles.pop()) == 64


def test_demarrage_refuse_sans_compte_couchdb(configuration):
    with pytest.raises(ConfigurationInvalide, match="couchdb.utilisateur"):
        create_app(configuration)


def test_reglages_transmis_a_flask(fichier_config):
    environ = {
        **ENVIRONNEMENT,
        "BIBLIO_SERVEUR_HTTPS": "true",
        "BIBLIO_COUCHDB_BASE": "essai",
    }
    config = create_app(Configuration(environ, fichier_config)).config
    assert config["SESSION_COOKIE_SECURE"] is True
    assert config["COUCHDB_DB"] == "essai"
    assert config["SECRET_KEY"] == "test"


def test_effet_immediat_et_faute_de_frappe(fichier_config):
    configuration = Configuration(ENVIRONNEMENT, fichier_config)
    create_app(configuration)
    cle = "comptes.longueur_mot_de_passe"
    assert configuration.valeur_sure(cle) == 8
    Configuration({}, fichier_config).definir(cle, "12")
    assert configuration.valeur_sure(cle) == 12
    ecrire(fichier_config, "[comptes]\nlongueur_mot_de_passe = douze\n")
    assert configuration.valeur_sure(cle) == 12
