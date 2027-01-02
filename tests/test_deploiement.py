"""Biblio derrière nginx, et fichiers de déploiement."""

import re
from pathlib import Path

import pytest

from biblio import create_app
from biblio.config import PARAMETRES, Configuration

from .conftest import ENVIRONNEMENT, URL

DOSSIER = Path(__file__).parent.parent / "deploiement"


@pytest.mark.parametrize(
    ("proxy", "attendue"), [("true", "192.168.1.20"), ("false", "127.0.0.1")]
)
def test_adresse_du_visiteur(serveur, caplog, fichier_config, proxy, attendue):
    """Sans nginx, l'en-tête vient du visiteur : il ne faut pas le croire."""
    reglages = {**ENVIRONNEMENT, "BIBLIO_SERVEUR_PROXY": proxy}
    app = create_app(Configuration(reglages, fichier_config))
    serveur.post(f"{URL}/_session", json={}, status=401)
    corps = {"identifiant": "alice", "mot_de_passe": "faux"}
    entetes = {"X-Forwarded-For": "10.0.0.1, 192.168.1.20"}
    reponse = app.test_client().post("/api/v1/session", json=corps, headers=entetes)
    assert reponse.status_code == 401
    (refus,) = [r for r in caplog.records if r.evenement == "connexion.refusee"]
    assert refus.champs["ip"] == attendue


def test_hote_transmis_par_nginx_seulement(fichier_config, caplog):
    """X-Forwarded-Host ne doit pas tromper le contrôle de l'origine."""
    reglages = {**ENVIRONNEMENT, "BIBLIO_SERVEUR_PROXY": "true"}
    app = create_app(Configuration(reglages, fichier_config))
    entetes = {"Origin": "http://pirate.test", "X-Forwarded-Host": "pirate.test"}
    app.test_client().post("/api/v1/session", json={}, headers=entetes)
    (refus,) = [r for r in caplog.records if r.evenement == "requete.suspecte"]
    assert refus.champs["raison"] == "origine"


def test_nginx_laisse_passer_les_photos():
    limite = re.search(
        r"client_max_body_size (\d+)m;", (DOSSIER / "nginx.conf").read_text()
    )
    assert int(limite[1]) > PARAMETRES["comptes.taille_photo"].maxi


def test_meme_port_partout():
    service = (DOSSIER / "biblio.service").read_text()
    nginx = (DOSSIER / "nginx.conf").read_text()
    adresse = f"127.0.0.1:{PARAMETRES['serveur.port'].defaut}"
    assert f"--bind {adresse}" in service
    assert f"proxy_pass http://{adresse};" in nginx
