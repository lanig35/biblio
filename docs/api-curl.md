# Essayer l'API avec curl

Ce guide parcourt toute l'API REST, de la création des comptes à la déconnexion, sur une
base de démonstration. Les blocs s'exécutent dans l'ordre, par copier-coller, dans un même
terminal `bash`. Un bloc qui demande un mot de passe se colle seul.

Il faut Biblio 0.5.0, `curl` 7.82 ou plus récent et `jq` : `sudo apt install curl jq`.

| Ce qui est isolé | Ce qui ne l'est pas |
|---|---|
| Le **catalogue** : tout se passe dans la base `biblio_demo_api`, supprimée à la fin | Les **comptes** : ils sont dans `_users`, la base partagée avec vos autres applications |

Le guide crée donc deux comptes réservés aux essais, `demo_api_a` et `demo_api_b`.
**N'utilisez pas votre propre compte** : l'étape 8 change un mot de passe, et il changerait
aussi pour vos autres applications.

## 1. Préparer les comptes et la base

Les comptes se gèrent avec la commande `biblio`, sur le serveur. L'API ne le permet pas
encore : ce sera le cas en 0.9.0.

Choisissez un mot de passe d'au moins 8 caractères pour chaque compte. Il est demandé au
clavier :

```bash
biblio compte ajouter demo_api_a
```

```bash
biblio compte ajouter demo_api_b
```

```bash
biblio compte lister --format table
```

Remplissez ensuite la base. Il faut créer les comptes avant, pour que des documents leur
soient attribués :

```bash
biblio admin seed --base biblio_demo_api --nombre 60
```

Dans un **deuxième terminal**, démarrez Biblio sur cette base, avec un autre port que
d'habitude. Laissez-le ouvert jusqu'à la fin :

```bash
BIBLIO_COUCHDB_BASE=biblio_demo_api BIBLIO_SERVEUR_PORT=8771 biblio serve
```

## 2. Préparer le terminal

```bash
API=http://127.0.0.1:8771/api/v1
COOKIES_A=$(mktemp)    # session de demo_api_a
COOKIES_B=$(mktemp)    # session de demo_api_b
COOKIES=$COOKIES_A     # session utilisée

# Appelle l'API avec la session en cours, et affiche le JSON reçu.
api() { curl -sS -b "$COOKIES" -c "$COOKIES" "$@"; }

# Même chose, mais n'affiche que le code HTTP.
code() { api -o /dev/null -w '%{http_code}\n' "$@"; }
```

- `-b` envoie le cookie de session et `-c` enregistre celui que renvoie Biblio. **Il faut
  toujours les deux** : le cookie est renouvelé pendant la session.
- `--json`, utilisé plus bas, envoie du JSON. Sans `-X`, c'est un `POST`.

Vérifiez que l'application répond. C'est la seule adresse accessible sans connexion :

```bash
api "$API/sante" | jq -c .      # {"statut":"ok"}
code "$API/documents"           # 401 : il faut se connecter
```

## 3. Se connecter

Le mot de passe est lu au clavier et passe par l'entrée standard : il n'apparaît ni dans
l'historique, ni dans la liste des processus.

```bash
connexion() {
  local mdp
  read -rsp "Mot de passe de $1 : " mdp; echo
  printf '%s' "$mdp" \
    | jq -Rs --arg nom "$1" '{identifiant: $nom, mot_de_passe: .}' \
    | api --json @- "$API/session" | jq -c .
}
```

```bash
connexion demo_api_a
```

```json
{"administrateur":false,"identifiant":"demo_api_a"}
```

Un mauvais mot de passe donne 401, un compte sans accès à Biblio donne 403.

```bash
api "$API/session" | jq -c .    # qui est connecté ?
```

La session expire après 10 minutes sans appel, par défaut. L'API répond alors 401 :
relancez `connexion demo_api_a`.

## 4. Lister les documents

```bash
api "$API/documents" | jq '{total, page, pages, taille}'
api "$API/documents?page=2&taille=5" | jq -r '.documents[] | [.support, .annee, .titre] | @tsv'
```

