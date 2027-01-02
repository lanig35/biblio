# Biblio

Catalogue partagé de livres, BD, CD et DVD. Application Flask, données dans CouchDB.

Version actuelle : catalogue des livres, BD, CD, disques et DVD, recherche simple et avancée, profil, gestion des accès, API documentée.

## Installation

Il faut Python 3.13 et un serveur CouchDB 3.2 ou plus récent.

```bash
git clone https://github.com/lanig35/biblio.git
cd biblio
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

## Configuration

Chaque paramètre est cherché dans une variable d'environnement, puis dans
`~/.config/biblio/config.ini`, puis dans les valeurs par défaut.

```bash
biblio config set couchdb.url http://192.168.1.16
biblio config set couchdb.utilisateur admin
biblio config set couchdb.mot_de_passe   # demandé au clavier
biblio config show
```

Le compte `couchdb.utilisateur` doit être administrateur CouchDB : par défaut, les autres
comptes n'ont pas accès à la base `_users`. En HTTP, son mot de passe circule en clair
entre Biblio et CouchDB : à réserver à un réseau local de confiance.

| Commande | Effet |
|---|---|
| `biblio config show [FAMILLE]` | Affiche les paramètres et leur source |
| `biblio config get FAMILLE.NOM` | Affiche un paramètre |
| `biblio config set FAMILLE.NOM [VALEUR]` | Enregistre un paramètre dans le fichier |
| `biblio config unset FAMILLE.NOM` | Revient à la valeur par défaut |

Ces commandes agissent sur le fichier de la machine où elles sont lancées. Les secrets
sont masqués. Une modification faite par la commande efface les commentaires du fichier.

### Paramètres et variables d'environnement

Une variable d'environnement est prioritaire sur le fichier. Une variable vide est ignorée.

| Paramètre | Variable d'environnement | Défaut | Rôle |
|---|---|---|---|
| `journal.niveau` | `BIBLIO_JOURNAL_NIVEAU` | `info` | Gravité minimale des événements gardés |
| `journal.journald` | `BIBLIO_JOURNAL_JOURNALD` | `true` | Écrire dans journald, s'il est présent |
| `journal.fichier` | `BIBLIO_JOURNAL_FICHIER` | – | Fichier où écrire aussi les événements |
| `journal.format` | `BIBLIO_JOURNAL_FORMAT` | `texte` | Format du fichier |
| `journal.rsyslog_adresse` | `BIBLIO_JOURNAL_RSYSLOG_ADRESSE` | – | Machine rsyslog où envoyer aussi les événements |
| `journal.rsyslog_port` | `BIBLIO_JOURNAL_RSYSLOG_PORT` | `514` | Port de rsyslog |
| `journal.rsyslog_protocole` | `BIBLIO_JOURNAL_RSYSLOG_PROTOCOLE` | `udp` | Protocole vers rsyslog |
| `serveur.adresse` | `BIBLIO_SERVEUR_ADRESSE` | `127.0.0.1` | Adresse d'écoute de Biblio |
| `serveur.port` | `BIBLIO_SERVEUR_PORT` | `8770` | Port d'écoute de Biblio |
| `serveur.https` | `BIBLIO_SERVEUR_HTTPS` | `false` | Biblio est servie en HTTPS |
| `serveur.proxy` | `BIBLIO_SERVEUR_PROXY` | `false` | Un serveur comme nginx est placé devant Biblio |
| `serveur.cle_secrete` | `BIBLIO_SERVEUR_CLE_SECRETE` | – | Signature des sessions, créée au premier démarrage |
| `couchdb.url` | `BIBLIO_COUCHDB_URL` | `http://127.0.0.1` | Adresse de CouchDB, sans le port |
| `couchdb.port` | `BIBLIO_COUCHDB_PORT` | `5984` | Port de CouchDB |
| `couchdb.utilisateur` | `BIBLIO_COUCHDB_UTILISATEUR` | – | Compte de service, administrateur CouchDB |
| `couchdb.mot_de_passe` | `BIBLIO_COUCHDB_MOT_DE_PASSE` | – | Mot de passe du compte de service |
| `couchdb.base` | `BIBLIO_COUCHDB_BASE` | `biblio` | Base de données de Biblio |
| `couchdb.delai` | `BIBLIO_COUCHDB_DELAI` | `10` | Attente maximale, en secondes |
| `couchdb.trace` | `BIBLIO_COUCHDB_TRACE` | `non` | Trace des requêtes : non, resume ou complet |
| `comptes.longueur_mot_de_passe` | `BIBLIO_COMPTES_LONGUEUR_MOT_DE_PASSE` | `8` | Nombre minimal de caractères d'un mot de passe |
| `comptes.taille_photo` | `BIBLIO_COMPTES_TAILLE_PHOTO` | `5` | Taille maximale d'une photo de profil, en Mo |
| `catalogue.documents_par_page` | `BIBLIO_CATALOGUE_DOCUMENTS_PAR_PAGE` | `12` | Documents affichés sur une page du catalogue |
| `catalogue.taille_max_api` | `BIBLIO_CATALOGUE_TAILLE_MAX_API` | `100` | Documents renvoyés au plus par une requête de l'API |

