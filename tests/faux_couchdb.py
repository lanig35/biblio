"""Petit CouchDB en mémoire, pour les documents du catalogue.

Il reproduit les révisions, les conflits, `_find` et les deux vues. Il refuse un
opérateur Mango qu'il ne connaît pas, plutôt que de mal répondre.
"""

import json
import re
from collections import Counter
from urllib.parse import parse_qs, unquote, urlsplit


class FauxCouchDB:
    """Base `biblio` et comptes de `_users`."""

    def __init__(self, serveur, url):
        self.documents = {}
        self.comptes = {}
        self.personne = None
        racine = re.escape(url)
        serveur.assert_all_requests_are_fired = False
        for methode, chemin, reponse in (
            ("GET", r"/_session", self._session),
            ("GET", r"/_users/[^/]+", self._compte),
            ("POST", r"/biblio/_find", self._find),
            ("POST", r"/biblio/_design/catalogue/_view/\w+", self._vue),
            ("GET", r"/biblio/document[^/?]+", self._lire),
            ("PUT", r"/biblio/document[^/?]+", self._ecrire),
            ("DELETE", r"/biblio/document[^/?]+(\?.*)?", self._supprimer),
        ):
            serveur.add_callback(methode, re.compile(f"{racine}{chemin}$"), reponse)

    @staticmethod
    def _reponse(contenu, statut=200):
        return statut, {}, json.dumps(contenu)

    def _session(self, _):
        nom, roles = self.personne or (None, [])
        return self._reponse({"userCtx": {"name": nom, "roles": roles}})

    def _compte(self, requete):
        nom = unquote(requete.url).rpartition(":")[2]
        if nom not in self.comptes:
            return self._reponse({"error": "not_found"}, 404)
        return self._reponse(self.comptes[nom])

    @staticmethod
    def _cle(requete):
        return unquote(urlsplit(requete.url).path.rpartition("/")[2])

    def _lire(self, requete):
        document = self.documents.get(self._cle(requete))
        if document is None:
            return self._reponse({"error": "not_found"}, 404)
        return self._reponse(document)

    def _perimee(self, cle, rev):
        return self.documents.get(cle, {}).get("_rev") != rev

    def _ecrire(self, requete):
        cle, document = self._cle(requete), json.loads(requete.body)
        if self._perimee(cle, document.get("_rev")):
            return self._reponse({"error": "conflict"}, 409)
        rang = int(document.get("_rev", "0-").split("-")[0]) + 1
        self.documents[cle] = {**document, "_rev": f"{rang}-x"}
        return self._reponse({"ok": True, "rev": f"{rang}-x"}, 201)

    def _supprimer(self, requete):
        cle = self._cle(requete)
        if self._perimee(cle, parse_qs(urlsplit(requete.url).query)["rev"][0]):
            return self._reponse({"error": "conflict"}, 409)
        del self.documents[cle]
        return self._reponse({"ok": True})

    def _convient(self, document, selecteur):
        for champ, attendu in selecteur.items():
            if champ == "$or":
                if not any(self._convient(document, choix) for choix in attendu):
                    return False
            elif attendu == {"$gt": None}:
                if document.get(champ) is None:
                    return False
            elif isinstance(attendu, dict):
                raise NotImplementedError(attendu)
            elif document.get(champ) != attendu:
                return False
        return True

    def _find(self, requete):
        corps = json.loads(requete.body)
        trouves = [
            document
            for document in self.documents.values()
            if self._convient(document, corps["selector"])
        ]
        for tri in reversed(corps.get("sort", [])):
            ((champ, _),) = tri.items()
            trouves.sort(key=lambda document: document[champ].casefold())
        debut = corps.get("skip", 0)
        page = trouves[debut : debut + corps["limit"]]
        return self._reponse({"docs": page, "bookmark": "nil"})

    def _vue(self, requete):
        options = json.loads(requete.body)
        nombres = Counter()
        for document in self.documents.values():
            qui = document["proprietaire"] if document["prive"] else None
            if requete.url.endswith("visibles"):
                nombres[qui] += qui in options["keys"]
            elif [qui] == options["startkey"]:
                nombres.update((qui, genre) for genre in document["genres"])
        lignes = [{"key": cle, "value": n} for cle, n in nombres.items() if n]
        return self._reponse({"rows": lignes})