`taille` va jusqu'à 100, ou jusqu'à la valeur de `catalogue.taille_max_api`. Le total ne compte que ce que la personne connectée peut voir : les
documents communs, et ses propres documents privés.

```bash
# Combien de documents de chaque support ?
api "$API/documents?taille=100" | jq -c '.documents | group_by(.support) | map({(.[0].support): length}) | add'

# Ceux que demo_api_a peut modifier
api "$API/documents?taille=100" | jq -r '.documents[] | select(.modifiable) | .titre'
```

La réponse contient l'adresse de la page suivante, `null` à la fin. Pour tout parcourir :

```bash
suivante="/api/v1/documents?taille=20"
while [ "$suivante" != null ]; do
  page=$(api "${API%/api/v1}$suivante")
  jq -r '.documents[].titre' <<<"$page"
  suivante=$(jq -r .suivante <<<"$page")
done | wc -l
```

## 5. Ajouter des documents

Seuls `support` et `titre` sont obligatoires. Un livre complet :

```bash
LIVRE=$(api --json @- "$API/documents" <<'JSON' | jq -r .id
{
  "support": "livre",
  "titre": "La Peste",
  "createurs": [{"nom": "Albert Camus", "role": "auteur"}],
  "annee": 1972,
  "editeur": "Gallimard",
  "code": "2-07-036042-3",
  "genres": ["Roman"],
  "details": {"pages": 280, "langue_origine": "français"}
}
JSON
)
echo "$LIVRE"
api "$API/documents/$LIVRE" | jq '{titre, code, genres, proprietaire_nom, modifiable, _rev}'
```

L'ISBN est vérifié, puis converti en 13 chiffres. Les genres passent en minuscules.

Le contenu de `details` dépend du support :

| Support | `details` |
|---|---|
| `livre` | `pages`, `langue_origine`, `resume` |
| `bd` | `serie`, `tome` |
| `cd` | `pistes` |
| `disque` | `format` (33, 45 ou 78), `pistes` |
| `dvd`, film | `contenu` : `"film"`, `duree`, `zone`, `synopsis` |
| `dvd`, série | `contenu` : `"serie"`, `saisons`, `zone`, `synopsis` |

```bash
api --json '{"support": "bd", "titre": "Persepolis", "details": {"serie": "Persepolis", "tome": 1}}' "$API/documents" | jq -c '{id, titre}'
api --json '{"support": "cd", "titre": "Kind of Blue", "details": {"pistes": ["So What", "Blue in Green"]}}' "$API/documents" | jq -c '{id, titre}'
api --json '{"support": "disque", "titre": "Un vinyle", "details": {"format": 33}}' "$API/documents" | jq -c '{id, titre}'
api --json '{"support": "dvd", "titre": "Un film", "details": {"contenu": "film", "duree": 83}}' "$API/documents" | jq -c '{id, titre}'
api --json '{"support": "dvd", "titre": "Une série", "details": {"contenu": "serie", "saisons": [{"numero": 1, "annee": 2015, "episodes": 10}]}}' "$API/documents" | jq -c '{id, titre}'
```

Gardez aussi un document privé, pour l'étape 7 :

```bash
PRIVE=$(api --json '{"support": "livre", "titre": "Journal intime", "prive": true}' "$API/documents" | jq -r .id)
```

Une saisie incorrecte est refusée en bloc, avec un message par champ :

```bash
api --json '{"support": "livre", "titre": "", "annee": 19722, "code": "978207036042"}' "$API/documents" | jq .
```

```json
{
  "code": 400,
  "errors": {
    "json": {
      "annee": [
        "Écrivez l'année avec quatre chiffres, par exemple 1972."
      ],
      "code": [
        "Un ISBN compte 10 ou 13 caractères. Celui-ci en a 12."
      ],
      "titre": [
        "Indiquez un titre."
      ]
    }
  },
  "message": "La demande est invalide.",
  "status": "Bad Request"
}
```

