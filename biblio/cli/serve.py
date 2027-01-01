"""`biblio serve` : démarre l'application."""

import argparse


def ajouter(commandes: argparse._SubParsersAction) -> None:
    """Déclare `biblio serve`."""
    serve = commandes.add_parser(
        "serve",
        help="démarrer Biblio",
        description="Écoute sur serveur.adresse et serveur.port.",
    )
    serve.set_defaults(executer=servir)


def servir(options: argparse.Namespace) -> int:
    """Lance le serveur de développement de Flask."""
    from .. import create_app

    app = create_app()
    valeur = app.extensions["configuration"].valeur
    app.run(
        host=valeur("serveur.adresse"), port=valeur("serveur.port"), load_dotenv=False
    )
    return 0
