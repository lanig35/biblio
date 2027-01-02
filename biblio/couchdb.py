"""Client de l'API HTTP de CouchDB."""

import logging
import threading
import time
from http.cookiejar import DefaultCookiePolicy
from typing import Any
from urllib.parse import quote, urlsplit

import requests
from flask import Flask, current_app

from . import trace
from .config import Configuration
from .journal import evenement

Document = dict[str, Any]


class ErreurCouchDB(Exception):
    """Réponse inattendue de CouchDB."""

    code = 500
    message = "Une erreur est survenue dans la base de données."
    statut: int | None = None  # statut HTTP renvoyé par CouchDB


class Injoignable(ErreurCouchDB):
    """CouchDB ne répond pas."""

    code = 503
    message = "La base de données ne répond pas. Réessayez dans un instant."


class BaseAbsente(ErreurCouchDB):
    """La base de l'application n'a pas été créée."""

    code = 503
    message = (
        "La base de données n'est pas initialisée : lancez « biblio admin init-db »."
    )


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

    def __init__(
        self,
        url: str,
        utilisateur: str,
        mot_de_passe: str,
        delai: int = 10,
        trace_: str = "non",
    ) -> None:
        self.url = url.rstrip("/")
        self._auth = (utilisateur, mot_de_passe)
        self._delai = delai
        self._trace = trace_
        self._local = threading.local()

    def _session(self, service: bool = True) -> requests.Session:
        """Session HTTP du thread : compte de service, ou aucun compte."""
        nom = "service" if service else "anonyme"
        if not hasattr(self._local, nom):
            session = requests.Session()
            # Sans compte, une fonction neutre évite que requests lise ~/.netrc.
            session.auth = self._auth if service else lambda requete: requete
            session.headers["Accept"] = "application/json"
            # Depuis la version 3.4, CouchDB peut répondre à Basic par un cookie.
            # Refuser les cookies évite d'en envoyer un périmé, ou celui d'un autre.
            session.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))
            setattr(self._local, nom, session)
        return getattr(self._local, nom)

    def _envoyer(
        self,
        session: requests.Session,
        methode: str,
        *chemin: str,
        brut: bool = False,
        **options: Any,
    ) -> tuple[Any, str | None]:
        """Envoie une requête. Renvoie le JSON et le cookie AuthSession éventuel.

        Avec `brut`, renvoie les octets reçus à la place du JSON.
        """
        route = "/" + "/".join(quote(partie, safe="") for partie in chemin)
        url = self.url + route
        debut = time.perf_counter()
        statut, octets = None, 0
        try:
            reponse = session.request(methode, url, timeout=self._delai, **options)
            statut, octets = reponse.status_code, len(reponse.content)
            reponse.raise_for_status()
            contenu = reponse.content if brut else reponse.json()
            return contenu, reponse.cookies.get("AuthSession")
        except (requests.ConnectionError, requests.Timeout) as erreur:
            raise Injoignable(f"{methode} {url} : {erreur}") from erreur
        except requests.HTTPError as erreur:
            statut = erreur.response.status_code
            classe = {404: Introuvable, 409: Conflit}.get(statut, ErreurCouchDB)
            echec = classe(str(erreur))
            echec.statut = statut
            raise echec from erreur
        except requests.exceptions.RequestException as erreur:
            raise ErreurCouchDB(f"{methode} {url} : {erreur}") from erreur
        finally:
            trace.noter(
                self._trace,
                methode,
                route,
                options,
                statut=statut,
                duree=time.perf_counter() - debut,
                octets=octets,
            )

    def _requete(self, methode: str, *chemin: str, **options: Any) -> Any:
        """Requête faite avec le compte de service."""
        return self._envoyer(self._session(), methode, *chemin, **options)[0]

    def ouvrir_session(self, nom: str, mot_de_passe: str) -> str | None:
        """Vérifie un mot de passe. Renvoie le cookie, ou None s'il est refusé."""
        try:
            _, cookie = self._envoyer(
                self._session(service=False),
                "POST",
                "_session",
                json={"name": nom, "password": mot_de_passe},
            )
        except ErreurCouchDB as erreur:
            # 403 : compte verrouillé après trop d'essais, depuis la version 3.4.
            if erreur.statut in (401, 403):
                return None
            raise
        return cookie

    def lire_session(self, cookie: str) -> tuple[str | None, list[str], str]:
        """Nom et rôles du titulaire du cookie, et cookie à garder.

        Le nom est None si la session a expiré. CouchDB renouvelle le cookie
        quand la session est utilisée : le nouveau remplace alors l'ancien.
        """
        try:
            reponse, nouveau = self._envoyer(
                self._session(service=False),
                "GET",
                "_session",
                headers={"Cookie": f"AuthSession={cookie}"},
            )
        except ErreurCouchDB as erreur:
            if erreur.statut in (400, 401, 403):
                return None, [], cookie
            raise
        contexte = reponse["userCtx"]
        return contexte["name"], contexte["roles"], nouveau or cookie

    def lire(self, base: str, identifiant: str) -> Document:
        """Lit un document, `_id` et `_rev` compris."""
        return self._requete("GET", base, identifiant)

    def lire_plusieurs(self, base: str, identifiants: list[str]) -> list[Document]:
        """Lit des documents dans l'ordre demandé. Ignore ceux qui n'existent plus."""
        reponse = self._requete(
            "POST",
            base,
            "_all_docs",
            params={"include_docs": "true"},
            json={"keys": identifiants},
        )
        return [ligne["doc"] for ligne in reponse["rows"] if ligne.get("doc")]

    def ecrire(self, base: str, document: Document) -> Document:
        """Crée le document, ou le met à jour s'il porte un `_rev`.

        Renvoie le document avec son nouveau `_rev`.
        """
        reponse = self._requete("PUT", base, document["_id"], json=document)
        return {**document, "_rev": reponse["rev"]}

    def ecrire_lot(self, base: str, documents: list[Document]) -> list[str]:
        """Écrit plusieurs documents en un appel. Renvoie les `_id` refusés.

        CouchDB répond pour chaque document : les autres sont bien enregistrés.
        """
        reponse = self._requete("POST", base, "_bulk_docs", json={"docs": documents})
        return [resultat["id"] for resultat in reponse if "error" in resultat]

    def supprimer(self, base: str, identifiant: str, rev: str) -> None:
        """Supprime la révision `rev` du document."""
        self._requete("DELETE", base, identifiant, params={"rev": rev})

    def lire_piece(self, base: str, identifiant: str, nom: str) -> bytes:
        """Lit une pièce jointe."""
        return self._requete("GET", base, identifiant, nom, brut=True)

    def joindre(
        self,
        base: str,
        identifiant: str,
        nom: str,
        contenu: bytes,
        type_: str,
        rev: str,
    ) -> None:
        """Ajoute ou remplace une pièce jointe. Change le `_rev` du document."""
        self._requete(
            "PUT",
            base,
            identifiant,
            nom,
            params={"rev": rev},
            data=contenu,
            headers={"Content-Type": type_},
        )

    def detacher(self, base: str, identifiant: str, nom: str, rev: str) -> None:
        """Supprime une pièce jointe. Change le `_rev` du document."""
        self._requete("DELETE", base, identifiant, nom, params={"rev": rev})

    def chercher(
        self,
        base: str,
        selecteur: dict[str, Any],
        *,
        champs: list[str] | None = None,
        tri: list[dict[str, str]] | None = None,
        limite: int = 25,
        signet: str | None = None,
        saut: int = 0,
        index: str | None = None,
        sans_index: bool = False,
    ) -> tuple[list[Document], str | None]:
        """Requête Mango. Renvoie une page de documents et le signet de la suivante.

        CouchDB signale les requêtes sans index, et l'avertissement est journalisé.
        `index` impose un index, sinon CouchDB le choisit.
        `sans_index` indique que le parcours de la base est voulu.
        """
        corps: dict[str, Any] = {"selector": selecteur, "limit": limite}
        if champs:
            corps["fields"] = champs
        if tri:
            corps["sort"] = tri
        if signet:
            corps["bookmark"] = signet
        if saut:
            corps["skip"] = saut
        if index:
            corps["use_index"] = [index, index]
        reponse = self._requete("POST", base, "_find", json=corps)
        avertissement = reponse.get("warning")
        if avertissement and not sans_index:
            evenement(
                "couchdb.sans_index",
                "Requête Mango sans index",
                logging.WARNING,
                base=base,
                detail=avertissement,
            )
        return reponse["docs"], reponse.get("bookmark")

    def vue(
        self, base: str, dessin: str, nom: str, **parametres: Any
    ) -> list[dict[str, Any]]:
        """Lignes d'une vue MapReduce. Les paramètres passent dans le corps."""
        reponse = self._requete(
            "POST", base, "_design", dessin, "_view", nom, json=parametres
        )
        return reponse["rows"]

    def version(self) -> str:
        """Version du serveur."""
        return self._requete("GET")["version"]

    def roles_service(self) -> list[str]:
        """Rôles du compte de service."""
        return self._requete("GET", "_session")["userCtx"]["roles"]

    def bases(self) -> list[str]:
        """Noms des bases du serveur."""
        return self._requete("GET", "_all_dbs")

    def infos_base(self, base: str) -> dict[str, Any]:
        """Informations sur une base."""
        return self._requete("GET", base)

    def creer_base(self, base: str) -> None:
        """Crée une base."""
        self._requete("PUT", base)

    def supprimer_base(self, base: str) -> None:
        """Supprime une base et tout son contenu."""
        self._requete("DELETE", base)

    def fermer_base(self, base: str) -> None:
        """Réserve la base aux administrateurs CouchDB."""
        acces = {"names": [], "roles": ["_admin"]}
        self._requete(
            "PUT", base, "_security", json={"admins": acces, "members": acces}
        )

    def noms_index(self, base: str) -> set[str]:
        """Noms des index Mango de la base."""
        return {
            index["name"] for index in self._requete("GET", base, "_index")["indexes"]
        }

    def creer_index(self, base: str, nom: str, champs: list[str]) -> bool:
        """Crée un index Mango. Renvoie False s'il existait déjà."""
        reponse = self._requete(
            "POST",
            base,
            "_index",
            json={"index": {"fields": champs}, "ddoc": nom, "name": nom},
        )
        return reponse["result"] == "created"


def adresse(url: str, port: int) -> str:
    """Adresse complète, avec le port après le nom du serveur."""
    parties = urlsplit(url)
    return parties._replace(netloc=f"{parties.netloc}:{port}").geturl().rstrip("/")


def depuis_configuration(configuration: Configuration) -> ClientCouchDB:
    """Crée le client du compte de service, sans contacter CouchDB."""
    valeur = configuration.valeur
    return ClientCouchDB(
        adresse(valeur("couchdb.url"), valeur("couchdb.port")),
        valeur("couchdb.utilisateur"),
        valeur("couchdb.mot_de_passe"),
        valeur("couchdb.delai"),
        valeur("couchdb.trace"),
    )


def init_app(app: Flask) -> None:
    """Attache le client à l'application."""
    configuration = app.extensions["configuration"]
    app.extensions["couchdb"] = depuis_configuration(configuration)


def client() -> ClientCouchDB:
    """Client de l'application courante."""
    return current_app.extensions["couchdb"]
