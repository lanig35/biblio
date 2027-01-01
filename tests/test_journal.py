"""Journalisation : événements, destinations et pannes."""

import json
import logging
import socket
import sys

import pytest

from biblio import create_app, journal
from biblio.config import Configuration

from .conftest import ENVIRONNEMENT, URL, session_couchdb
from .test_acces import COOKIE


@pytest.fixture(autouse=True)
def journal_propre():
    """Ferme les destinations après chaque test."""
    yield
    journal.configurer(Configuration({}), lambda record: {})


@pytest.fixture
def configurer(fichier_config):
    """Installe les destinations voulues."""

    def installer(console=False, **reglages):
        environ = {f"BIBLIO_JOURNAL_{nom.upper()}": v for nom, v in reglages.items()}
        configuration = Configuration(environ, fichier_config)
        journal.configurer(configuration, lambda record: {}, console=console)

    return installer


@pytest.fixture
def lignes(monkeypatch, tmp_path):
    """Événements écrits en JSON, pour l'application et la CLI."""
    chemin = tmp_path / "biblio.log"
    reglages = {
        "BIBLIO_JOURNAL_FICHIER": str(chemin),
        "BIBLIO_JOURNAL_FORMAT": "json",
    }
    for nom, valeur in reglages.items():
        monkeypatch.setenv(nom, valeur)
        monkeypatch.setitem(ENVIRONNEMENT, nom, valeur)

    def lire():
        if not chemin.exists():
            return []
        return [json.loads(li) for li in chemin.read_text("utf-8").splitlines()]

    return lire


def udp():
    """Serveur UDP local."""
    recepteur = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    recepteur.bind(("127.0.0.1", 0))
    recepteur.settimeout(5)
    return recepteur


# Destinations


def test_fichier_texte(configurer, tmp_path):
    chemin = tmp_path / "biblio.log"
    configurer(fichier=str(chemin))
    journal.evenement("compte.ouvert", "Accès ouvert", compte="alice", vide=None)
    date, reste = chemin.read_text("utf-8").split(" ", 1)
    assert date[10] == "T"
    assert reste == "INFO compte.ouvert : Accès ouvert compte=alice\n"
    assert chemin.stat().st_mode & 0o007 == 0


def test_fichier_suit_la_rotation(configurer, tmp_path):
    chemin = tmp_path / "biblio.log"
    configurer(fichier=str(chemin))
    journal.evenement("a", "Avant")
    chemin.rename(tmp_path / "biblio.log.1")
    journal.evenement("b", "Après")
    assert "Après" in chemin.read_text("utf-8")


def test_une_valeur_ne_peut_pas_imiter_un_evenement(configurer, tmp_path):
    chemin = tmp_path / "biblio.log"
    configurer(fichier=str(chemin))
    valeur = 'x"\n2027-01-01 INFO connexion.reussie\u2028\x1b[31m'
    journal.evenement("a", "Message\nfaux", valeur=valeur)
    texte = chemin.read_text("utf-8")
    assert len(texte.splitlines()) == 1
    assert "\x1b" not in texte
    assert r'valeur="x\"\n2027' in texte


def test_trace_decalee_en_texte(configurer, tmp_path):
    chemin = tmp_path / "biblio.log"
    configurer(fichier=str(chemin))
    try:
        raise RuntimeError("panne")
    except RuntimeError:
        logging.getLogger(journal.NOM).exception("Échec")
    premiere, *trace = chemin.read_text("utf-8").splitlines()
    assert "ERROR erreur.imprevue : Échec" in premiere
    assert trace[-1] == "    RuntimeError: panne"


def test_niveau(configurer, tmp_path):
    chemin = tmp_path / "biblio.log"
    configurer(fichier=str(chemin), niveau="warning")
    journal.evenement("a", "Discret")
    journal.evenement("b", "Important", logging.WARNING)
    assert "Discret" not in chemin.read_text("utf-8")
    assert "Important" in chemin.read_text("utf-8")


@pytest.mark.skipif(sys.platform == "win32", reason="journald est propre à Linux")
def test_journald(configurer, monkeypatch, tmp_path, capsys):
    chemin = tmp_path / "s"
    monkeypatch.setattr(journal, "SOCKET_JOURNALD", chemin)
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as recepteur:
        recepteur.bind(str(chemin))
        recepteur.settimeout(5)
        configurer(console=True)
        journal.evenement("a.b", "Titre", logging.WARNING, compte="é", detail="1\n2")
        recu = recepteur.recv(65536)
    assert b"PRIORITY=4\n" in recu
    assert b"SYSLOG_IDENTIFIER=biblio\n" in recu
    assert b"BIBLIO_EVENEMENT=a.b\n" in recu
    assert "BIBLIO_COMPTE=é\n".encode() in recu
    assert b"BIBLIO_DETAIL\n\x03\0\0\0\0\0\0\x001\n2\n" in recu
    # Sous systemd, la sortie d'erreur irait aussi dans journald.
    assert capsys.readouterr().err == ""


