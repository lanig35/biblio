"""Paramètres de Biblio.

Chaque paramètre est cherché dans une variable d'environnement, puis dans le
fichier de configuration, puis dans les valeurs par défaut. Pour en ajouter un,
il suffit de le décrire dans `PARAMETRES`.
"""

import configparser
import os
import secrets
import stat
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .journal import evenement

Valeur = str | int | bool

MASQUE = "********"
VRAI = {"true", "oui", "vrai", "yes", "on", "1"}
FAUX = {"false", "non", "faux", "no", "off", "0"}
ENTETE = (
    "# Configuration de Biblio, modifiée par « biblio config ».\n"
    "# Un commentaire ajouté ici sera perdu à la prochaine modification.\n\n"
)


class ConfigurationInvalide(Exception):
    """Paramètre inconnu, manquant ou inutilisable."""


def _verifier_url(texte: str) -> None:
    """Adresse http(s) seule : le port et le compte ont leurs paramètres."""
    url = urlsplit(texte)
    if url.scheme not in ("http", "https") or not url.hostname:
        raise ValueError("une adresse commençant par http:// ou https:// est attendue")
    if url.username or url.password:
        raise ValueError("l'adresse ne doit contenir ni compte ni mot de passe")
    if url.port:
        raise ValueError("l'adresse ne doit pas contenir le port, réglé à part")


def _verifier_fichier(texte: str) -> None:
    """Chemin complet : Biblio et la CLI ne partent pas du même dossier."""
    if not Path(texte).is_absolute():
        raise ValueError("un chemin complet est attendu, par exemple /var/log/…")


def _verifier_hote(texte: str) -> None:
    """Nom ou adresse IP seuls."""
    if set(texte) & set("/@ "):
        raise ValueError("un nom de machine ou une adresse IP est attendu")


@dataclass(frozen=True)
class Parametre:
    """Description d'un paramètre."""

    famille: str
    nom: str
    description: str
    defaut: Valeur | None = None
    nature: type = str
    mini: int | None = None
    maxi: int | None = None
    choix: tuple[str, ...] = ()
    controle: Callable[[str], None] | None = None
    secret: bool = False
    obligatoire: bool = False
    immediat: bool = False

    @property
    def cle(self) -> str:
        """Nom complet, par exemple `couchdb.port`."""
        return f"{self.famille}.{self.nom}"

    @property
    def variable(self) -> str:
        """Variable d'environnement correspondante."""
        return f"BIBLIO_{self.famille}_{self.nom}".upper()

    def convertir(self, texte: str) -> Valeur:
        """Convertit et contrôle un texte. Lève ValueError, sans citer la valeur."""
        if self.nature is bool:
            if texte.lower() in VRAI:
                return True
            if texte.lower() in FAUX:
                return False
            raise ValueError("true ou false est attendu")
        if self.nature is int:
            try:
                nombre = int(texte)
            except ValueError:
                raise ValueError("un nombre entier est attendu") from None
            if not self.mini <= nombre <= self.maxi:
                raise ValueError(f"un nombre de {self.mini} à {self.maxi} est attendu")
            return nombre
        if self.choix and texte not in self.choix:
            raise ValueError(f"valeurs possibles : {', '.join(self.choix)}")
        if not texte.isprintable() or texte != texte.strip():
            raise ValueError("ni saut de ligne, ni espace au début ou à la fin")
        if self.controle:
            self.controle(texte)
        return texte


