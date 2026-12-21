"""Build de la version taguée (AD-21) : une roue construite hors ligne depuis `origin`.

`content/delivery.yaml` donne l'argv du build et celui de la sonde (10.3). `ci` clone
`origin.git` en `--shared` dans `ci/build-<tag>/` au commit du tag, puis lance le build par
`toolrun` (uv résolu par le registre, AD-16 ; environnement hors ligne, AD-12), sortie dans
`ci/build-<tag>.dist/`, hors de l'arbre. `ci` n'écrit ni `github.json` ni `artifacts/` :
`github_sim` accepte le build (`build_candidate`), puis écrit la version et copie la roue
(`start_build`, `record_build`). L'arbre et la sortie sont jetables.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from devsecops_dojo import github_sim, toolrun, wsfs
from devsecops_dojo.ci import NOT_YOUR_CODE, _tokens_in, bound_output, discard_tree, expand
from devsecops_dojo.config import Settings
from devsecops_dojo.contracts import AppError
from devsecops_dojo.contracts.github import (
    BuildState,
    EnvName,
    ProbeState,
    Release,
)
from devsecops_dojo.gitio import Git, GitError
from devsecops_dojo.wsfs import Layout

BUILD_TOKENS = frozenset({"out"})
"""Jeton de l'argv du build : `{out}`, dossier de sortie hors de l'arbre cloné."""
INTERRUPTED_TEXT = "Construction interrompue."
NO_WHEEL_TEXT = "Le build n'a produit aucune roue (ou plusieurs)."


class DeliveryError(AppError):
    """`content/delivery.yaml` est absent ou invalide."""


class _Spec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class BuildSpec(_Spec):
    tool: str = Field(default="uv", min_length=1)
    argv: list[str] = Field(min_length=1)

    @field_validator("argv")
    @classmethod
    def _known_tokens(cls, value: list[str]) -> list[str]:
        return _tokens_in(value, BUILD_TOKENS)


class ProbeSpec(_Spec):
    argv: list[str] = Field(min_length=1)
    """Arguments du Python de `cache/venv/` (10.3)."""

    @field_validator("argv")
    @classmethod
    def _no_tokens(cls, value: list[str]) -> list[str]:
        return _tokens_in(value, frozenset())


class Delivery(_Spec):
    """`content/delivery.yaml`."""

    schema_version: Literal[1]
    build: BuildSpec
    probe: ProbeSpec


def load_delivery(settings: Settings, path: Path | None = None) -> Delivery:
    """Lit et valide `content/delivery.yaml` ; `DeliveryError` s'il est absent ou invalide."""
    target = path or settings.delivery_path()
    try:
        data = yaml.safe_load(target.read_text(encoding="utf-8"))
        return Delivery.model_validate(data)
    except (OSError, UnicodeDecodeError, yaml.YAMLError, ValidationError) as exc:
        raise DeliveryError(
            f"La description de la livraison ({target.name}) est absente ou invalide : {exc}",
            "Réinstallez DevSecOps Dojo pour retrouver le contenu d'origine.",
        ) from None


def build_tree(layout: Layout, tag: str) -> Path:
    """`ci/build-<tag>/` : l'arbre jetable du build."""
    return layout.ci / f"build-{tag}"


def build_out(tree: Path) -> Path:
    """Sortie du build, à côté de l'arbre (jamais dedans)."""
    return tree.with_name(tree.name + ".dist")


def prepare_build_tree(git: Git, layout: Layout, tag: str, commit_sha: str) -> Path:
    """Clone `origin.git` en `--shared` dans `ci/build-<tag>/`, au commit du tag. `GitError`."""
    tree = build_tree(layout, tag)
    discard_tree(tree)
    wsfs.remove_tree(build_out(tree))
    wsfs.make_dirs(layout.ci)
    args = ("clone", "--shared", "--no-checkout", "--quiet", str(layout.origin), str(tree))
    git.internal(*args, cwd=layout.ci)
    git.internal("-c", "advice.detachedHead=false", "checkout", "--quiet", commit_sha, cwd=tree)
    git.internal("remote", "remove", "origin", cwd=tree)
    return tree


