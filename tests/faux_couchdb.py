"""Petit CouchDB en mémoire, pour les documents du catalogue.

Il reproduit les révisions, les conflits, `_find` et les trois vues. Il refuse un
opérateur Mango qu'il ne connaît pas, plutôt que de mal répondre.
"""

import json
import re
from collections import Counter
from urllib.parse import parse_qs, unquote, urlsplit

ABSENT = object()


class FauxCouchDB:
    """Base `biblio` et comptes de `_users`."""

    def __init__(self, serveur, url):
        self.documents = {}
        self.comptes = {}
        self.requetes = []
        self.personne = None
        racine = re.escape(url)
        serveur.assert_all_requests_are_fired = False
        for methode, chemin, reponse in (
            ("GET", r"/_session", self._session),
            ("GET", r"/_users/[^/]+", self._compte),
            ("POST", r"/biblio/_find", self._find),
            ("POST", r"/biblio/_design/catalogue/_view/\w+", self._vue),
            ("POST", r"/biblio/_all_docs\?include_docs=true", self._plusieurs),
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
        """Mango, pour les opérateurs que Biblio emploie."""
        return all(
            self._groupe(document, champ, attendu)
            if champ in ("$and", "$or", "$nor")
            else self._valeur_convient(self._champ(document, champ), attendu)
            for champ, attendu in selecteur.items()
        )

    def _groupe(self, document, operateur, choix):
        resultats = [self._convient(document, selecteur) for selecteur in choix]
        if operateur == "$and":
            return all(resultats)
        return any(resultats) == (operateur == "$or")

    @staticmethod
    def _champ(document, chemin):
        for nom in chemin.split("."):
            if not isinstance(document, dict) or nom not in document:
                return ABSENT
            document = document[nom]
        return document

    def _valeur_convient(self, valeur, attendu):
        if valeur is ABSENT:
            return False
        if not isinstance(attendu, dict):
            return valeur == attendu
        if any(not cle.startswith("$") for cle in attendu):
            return self._convient(valeur, attendu)
        return all(self._operateur(valeur, *paire) for paire in attendu.items())

    def _operateur(self, valeur, operateur, attendu):
        # Comme CouchDB, null est plus petit que tout nombre.
        rang = (valeur is not None, valeur or 0)
        match operateur:
            case "$gt" if attendu is None:
                return valeur is not None
            case "$gte":
                return rang >= (True, attendu)
            case "$lte":
                return rang <= (True, attendu)
            case "$in":
                return valeur in attendu
            case "$all":
                return all(element in valeur for element in attendu)
            case "$size":
                return len(valeur) == attendu
            case "$regex":
                return isinstance(valeur, str) and bool(re.search(attendu, valeur))
            case "$type" if attendu == "string":
                return isinstance(valeur, str)
            case "$elemMatch":
                return any(self._valeur_convient(v, attendu) for v in valeur)
        raise NotImplementedError(operateur)

    def _find(self, requete):
        corps = json.loads(requete.body)
        self.requetes.append(corps)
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

    def _plusieurs(self, requete):
        lignes = [
            {"key": cle, "doc": self.documents.get(cle)}
            for cle in json.loads(requete.body)["keys"]
        ]
        return self._reponse({"rows": lignes})

    def _mots(self, options):
        debut, fin = options["startkey"], options["endkey"]
        return [
            {"id": cle, "key": [qui, mot], "value": document["recherche"]["titre"]}
            for cle, document in self.documents.items()
            for qui in [document["proprietaire"] if document["prive"] else None]
            for texte in (
                document["recherche"]["titre"],
                *(p["nom"] for p in document["recherche"]["personnes"]),
            )
            for mot in texte.split()
            if qui == debut[0] and debut[1] <= mot <= fin[1]
        ]

    def _vue(self, requete):
        options = json.loads(requete.body)
        if requete.url.endswith("mots"):
            return self._reponse({"rows": self._mots(options)})
        nombres = Counter()
        for document in self.documents.values():
            qui = document["proprietaire"] if document["prive"] else None
            if requete.url.endswith("visibles"):
                nombres[qui] += qui in options["keys"]
            elif [qui] == options["startkey"]:
                nombres.update((qui, genre) for genre in document["genres"])
        lignes = [{"key": cle, "value": n} for cle, n in nombres.items() if n]
        return self._reponse({"rows": lignes})