PARAMETRES = {
    parametre.cle: parametre
    for parametre in (
        Parametre(
            "journal",
            "niveau",
            "Gravité minimale des événements gardés",
            "info",
            choix=("debug", "info", "warning", "error"),
        ),
        Parametre(
            "journal", "journald", "Écrire dans journald, s'il est présent", True, bool
        ),
        Parametre(
            "journal",
            "fichier",
            "Fichier où écrire aussi les événements",
            controle=_verifier_fichier,
        ),
        Parametre(
            "journal",
            "format",
            "Format du fichier",
            "texte",
            choix=("texte", "json"),
        ),
        Parametre(
            "journal",
            "rsyslog_adresse",
            "Machine rsyslog où envoyer aussi les événements",
            controle=_verifier_hote,
        ),
        Parametre("journal", "rsyslog_port", "Port de rsyslog", 514, int, 1, 65535),
        Parametre(
            "journal",
            "rsyslog_protocole",
            "Protocole vers rsyslog",
            "udp",
            choix=("udp", "tcp"),
        ),
        Parametre("serveur", "adresse", "Adresse d'écoute de Biblio", "127.0.0.1"),
        Parametre("serveur", "port", "Port d'écoute de Biblio", 8770, int, 1, 65535),
        Parametre("serveur", "https", "Biblio est servie en HTTPS", False, bool),
        Parametre(
            "serveur",
            "proxy",
            "Un serveur comme nginx est placé devant Biblio",
            False,
            bool,
        ),
        Parametre(
            "serveur",
            "cle_secrete",
            "Signature des sessions, créée au premier démarrage",
            secret=True,
        ),
        Parametre(
            "couchdb",
            "url",
            "Adresse de CouchDB, sans le port",
            "http://127.0.0.1",
            controle=_verifier_url,
        ),
        Parametre("couchdb", "port", "Port de CouchDB", 5984, int, 1, 65535),
        Parametre(
            "couchdb",
            "utilisateur",
            "Compte de service, administrateur CouchDB",
            obligatoire=True,
        ),
        Parametre(
            "couchdb",
            "mot_de_passe",
            "Mot de passe du compte de service",
            secret=True,
            obligatoire=True,
        ),
        Parametre("couchdb", "base", "Base de données de Biblio", "biblio"),
        Parametre(
            "couchdb",
            "delai",
            "Attente maximale, en secondes",
            10,
            int,
            1,
            60,
        ),
        Parametre(
            "couchdb",
            "trace",
            "Trace des requêtes : non, resume ou complet",
            "non",
            choix=("non", "resume", "complet"),
        ),
        Parametre(
            "comptes",
            "longueur_mot_de_passe",
            "Nombre minimal de caractères d'un mot de passe",
            8,
            int,
            6,
            64,
            immediat=True,
        ),
        Parametre(
            "comptes",
            "taille_photo",
            "Taille maximale d'une photo de profil, en Mo",
            5,
            int,
            1,
            20,
            immediat=True,
        ),
        Parametre(
            "catalogue",
            "documents_par_page",
            "Documents affichés sur une page du catalogue",
            12,
            int,
            4,
            100,
            immediat=True,
        ),
        Parametre(
            "catalogue",
            "taille_max_api",
            "Documents renvoyés au plus par une requête de l'API",
            100,
            int,
            10,
            500,
            immediat=True,
        ),
    )
}
FAMILLES = tuple(dict.fromkeys(p.famille for p in PARAMETRES.values()))


def parametre(cle: str) -> Parametre:
    """Description du paramètre `famille.nom`."""
    try:
        return PARAMETRES[cle]
    except KeyError:
        raise ConfigurationInvalide(
            f"Paramètre inconnu : {cle}. Liste complète : biblio config show."
        ) from None


def chemin_par_defaut(environ: Mapping[str, str]) -> Path:
    """Fichier désigné par BIBLIO_CONFIG, sinon ~/.config/biblio/config.ini."""
    if choisi := environ.get("BIBLIO_CONFIG"):
        return Path(choisi)
    return Path.home() / ".config" / "biblio" / "config.ini"