def discard_build(tree: Path) -> None:
    """Supprime l'arbre du build et sa sortie (`ci/` est jetable) ; jamais d'exception."""
    discard_tree(tree)
    try:
        wsfs.remove_tree(build_out(tree))
    except OSError:
        pass


@dataclass
class BuildResult:
    """Résultat d'un build : état, sortie verbatim, code de sortie, roue produite."""

    state: BuildState
    output: str = ""
    exit_code: int | None = None
    wheel: Path | None = None
    interrupted: bool = False


def _tool_error(tool: str, why: str, output: str = "") -> BuildResult:
    text = f"{tool} {why}. {NOT_YOUR_CODE}"
    return BuildResult("error", f"{output}\n{text}".strip())


def run_build(
    spec: Delivery,
    tree: Path,
    settings: Settings,
    *,
    on_start: Callable[[Any], None] | None = None,
) -> BuildResult:
    """Lance l'argv du build dans `tree` ; code 0 et une seule roue : `success`, autre code :
    `failure` (sortie gardée) ; outil absent, délai dépassé, roue manquante : `error`."""
    out = build_out(tree)
    wsfs.remove_tree(out)
    wsfs.make_dirs(out)
    tool = spec.build.tool
    argv = expand(spec.build.argv, {"out": str(out)})
    try:
        handle = toolrun.spawn_tool(
            tool,
            argv,
            cwd=tree,
            venv=tree / ".venv-absent",
            timeout=settings.pipeline_job_timeout_s,
            settings=settings,
        )
    except toolrun.ToolUnavailable as exc:
        return _tool_error(tool, f"est indisponible ({exc.status.reason or exc.status.state})")
    except OSError as exc:
        return _tool_error(tool, f"n'a pas démarré ({type(exc).__name__})")
    if on_start is not None:
        on_start(handle)
    result = toolrun.collect(handle)
    output = bound_output(result.stdout + result.stderr)
    if handle.interrupted:
        return BuildResult("error", f"{output}\n{INTERRUPTED_TEXT}".strip(), interrupted=True)
    if result.timed_out or result.returncode is None:
        delay = f"{settings.pipeline_job_timeout_s:g}"
        return _tool_error(tool, f"n'a pas fini en {delay} s et a été arrêté", output)
    if result.returncode != 0:
        return BuildResult("failure", output, result.returncode)
    wheels = sorted(out.glob("*.whl"))
    if len(wheels) != 1:
        return BuildResult("error", f"{output}\n{NO_WHEEL_TEXT} {NOT_YOUR_CODE}".strip(), 0)
    return BuildResult("success", output, 0, wheels[0])


def build_release(
    git: Git,
    layout: Layout,
    settings: Settings,
    tag: str,
    *,
    on_start: Callable[[Any], None] | None = None,
    on_running: Callable[[Release], None] | None = None,
) -> tuple[Release, BuildResult]:
    """Construit la version `tag` de `origin` (intention `delivery_build`, op `build_release`).

    `github_sim.build_candidate` refuse d'abord (`GithubSimError`, rien n'est écrit) ; sinon la
    version passe en `running` (`on_running`), le build tourne, et `github_sim.record_build`
    écrit le résultat (la roue dans `artifacts/<tag>/` si elle réussit)."""
    candidate = github_sim.build_candidate(git, layout, tag)
    running = github_sim.start_build(layout, candidate)
    if on_running is not None:
        on_running(running)
    tree = build_tree(layout, tag)
    try:
        try:
            spec = load_delivery(settings)
            tree = prepare_build_tree(git, layout, tag, candidate.commit_sha)
            result = run_build(spec, tree, settings, on_start=on_start)
        except DeliveryError as error:
            result = BuildResult("error", f"{error.cause_text} {NOT_YOUR_CODE}")
        except (GitError, OSError) as error:
            why = type(error).__name__
            result = BuildResult(
                "error", f"L'arbre du build n'a pas pu être préparé ({why}). {NOT_YOUR_CODE}"
            )
        release = github_sim.record_build(
            layout,
            tag,
            result.state,
            output=result.output,
            exit_code=result.exit_code,
            wheel=result.wheel,
        )
    except BaseException:
        # Exception imprévue (outil, écriture de `github.json`) : la version ne reste pas
        # `running`, sans quoi plus rien ne la relancerait.
        try:
            github_sim.abandon_builds(layout, f"{INTERRUPTED_TEXT} {NOT_YOUR_CODE}")
        except Exception:  # noqa: BLE001 - l'exception d'origine prime
            pass
        raise
    finally:
        discard_build(tree)
    return release, result


