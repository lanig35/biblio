# Biblio

Catalogue partagé de livres, BD, CD et DVD. Application Flask, données dans CouchDB.

Version actuelle : le socle (configuration, accès à CouchDB, API documentée, gabarit web).

## Installation

Il faut Python 3.13 et un serveur CouchDB 3.2 ou plus récent.

```bash
git clone https://github.com/lanig35/biblio.git
cd biblio
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
chmod 600 .env
```

Compléter ensuite `.env`. Le compte `COUCHDB_USER` doit être administrateur CouchDB :
par défaut, les autres comptes n'ont pas accès à la base `_users`.

En HTTP, le mot de passe de ce compte circule en clair entre Biblio et CouchDB :
à réserver à un réseau local de confiance.

## Démarrage

```bash
flask init-db   # crée la base et les index ; peut être relancée sans risque
flask run       # http://127.0.0.1:8770
```

| Adresse | Contenu |
|---|---|
| `/` | Interface web |
| `/api/v1/` | API REST |
| `/api/docs` | Documentation Swagger |
| `/api/openapi.json` | Description OpenAPI |

`/api/v1/sante` répond 200 si la base est accessible, 503 sinon.

## Tests

```bash
ruff check . && ruff format --check .
pytest
```

Les tests d'intégration sont ignorés par défaut. Pour les lancer sur un vrai CouchDB,
dans une base temporaire supprimée à la fin :

```bash
export TEST_COUCHDB_URL=http://192.168.1.16:5984 TEST_COUCHDB_USER=admin
read -rs TEST_COUCHDB_PASSWORD && export TEST_COUCHDB_PASSWORD
pytest tests/integration
```

## Licences des fichiers inclus

Bootstrap (MIT), Schibsted Grotesk (OFL) et Swagger UI (Apache 2.0) : voir `biblio/static/vendor/`.
