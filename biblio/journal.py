"""Journalisation : journald par défaut, fichier et rsyslog en option.

Tout le code utilise `evenement()`. Une destination en panne est signalée une fois
sur la sortie d'erreur et n'arrête jamais Biblio.

Ne jamais journaliser un mot de passe, un cookie, un jeton, ni le titre d'un
document : il peut être privé.
"""

import json
import logging
import os
import socket
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import suppress
from datetime import datetime
from logging.handlers import WatchedFileHandler
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .config import Configuration

    Contexte = Callable[[logging.LogRecord], dict[str, Any]]

NOM = "biblio"  # aussi le nom de `app.logger`
SOCKET_JOURNALD = Path("/run/systemd/journal/socket")
# Gravités communes à journald et à syslog.
GRAVITES = {
    logging.CRITICAL: 2,
    logging.ERROR: 3,
    logging.WARNING: 4,
    logging.INFO: 6,
    logging.DEBUG: 7,
}
DAEMON = 3  # catégorie syslog des services
TAILLE_CHAMP = 32_000  # octets ; un message journald tient dans un datagramme
TAILLE_SYSLOG = 8_000  # octets ; maximum accepté par défaut par rsyslog
ATTENTE_ENVOI = 2  # secondes
PAUSE_APRES_ECHEC = 30  # secondes sans nouvel essai vers rsyslog

_logger = logging.getLogger(NOM)


def evenement(
    nom: str, message: str, niveau: int = logging.INFO, **champs: Any
) -> None:
    """Journalise un événement.

    `nom` est stable et sert à filtrer, par exemple `compte.ouvert`. `message` est
    une phrase fixe : ce qui varie va dans `champs`. Un champ None est ignoré.
    """
    _logger.log(niveau, message, extra={"evenement": nom, "champs": champs})


def _gravite(record: logging.LogRecord) -> int:
    return GRAVITES.get(record.levelno, GRAVITES[logging.INFO])


def _sur_une_ligne(texte: str) -> str:
    """Rend visibles les caractères de contrôle : une valeur reçue d'un
    utilisateur ne doit pas pouvoir imiter une nouvelle ligne du journal."""
    return "".join(
        c if c.isprintable() else c.encode("unicode_escape").decode("ascii")
        for c in texte
    )


def _champ(valeur: Any) -> str:
    texte = str(valeur).lower() if isinstance(valeur, bool) else str(valeur)
    if texte and texte.isprintable() and not set(texte) & set(' "=\\'):
        return texte
    echappe = texte.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{_sur_une_ligne(echappe)}"'


def _trace(record: logging.LogRecord) -> str:
    """Trace d'exécution, ou texte vide."""
    if not record.exc_info:
        return ""
    return logging.Formatter().formatException(record.exc_info)


def phrase(record: logging.LogRecord) -> str:
    """Message suivi de ses champs, sur une ligne et sans la trace."""
    champs = (f"{nom}={_champ(valeur)}" for nom, valeur in record.champs.items())
    return " ".join([_sur_une_ligne(record.getMessage()), *champs])


class FormatTexte(logging.Formatter):
    """Une ligne lisible : date, niveau, événement, message, champs."""

    def format(self, record: logging.LogRecord) -> str:
        """Met l'événement en forme."""
        date = datetime.fromtimestamp(record.created).astimezone()
        ligne = (
            f"{date.isoformat(timespec='seconds')} {record.levelname} "
            f"{record.evenement} : {phrase(record)}"
        )
        trace = _trace(record)
        # Décalée, pour qu'aucune de ses lignes ne ressemble à un événement.
        return ligne + "".join(f"\n    {li}" for li in trace.splitlines())


class FormatJson(logging.Formatter):
    """Un objet JSON par ligne, pour `jq`, Alloy et Loki."""

    def format(self, record: logging.LogRecord) -> str:
        """Met l'événement en forme. Loki reconnaît de lui-même la clé `level`."""
        date = datetime.fromtimestamp(record.created).astimezone()
        donnees = {
            **record.champs,
            "date": date.isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "evenement": record.evenement,
            "message": record.getMessage(),
            "pid": record.process,
        }
        if trace := _trace(record):
            donnees["trace"] = trace
        return json.dumps(donnees, ensure_ascii=False, default=str)


class Completer(logging.Filter):
    """Ajoute à chaque message son événement et son contexte."""

    def __init__(self, contexte: "Contexte") -> None:
        super().__init__()
        self._contexte = contexte

    def filter(self, record: logging.LogRecord) -> bool:
        """Complète le message, sans jamais l'écarter."""
        if not hasattr(record, "evenement"):
            # Message écrit par Flask ou directement avec `app.logger`.
            record.evenement = "erreur.imprevue" if record.exc_info else "message"
        champs = {**getattr(record, "champs", {}), **self._contexte(record)}
        record.champs = {nom: v for nom, v in champs.items() if v is not None}
        return True


