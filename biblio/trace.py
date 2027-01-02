"""Trace des requêtes envoyées à CouchDB, réglée par `couchdb.trace`.

- `resume` : une ligne de journal par requête, et le total de chaque page.
- `complet` : en plus, le contenu envoyé. Il contient des titres et des textes
  recherchés : il n'est écrit que dans un terminal, jamais dans le journal.

Les en-têtes ne sont jamais tracés : ils portent le mot de passe et les cookies.
"""

import json
import sys
from collections.abc import Mapping
from contextlib import suppress
from typing import Any
from urllib.parse import urlencode

from flask import Flask, Response, g, has_request_context, request

from .journal import evenement

# Chemins dont le contenu peut comporter un mot de passe.
SECRETS = ("_session", "_users", "_node")
LONGUEUR_MAXIMALE = 4_000  # caractères affichés par requête


def _contenu(base: str, options: Mapping[str, Any]) -> str:
    """Contenu envoyé, prêt à afficher. Vide s'il n'y en a pas."""
    if "data" in options:
        return f"({len(options['data'])} octets)"
    if "json" not in options:
        return ""
    if base in SECRETS:
        return "(contenu masqué)"
    texte = json.dumps(options["json"], ensure_ascii=False, indent=2)
    if len(texte) > LONGUEUR_MAXIMALE:
        reste = len(texte) - LONGUEUR_MAXIMALE
        texte = f"{texte[:LONGUEUR_MAXIMALE]}\n… {reste} caractères de plus"
    # Une donnée enregistrée ne doit pas pouvoir piloter le terminal.
    return "".join(c if c.isprintable() or c == "\n" else "\ufffd" for c in texte)


def _afficher(methode: str, adresse: str, contenu: str) -> None:
    """Écrit le contenu sur la sortie d'erreur, si c'est un terminal."""
    with suppress(Exception):  # la sortie d'erreur peut être absente ou fermée
        if sys.stderr.isatty():
            sys.stderr.write(f"--> {methode} {adresse}\n{contenu}\n")


def noter(
    mode: str,
    methode: str,
    chemin: str,
    options: Mapping[str, Any],
    *,
    statut: int | None,
    duree: float,
    octets: int,
) -> None:
    """Trace une requête terminée. `statut` est None si CouchDB n'a pas répondu."""
    if mode == "non":
        return
    parametres = options.get("params")
    adresse = f"{chemin}?{urlencode(parametres)}" if parametres else chemin
    duree_ms = round(duree * 1000)
    if mode == "complet":
        contenu = _contenu(chemin.split("/")[1], options)
        if contenu:
            _afficher(methode, adresse, contenu)
    evenement(
        "couchdb.requete",
        "Requête vers CouchDB",
        requete=f"{methode} {adresse}",
        statut=statut or "sans réponse",
        duree_ms=duree_ms,
        octets=octets,
    )
    if has_request_context():
        nombre, total = g.get("trace_couchdb", (0, 0))
        g.trace_couchdb = nombre + 1, total + duree_ms


def _totaliser(reponse: Response) -> Response:
    """Note ce que la page a demandé à CouchDB."""
    if "trace_couchdb" in g:
        nombre, duree_ms = g.trace_couchdb
        evenement(
            "couchdb.total",
            "Requêtes vers CouchDB pour cette page",
            # Sans les paramètres de l'adresse : ils peuvent contenir une recherche.
            page=f"{request.method} {request.path}",
            nombre=nombre,
            duree_ms=duree_ms,
        )
    return reponse


def init_app(app: Flask) -> None:
    """Ajoute le total de chaque page."""
    app.after_request(_totaliser)