### Rechercher

`q` cherche dans le titre et le nom des personnes. `-G` et `--data-urlencode` s'occupent des
accents et des espaces :

```bash
chercher() { api -G "$API/documents" "$@" | jq -r '"\(.total) trouvés", (.documents[] | "  \(.support)  \(.titre)")'; }

chercher --data-urlencode "q=camus peste"     # tous les mots, dans n'importe quel ordre
chercher --data-urlencode "piste=blue green"  # les deux mots dans une même piste
chercher -d personne=camus -d role=auteur -d annee_min=1970 -d annee_max=1980
chercher -d support=bd -d support=cd -d portee=miens -d tri=ajout
chercher -d titre=peste -d piste=green -d accord=un    # au moins un des deux
code "$API/documents?titree=peste"            # 400 : un critère inconnu est refusé
```

Un critère peut se répéter : `support`, `genre`, `genre_sans` et `sans`. La liste complète est dans
Swagger. Les genres utilisés, avec leur nombre :

```bash
api "$API/genres" | jq -c '.[:5]'
```

## 6. Modifier et supprimer

Un `PUT` **remplace** le document : un champ absent reprend sa valeur par défaut. On part donc
du document lu, on garde les champs modifiables et `_rev`, puis on change ce que l'on veut.

```bash
MODIFIABLE='{support, titre, createurs, annee, editeur, code, genres, prive, details, _rev}'

api "$API/documents/$LIVRE" | jq "$MODIFIABLE" > /tmp/livre.json
jq '.titre = "La Peste (poche)" | .genres += ["classique"]' /tmp/livre.json \
  | api -X PUT --json @- "$API/documents/$LIVRE" | jq -c '{titre, genres, _rev}'
```

`_rev` est la révision lue. Si le document a changé entre-temps, l'API refuse au lieu
d'écraser. Renvoyer l'ancienne version le montre :

```bash
code -X PUT --json @/tmp/livre.json "$API/documents/$LIVRE"    # 409
rm /tmp/livre.json
```

Il faut alors relire le document et recommencer. Pour supprimer, `_rev` va dans l'adresse :

```bash
REV=$(api "$API/documents/$LIVRE" | jq -r ._rev)
code -X DELETE "$API/documents/$LIVRE?_rev=$REV"    # 204 : supprimé
code "$API/documents/$LIVRE"                        # 404
```

## 7. Vérifier les droits avec le deuxième compte

Ajoutez un document commun avec `demo_api_a`, puis connectez `demo_api_b`. Les deux sessions
restent ouvertes, chacune dans son fichier de cookies :

```bash
COMMUN=$(api --json '{"support": "livre", "titre": "Document commun"}' "$API/documents" | jq -r .id)
COOKIES=$COOKIES_B
```

```bash
connexion demo_api_b
```

```bash
code "$API/documents/$COMMUN"    # 200 : tout le monde le voit
code "$API/documents/$PRIVE"     # 404 : privé, comme s'il n'existait pas
REV=$(api "$API/documents/$COMMUN" | jq -r ._rev)
code -X DELETE "$API/documents/$COMMUN?_rev=$REV"    # 403 : ajouté par quelqu'un d'autre
```

Revenez à `demo_api_a` :

```bash
COOKIES=$COOKIES_A
code "$API/documents/$PRIVE"     # 200
```

## 8. Gérer son profil

Nom affiché et mail :

```bash
api "$API/profil" | jq .
REV=$(api "$API/profil" | jq -r ._rev)
jq -n --arg rev "$REV" '{nom: "Alice Démo", mail: "alice@example.org", _rev: $rev}' \
  | api -X PUT --json @- "$API/profil" | jq -c '{nom, mail, photo}'
```

Sans photo, l'avatar montre les initiales :

```bash
api "$API/utilisateurs/demo_api_a/avatar" | grep -o '>AD<'
```