class Tolerant(logging.Handler):
    """Destination dont la panne est signalée une fois, sans gêner l'application."""

    destination = ""

    def emit(self, record: logging.LogRecord) -> None:
        """Écrit le message, ou signale la panne."""
        self._echec = False
        try:
            super().emit(record)
        except Exception:
            self.handleError(record)
        if not self._echec:
            self._signalee = False

    def handleError(self, record: logging.LogRecord) -> None:  # noqa: N802
        """Signale le début d'une panne sur la sortie d'erreur."""
        self._echec = True
        if getattr(self, "_signalee", False):
            return
        self._signalee = True
        with suppress(Exception):  # la sortie d'erreur peut être fermée
            sys.stderr.write(
                f"Journal : envoi impossible vers {self.destination} "
                f"({sys.exception()}).\n"
            )


class _Journald(logging.Handler):
    """Protocole natif de journald : les champs restent filtrables.

    https://systemd.io/JOURNAL_NATIVE_PROTOCOL/
    """

    def __init__(self, chemin: Path) -> None:
        super().__init__()
        self._chemin = str(chemin)
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self._socket.settimeout(ATTENTE_ENVOI)

    def emit(self, record: logging.LogRecord) -> None:
        """Envoie le message et ses champs dans un datagramme."""
        trace = _trace(record)
        champs = {
            "MESSAGE": phrase(record) + (f"\n{trace}" if trace else ""),
            "PRIORITY": _gravite(record),
            "SYSLOG_IDENTIFIER": NOM,
            "BIBLIO_EVENEMENT": record.evenement,
        }
        champs |= {f"BIBLIO_{nom.upper()}": v for nom, v in record.champs.items()}
        datagramme = b"".join(
            self._serialiser(nom, valeur) for nom, valeur in champs.items()
        )
        self._socket.sendto(datagramme, self._chemin)

    @staticmethod
    def _serialiser(nom: str, valeur: Any) -> bytes:
        octets = str(valeur).encode(errors="backslashreplace")[:TAILLE_CHAMP]
        if b"\n" not in octets:
            return b"%s=%s\n" % (nom.encode(), octets)
        # Une valeur de plusieurs lignes est précédée de sa taille.
        taille = len(octets).to_bytes(8, "little")
        return b"%s\n%s%s\n" % (nom.encode(), taille, octets)

    def close(self) -> None:
        """Ferme le socket."""
        self._socket.close()
        super().close()


class _Rsyslog(logging.Handler):
    """Envoi à un serveur rsyslog distant, au format RFC 5424.

    `logging.handlers.SysLogHandler` se connecte dès sa création et sans délai
    maximal : un serveur éteint bloquerait le démarrage de Biblio.
    """

    def __init__(self, hote: str, port: int, protocole: str) -> None:
        super().__init__()
        self._adresse = (hote, port)
        self._type = socket.SOCK_STREAM if protocole == "tcp" else socket.SOCK_DGRAM
        self._socket: socket.socket | None = None
        self._pid = 0
        self._reprise = 0.0
        self._machine = socket.gethostname() or "-"

    def _ouvrir(self) -> socket.socket:
        erreur: OSError | None = None
        for famille, type_, protocole, _, adresse in socket.getaddrinfo(
            *self._adresse, type=self._type
        ):
            essai = socket.socket(famille, type_, protocole)
            try:
                essai.settimeout(ATTENTE_ENVOI)
                essai.connect(adresse)
                return essai
            except OSError as echec:
                essai.close()
                erreur = echec
        raise erreur or OSError("adresse introuvable")

    def _fermer(self) -> None:
        if self._socket:
            self._socket.close()
            self._socket = None

    def _ligne(self, record: logging.LogRecord) -> bytes:
        date = datetime.fromtimestamp(record.created).astimezone()
        texte = phrase(record)
        if trace := _trace(record):
            texte += " trace=" + _champ(trace)
        ligne = (
            f"<{DAEMON * 8 + _gravite(record)}>1 "
            f"{date.isoformat(timespec='milliseconds')} {self._machine} {NOM} "
            f"{record.process} {record.evenement[:32]} - {texte}"
        )
        octets = ligne.encode(errors="backslashreplace")
        if len(octets) > TAILLE_SYSLOG:
            # Sans couper un caractère en deux.
            octets = octets[:TAILLE_SYSLOG].decode(errors="ignore").encode()
        return octets

    def emit(self, record: logging.LogRecord) -> None:
        """Envoie le message, en rouvrant la connexion si elle est tombée."""
        if time.monotonic() < self._reprise:
            # Après un échec, ne pas faire attendre chaque requête.
            raise ConnectionError("serveur en panne")
        ligne = self._ligne(record)
        if self._type == socket.SOCK_STREAM:
            ligne += b"\n"
        if self._pid != os.getpid():
            # Gunicorn peut dupliquer le processus : chacun a sa connexion.
            self._fermer()
            self._pid = os.getpid()
        try:
            if self._socket:
                try:
                    self._socket.sendall(ligne)
                    return
                except OSError:
                    self._fermer()
            self._socket = self._ouvrir()
            self._socket.sendall(ligne)
        except OSError:
            self._fermer()
            self._reprise = time.monotonic() + PAUSE_APRES_ECHEC
            raise

    def close(self) -> None:
        """Ferme la connexion."""
        self._fermer()
        super().close()