def test_rsyslog_udp(configurer):
    with udp() as recepteur:
        port = str(recepteur.getsockname()[1])
        configurer(rsyslog_adresse="127.0.0.1", rsyslog_port=port)
        journal.evenement("compte.cree", "Compte créé", compte="alice")
        recu = recepteur.recv(65536).decode()
        journal.evenement("long", "Long", valeur="é" * 10_000)
        long_ = recepteur.recv(65536)
    assert recu.startswith("<30>1 ")  # daemon, info
    assert " biblio " in recu
    assert recu.endswith(" compte.cree - Compte créé compte=alice")
    assert len(long_) <= journal.TAILLE_SYSLOG
    long_.decode()


def test_rsyslog_tcp_rouvre_la_connexion(configurer):
    with socket.create_server(("127.0.0.1", 0)) as ecoute:
        ecoute.settimeout(5)
        port = str(ecoute.getsockname()[1])
        configurer(
            rsyslog_adresse="127.0.0.1", rsyslog_port=port, rsyslog_protocole="tcp"
        )
        journal.evenement("a", "Un")
        connexion, _ = ecoute.accept()
        with connexion:
            assert connexion.recv(65536).endswith(b" a - Un\n")
        for _ in range(3):  # le premier envoi après une coupure peut se perdre
            journal.evenement("b", "Deux")
        connexion, _ = ecoute.accept()
        with connexion:
            assert b" b - Deux\n" in connexion.recv(65536)


def test_panne_signalee_une_fois(configurer, tmp_path, capsys):
    with socket.create_server(("127.0.0.1", 0)) as ecoute:
        port = str(ecoute.getsockname()[1])
    configurer(
        fichier=str(tmp_path / "absent" / "biblio.log"),
        rsyslog_adresse="127.0.0.1",
        rsyslog_port=port,
        rsyslog_protocole="tcp",
    )
    for _ in range(3):
        journal.evenement("a", "Message")
    erreurs = capsys.readouterr().err.splitlines()
    assert len(erreurs) == 2
    assert "biblio.log" in erreurs[0]
    assert "rsyslog" in erreurs[1]


def test_configuration_incorrecte_journalisee(fichier_config, capsys):
    """Un réglage faux n'empêche pas de signaler le problème."""
    environ = {"BIBLIO_JOURNAL_NIVEAU": "bavard"}
    configuration = Configuration(environ, fichier_config)
    journal.configurer(configuration, lambda record: {}, console=True)
    journal.evenement("a", "Visible")
    assert "Visible" in capsys.readouterr().err


# Événements de l'application


def test_connexion_et_deconnexion(lignes, biblio, serveur):
    navigateur = biblio.test_client()
    identifiants = {"identifiant": "alice", "mot_de_passe": "secret-alice"}
    serveur.post(f"{URL}/_session", json={"ok": True}, headers=COOKIE)
    serveur.get(f"{URL}/_session", json=session_couchdb("alice", "biblio"))
    navigateur.post("/api/v1/session", json=identifiants)
    navigateur.delete("/api/v1/session")
    navigateur.delete("/api/v1/session")  # déjà fermée : pas d'événement
    demarrage, connexion, deconnexion = lignes()
    assert demarrage["evenement"] == "application.demarree"
    assert connexion["evenement"] == "connexion.reussie"
    assert (connexion["utilisateur"], connexion["ip"]) == ("alice", "127.0.0.1")
    assert deconnexion["evenement"] == "connexion.fermee"
    assert deconnexion["compte"] == "alice"
    assert "secret-alice" not in json.dumps(lignes())


def test_connexion_refusee_sans_le_nom(lignes, biblio, serveur):
    serveur.post(f"{URL}/_session", json={}, status=401)
    identifiants = {"identifiant": "mon-mot-de-passe", "mot_de_passe": "secret"}
    biblio.test_client().post("/api/v1/session", json=identifiants)
    refus = lignes()[-1]
    assert (refus["evenement"], refus["level"]) == ("connexion.refusee", "warning")
    assert refus["chemin"] == "/api/v1/session"
    assert "mon-mot-de-passe" not in json.dumps(refus)


