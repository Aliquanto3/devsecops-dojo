"""Build de la version taguée (AD-21) : une roue construite hors ligne depuis `origin`.

`content/delivery.yaml` donne l'argv du build et celui de la sonde (10.3). `ci` clone
`origin.git` en `--shared` dans `ci/build-<tag>/` au commit du tag, puis lance le build par
`toolrun` (uv résolu par le registre, AD-16 ; environnement hors ligne, AD-12), sortie dans
`ci/build-<tag>.dist/`, hors de l'arbre. `ci` n'écrit ni `github.json` ni `artifacts/` :
`github_sim` accepte le build (`build_candidate`), puis écrit la version et copie la roue
(`start_build`, `record_build`). L'arbre et la sortie sont jetables.
"""

from __future__ import annotations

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
from devsecops_dojo.contracts.github import BuildState, Release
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


__all__ = [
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
    "run_build",
]
