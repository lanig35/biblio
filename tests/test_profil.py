"""Profil : API et page."""

import io
import json
import re

import pytest
from PIL import Image

from .conftest import URL, session_couchdb

ADRESSE = f"{URL}/_users/org.couchdb.user%3Aalice"
PIECE = {"digest": "md5-abc", "stub": True, "revpos": 2, "content_type": "image/webp"}
COMPTE = {
    "_id": "org.couchdb.user:alice",
    "_rev": "4-d",
    "type": "user",
    "name": "alice",
    "roles": ["todo", "biblio"],
    "derived_key": "empreinte",
    "salt": "sel",
    "todo_reglages": {"theme": "sombre"},
    "biblio_profil": {"nom": "Alice Martin", "mail": "alice@example.org"},
}
AVEC_PHOTO = {**COMPTE, "_attachments": {"avatar": PIECE}}
JETON = {"jeton": "jeton"}


def png(taille=(300, 200)):
    sortie = io.BytesIO()
    Image.new("RGB", taille, "red").save(sortie, "PNG")
    return sortie.getvalue()


def envoye(appel):
    return json.loads(appel.calls[0].request.body)


@pytest.fixture
def compte(serveur):
    """Document d'alice, avec une photo."""
    return serveur.get(ADRESSE, json=AVEC_PHOTO)


def test_lire(connecte, compte):
    profil = connecte.get("/api/v1/profil").json
    assert profil.pop("avatar").startswith("/api/v1/utilisateurs/alice/avatar?v=")
    assert profil == {
        "identifiant": "alice",
        "nom": "Alice Martin",
        "mail": "alice@example.org",
        "photo": True,
        "_rev": "4-d",
    }


def test_modifier_ne_touche_qu_au_profil(connecte, serveur, compte):
    appel = serveur.put(ADRESSE, json={"ok": True, "rev": "5-e"}, status=201)
    corps = {"nom": "  Alice   Durand ", "mail": "", "_rev": "4-d"}
    reponse = connecte.put("/api/v1/profil", json=corps)
    assert reponse.status_code == 200
    assert (reponse.json["nom"], reponse.json["_rev"]) == ("Alice Durand", "5-e")
    attendu = {"biblio_profil": {"nom": "Alice Durand", "mail": ""}}
    # Photo, empreinte du mot de passe et champs des autres applications compris.
    assert envoye(appel) == {**AVEC_PHOTO, **attendu}


def test_revision_perimee(connecte, compte):
    corps = {"nom": "A", "mail": "", "_rev": "3-c"}
    assert connecte.put("/api/v1/profil", json=corps).status_code == 409


@pytest.mark.parametrize(
    ("corps", "champ"),
    [
        ({"nom": "x" * 81}, "nom"),
        ({"nom": "a\u202eb"}, "nom"),
        ({"mail": "alice"}, "mail"),
        ({"nom": None}, "nom"),
        ({"roles": ["biblio_admin"]}, "roles"),
    ],
)
def test_profil_refuse(connecte, corps, champ):
    reponse = connecte.put("/api/v1/profil", json={"_rev": "4-d", **corps})
    assert reponse.status_code == 400
    assert list(reponse.json["errors"]["json"]) == [champ]


def test_page(connecte, compte):
    page = connecte.get("/profil").text
    assert 'value="Alice Martin"' in page
    assert "Retirer la photo" in page
    assert page.count("btn-primary") == 1
    assert page.count('aria-current="page"') == 1
    assert "<script" not in page


def test_page_sans_photo_ni_nom(connecte, serveur):
    serveur.get(ADRESSE, json={k: v for k, v in COMPTE.items() if k != "biblio_profil"})
    page = connecte.get("/profil").text
    assert "Vos initiales la remplacent" in page
    assert "Retirer la photo" not in page


def test_page_enregistrer(connecte, serveur, compte):
    serveur.put(ADRESSE, json={"ok": True, "rev": "5-e"}, status=201)
    donnees = {**JETON, "nom": "Alice", "mail": "a@b.fr", "_rev": "4-d"}
    reponse = connecte.post("/profil", data=donnees, follow_redirects=True)
    assert "Votre profil est enregistré" in reponse.text


def test_page_garde_la_saisie_refusee(connecte, compte):
    donnees = {**JETON, "nom": "Nouveau <b>", "mail": "faux", "_rev": "4-d"}
    reponse = connecte.post("/profil", data=donnees)
    assert reponse.status_code == 400
    assert 'value="Nouveau &lt;b&gt;"' in reponse.text
    assert "Adresse mail incorrecte" in reponse.text


def test_page_conflit(connecte, compte):
    donnees = {**JETON, "nom": "Nouveau", "mail": "", "_rev": "3-c"}
    reponse = connecte.post("/profil", data=donnees)
    assert reponse.status_code == 409
    assert "a changé ailleurs" in reponse.text
    assert 'value="Nouveau"' in reponse.text


@pytest.fixture
def mot_de_passe(serveur, navigateur):
    """CouchDB accepte « ancien-secret », puis « nouveau-secret »."""
    etat = {"actuel": "ancien-secret", "roles": ["biblio"]}

    def ouvrir(requete):
        if json.loads(requete.body)["password"] != etat["actuel"]:
            return 401, {}, "{}"
        cookie = {"Set-Cookie": f"AuthSession={etat['actuel']}; Path=/"}
        return 200, cookie, '{"ok": true}'

    def ecrire(requete):
        etat["envoye"] = json.loads(requete.body)
        etat["actuel"] = etat["envoye"]["password"]
        return 201, {}, '{"ok": true, "rev": "5-e"}'

    def lire(requete):
        return 200, {}, json.dumps(session_couchdb("alice", *etat["roles"]))

    serveur.assert_all_requests_are_fired = False
    serveur.add_callback("POST", f"{URL}/_session", ouvrir)
    serveur.add_callback("GET", f"{URL}/_session", lire)
    serveur.add_callback("PUT", ADRESSE, ecrire)
    with navigateur.session_transaction() as session:
        session.update(couchdb="cookie", jeton="jeton")
    return etat


