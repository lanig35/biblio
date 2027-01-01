"""Commandes d'administration : `flask init-db`."""

import click
from flask import Flask, current_app
from flask.cli import with_appcontext

from . import schema
from .couchdb import ErreurCouchDB, client


@click.command("init-db")
@with_appcontext
def init_db() -> None:
    """Crée la base et les index manquants."""
    base = current_app.config["COUCHDB_DB"]
    try:
        crees = schema.initialiser(client(), base)
    except ErreurCouchDB as erreur:
        raise click.ClickException(str(erreur)) from erreur
    for element in crees:
        click.echo(f"Créé : {element}")
    click.echo(f"La base {base} est prête.")


def init_app(app: Flask) -> None:
    """Enregistre les commandes."""
    app.cli.add_command(init_db)
