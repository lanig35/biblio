# Installer Biblio sur le Raspberry

Ce guide installe Biblio comme un service, qui démarre avec la machine. Il est écrit pour
Debian Trixie et Python 3.13.

```
navigateur ──HTTP──► nginx (port 80) ──► Gunicorn (127.0.0.1:8770) ──► Biblio ──réseau──► CouchDB
```

| Élément | Emplacement |
|---|---|
| Compte du service | `biblio`, sans connexion possible |
| Programme | `/opt/biblio` |
| Réglages | `/etc/biblio/config.ini` |
| Commande | `sudo biblio …` |
| Journal | `journalctl -t biblio` |

**Réseau local seulement.** En HTTP, les mots de passe circulent en clair entre le navigateur, le
Raspberry et CouchDB. N'ouvrez pas Biblio sur Internet.

Votre copie du dépôt reste votre version de développement, avec sa propre configuration :
`biblio` sans `sudo` continue de l'utiliser.

## 1. Installer le programme

```bash
sudo apt install nginx git python3-venv
sudo useradd --system --home-dir /nonexistent --shell /usr/sbin/nologin biblio
sudo python3 -m venv /opt/biblio
sudo /opt/biblio/bin/pip install "biblio[serveur] @ git+https://github.com/lanig35/biblio@v0.6.0"
```

`v0.6.0` est le tag de la version. Pour essayer une branche avant sa fusion, mettez son nom à la
place.

Les étapes suivantes utilisent des fichiers du dossier `deploiement`. Placez-vous dans votre
copie du dépôt, à la même version :

```bash
cd ~/biblio          # à adapter
git fetch --tags && git switch --detach v0.6.0
```

## 2. Régler le service

Installez la commande, puis partez de votre configuration actuelle :

```bash
sudo install -m 755 deploiement/commande-biblio /usr/local/sbin/biblio
sudo install -d -o biblio -g biblio -m 700 /etc/biblio
sudo install -o biblio -g biblio -m 600 ~/.config/biblio/config.ini /etc/biblio/config.ini
sudo biblio config set serveur.proxy true
sudo biblio config unset serveur.cle_secrete
sudo biblio config show --format table
```

- `serveur.proxy` fait noter dans le journal la vraie adresse des visiteurs, et non celle de
  nginx. **À n'activer que derrière nginx** : sinon, un visiteur pourrait inventer la sienne.
- Sans `serveur.cle_secrete`, le service crée la sienne au premier démarrage.
- `serveur.adresse` et `serveur.port` ne servent qu'à `biblio serve`. Ici, l'adresse est dans le
  fichier du service.

Pour une première installation, sans configuration à copier, réglez `couchdb.url`,
`couchdb.utilisateur` et `couchdb.mot_de_passe` avec `sudo biblio config set`.

Vérifiez CouchDB, puis préparez la base :

```bash
sudo biblio admin check-db
sudo biblio admin init-db
sudo biblio compte lister
```

## 3. Démarrer le service

```bash
sudo install -m 644 deploiement/biblio.service /etc/systemd/system/biblio.service
sudo systemctl daemon-reload
sudo systemctl enable --now biblio
systemctl status biblio --no-pager
curl -s http://127.0.0.1:8770/api/v1/sante      # {"statut":"ok"}
```

## 4. Ouvrir Biblio au réseau local

```bash
sudo install -m 644 deploiement/nginx.conf /etc/nginx/sites-available/biblio
sudo ln -s /etc/nginx/sites-available/biblio /etc/nginx/sites-enabled/biblio
sudo rm /etc/nginx/sites-enabled/default        # la page d'accueil de nginx
sudo nginx -t && sudo systemctl reload nginx
curl -s http://127.0.0.1/api/v1/sante
```

Depuis un autre poste, ouvrez `http://` suivi de l'adresse du Raspberry, donnée par
`hostname -I`.

Si un pare-feu est actif, ouvrez le port 80 au réseau local. Le port 8770 reste fermé : Gunicorn
n'écoute que sur le Raspberry.

### Utiliser `http://biblio.local`

Les noms en `.local` sont annoncés par la machine elle-même, avec Avahi. Le Raspberry peut
annoncer `biblio.local` en plus de son propre nom :

```bash
sudo apt install avahi-daemon avahi-utils
sudo tee /etc/systemd/system/biblio-nom.service >/dev/null <<'FIN'
[Unit]
Description=Annonce biblio.local sur le réseau local
Requires=avahi-daemon.service
After=avahi-daemon.service network-online.target
Wants=network-online.target

[Service]
ExecStart=/bin/sh -c 'exec avahi-publish -a -R biblio.local "$(hostname -I | cut -d" " -f1)"'
Restart=always
RestartSec=10
User=nobody

[Install]
WantedBy=multi-user.target
FIN
sudo systemctl daemon-reload
sudo systemctl enable --now biblio-nom
```