def test_changer_le_mot_de_passe(navigateur, compte, mot_de_passe):
    corps = {"actuel": "ancien-secret", "nouveau": "nouveau-secret"}
    reponse = navigateur.put("/api/v1/profil/mot-de-passe", json=corps)
    assert reponse.status_code == 204
    assert mot_de_passe["envoye"] == {**AVEC_PHOTO, "password": "nouveau-secret"}
    with navigateur.session_transaction() as session:
        assert session["couchdb"] == "nouveau-secret"


@pytest.mark.parametrize(
    ("actuel", "nouveau", "confirmation", "message"),
    [
        ("faux", "nouveau-secret", "nouveau-secret", "pas votre mot de passe actuel"),
        ("", "nouveau-secret", "nouveau-secret", "pas votre mot de passe actuel"),
        ("ancien-secret", "court", "court", "au moins 8"),
        ("ancien-secret", "nouveau-secret", "autre", "pas le même"),
    ],
)
def test_mot_de_passe_refuse(
    navigateur, compte, mot_de_passe, actuel, nouveau, confirmation, message
):
    donnees = {"actuel": actuel, "nouveau": nouveau, "confirmation": confirmation}
    reponse = navigateur.post("/profil/mot-de-passe", data={**JETON, **donnees})
    assert reponse.status_code == 400
    assert message in reponse.text.replace("&#39;", "'")
    assert "envoye" not in mot_de_passe
    assert "nouveau-secret" not in reponse.text
    # Le curseur va au champ en erreur, seul de la page.
    (cible,) = re.findall(r"<input[^>]* autofocus[^>]*>", reponse.text)
    assert 'aria-invalid="true"' in cible


def test_compte_administrateur_du_serveur(navigateur, compte, mot_de_passe):
    mot_de_passe["roles"] = ["_admin", "biblio"]
    corps = {"actuel": "ancien-secret", "nouveau": "nouveau-secret"}
    reponse = navigateur.put("/api/v1/profil/mot-de-passe", json=corps)
    assert reponse.status_code == 400
    assert "administrateur du serveur" in reponse.text
    assert "envoye" not in mot_de_passe


def test_photo_par_la_page(connecte, serveur, compte):
    appel = serveur.put(f"{ADRESSE}/avatar", json={"ok": True}, status=201)
    donnees = {**JETON, "photo": (io.BytesIO(png()), "moi.png")}
    reponse = connecte.post("/profil/photo", data=donnees, follow_redirects=True)
    assert "Votre photo est enregistrée" in reponse.text
    requete = appel.calls[0].request
    assert requete.url.endswith("?rev=4-d")
    assert requete.headers["Content-Type"] == "image/webp"
    assert Image.open(io.BytesIO(requete.body)).size == (256, 256)


@pytest.mark.parametrize(
    ("contenu", "message"),
    [
        (b"", "Choisissez une photo"),
        (b"texte", "PNG, JPEG ou WebP lisible"),
        (b"x" * 5_000_001, "dépasse 5 Mo"),
    ],
)
def test_photo_refusee(connecte, compte, contenu, message):
    donnees = {**JETON, "photo": (io.BytesIO(contenu), "moi.png")}
    reponse = connecte.post("/profil/photo", data=donnees)
    assert reponse.status_code == 400
    assert message in reponse.text
    assert re.search(r'<input type="file"[^>]* autofocus>', reponse.text)


@pytest.mark.parametrize("fin", ["photo", "photo/retirer", "mot-de-passe"])
def test_adresse_d_un_formulaire_rechargee(connecte, fin):
    reponse = connecte.get(f"/profil/{fin}")
    assert (reponse.status_code, reponse.location) == (302, "/profil")


def test_envois_limites(navigateur):
    """Les autres routes n'acceptent pas plus de 1 Mo."""
    gros = {"identifiant": "x" * 1_100_000, "mot_de_passe": "x"}
    assert navigateur.post("/api/v1/session", json=gros).status_code == 413
    assert navigateur.post("/connexion", data=gros).status_code == 413


def test_retirer_la_photo(connecte, serveur, compte):
    appel = serveur.delete(f"{ADRESSE}/avatar", json={"ok": True})
    connecte.post("/profil/photo/retirer", data=JETON)
    assert appel.calls[0].request.url.endswith("?rev=4-d")


def test_avatar_photo(connecte, serveur, compte):
    serveur.get(f"{ADRESSE}/avatar", body=b"octets")
    reponse = connecte.get("/api/v1/utilisateurs/alice/avatar")
    assert (reponse.data, reponse.mimetype) == (b"octets", "image/webp")
    assert reponse.headers["X-Content-Type-Options"] == "nosniff"
    assert reponse.headers["Cache-Control"] == "private, max-age=3600"


def test_avatar_initiales(connecte, serveur):
    serveur.get(ADRESSE, json=COMPTE)
    reponse = connecte.get("/api/v1/utilisateurs/alice/avatar")
    assert reponse.mimetype == "image/svg+xml"
    assert ">AM</text>" in reponse.text


def test_compte_d_une_autre_application_invisible(connecte, serveur):
    serveur.get(ADRESSE, json={**COMPTE, "roles": ["todo"]})
    assert connecte.get("/api/v1/utilisateurs/alice/avatar").status_code == 404
