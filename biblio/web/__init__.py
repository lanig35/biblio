"""Pages HTML."""

from flask import Blueprint, current_app, render_template

from .. import schema
from ..couchdb import client

bp = Blueprint("web", __name__)


@bp.get("/")
def accueil() -> str:
    """Page d'accueil provisoire, remplacée par le catalogue."""
    schema.verifier(client(), current_app.config["COUCHDB_DB"])
    return render_template("web/accueil.html")
