"""`biblio completion` : complétion des commandes avec la touche Tab.

Le script est déduit de l'analyseur des arguments : une nouvelle commande ou une
nouvelle option y figure d'elle-même. Il contient toutes les réponses, et ne lance
donc pas Python à chaque appui sur Tab, ce qui serait lent sur le Raspberry.

Pour proposer les valeurs d'un argument sans `choices`, lui donner un attribut
`candidats`.
"""

import argparse
import shlex
import sys
from collections.abc import Iterator

from ..config import PARAMETRES

SCRIPT = r"""# Complétion bash de la commande biblio, version @VERSION@.
# Créée par « biblio completion bash » : à recréer après une mise à jour.

# Met dans `mots` les réponses possibles. Échoue si la clé est inconnue.
_biblio_candidats() {
    case $1 in
@CAS@
        *) return 1 ;;
    esac
}

_biblio() {
    local actuel=${COMP_WORDS[COMP_CWORD]}
    local commande="" option="" dernier="" debut="" mots="" mot
    local -i rang=1 i
    COMPREPLY=()

    # Retrouve la commande, l'option qui attend une valeur et le rang de l'argument.
    for ((i = 1; i < COMP_CWORD; i++)); do
        mot=${COMP_WORDS[i]}
        if [[ $mot == "=" ]]; then
            continue
        elif [[ -n $option ]]; then
            option=""
        elif [[ $mot == -* ]]; then
            if _biblio_candidats "$commande $mot"; then option=$mot; fi
        elif _biblio_candidats "$commande/$mot:options"; then
            commande+="/$mot"
        else
            dernier=$mot
            rang+=1
        fi
    done

    # « --format=js » : bash coupe au signe « = ».
    if [[ $actuel == "=" ]]; then actuel=""; fi

    mots=""
    if [[ -n $option ]]; then
        _biblio_candidats "$commande $option"
    elif [[ $actuel == -* ]]; then
        _biblio_candidats "$commande:options"
    else
        _biblio_candidats "$commande:$rang:$dernier" ||
            _biblio_candidats "$commande:$rang" ||
            _biblio_candidats "$commande:options"
    fi

    # « --columns cle,va » : complète le dernier nom, sans répéter les autres.
    if [[ $option == --columns ]]; then
        compopt -o nospace 2>/dev/null
        if [[ $actuel == *,* ]]; then
            debut=${actuel%,*},
            actuel=${actuel##*,}
        fi
        local restants=""
        for mot in $mots; do
            if [[ ,$debut != *,$mot,* ]]; then restants+=" $mot"; fi
        done
        mots=$restants
    fi
    mapfile -t COMPREPLY < <(compgen -P "$debut" -W "$mots" -- "$actuel")
}

complete -F _biblio biblio
"""


def ajouter(commandes: argparse._SubParsersAction) -> None:
    """Déclare `biblio completion`."""
    completion = commandes.add_parser(
        "completion",
        help="afficher le script de complétion",
        description="Affiche le script à installer pour compléter les commandes "
        "avec la touche Tab. Installation : voir le README.",
    )
    completion.add_argument(
        "shell", choices=("bash",), help="interpréteur de commandes"
    )
    completion.set_defaults(executer=afficher_script, lecture=True)


def afficher_script(options: argparse.Namespace) -> int:
    """Écrit le script sur la sortie standard."""
    from . import analyseur

    sys.stdout.write(script(analyseur()))
    return 0


def script(analyseur: argparse.ArgumentParser) -> str:
    """Script bash pour toutes les commandes de l'analyseur."""
    from ..version import __version__

    cas = "\n".join(
        f"        {shlex.quote(cle)}) mots={shlex.quote(' '.join(mots))} ;;"
        for cle, mots in reponses(analyseur)
    )
    return SCRIPT.replace("@VERSION@", __version__).replace("@CAS@", cas)


def reponses(
    analyseur: argparse.ArgumentParser, commande: str = ""
) -> Iterator[tuple[str, list[str]]]:
    """Réponses possibles à chaque endroit. Les clés, pour `/config/set` :

    - `/config/set:options` : les options ;
    - `/config/set --format` : les valeurs d'une option ;
    - `/config/set:1` : le premier argument ;
    - `/config/set:2:serveur.https` : le deuxième, selon celui qui précède.
    """
    options: list[str] = []
    rang = 0
    for action in analyseur._actions:
        if isinstance(action, argparse._SubParsersAction):
            yield f"{commande}:1", list(action.choices)
            for nom, suivant in action.choices.items():
                yield from reponses(suivant, f"{commande}/{nom}")
        elif action.option_strings:
            options += [nom for nom in action.option_strings if nom.startswith("--")]
            if action.nargs != 0:
                for nom in action.option_strings:
                    yield f"{commande} {nom}", _valeurs(analyseur, action)
        else:
            rang += 1
            if (commande, action.dest) == ("/config/set", "valeur"):
                for cle, param in PARAMETRES.items():
                    choix = ("true", "false") if param.nature is bool else param.choix
                    yield f"{commande}:{rang}:{cle}", list(choix)
            yield f"{commande}:{rang}", _valeurs(analyseur, action)
    yield f"{commande}:options", options


def _valeurs(analyseur: argparse.ArgumentParser, action: argparse.Action) -> list[str]:
    if action.dest == "columns":
        return list(analyseur.get_default("colonnes").toutes)
    return [str(v) for v in action.choices or getattr(action, "candidats", ())]
