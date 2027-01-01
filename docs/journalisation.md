# Journaliser dans un fichier ou vers rsyslog

Par défaut, Biblio écrit dans journald, qui limite déjà sa taille : il n'y a rien à faire.
Ce guide sert si vous voulez **aussi** un fichier ou un envoi vers une autre machine.
Il est écrit pour Debian. La liste des paramètres est dans le [README](../README.md#journal).

## Fichier et rotation

Biblio ne limite pas la taille de son fichier. C'est le rôle de `logrotate` : sans lui, le
fichier grossit sans fin.

### 1. Installer logrotate

```bash
sudo apt install logrotate
systemctl list-timers logrotate.timer    # passage automatique, une fois par jour
```

### 2. Créer le dossier

À faire avec le compte qui lance Biblio, ou en remplaçant `$USER` par son nom :

```bash
sudo install -d -o "$USER" -g adm -m 2750 /var/log/biblio
```

Ce compte peut écrire, le groupe `adm` peut lire, les autres n'ont aucun accès. Lancez
toujours les commandes `biblio` avec ce compte : un autre ne pourrait pas écrire dans le
fichier. La commande fonctionnerait, avec un avertissement.

### 3. Régler Biblio

```bash
biblio config set journal.fichier /var/log/biblio/biblio.log
biblio config set journal.format texte    # ou json, pour jq ou Loki
```

Redémarrez ensuite Biblio.

### 4. Configurer la rotation

Créez `/etc/logrotate.d/biblio`, par exemple avec `sudo nano /etc/logrotate.d/biblio` :

```
/var/log/biblio/biblio.log {
    weekly
    maxsize 10M
    rotate 8
    compress
    delaycompress
    missingok
    notifempty
}
```

| Ligne | Effet |
|---|---|
| `weekly` | Une rotation par semaine. Aussi possible : `daily`, `monthly` |
| `maxsize 10M` | Rotation plus tôt si le fichier dépasse 10 Mo, constatée au passage quotidien |
| `rotate 8` | Garde 8 anciens fichiers, supprime le plus vieux |
| `compress`, `delaycompress` | Compresse les anciens fichiers, sauf le plus récent |
| `missingok`, `notifempty` | Ne fait rien si le fichier est absent ou vide |

N'ajoutez pas `copytruncate`, qui peut perdre des messages. Il est inutile de redémarrer
Biblio : il rouvre le fichier de lui-même.

### 5. Vérifier

```bash
# Biblio écrit : deux lignes de plus à la fin du fichier
biblio config set journal.niveau info
tail -n 2 /var/log/biblio/biblio.log

# La configuration est correcte : aucune ligne « error ». Ne modifie rien
sudo logrotate -d /etc/logrotate.d/biblio

# La rotation fonctionne : la forcer, puis écrire à nouveau
sudo logrotate -f /etc/logrotate.d/biblio
biblio config set journal.niveau info
ls -l /var/log/biblio
```

Vous devez voir `biblio.log`, avec les nouveaux messages, et `biblio.log.1`, avec les
anciens. Après une rotation, `biblio.log` n'existe plus jusqu'au message suivant : c'est
normal.

Le lendemain, vérifiez le passage automatique :

```bash
systemctl status logrotate.service
sudo grep biblio /var/lib/logrotate/status    # date de la dernière rotation
```

### En cas de problème

| Symptôme | Cause probable |
|---|---|
| `Journal : envoi impossible vers /var/log/biblio/…` | Dossier absent, ou autre compte que celui de l'étape 2 |
| `biblio.log` absent | Biblio pas redémarré, ou aucun message depuis la rotation |
| `insecure permissions` dans logrotate | Dossier modifiable par son groupe ou par tous : refaire l'étape 2 |
| Commandes de lecture absentes du fichier | Normal : elles sont au niveau `debug` |

## Envoi vers rsyslog

Les messages circulent en clair, avec des noms de comptes et des adresses IP : à réserver
au réseau local.

Sur la machine rsyslog, créez `/etc/rsyslog.d/biblio.conf` :

```
module(load="imudp")
input(type="imudp" port="514")
if $programname == "biblio" then /var/log/biblio.log
```

Si `/etc/rsyslog.conf` active déjà `imudp`, gardez seulement la dernière ligne. Puis :

```bash
sudo rsyslogd -N1                 # vérifie la configuration
sudo systemctl restart rsyslog
```

Ouvrez le port 514 en UDP à la machine de Biblio si un pare-feu est actif. Ajoutez aussi
une rotation pour ce fichier, comme à l'étape 4.

Sur la machine de Biblio, en remplaçant l'adresse par celle de la machine rsyslog :

```bash
biblio config set journal.rsyslog_adresse 192.168.1.20
biblio config set journal.niveau info     # envoie deux messages
```

Ils doivent apparaître dans `/var/log/biblio.log`. Redémarrez ensuite Biblio. En UDP, rien
ne signale un message perdu : pour le savoir, utilisez `tcp` des deux côtés
(`journal.rsyslog_protocole`, et `imtcp` au lieu de `imudp`).

## Revenir à journald seul

```bash
biblio config unset journal.fichier
biblio config unset journal.rsyslog_adresse
sudo rm /etc/logrotate.d/biblio
```

Redémarrez ensuite Biblio.