# --- Sonde (10.3) ---------------------------------------------------------------------------

PROBE_TOOL = "python"
ENV_VARIABLE = "INVENTORY_ENV"
"""Variable que lit la sonde de l'application d'exercice : `staging` ou `prod`."""


@dataclass
class ProbeResult:
    """Résultat d'une sonde : état, sortie verbatim, durée."""

    state: ProbeState
    output: str = ""
    duration_ms: int = 0
    exit_code: int | None = None
    interrupted: bool = False


def probe_environment(settings: Settings, wheel: Path, env: EnvName) -> dict[str, str]:
    """Environnement de la sonde : celui d'AD-12 (hors ligne), `PYTHONPATH` sur la roue servie
    (importée depuis le zip) et `INVENTORY_ENV`."""
    environment = toolrun.offline_environment(settings)
    environment["PYTHONPATH"] = str(wheel)
    environment[ENV_VARIABLE] = env
    environment["NO_COLOR"] = "1"
    return environment


def run_probe(
    layout: Layout,
    settings: Settings,
    spec: Delivery,
    env: EnvName,
    wheel: Path,
    *,
    on_start: Callable[[Any], None] | None = None,
) -> ProbeResult:
    """Lance l'argv de sonde avec le Python de `cache/venv/` : code 0 `success`, autre code
    `failure` ; outil absent, délai dépassé ou interruption `error`. Rien ne reste lancé : le
    processus est attendu, et son arbre arrêté au délai (`procs`)."""
    started = time.monotonic()

    def elapsed() -> int:
        return int((time.monotonic() - started) * 1000)

    venv = toolrun.venv_dir(layout.root)
    try:
        if toolrun.venv_python(venv) is None:
            synced = toolrun.sync_environment(layout.repo, venv, settings, on_start=on_start)
            if not synced.ok:
                why = synced.error or synced.stderr.strip()[-300:] or "uv sync a échoué"
                return ProbeResult(
                    "error",
                    f"L'environnement d'exercice n'a pas pu être créé ({why}). {NOT_YOUR_CODE}",
                    elapsed(),
                )
        handle = toolrun.spawn_python(
            venv,
            spec.probe.argv,
            env=probe_environment(settings, wheel, env),
            cwd=wheel.parent,
            timeout=settings.delivery_probe_timeout_s,
        )
    except OSError as exc:
        why = f"n'a pas démarré ({type(exc).__name__})"
        return ProbeResult("error", f"{PROBE_TOOL} {why}. {NOT_YOUR_CODE}", elapsed())
    if on_start is not None:
        on_start(handle)
    result = toolrun.collect(handle)
    output = bound_output(result.stdout + result.stderr)
    if handle.interrupted:
        return ProbeResult(
            "error", f"{output}\nSonde interrompue.".strip(), elapsed(), interrupted=True
        )
    if result.timed_out or result.returncode is None:
        delay = f"{settings.delivery_probe_timeout_s:g}"
        text = f"La sonde n'a pas fini en {delay} s et a été arrêtée. {NOT_YOUR_CODE}"
        return ProbeResult("error", f"{output}\n{text}".strip(), elapsed())
    state: ProbeState = "success" if result.returncode == 0 else "failure"
    return ProbeResult(state, output, elapsed(), result.returncode)