Pour envoyer une photo, donnez un fichier PNG, JPEG ou WebP de 5 Mo au maximum. Celui-ci est
fabriqué pour l'essai, avec la bibliothèque Pillow installée avec Biblio. Activez
l'environnement du projet (`. .venv/bin/activate`), ou utilisez une photo à vous :

```bash
python3 -c 'from PIL import Image; Image.new("RGB", (400, 300), "#8c95c9").save("/tmp/photo.png")'
api -X PUT -H 'Content-Type: image/png' --data-binary @/tmp/photo.png "$API/profil/avatar" | jq -c '{nom, photo}'
rm /tmp/photo.png
```

```bash
api "$API/utilisateurs/demo_api_a/avatar" -o /tmp/avatar.webp -w '%{http_code} %{content_type}\n'    # 200 image/webp
rm /tmp/avatar.webp
code -X DELETE "$API/profil/avatar"    # 200 : retour aux initiales
```

Mot de passe. Il change dans CouchDB, donc pour toutes les applications qui utilisent ce
compte :

```bash
changer_mot_de_passe() {
  local actuel nouveau
  read -rsp "Mot de passe actuel : " actuel; echo
  read -rsp "Nouveau mot de passe : " nouveau; echo
  printf '%s\n%s\n' "$actuel" "$nouveau" \
    | jq -Rn '{actuel: input, nouveau: input}' \
    | api -X PUT --json @- "$API/profil/mot-de-passe" -w '%{http_code}\n'
}
```

```bash
changer_mot_de_passe             # 204 : changé
```

```bash
api "$API/session" | jq -c .     # toujours connecté
```

## 9. Se déconnecter

```bash
code -X DELETE "$API/session"    # 204
code "$API/documents"            # 401
COOKIES=$COOKIES_B
code -X DELETE "$API/session"    # 204
```

## 10. Nettoyer

Arrêtez Biblio dans le deuxième terminal avec `Ctrl+C`, puis supprimez la base. La commande
demande de retaper son nom :

```bash
rm -f "$COOKIES_A" "$COOKIES_B"
biblio admin drop biblio_demo_api
```

Retirez l'accès des deux comptes :

```bash
biblio compte retirer demo_api_a
biblio compte retirer demo_api_b
```

Les comptes existent encore dans CouchDB, car Biblio n'en supprime jamais. Pour les effacer,
il faut s'adresser à CouchDB, avec son compte administrateur. Ces lignes ne touchent que les
deux comptes d'essai :

```bash
COUCHDB="$(biblio config get couchdb.url):$(biblio config get couchdb.port)"
ADMIN=$(biblio config get couchdb.utilisateur)
read -rsp "Mot de passe de $ADMIN : " MDP_ADMIN; echo
```

```bash
couchdb() { curl -sS -K <(printf 'user = "%s:%s"\n' "$ADMIN" "$MDP_ADMIN") "$@"; }

for nom in demo_api_a demo_api_b; do
  adresse="$COUCHDB/_users/org.couchdb.user:$nom"
  rev=$(couchdb "$adresse" | jq -r ._rev)
  couchdb -X DELETE "$adresse?rev=$rev" | jq -c .
done
unset MDP_ADMIN
```

Si ce mot de passe contient `"` ou `\`, faites précéder chacun de ces signes d'un `\`.

## Codes de réponse

| Code | Sens |
|---|---|
| 200, 201, 204 | Réussi ; créé ; réussi sans contenu |
| 400 | Saisie refusée : voir `errors` |
| 401 | Pas connecté, session expirée, ou mauvais mot de passe |
| 403 | Document commun ajouté par quelqu'un d'autre, ou compte sans accès à Biblio |
| 404 | Document absent, ou privé et à quelqu'un d'autre |
| 409 | Modifié entre-temps : relire, puis recommencer |
| 413 | Envoi trop volumineux |
| 503 | CouchDB ne répond pas, ou `biblio admin init-db` n'a pas été lancé |

La liste complète des ressources et des champs est dans Swagger, à l'adresse `/api/docs`,
après connexion dans le navigateur.
