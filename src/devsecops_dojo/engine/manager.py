"""Espaces ouverts : une file et un surveillant par espace actif, les autres en veille (AD-1).

`workspace_id` = `<parcours>.<scenario_id>.<mode>` (par exemple `llm.bac-a-sable-libre.A`),
utilisable tel quel dans une URL. Au plus `Settings.max_active_workspaces` espaces sont
actifs ; le moins récemment utilisé s'endort (file et surveillant arrêtés), et se rouvre à la
demande. Son journal d'événements reste : `seq` continue de croître pendant le lancement.
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, get_args

from devsecops_dojo import ci, github_sim, projections
from devsecops_dojo.config import Settings
from devsecops_dojo.contracts import AppError
from devsecops_dojo.engine import hints
from devsecops_dojo.engine.fingerprint import fingerprint
from devsecops_dojo.engine.operations import (
    EPOCH_STATES,
    SILENT_STATES,
    OpContext,
    Operation,
    OperationRefused,
    OpResult,
    Projection,
    Projector,
    Validator,
    WorkspaceEngine,
)
from devsecops_dojo.engine.pipeline import RUNNERS, PipelineRunner, scenario_enabled
from devsecops_dojo.engine.snapshots import (
    RESTORED_KEY,
    pending_restore,
    restore_operation,
    resume_operation,
)
from devsecops_dojo.engine.steps import StepRunner
from devsecops_dojo.engine.watcher import TreeWatcher
from devsecops_dojo.engine.workspace import prepare_workspace, resolve_git
from devsecops_dojo.events import EngineStateName, EventLog, ExternalChange, Kind
from devsecops_dojo.gitio import Git
from devsecops_dojo.progress.facts import ProgressStore
from devsecops_dojo.scenarios import LoadedScenario, Scenario
from devsecops_dojo.scenarios.model import KEBAB_PATTERN, Mode, Track
from devsecops_dojo.wsfs import Layout

log = logging.getLogger("devsecops_dojo")
STOP_WATCH_STATES: frozenset[EngineStateName] = frozenset({"restoring"})
"""États pendant lesquels le surveillant est arrêté (et non suspendu) : restauration (AD-6)."""
STILL_STOPPING_TEXT = (
    "Cet espace termine sa mise en veille : l'action en cours s'achève. Réessayez dans un instant."
)

_ID = re.compile(
    r"^(?P<track>{tracks})\.(?P<scenario_id>{kebab})\.(?P<mode>{modes})$".format(
        tracks="|".join(get_args(Track)),
        kebab=KEBAB_PATTERN.strip("^$"),
        modes="|".join(get_args(Mode)),
    )
)


class WorkspaceNotFound(AppError):
    """Identifiant d'espace invalide, ou espace pas encore préparé (404)."""

    def __init__(self, workspace_id: str) -> None:
        super().__init__(
            f"L'espace « {workspace_id} » n'existe pas.",
            "Ouvrez le scénario depuis l'accueil pour préparer son espace.",
        )


def workspace_id_for(track: str, scenario_key: str) -> str:
    """`workspace_id` de l'espace `<parcours>/<scenario_id>.<mode>`."""
    return f"{track}.{scenario_key}"


def parse_workspace_id(workspace_id: str) -> tuple[str, str, str]:
    """`(parcours, scenario_id, mode)` ; lève `WorkspaceNotFound` si l'identifiant est invalide."""
    match = _ID.match(workspace_id)
    if match is None:
        raise WorkspaceNotFound(workspace_id)
    return match["track"], match["scenario_id"], match["mode"]


def repo_projector(settings: Settings, git_path: Path | None = None) -> Projector:
    """Projection d'un espace : empreinte canonique (AD-6) et vues calculées (AD-2).

    Les marques `new` comparent l'état relu à celui de la dernière projection publiée.
    """
    resolved: dict[str, Path] = {}

    def project(ctx: OpContext) -> Projection:
        if not (ctx.layout.repo / ".git").exists():
            return Projection({}, "")
        if "git" not in resolved:
            resolved["git"] = git_path or resolve_git(settings)
        git = Git.for_workspace(resolved["git"], ctx.layout.root, settings)
        digest = fingerprint(ctx.layout, git)
        try:
            jobs = frozenset(ci.load_pipeline(settings).job_ids)
        except ci.PipelineError:
            jobs = frozenset()
        projected = projections.project(
            git,
            ctx.layout,
            ctx.last_views,
            after_restore=bool(ctx.data.get(RESTORED_KEY)),
            pipeline_jobs=jobs,
        )
        return Projection(projected.views.model_dump(mode="json"), digest, projected.linker)

    return project