- « – » : aucune valeur par défaut. `couchdb.utilisateur` et `couchdb.mot_de_passe` sont obligatoires.
- `BIBLIO_CONFIG` désigne un autre fichier de configuration. Elle n'existe qu'en variable.

```bash
BIBLIO_SERVEUR_PORT=8771 biblio serve      # pour une seule commande
```

### Formats de sortie

| Option | Usage |
|---|---|
| `--format text` | Pour lire (par défaut) |
| `--format plain` | Pour un script : une ligne par élément, champs séparés par une tabulation |
| `--format json` | Pour `jq` |
| `--format table` | Colonnes alignées, au choix avec `--columns` |

```bash
port=$(biblio config get couchdb.port --format plain)
biblio config show --format json | jq -r '.[] | select(.source == "fichier") | .cle'
biblio config show --format table --columns cle,valeur,variable
```

Toutes les commandes qui affichent un résultat ont ces options.
Seul le résultat va sur la sortie standard, les messages vont sur la sortie d'erreur.
Codes de retour : 0 succès, 1 échec, 2 arguments invalides.

### Complétion avec la touche Tab

Commandes, options, paramètres et colonnes se complètent dans bash. Le paquet
`bash-completion` est nécessaire :

```bash
mkdir -p ~/.local/share/bash-completion/completions
biblio completion bash > ~/.local/share/bash-completion/completions/biblio
```

Ouvrez ensuite un nouveau terminal. Recréez ce fichier après chaque mise à jour de Biblio.
Pour un essai dans le terminal ouvert, sans rien installer : `source <(biblio completion bash)`

## Démarrage

```bash
biblio admin check-db               # vérifie CouchDB, le compte de service et la base
biblio admin init-db                # à relancer après chaque mise à jour
biblio compte ajouter alain --admin # donne l'accès à un premier compte
biblio serve                        # http://127.0.0.1:8770
```

`serveur.adresse` à `0.0.0.0` rend Biblio accessible depuis le réseau local.

`biblio serve` convient au développement. Pour une installation durable, avec systemd, Gunicorn et
nginx : [docs/deploiement.md](docs/deploiement.md).

| Adresse | Contenu |
|---|---|
| `/` | Interface web |
| `/api/v1/` | API REST |
| `/api/docs` | Documentation Swagger |
| `/api/openapi.json` | Description OpenAPI |

`/api/v1/sante` répond 200 si la base est accessible, 503 sinon.

Sauf `/api/v1/sante`, tout demande une connexion.

Pour essayer l'API pas à pas, sur une base de démonstration : [docs/api-curl.md](docs/api-curl.md).

## Recherche

- **Catalogue** : un ou plusieurs mots, cherchés dans le titre et le nom des personnes.
- **Recherche avancée** (`/recherche`) : textes, personne et son rôle, pistes, supports, genres,
  période, détails de chaque support, informations qui manquent, exclusions. On demande tous les
  critères, ou au moins un.

Un texte se cherche au début des mots, sans accents ni majuscules : « star » trouve *Stardust*, pas
*Mustard*. L'adresse d'une page de résultats se garde en favori et se partage ; chacun n'y voit que
les documents auxquels il a droit.

L'administrateur peut afficher la requête Mango d'une recherche avancée, pour la copier dans Fauxton.

Après une mise à jour depuis la 0.4, relancez `biblio admin init-db` : il ajoute les index et la vue,
et recalcule le texte de recherche des documents déjà enregistrés.

## Base de démonstration

`biblio admin seed` remplit une base à part avec des documents fictifs, pour essayer Biblio
sans toucher au vrai catalogue. La commande utilise Faker, à installer une fois :
`pip install -e ".[demo]"` (déjà présent avec `.[dev]`).

```bash
biblio admin seed                          # 200 documents dans biblio_demo
biblio admin seed --base biblio_demo_2 --nombre 3000 --graine 42
BIBLIO_COUCHDB_BASE=biblio_demo BIBLIO_SERVEUR_PORT=8771 biblio serve
```

- Le nom de la base commence toujours par `biblio_demo`. La base de `couchdb.base` est refusée.
- Aucun compte n'est créé : on se connecte avec son compte habituel. Les documents sont
  répartis entre les comptes existants et des propriétaires fictifs.
- `--graine` redonne les mêmes documents, avec la même version de Faker et les mêmes comptes.
  Les dates d'ajout suivent le jour de la commande.
- `--ajouter` complète une base qui contient déjà des documents.

### Supprimer une base