- Réservez une adresse fixe au Raspberry dans votre box. Si elle change, relancez
  `biblio-nom`.
- Un poste qui ne trouve pas ce nom peut l'apprendre de son fichier `hosts`, avec une ligne
  `192.168.1.x biblio.local` : `/etc/hosts` sous Linux et macOS,
  `C:\Windows\System32\drivers\etc\hosts` sous Windows, à ouvrir en administrateur.

## 5. Vérifier

1. Connectez-vous, cherchez un document, envoyez une photo de profil.
2. La connexion est notée avec l'adresse de votre poste, pas `127.0.0.1` :
   `journalctl -t biblio BIBLIO_EVENEMENT=connexion.reussie -n 1 -o verbose | grep BIBLIO_IP`
3. Redémarrez le Raspberry : Biblio répond sans intervention.
4. Arrêtez CouchDB : Biblio annonce que la base ne répond pas. Relancez-le : Biblio reprend
   seul, sans redémarrage.

## Développer sur la même machine

Votre version de développement et le service ne doivent partager ni le port, ni la base :

```bash
biblio config set serveur.port 8771
biblio config set couchdb.base biblio_dev
biblio admin init-db
```

## Mettre à jour

```bash
V=v0.6.1             # la nouvelle version
sudo /opt/biblio/bin/pip install --upgrade "biblio[serveur] @ git+https://github.com/lanig35/biblio@$V"
sudo biblio admin init-db
sudo systemctl restart biblio
curl -s http://127.0.0.1/api/v1/sante
journalctl -t biblio BIBLIO_EVENEMENT=application.demarree -n 1     # version démarrée
```

Si les fichiers de `deploiement` ont changé, réinstallez-les comme aux étapes 2 à 4. Pour le
savoir, dans votre copie du dépôt :

```bash
git fetch --tags && git diff --stat v0.6.0 v0.6.1 -- deploiement
```

Pour réinstaller une branche dont le contenu a changé, mais pas la version, ajoutez
`--force-reinstall --no-deps`.

## Revenir à la version précédente

Les mêmes commandes, avec l'ancien tag. Lisez d'abord la description de la version que vous
quittez : si elle a transformé des données, elle dit comment revenir en arrière.

## Sauvegarder

Une commande `biblio admin backup` est prévue. En attendant, cette copie contient tout le
catalogue, pièces jointes comprises. Le mot de passe est demandé au clavier :

```bash
umask 077
COUCHDB=http://192.168.1.16:5984
curl -sS --fail -u admin "$COUCHDB/biblio/_all_docs?include_docs=true&attachments=true" \
  -H 'Accept: application/json' -o "biblio-$(date +%F).json"
```

Les comptes sont dans `_users`, partagée avec vos autres applications. La même commande avec
`_users` à la place de `biblio` les copie, avec les empreintes des mots de passe : gardez ce
fichier à l'abri. Sauvegardez aussi `/etc/biblio/config.ini`.

## En cas de problème

```bash
systemctl status biblio nginx --no-pager
journalctl -u biblio -n 50              # Gunicorn et systemd
journalctl -t biblio -p warning -n 50   # Biblio
sudo tail /var/log/nginx/error.log
sudo biblio admin check-db
```

| Signe | Cause probable |
|---|---|
| « 502 Bad Gateway » | Le service est arrêté : `systemctl status biblio` |
| « La base de données ne répond pas » | CouchDB ou son PC est arrêté |
| `nginx -t` : « Address family not supported » | IPv6 est désactivé : retirez la ligne `listen [::]:80` |
| La page d'accueil de nginx s'affiche | `sites-enabled/default` n'a pas été retiré |
| Chaque formulaire est refusé | nginx ne transmet pas `Host` : reprenez son fichier |
| Le service s'arrête aussitôt | Configuration incorrecte : `journalctl -u biblio` donne le paramètre |
| `sudo biblio` : commande introuvable | `/usr/local/sbin/biblio` n'est pas installé |

Journal dans un fichier : suivez [journalisation.md](journalisation.md) en créant le dossier pour
le compte `biblio`, et en écrivant `sudo biblio config …` :

```bash
sudo install -d -o biblio -g adm -m 2750 /var/log/biblio
```

## Désinstaller

Le catalogue et les comptes restent dans CouchDB.

```bash
sudo systemctl disable --now biblio
sudo rm /etc/systemd/system/biblio.service /etc/nginx/sites-enabled/biblio
sudo rm /etc/nginx/sites-available/biblio /usr/local/sbin/biblio
sudo rm -r /opt/biblio /etc/biblio
sudo systemctl daemon-reload && sudo systemctl reload nginx
sudo userdel biblio
```
