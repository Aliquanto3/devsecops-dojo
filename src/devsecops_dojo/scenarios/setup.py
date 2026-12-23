"""Exécution du setup d'un scénario dans un espace vide (AD-3, AD-5, AD-7).

Crée `repo/` (remote `origin`), `origin.git/` (dépôt nu), `hooks/` et `github.json` (vide, écrit
par `github_sim`), puis applique les ops dans l'ordre et recalcule enfin les PR ouvertes contre
les refs finales de `origin` (AD-8). git est lancé par `gitio` en contexte interne ; les
fichiers sont écrits par `wsfs`. Le setup ne lance jamais le pipeline de `ci` : seul l'op
`build_release` y construit une version taguée (AD-21).
"""

from __future__ import annotations

from pathlib import Path

from devsecops_dojo import github_sim, wsfs
from devsecops_dojo.config import Settings
from devsecops_dojo.gitio import Git
from devsecops_dojo.scenarios.context import SetupContext, SetupError
from devsecops_dojo.scenarios.model import Scenario
from devsecops_dojo.scenarios.ops import REGISTRY
from devsecops_dojo.wsfs import Layout

ORIGIN_URL = "../origin.git"
"""URL du remote `origin`, relative à `repo/` : l'espace reste déplaçable (AD-5)."""


def run_setup(
    scenario: Scenario,
    layout: Layout,
    git: Git,
    exercise_root: Path | None = None,
    settings: Settings | None = None,
) -> dict[str, str]:
    """Prépare l'espace et rend les alias résolus (`alias -> element_id`).

    `exercise_root` : `content/exercise/` ; par défaut celui des réglages. `settings` : ceux de
    l'espace (op `build_release`) ; par défaut les réglages courants."""
    if scenario.template != "empty":
        raise SetupError(f"Le gabarit « {scenario.template} » n'est pas disponible.")
    wsfs.make_dirs(layout.root)
    wsfs.make_dirs(layout.hooks)
    # `--template=` : aucun gabarit du poste (`info/exclude`, exemples de hooks), dont le
    # contenu varie selon l'installation de git. SHA-1 imposé : la grammaire `commit:<sha>`
    # (AD-17) attend 40 caractères hexadécimaux, quel que soit le format par défaut de git.
    init = ("init", "-q", "--template=", "--object-format=sha1")
    git.internal(*init, "--bare", layout.origin.name, cwd=layout.root)
    git.internal(*init, layout.repo.name, cwd=layout.root)
    git.internal("remote", "add", "origin", ORIGIN_URL, cwd=layout.repo)
    # Dès git 2.48, `fetch` crée `refs/remotes/origin/HEAD` : jamais ici, pour que l'espace et son
    # empreinte (AD-18) soient les mêmes avec tout git accepté (un git plus ancien ignore la clé).
    git.internal("config", "remote.origin.followRemoteHEAD", "never", cwd=layout.repo)
    github_sim.init(layout)
    ctx = SetupContext(layout=layout, git=git)
    if exercise_root is not None:
        ctx.exercise_root = exercise_root
    if settings is not None:
        ctx.settings = settings
    for op in scenario.setup:
        produced = REGISTRY[op.op].apply(op, ctx)
        if op.as_ is not None:
            ctx.aliases[op.as_] = produced
    github_sim.refresh(git, layout)
    return dict(ctx.aliases)