def test_compte_sans_acces(lignes, biblio, serveur):
    serveur.post(f"{URL}/_session", json={"ok": True}, headers=COOKIE)
    serveur.get(f"{URL}/_session", json=session_couchdb("bob", "todo"))
    identifiants = {"identifiant": "bob", "mot_de_passe": "secret"}
    biblio.test_client().post("/api/v1/session", json=identifiants)
    assert lignes()[-1]["evenement"] == "connexion.sans_acces"
    assert lignes()[-1]["compte"] == "bob"


def test_session_expiree(lignes, biblio, serveur):
    serveur.get(f"{URL}/_session", json=session_couchdb(None))
    navigateur = biblio.test_client()
    with navigateur.session_transaction() as session:
        session.update(couchdb="cookie", nom="alice")
    navigateur.get("/?q=recherche")
    assert lignes()[-1]["evenement"] == "connexion.expiree"
    assert lignes()[-1]["compte"] == "alice"


def test_requete_suspecte(lignes, biblio):
    biblio.test_client().post("/connexion", data={})
    assert lignes()[-1]["evenement"] == "requete.suspecte"
    assert lignes()[-1]["raison"] == "jeton"


def test_erreur_couchdb(lignes, biblio, serveur):
    serveur.get(f"{URL}/biblio", json={}, status=500)
    biblio.test_client().get("/api/v1/sante?q=prive")
    erreur = lignes()[-1]
    assert (erreur["evenement"], erreur["level"]) == ("couchdb.erreur", "error")
    assert erreur["statut"] == 500
    assert erreur["chemin"] == "/api/v1/sante"


def test_exception_imprevue(lignes, biblio, monkeypatch):
    def echouer(*_):
        raise RuntimeError("panne")

    biblio.testing = False
    monkeypatch.setattr("biblio.schema.verifier", echouer)
    assert biblio.test_client().get("/api/v1/sante").status_code == 500
    assert lignes()[-1]["evenement"] == "erreur.imprevue"
    assert "RuntimeError: panne" in lignes()[-1]["trace"]


def test_ancien_parametre_signale(lignes, fichier_config):
    fichier_config.parent.mkdir(parents=True)
    fichier_config.write_text("[general]\nniveau_journal = info\n", "utf-8")
    fichier_config.chmod(0o600)
    create_app(Configuration(ENVIRONNEMENT, fichier_config))
    assert lignes()[0]["evenement"] == "configuration.douteuse"
    assert "general.niveau_journal" in lignes()[0]["detail"]


# Événements de la CLI


def test_cli_modification(lignes, lancer, monkeypatch):
    monkeypatch.setenv("SUDO_USER", "alain")
    commande = ("config", "set", "couchdb.mot_de_passe")
    assert lancer(*commande, saisie="tres-secret\n")[0] == 0
    modification, appel = lignes()
    assert modification["evenement"] == "configuration.modifiee"
    assert modification["parametre"] == "couchdb.mot_de_passe"
    assert (appel["evenement"], appel["commande"]) == ("cli.appel", "config set")
    assert (appel["code"], appel["sudo"]) == (0, "alain")
    assert appel["systeme"]
    assert "tres-secret" not in json.dumps(lignes())


def test_cli_secret_sur_la_ligne_de_commande(lignes, lancer):
    assert lancer("config", "set", "couchdb.mot_de_passe", "tres-secret")[0] == 2
    assert lignes()[-1]["code"] == 2
    assert "tres-secret" not in json.dumps(lignes())


def test_cli_lecture_au_niveau_debug(lignes, lancer, monkeypatch):
    assert lancer("config", "show")[0] == 0
    assert lignes() == []
    monkeypatch.setenv("BIBLIO_JOURNAL_NIVEAU", "debug")
    lancer("config", "show")
    assert lignes()[-1]["level"] == "debug"


def test_cli_echec_visible(lignes, lancer):
    assert lancer("config", "get", "couchdb.prot")[0] == 1
    assert lignes()[-1]["level"] == "warning"
    assert "Paramètre inconnu" in lignes()[-1]["erreur"]


def test_cli_compte(lignes, lancer, serveur):
    adresse = f"{URL}/_users/org.couchdb.user%3Aalice"
    document = {"_id": "org.couchdb.user:alice", "_rev": "1-a", "roles": []}
    serveur.get(adresse, json=document)
    serveur.put(adresse, json={"rev": "2-b"})
    assert lancer("compte", "ajouter", "alice")[0] == 0
    acces, appel = lignes()
    assert (acces["evenement"], acces["compte"]) == ("compte.ouvert", "alice")
    assert appel["commande"] == "compte ajouter"


def test_cli_n_ecrit_rien_au_terminal(lancer):
    assert lancer("config", "get", "couchdb.port") == (0, "5984\n", "")