```bash
biblio admin drop biblio_demo --dry-run    # contrôle, sans rien supprimer
biblio admin drop biblio_demo              # demande de retaper le nom de la base
```

| Base | Suppression |
|---|---|
| Base système, dont le nom commence par `_` | Toujours refusée |
| Base de `couchdb.base`, ou base sans les vues de Biblio | Refusée, sauf avec `--force` |
| Autre base de Biblio | Après confirmation, ou avec `--yes` dans un script |

`--force` demande toujours une confirmation au clavier : il ne s'utilise pas avec `--yes`.
**Sauvegardez avant d'utiliser `--force`** : il permet de supprimer le vrai catalogue, ou la
base d'une autre application.

## Accès des utilisateurs

Les comptes sont ceux de la base `_users` de CouchDB, partagée avec d'autres applications.
Un compte n'entre dans Biblio que s'il a le rôle `biblio` ou `biblio_admin`.

| Commande | Effet |
|---|---|
| `biblio compte ajouter NOM` | Ouvre l'accès. Le mot de passe d'un compte existant ne change pas ; un compte absent est créé |
| `biblio compte ajouter NOM --admin` | Donne aussi les droits d'administrateur |
| `biblio compte retirer NOM` | Retire l'accès et les droits d'administrateur. Le compte CouchDB est conservé |
| `biblio compte lister` | Affiche les comptes qui ont accès |

La durée d'une connexion est celle de CouchDB : 10 minutes d'inactivité par défaut.

## Journal

Biblio trace les connexions, la gestion des comptes, les changements de profil et de
configuration, les appels de la commande `biblio` et les erreurs. Jamais un mot de passe.

Par défaut, tout va dans journald. Sans journald, `biblio serve` écrit sur la sortie d'erreur.

```bash
journalctl -t biblio -f                                  # suivre, commandes comprises
journalctl -t biblio -p warning --since today            # problèmes du jour
journalctl -t biblio BIBLIO_EVENEMENT=connexion.refusee  # un seul événement
journalctl -t biblio BIBLIO_COMPTE=alice -o json-pretty  # tous les champs
```

Un compte ordinaire ne voit que ses propres messages : ajoutez-le au groupe `systemd-journal`.

| Paramètre | Effet |
|---|---|
| `journal.niveau` | `debug`, `info` (par défaut), `warning` ou `error`. Les commandes de lecture sont au niveau `debug`, sauf échec |
| `journal.journald` | `false` pour ne pas écrire dans journald |
| `journal.fichier` | Écrit aussi dans ce fichier. Son dossier doit exister |
| `journal.format` | Format du fichier : `texte` ou `json` |
| `journal.rsyslog_adresse` | Envoie aussi à cette machine rsyslog |
| `journal.rsyslog_port`, `journal.rsyslog_protocole` | 514 et `udp` par défaut |

`journal.niveau` remplace `general.niveau_journal`. Pour retirer l'ancien réglage :
`biblio config unset general.niveau_journal`.

Le fichier grossit sans limite si `logrotate` n'est pas configuré. Installation, réglage et
vérification, pour le fichier comme pour rsyslog : [docs/journalisation.md](docs/journalisation.md).

### Voir les requêtes envoyées à CouchDB

`couchdb.trace` vaut `non` par défaut. Pour un seul lancement, dans un terminal :

```bash
BIBLIO_COUCHDB_TRACE=complet biblio serve
```

- `resume` : une ligne par requête dans le journal (méthode, adresse, code, durée, taille), puis le
  total de chaque page.
- `complet` : en plus, le contenu envoyé, par exemple le sélecteur Mango. Il peut montrer des titres
  privés et des textes recherchés : il ne s'affiche **que dans le terminal**, jamais dans le journal.

Ni mot de passe ni cookie n'est tracé : le contenu envoyé à `_session` et à `_users` est masqué. Il
faut `journal.niveau` à `info` ou `debug`. Cela marche aussi avec les commandes `biblio admin` et
`biblio compte`.

```bash
journalctl -t biblio BIBLIO_EVENEMENT=couchdb.requete -f   # chaque requête
journalctl -t biblio BIBLIO_EVENEMENT=couchdb.total -f     # le total par page
```

## Tests

```bash
ruff check . && ruff format --check .
pytest
```

Les tests d'intégration sont ignorés par défaut. Sur un vrai CouchDB, ils créent une base
`biblio_test_...` et des comptes `test_biblio_...` dans `_users`, puis les suppriment :

```bash
export TEST_COUCHDB_URL=http://192.168.1.16:5984 TEST_COUCHDB_USER=admin
read -rs TEST_COUCHDB_PASSWORD && export TEST_COUCHDB_PASSWORD
pytest tests/integration
```

## Licences des fichiers inclus

Bootstrap (MIT), Schibsted Grotesk (OFL) et Swagger UI (Apache 2.0) : voir `biblio/static/vendor/`.