def serve_release(
    layout: Layout,
    settings: Settings,
    tag: str,
    action: Literal["deploy", "promote"],
    *,
    on_start: Callable[[Any], None] | None = None,
    on_served: Callable[[EnvName], None] | None = None,
) -> tuple[EnvName, ProbeResult]:
    """Déploie `tag` en staging (`deploy`) ou le promeut vers la prod simulée (`promote`), puis
    lance la sonde (intentions `delivery_deploy` et `delivery_promote`, op `deploy_release`).

    `github_sim` refuse d'abord (`GithubSimError`, rien n'est écrit) ; sinon il écrit la version
    servie (`on_served`), la sonde tourne, et `github_sim` écrit son résultat."""
    env: EnvName = "staging" if action == "deploy" else "prod"
    if action == "deploy":
        github_sim.deploy(layout, tag)
    else:
        github_sim.promote(layout, tag)
    if on_served is not None:
        on_served(env)
    return env, _probe_served(layout, settings, env, tag, on_start)


def rollback_release(
    layout: Layout,
    settings: Settings,
    *,
    on_start: Callable[[Any], None] | None = None,
    on_served: Callable[[EnvName, str], None] | None = None,
) -> tuple[str, ProbeResult]:
    """Rollback de la prod simulée (intention `delivery_rollback`) : `github_sim` refuse d'abord
    (`GithubSimError`, rien n'est écrit) ; sinon la prod sert la version précédente (`on_served`
    reçoit l'environnement et cette version), puis la sonde réelle de cette version tourne.
    Rend la version rendue et le résultat de la sonde."""
    served = github_sim.rollback(layout, "prod")
    tag = served.serving or ""
    if on_served is not None:
        on_served("prod", tag)
    return tag, _probe_served(layout, settings, "prod", tag, on_start)


def _probe_served(
    layout: Layout,
    settings: Settings,
    env: EnvName,
    tag: str,
    on_start: Callable[[Any], None] | None,
) -> ProbeResult:
    """Sonde réelle de la version que `env` sert, puis son verdict écrit par `github_sim`."""
    try:
        release = github_sim.load(layout).deliveries.release(tag)
        artifact = release.artifact if release is not None else None
        try:
            spec = load_delivery(settings)
        except DeliveryError as error:
            result = ProbeResult("error", f"{error.cause_text} {NOT_YOUR_CODE}")
        else:
            if artifact is None:
                result = ProbeResult("error", f"Aucune roue à servir pour {tag}. {NOT_YOUR_CODE}")
            else:
                wheel = layout.root / artifact.path
                result = run_probe(layout, settings, spec, env, wheel, on_start=on_start)
        github_sim.record_probe(
            layout,
            env,
            tag,
            result.state,
            output=result.output,
            duration_ms=result.duration_ms,
        )
    except BaseException:
        # Exception imprévue : la version servie ne reste pas sans verdict de sonde.
        try:
            github_sim.record_probe(
                layout, env, tag, "error", output=f"Sonde interrompue. {NOT_YOUR_CODE}"
            )
        except Exception:  # noqa: BLE001 - l'exception d'origine prime
            pass
        raise
    return result


__all__ = [
    "ProbeResult",
    "BuildResult",
    "BuildSpec",
    "Delivery",
    "DeliveryError",
    "ProbeSpec",
    "build_out",
    "build_release",
    "build_tree",
    "discard_build",
    "load_delivery",
    "prepare_build_tree",
    "probe_environment",
    "rollback_release",
    "run_build",
    "run_probe",
    "serve_release",
]