class Configuration:
    """Lecture et modification des paramètres."""

    def __init__(
        self, environ: Mapping[str, str] | None = None, chemin: Path | None = None
    ) -> None:
        self._environ = os.environ if environ is None else environ
        self.chemin = chemin or chemin_par_defaut(self._environ)
        self._etat: tuple[int, int, int] | None = None
        self._contenu: dict[str, str] = {}
        self._valides: dict[str, Valeur | None] = {}

    def _fichier(self) -> dict[str, str]:
        """Contenu du fichier, relu seulement s'il a changé."""
        try:
            infos = self.chemin.stat()
            etat = (infos.st_mtime_ns, infos.st_size, infos.st_ino)
            if etat != self._etat:
                self._contenu = {
                    f"{famille}.{nom}": texte
                    for famille, section in self._analyser().items()
                    for nom, texte in section.items()
                }
                self._etat = etat
        except FileNotFoundError:
            self._contenu, self._etat = {}, None
        except OSError as erreur:
            raise ConfigurationInvalide(
                f"Lecture impossible : {self.chemin} ({erreur.strerror})."
            ) from erreur
        return self._contenu

    def _analyser(self) -> configparser.ConfigParser:
        # Sans interpolation : un mot de passe peut contenir %.
        analyseur = configparser.ConfigParser(
            interpolation=None, default_section="\0", empty_lines_in_values=False
        )
        try:
            # utf-8-sig accepte aussi un fichier enregistré par le Bloc-notes.
            with self.chemin.open(encoding="utf-8-sig") as fichier:
                analyseur.read_file(fichier)
        except FileNotFoundError:
            pass
        except configparser.Error as erreur:
            # Le message d'origine cite la ligne, qui peut contenir un secret.
            ligne = getattr(erreur, "lineno", None)
            ligne = ligne or next((n for n, _ in getattr(erreur, "errors", [])), "?")
            raise ConfigurationInvalide(
                f"Fichier illisible : {self.chemin}, ligne {ligne}."
            ) from None
        except UnicodeDecodeError:
            raise ConfigurationInvalide(
                f"Fichier illisible : {self.chemin} n'est pas en UTF-8."
            ) from None
        return analyseur

    def source(self, cle: str) -> str:
        """Origine de la valeur : environnement, fichier ou défaut."""
        return self._texte(parametre(cle))[1]

    def _texte(self, param: Parametre) -> tuple[str | None, str]:
        if texte := self._environ.get(param.variable):
            return texte, "environnement"
        if texte := self._fichier().get(param.cle):
            return texte, "fichier"
        return None, "défaut"

    def valeur(self, cle: str) -> Valeur | None:
        """Valeur du paramètre, contrôlée."""
        param = parametre(cle)
        texte, source = self._texte(param)
        if texte is None:
            return param.defaut
        try:
            return param.convertir(texte)
        except ValueError as erreur:
            origine = param.variable if source == "environnement" else self.chemin
            raise ConfigurationInvalide(f"{cle} ({origine}) : {erreur}.") from None

    def valeur_sure(self, cle: str) -> Valeur | None:
        """Comme `valeur`, mais garde la dernière valeur correcte.

        Sert pendant que l'application tourne : une faute de frappe dans le
        fichier ne doit pas l'arrêter.
        """
        try:
            self._valides[cle] = self.valeur(cle)
        except ConfigurationInvalide:
            return self._valides.get(cle, parametre(cle).defaut)
        return self._valides[cle]

    def verifier(self) -> None:
        """Contrôle tous les paramètres avant de démarrer."""
        manquants = [
            cle
            for cle, param in PARAMETRES.items()
            if self.valeur(cle) is None and param.obligatoire
        ]
        if manquants:
            raise ConfigurationInvalide(
                f"Paramètres à définir : {', '.join(manquants)}. "
                f"Utilisez : biblio config set {manquants[0]}"
            )
        for cle in PARAMETRES:
            self.valeur_sure(cle)

    def avertissements(self) -> list[str]:
        """Noms inconnus et fichier trop ouvert."""
        connues = {p.variable for p in PARAMETRES.values()} | {"BIBLIO_CONFIG"}
        messages = [
            f"Variable d'environnement inconnue : {nom}."
            for nom in sorted(self._environ)
            if nom.startswith("BIBLIO_") and nom not in connues
        ]
        contenu = self._fichier()
        messages += [
            f"Paramètre inconnu dans {self.chemin} : {cle}."
            for cle in contenu
            if cle not in PARAMETRES
        ]
        if os.name == "posix" and contenu:
            if stat.S_IMODE(self.chemin.stat().st_mode) & 0o077:
                messages.append(
                    f"{self.chemin} est accessible à d'autres comptes. "
                    f"Corrigez avec : chmod 600 {self.chemin}"
                )
        return messages

    def definir(self, cle: str, texte: str) -> None:
        """Enregistre une valeur dans le fichier."""
        param = parametre(cle)
        if not texte:
            raise ConfigurationInvalide(f"{cle} : la valeur est vide.")
        try:
            valeur = param.convertir(texte)
        except ValueError as erreur:
            raise ConfigurationInvalide(f"{cle} : {erreur}.") from None
        with self._modifier() as analyseur:
            if not analyseur.has_section(param.famille):
                analyseur.add_section(param.famille)
            analyseur.set(param.famille, param.nom, en_texte(valeur))
        # Le nom seulement : la valeur peut être un secret.
        evenement("configuration.modifiee", "Paramètre enregistré", parametre=cle)

    def retirer(self, cle: str) -> bool:
        """Enlève une valeur du fichier. Renvoie False si elle n'y était pas."""
        famille, _, nom = cle.partition(".")
        if cle not in self._fichier():
            parametre(cle)
            return False
        with self._modifier() as analyseur:
            analyseur.remove_option(famille, nom)
            if not analyseur.options(famille):
                analyseur.remove_section(famille)
        evenement("configuration.modifiee", "Paramètre retiré", parametre=cle)
        return True

    def creer_cle_secrete(self) -> None:
        """Crée la clé des sessions si elle manque.

        Plusieurs processus peuvent démarrer ensemble : le verrou de `_modifier`
        garantit qu'ils utilisent tous la même.
        """
        if self.valeur("serveur.cle_secrete"):
            return
        with self._modifier() as analyseur:
            if not analyseur.has_section("serveur"):
                analyseur.add_section("serveur")
            if not analyseur.get("serveur", "cle_secrete", fallback=""):
                analyseur.set("serveur", "cle_secrete", secrets.token_hex(32))

    @contextmanager
    def _modifier(self) -> Iterator[configparser.ConfigParser]:
        """Relit le fichier, laisse le modifier, puis le remplace d'un seul coup."""
        try:
            self.chemin.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with _verrou(self.chemin.with_name(self.chemin.name + ".verrou")):
                analyseur = self._analyser()
                yield analyseur
                # mkstemp crée un fichier lisible par son seul propriétaire.
                numero, temporaire = tempfile.mkstemp(dir=self.chemin.parent)
                try:
                    with open(numero, "w", encoding="utf-8") as fichier:
                        fichier.write(ENTETE)
                        analyseur.write(fichier)
                    os.replace(temporaire, self.chemin)
                except BaseException:
                    os.unlink(temporaire)
                    raise
        except OSError as erreur:
            raise ConfigurationInvalide(
                f"Écriture impossible : {self.chemin} ({erreur.strerror or erreur})."
            ) from erreur
        self._etat = None


@contextmanager
def _verrou(chemin: Path, attente: float = 5) -> Iterator[None]:
    """Un seul processus à la fois modifie la configuration."""
    limite = time.monotonic() + attente
    while True:
        try:
            os.close(os.open(chemin, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            break
        except FileExistsError:
            if time.monotonic() > limite:
                raise TimeoutError(
                    f"une autre modification est en cours ; sinon, supprimez {chemin}"
                ) from None
            time.sleep(0.05)
    try:
        yield
    finally:
        chemin.unlink(missing_ok=True)


def en_texte(valeur: Valeur | None) -> str:
    """Écriture d'une valeur dans le fichier ou à l'écran."""
    if valeur is None:
        return ""
    return str(valeur).lower() if isinstance(valeur, bool) else str(valeur)