class _Fichier(WatchedFileHandler):
    """Fichier rouvert quand `logrotate` le déplace."""

    def _open(self):
        # Lisible par le groupe, pour Alloy, mais pas par tous les comptes.
        return open(
            self.baseFilename,
            "a",
            encoding="utf-8",
            errors="backslashreplace",
            opener=lambda chemin, options: os.open(chemin, options, 0o640),
        )


class VersJournald(Tolerant, _Journald):
    """Destination journald."""

    destination = "journald"


class VersRsyslog(Tolerant, _Rsyslog):
    """Destination rsyslog."""

    destination = "rsyslog"


class VersFichier(Tolerant, _Fichier):
    """Destination fichier."""

    def __init__(self, chemin: str) -> None:
        self.destination = chemin
        super().__init__(chemin, delay=True)


class VersConsole(Tolerant, logging.StreamHandler):
    """Sortie d'erreur."""

    destination = "la sortie d'erreur"


def journald_present() -> bool:
    """Indique si journald écoute sur cette machine."""
    return hasattr(socket, "AF_UNIX") and SOCKET_JOURNALD.exists()


def _destinations(
    configuration: "Configuration", console: bool
) -> Iterator[logging.Handler]:
    # Une configuration incorrecte ne doit pas empêcher de journaliser l'erreur.
    valeur = configuration.valeur_sure
    journald = bool(valeur("journal.journald")) and journald_present()
    if journald:
        yield VersJournald(SOCKET_JOURNALD)
    # Sous systemd, la sortie d'erreur va déjà à journald : ne pas écrire deux fois.
    if console and (not journald or (sys.stderr and sys.stderr.isatty())):
        destination = VersConsole()
        destination.setFormatter(FormatTexte())
        yield destination
    if chemin := valeur("journal.fichier"):
        destination = VersFichier(chemin)
        json_ = valeur("journal.format") == "json"
        destination.setFormatter(FormatJson() if json_ else FormatTexte())
        yield destination
    if hote := valeur("journal.rsyslog_adresse"):
        yield VersRsyslog(
            hote, valeur("journal.rsyslog_port"), valeur("journal.rsyslog_protocole")
        )


def configurer(
    configuration: "Configuration", contexte: "Contexte", *, console: bool = False
) -> None:
    """Installe les destinations choisies, à la place des précédentes.

    `contexte` donne les champs ajoutés à chaque message. `console` écrit aussi
    sur la sortie d'erreur, si c'est un terminal ou si journald est absent.
    """
    for ancienne in _logger.handlers[:]:
        if isinstance(ancienne, (Tolerant, logging.NullHandler)):
            _logger.removeHandler(ancienne)
            ancienne.close()
    completer = Completer(contexte)
    # NullHandler : sans destination, Python écrirait sur la sortie d'erreur.
    for destination in (logging.NullHandler(), *_destinations(configuration, console)):
        destination.addFilter(completer)
        _logger.addHandler(destination)
    _logger.setLevel(configuration.valeur_sure("journal.niveau").upper())


def contexte_requete(record: logging.LogRecord) -> dict[str, Any]:
    """Contexte du serveur : qui, d'où, et la requête en cas de problème."""
    from flask import g, has_request_context, request

    if not has_request_context():
        return {}
    utilisateur = g.get("utilisateur")
    champs = {
        "utilisateur": utilisateur.nom if utilisateur else None,
        "ip": request.remote_addr,
    }
    if record.levelno >= logging.WARNING:
        # Sans les paramètres de l'adresse : ils peuvent contenir une recherche.
        champs |= {"methode": request.method, "chemin": request.path}
    return champs


def contexte_commande(record: logging.LogRecord) -> dict[str, Any]:
    """Contexte de la CLI : compte système, et compte d'origine avec sudo."""
    import getpass

    try:
        systeme = getpass.getuser()
    except (OSError, KeyError, ImportError):
        systeme = None
    return {"systeme": systeme, "sudo": os.environ.get("SUDO_USER")}