GithubRefresher = Callable[[OpContext], str | None]
"""Recalcule les PR contre les refs de `origin` ; rend la nouvelle empreinte si l'état du
GitHub simulé a changé, sinon `None`."""


def github_refresher(settings: Settings, git_path: Path | None = None) -> GithubRefresher:
    """Après un changement des refs de `origin` : `github_sim.refresh` dans la file (AD-8)."""
    resolved: dict[str, Path] = {}

    def refresh(ctx: OpContext) -> str | None:
        if not (ctx.layout.repo / ".git").exists():
            return None
        if "git" not in resolved:
            resolved["git"] = git_path or resolve_git(settings)
        git = Git.for_workspace(resolved["git"], ctx.layout.root, settings)
        if not github_sim.refresh(git, ctx.layout).updated:
            return None
        return fingerprint(ctx.layout, git)

    return refresh


def external_change(
    engine: WorkspaceEngine,
    projector: Projector,
    refresh_github: GithubRefresher | None = None,
) -> Operation:
    """Opération « changement externe » : porte l'`epoch` de sa création (AD-1).

    La pré-vérification l'abandonne sans bruit si ni l'empreinte ni le `RepoState` relu
    n'ont changé depuis la dernière projection : l'empreinte ignore la configuration, or
    `git branch -u` ne change que l'amont, que le `RepoState` porte. Le corps recalcule
    ensuite les PR du GitHub simulé : les refs de `origin` ont pu changer hors de
    l'application (AD-8) ; la projection publiée après le corps relit l'état recalculé.
    """

    def precheck(ctx: OpContext) -> bool:
        projection = projector(ctx)
        ctx.data["fingerprint"] = projection.fingerprint
        if projection.fingerprint != ctx.last_fingerprint:
            return True
        return projection.views.get("repo") != ctx.last_views.get("repo")

    def body(ctx: OpContext) -> int:
        if refresh_github is not None and (refreshed := refresh_github(ctx)) is not None:
            ctx.data["fingerprint"] = refreshed
        ctx.emit(Kind.EXTERNAL_CHANGE, ExternalChange(fingerprint=ctx.data["fingerprint"]))
        return 0

    return Operation(
        "external_change",
        body,
        epoch=engine.epoch,
        writes=False,
        precheck=precheck,
        reason_text="Mise à jour après une modification faite hors de l'application.",
    )


def setup_operation(
    loaded: LoadedScenario,
    track: str,
    settings: Settings,
    *,
    git_path: Path | None = None,
    replace: bool = False,
) -> Operation:
    """Opération de préparation de l'espace (état `setup`, nouvel `epoch`)."""

    def body(ctx: OpContext) -> int:
        if replace:
            hints.settle(ctx)  # le palier en lecture devient un fait avant la reconstruction
        ctx.output("Préparation de l'espace du scénario…", "app")
        prepare_workspace(loaded, track, settings=settings, git_path=git_path, replace=replace)
        ctx.output("L'espace est prêt.", "app")
        return 0

    return Operation("setup", body, state="setup", validate=False)


@dataclass
class _Active:
    engine: WorkspaceEngine
    watcher: Any = None
    watch_options: dict[str, Any] = field(default_factory=dict)
    pipeline: PipelineRunner | None = None


WatcherFactory = Callable[[Path, Callable[[], None]], Any]


