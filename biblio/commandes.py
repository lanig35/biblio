"""Commandes d'administration : `flask init-db` et `flask compte`."""

from collections.abc import Callable
from functools import wraps
from typing import Any

import click
from flask import Flask, current_app
from flask.cli import AppGroup, with_appcontext

from . import comptes, schema
from .acces import ROLE_ADMIN
from .couchdb import ErreurCouchDB, Introuvable, client

compte = AppGroup("compte", help="Gère les accès à Biblio.")


def erreurs_lisibles(commande: Callable[..., None]) -> Callable[..., None]:
    """Affiche les erreurs prévues sans trace d'exécution."""

    @wraps(commande)
    def enveloppe(*args: Any, **options: Any) -> None:
        try:
            commande(*args, **options)
        except (ErreurCouchDB, comptes.CompteInvalide) as erreur:
            raise click.ClickException(str(erreur)) from erreur

    return enveloppe


@click.command("init-db")
@with_appcontext
@erreurs_lisibles
def init_db() -> None:
    """Crée la base et les index manquants."""
    base = current_app.config["COUCHDB_DB"]
    for element in schema.initialiser(client(), base):
        click.echo(f"Créé : {element}")
    click.echo(f"La base {base} est prête.")


@compte.command("ajouter")
@click.argument("nom")
@click.option("--admin", is_flag=True, help="Donne aussi les droits d'administrateur.")
@erreurs_lisibles
def ajouter(nom: str, admin: bool) -> None:
    """Donne l'accès à NOM, et crée son compte CouchDB s'il n'existe pas."""
    if comptes.existe(client(), nom):
        change = comptes.ouvrir_acces(client(), nom, admin=admin)
        click.echo(
            f"Accès ouvert au compte existant {nom}. Son mot de passe est inchangé."
            if change
            else f"{nom} a déjà cet accès."
        )
        return
    mot_de_passe = click.prompt(
        f"Mot de passe de {nom}", hide_input=True, confirmation_prompt="Confirmation"
    )
    comptes.creer(client(), nom, mot_de_passe, admin=admin)
    click.echo(f"Compte {nom} créé.")


@compte.command("retirer")
@click.argument("nom")
@erreurs_lisibles
def retirer(nom: str) -> None:
    """Retire l'accès à NOM. Son compte CouchDB est conservé."""
    try:
        change = comptes.retirer_acces(client(), nom)
    except Introuvable as erreur:
        raise click.ClickException(f"Le compte {nom} n'existe pas.") from erreur
    click.echo(
        f"{nom} n'a plus accès à Biblio. Son compte CouchDB est conservé."
        if change
        else f"{nom} n'avait pas accès à Biblio."
    )


@compte.command("lister")
@erreurs_lisibles
def lister() -> None:
    """Affiche les comptes qui ont accès à Biblio."""
    trouves = comptes.lister(client())
    for element in trouves:
        admin = " (administrateur)" if ROLE_ADMIN in element["roles"] else ""
        click.echo(element["name"] + admin)
    if not trouves:
        click.echo("Aucun compte. Commencez par : flask compte ajouter <nom> --admin")


def init_app(app: Flask) -> None:
    """Enregistre les commandes."""
    app.cli.add_command(init_db)
    app.cli.add_command(compte)
