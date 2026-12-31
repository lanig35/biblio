"""Client de l'API HTTP de CouchDB."""

import threading
from http.cookiejar import DefaultCookiePolicy
from typing import Any
from urllib.parse import quote

import requests
from flask import Flask, current_app

DELAI = 10

Document = dict[str, Any]


class ErreurCouchDB(Exception):
    """Réponse inattendue de CouchDB."""

    code = 500
    message = "Une erreur est survenue dans la base de données."


class Injoignable(ErreurCouchDB):
    """CouchDB ne répond pas."""

    code = 503
    message = "La base de données ne répond pas. Réessayez dans un instant."


class BaseAbsente(ErreurCouchDB):
    """La base de l'application n'a pas été créée."""

    code = 503
    message = "La base de données n'est pas initialisée : lancez « flask init-db »."


class Introuvable(ErreurCouchDB):
    """Le document ou la base n'existe pas."""

    code = 404
    message = "Cet élément n'existe pas ou n'est plus disponible."


class Conflit(ErreurCouchDB):
    """Le `_rev` fourni n'est plus le dernier."""

    code = 409
    message = "Cet élément a été modifié entre-temps. Rechargez-le puis recommencez."


class ClientCouchDB:
    """Accès aux bases avec le compte de service.

    `requests.Session` n'est pas garantie entre threads : chaque thread a la sienne.
    """

    def __init__(self, url: str, utilisateur: str, mot_de_passe: str) -> None:
        self._url = url.rstrip("/")
        self._auth = (utilisateur, mot_de_passe)
        self._local = threading.local()

    @property
    def _session(self) -> requests.Session:
        if not hasattr(self._local, "session"):
            session = requests.Session()
            session.auth = self._auth
            session.headers["Accept"] = "application/json"
            # Depuis la version 3.4, CouchDB peut répondre à Basic par un cookie.
            # Le refuser évite d'envoyer plus tard un cookie périmé.
            session.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))
            self._local.session = session
        return self._local.session

    def _requete(self, methode: str, *chemin: str, **options: Any) -> Any:
        url = "/".join([self._url, *(quote(partie, safe="") for partie in chemin)])
        try:
            reponse = self._session.request(methode, url, timeout=DELAI, **options)
            reponse.raise_for_status()
            return reponse.json()
        except (requests.ConnectionError, requests.Timeout) as erreur:
            raise Injoignable(f"{methode} {url} : {erreur}") from erreur
        except requests.HTTPError as erreur:
            classe = {404: Introuvable, 409: Conflit}.get(
                erreur.response.status_code, ErreurCouchDB
            )
            raise classe(str(erreur)) from erreur
        except requests.exceptions.RequestException as erreur:
            raise ErreurCouchDB(f"{methode} {url} : {erreur}") from erreur

    def lire(self, base: str, identifiant: str) -> Document:
        """Lit un document, `_id` et `_rev` compris."""
        return self._requete("GET", base, identifiant)

    def ecrire(self, base: str, document: Document) -> Document:
        """Crée le document, ou le met à jour s'il porte un `_rev`.

        Renvoie le document avec son nouveau `_rev`.
        """
        reponse = self._requete("PUT", base, document["_id"], json=document)
        return {**document, "_rev": reponse["rev"]}

    def supprimer(self, base: str, identifiant: str, rev: str) -> None:
        """Supprime la révision `rev` du document."""
        self._requete("DELETE", base, identifiant, params={"rev": rev})

    def chercher(
        self,
        base: str,
        selecteur: dict[str, Any],
        *,
        tri: list[dict[str, str]] | None = None,
        limite: int = 25,
        signet: str | None = None,
    ) -> tuple[list[Document], str | None]:
        """Requête Mango. Renvoie une page de documents et le signet de la suivante."""
        corps: dict[str, Any] = {"selector": selecteur, "limit": limite}
        if tri:
            corps["sort"] = tri
        if signet:
            corps["bookmark"] = signet
        reponse = self._requete("POST", base, "_find", json=corps)
        if avertissement := reponse.get("warning"):
            current_app.logger.warning("Requête Mango : %s", avertissement)
        return reponse["docs"], reponse.get("bookmark")

    def bases(self) -> list[str]:
        """Noms des bases du serveur."""
        return self._requete("GET", "_all_dbs")

    def infos_base(self, base: str) -> dict[str, Any]:
        """Informations sur une base."""
        return self._requete("GET", base)

    def creer_base(self, base: str) -> None:
        """Crée une base."""
        self._requete("PUT", base)

    def fermer_base(self, base: str) -> None:
        """Réserve la base aux administrateurs CouchDB."""
        acces = {"names": [], "roles": ["_admin"]}
        self._requete(
            "PUT", base, "_security", json={"admins": acces, "members": acces}
        )

    def creer_index(self, base: str, nom: str, champs: list[str]) -> bool:
        """Crée un index Mango. Renvoie False s'il existait déjà."""
        reponse = self._requete(
            "POST",
            base,
            "_index",
            json={"index": {"fields": champs}, "ddoc": nom, "name": nom},
        )
        return reponse["result"] == "created"


def init_app(app: Flask) -> None:
    """Attache le client à l'application, sans contacter CouchDB."""
    app.extensions["couchdb"] = ClientCouchDB(
        app.config["COUCHDB_URL"],
        app.config["COUCHDB_USER"],
        app.config["COUCHDB_PASSWORD"],
    )


def client() -> ClientCouchDB:
    """Client de l'application courante."""
    return current_app.extensions["couchdb"]