class WorkspaceManager:
    """Registre des espaces : ouverture, veille, réveil ; un journal par espace et par lancement."""

    def __init__(
        self,
        settings: Settings,
        *,
        boot_id: str | None = None,
        projector: Projector | None = None,
        validator: Validator | None = None,
        watcher_factory: WatcherFactory | None = None,
        watch: bool = True,
        git_path: Path | None = None,
        osv_url: str = "",
        blockers: Callable[[Scenario], dict[str, Any] | None] | None = None,
    ) -> None:
        """`watch=False` : aucun surveillant (tests) ; `watcher_factory` remplace `TreeWatcher`.
        `osv_url` : point OSV local du serveur, jeton `{osv_url}` du pipeline (AD-11).
        `blockers` : encart « Ce qui l'aurait bloqué » d'un scénario, fourni par le web (5.9)."""
        self.settings = settings
        self._osv_url = osv_url
        self.boot_id = boot_id or secrets.token_hex(8)
        self._git_path = git_path
        self._progress = ProgressStore.for_dir(settings.resolved_data_dir())
        self._steps = StepRunner(settings, self._progress, blockers)
        self._projector = self._steps.designating(projector or repo_projector(settings, git_path))
        self._refresh_github = github_refresher(settings, git_path)
        self._validator = validator or self._steps.validate
        if watch and watcher_factory is None:
            quiet_s = settings.watch_quiet_ms / 1000

            def watcher_factory(repo: Path, on_change: Callable[[], None]) -> TreeWatcher:
                return TreeWatcher(repo, on_change, quiet_s=quiet_s)

        self._watcher_factory = watcher_factory if watch else None
        self._lock = threading.RLock()
        self._active: OrderedDict[str, _Active] = OrderedDict()
        self._logs: dict[str, EventLog] = {}
        self._stopping: dict[str, WorkspaceEngine] = {}
        """Files endormies dont le fil tourne encore : l'espace ne se rouvre pas avant (AD-1)."""
        self._closed = False

    # ------------------------------------------------------------ lecture
    def layout(self, workspace_id: str) -> Layout:
        track, scenario_id, mode = parse_workspace_id(workspace_id)
        return Layout.for_scenario(self.settings.workspaces_path(), track, scenario_id, mode)

    def active_ids(self) -> list[str]:
        """Espaces actifs, du moins récent au plus récent."""
        with self._lock:
            return list(self._active)

    def events(self, workspace_id: str) -> EventLog:
        """Journal de l'espace (créé à la première demande d'un espace valide)."""
        parse_workspace_id(workspace_id)
        with self._lock:
            found = self._logs.get(workspace_id)
            if found is None:
                found = EventLog(workspace_id, self.boot_id, self.settings.event_buffer)
                self._logs[workspace_id] = found
            return found

    @property
    def closed(self) -> bool:
        return self._closed

    # ---------------------------------------------------- ouverture, veille
    def get(self, workspace_id: str) -> WorkspaceEngine:
        """File de l'espace, réveillé au besoin ; `WorkspaceNotFound` s'il n'existe pas."""
        layout = self.layout(workspace_id)
        with self._lock:
            active = self._active.get(workspace_id)
            if active is not None:
                self._active.move_to_end(workspace_id)
                return active.engine
            if not layout.root.is_dir():
                raise WorkspaceNotFound(workspace_id)
            engine, evicted = self._open(workspace_id, layout)
        self._sleep_all(evicted)
        return engine

    def create(
        self, loaded: LoadedScenario, track: str, *, replace: bool = False
    ) -> tuple[WorkspaceEngine, Future[OpResult]]:
        """Prépare l'espace de `loaded` pour `track` par une opération `setup` de sa file."""
        workspace_id = workspace_id_for(track, loaded.scenario.key)
        layout = self.layout(workspace_id)
        with self._lock:
            active = self._active.get(workspace_id)
            if active is not None:
                self._active.move_to_end(workspace_id)
                engine, evicted = active.engine, []
            else:
                engine, evicted = self._open(workspace_id, layout)
        self._sleep_all(evicted)
        op = setup_operation(loaded, track, self.settings, git_path=self._git_path, replace=replace)
        return engine, engine.submit(op)

    def _open(self, workspace_id: str, layout: Layout) -> tuple[WorkspaceEngine, list[_Active]]:
        if self._closed:
            raise OperationRefused("DevSecOps Dojo s'arrête : l'espace ne peut plus être ouvert.")
        stopping = self._stopping.get(workspace_id)
        if stopping is not None:
            if stopping.alive:
                # Un seul écrivain : l'ancienne file finit son opération avant toute réouverture.
                raise OperationRefused(STILL_STOPPING_TEXT)
            del self._stopping[workspace_id]
        holder: dict[str, _Active] = {}

        def on_state(state: EngineStateName) -> None:
            active = holder.get("active")
            if active is not None:
                self._follow_state(active, state)

        engine = WorkspaceEngine(
            workspace_id,
            layout,
            self.events(workspace_id),
            self.settings,
            projector=self._projector,
            validator=self._validator,
            on_state=on_state,
            git_path=self._git_path,
            panel=self._steps.panel,
            progress=self._progress,
            replay=self._steps.replay,
        )
        runner = PipelineRunner(
            engine,
            self.settings,
            enabled=lambda: scenario_enabled(engine, self._steps.scenario),
            git_path=self._resolved_git,
            osv_url=self._osv_url,
        )
        engine.after_op = runner.scan
        RUNNERS[workspace_id] = runner
        active = _Active(engine, pipeline=runner)
        holder["active"] = active
        self._active[workspace_id] = active
        evicted = []
        while len(self._active) > self.settings.max_active_workspaces:
            # Le moins récent au repos d'abord ; à défaut, le moins récent.
            candidates = [key for key in self._active if key != workspace_id]
            idle = [key for key in candidates if not self._active[key].engine.busy]
            evicted.append(self._retire((idle or candidates)[0]))
        pending = pending_restore(layout)
        if pending is None:
            try:
                # Arrêt brutal pendant un build (AD-21) : la version redevient relançable.
                github_sim.abandon_builds(layout)
            except github_sim.GithubSimError, OSError:
                log.warning("Builds interrompus illisibles pour %s", workspace_id)
        engine.start()
        if pending is not None:
            # Arrêt pendant une restauration : la reprise passe avant toute autre opération.
            snapshot_id = pending.get("snapshot_id")
            engine.submit(
                resume_operation(
                    snapshot_id if isinstance(snapshot_id, int) else None, self._resolved_git()
                )
            )
        return engine, evicted

    def _resolved_git(self) -> Path:
        if self._git_path is None:
            self._git_path = resolve_git(self.settings)
        return self._git_path

    def restore(self, workspace_id: str, snapshot_id: int) -> Future[OpResult]:
        """Rétablit l'instantané `snapshot_id` par une opération `restoring` de la file (AD-6)."""
        engine = self.get(workspace_id)
        return engine.submit(restore_operation(snapshot_id, self._resolved_git()))

    def _follow_state(self, active: _Active, state: EngineStateName) -> None:
        """Suspend ou reprend le surveillant selon l'état (appelé par le fil de la file).

        Entrée en `setup` ou `restoring` (nouvel `epoch`) : les runs du pipeline sont arrêtés
        avant que l'opération ne vide `ci/` (AD-10)."""
        if state in EPOCH_STATES and active.pipeline is not None:
            active.pipeline.cancel_all()
        if self._watcher_factory is None or active.engine.closed:
            return
        if state in STOP_WATCH_STATES:
            # Arrêté, pas seulement suspendu : sous Windows, son handle sur `repo/` empêcherait
            # de renommer le dossier (AD-6). Un nouveau surveillant reprend au repos.
            if active.watcher is not None:
                active.watcher.stop()
                active.watcher = None
            return
        if state in SILENT_STATES:
            if active.watcher is not None:
                active.watcher.suspend()
            return
        if active.watcher is None:
            if not (active.engine.layout.repo / ".git").exists():
                return
            active.watcher = self._watcher_factory(
                active.engine.layout.repo, lambda: self._propose_external(active)
            )
            active.watcher.start()
        else:
            active.watcher.resume()

    def _propose_external(self, active: _Active) -> None:
        try:
            op = external_change(active.engine, self._projector, self._refresh_github)
            active.engine.submit(op)
        except OperationRefused as refused:
            log.info("Changement externe ignoré : %s", refused.reason_text)

    def _retire(self, workspace_id: str) -> _Active:
        """Retire un espace actif (sous le verrou) : il reste « en veille » jusqu'à son arrêt."""
        active = self._active.pop(workspace_id)
        self._stopping[workspace_id] = active.engine
        return active

    def _sleep_all(self, evicted: list[_Active]) -> None:
        # D'abord refuser partout (sans attendre), puis attendre chaque file dans un délai commun.
        for active in evicted:
            active.engine.request_stop()
        deadline = time.monotonic() + self.settings.engine_stop_timeout_s
        for active in evicted:
            # Les runs du pipeline de l'espace s'arrêtent avec lui (AD-10).
            if active.pipeline is not None:
                active.pipeline.stop()
                if RUNNERS.get(active.engine.workspace_id) is active.pipeline:
                    del RUNNERS[active.engine.workspace_id]
            active.engine.join(max(0.0, deadline - time.monotonic()))
            # Après la file : un changement d'état tardif ne relance plus le surveillant.
            if active.watcher is not None:
                active.watcher.stop()
            with self._lock:
                engine = active.engine
                if not engine.alive and self._stopping.get(engine.workspace_id) is engine:
                    del self._stopping[engine.workspace_id]
            if active.engine.alive:
                log.warning(
                    "L'espace %s ne s'est pas arrêté dans le délai : il ne se rouvrira qu'après "
                    "la fin de son opération.",
                    active.engine.workspace_id,
                )

    def sleep(self, workspace_id: str) -> None:
        """Endort un espace actif (sans effet s'il dort déjà)."""
        with self._lock:
            active = self._retire(workspace_id) if workspace_id in self._active else None
        if active is not None:
            self._sleep_all([active])

    def close(self) -> None:
        """Endort tous les espaces : fin du lancement."""
        with self._lock:
            self._closed = True
            actives = [self._retire(key) for key in list(self._active)]
        self._sleep_all(actives)
