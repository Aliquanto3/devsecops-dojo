"""Constats d'un outil tirés d'une exécution machine, jamais du texte humain (AD-10).

`ruff check --output-format json` donne les fichier:ligne exacts, comme les rapports JSON de
gitleaks et de `trivy config`. pytest n'a pas de sortie machine avec les lignes : `--junitxml`
donne les fichiers des tests en échec (le nom de classe est le chemin du module). Le terminal
ne lie dans la sortie humaine que ce que ces constats désignent.
"""

from __future__ import annotations

import json
import uuid
import xml.etree.ElementTree as ET  # noqa: S405 - fichier écrit par pytest dans cache/, pas du réseau
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from devsecops_dojo import procs, toolrun
from devsecops_dojo.config import Settings

RUFF_HUMAN_ONLY = frozenset({"--fix", "--statistics", "--show-fixes", "--diff"})
"""Options de la sortie humaine ou d'écriture, retirées de l'exécution machine de ruff."""


@dataclass(frozen=True)
class Findings:
    """Fichiers (chemins posix relatifs au dépôt) désignés par l'outil."""

    lines: dict[str, frozenset[int]] = field(default_factory=dict)
    """Fichier -> lignes exactes (ruff) ; une ligne vide : tout numéro de ligne du fichier."""
    error: str = ""
    """Raison pour laquelle l'exécution machine n'a rien donné ; vide si elle a abouti."""

    def covers(self, path: str, line: int) -> bool:
        if path not in self.lines:
            return False
        exact = self.lines[path]
        return not exact or line in exact


def relative_posix(name: str, repo: Path) -> str | None:
    """Chemin posix relatif à `repo` d'un nom de fichier d'outil ; `None` s'il en sort."""
    path = Path(name)
    try:
        if path.is_absolute() or name.startswith("/"):
            path = path.resolve().relative_to(repo.resolve())
    except OSError, ValueError:
        return None
    posix = path.as_posix()
    return None if posix.startswith("../") or posix in ("", ".") else posix.removeprefix("./")


def parse_ruff(stdout: str, repo: Path) -> Findings:
    """Constats du JSON de `ruff check --output-format json`."""
    try:
        data = json.loads(stdout or "[]")
    except ValueError:
        return Findings(error="la sortie machine de ruff est illisible")
    if not isinstance(data, list):
        return Findings(error="la sortie machine de ruff est inattendue")
    lines: dict[str, set[int]] = {}
    for item in data:
        try:
            path = relative_posix(item["filename"], repo)
            row = int(item["location"]["row"])
        except KeyError, TypeError, ValueError:
            continue
        if path is not None:
            lines.setdefault(path, set()).add(row)
    return Findings({path: frozenset(rows) for path, rows in lines.items()})


def parse_gitleaks(report: str, repo: Path) -> Findings:
    """Secrets du rapport JSON de gitleaks : fichier et ligne de chaque constat."""
    try:
        data = json.loads(report or "[]")
    except ValueError:
        return Findings(error="le rapport machine de gitleaks est illisible")
    if not isinstance(data, list):
        return Findings(error="le rapport machine de gitleaks est inattendu")
    lines: dict[str, set[int]] = {}
    for item in data:
        try:
            path = relative_posix(item["File"], repo)
            row = int(item["StartLine"])
        except KeyError, TypeError, ValueError:
            continue
        if path is not None:
            lines.setdefault(path, set()).add(row)
    return Findings({path: frozenset(rows) for path, rows in lines.items()})


def parse_trivy(report: str, repo: Path) -> Findings:
    """Constats du rapport JSON de `trivy config` : `Results[].Target` et, pour chaque erreur de
    configuration, `CauseMetadata.StartLine` (absente ou 0 : tout le fichier, ensemble vide)."""
    try:
        data = json.loads(report or "{}")
    except ValueError:
        return Findings(error="le rapport machine de trivy est illisible")
    if not isinstance(data, dict):
        return Findings(error="le rapport machine de trivy est inattendu")
    lines: dict[str, set[int]] = {}
    whole: set[str] = set()
    results = data.get("Results") or []
    if not isinstance(results, list):
        return Findings(error="le rapport machine de trivy est inattendu")
    for result in results:
        try:
            path = relative_posix(result["Target"], repo)
            items = result.get("Misconfigurations") or []
        except AttributeError, KeyError, TypeError:
            continue
        if path is None or not isinstance(items, list):
            continue
        for item in items:
            try:
                start = int((item.get("CauseMetadata") or {}).get("StartLine") or 0)
            except AttributeError, OverflowError, TypeError, ValueError:
                continue
            if start > 0:
                lines.setdefault(path, set()).add(start)
            else:
                whole.add(path)
    found = {path: frozenset(rows) for path, rows in lines.items()}
    found.update({path: frozenset() for path in whole})
    return Findings(found)


def parse_junit(xml_text: str, repo: Path) -> Findings:
    """Fichiers des tests en échec ou en erreur d'un rapport JUnit de pytest."""
    try:
        root = ET.fromstring(xml_text)  # noqa: S314 - rapport écrit par notre propre pytest
    except ET.ParseError:
        return Findings(error="le rapport machine de pytest est illisible")
    files: dict[str, frozenset[int]] = {}
    for case in root.iter("testcase"):
        if case.find("failure") is None and case.find("error") is None:
            continue
        parts = (case.get("classname") or "").split(".")
        # `tests.test_a` ou `tests.test_a.TestClasse` : le plus long préfixe qui est un module.
        for end in range(len(parts), 0, -1):
            candidate = "/".join(parts[:end]) + ".py"
            if (repo / candidate).is_file():
                files[candidate] = frozenset()
                break
    return Findings(files)


def machine_ruff_args(args: Sequence[str]) -> list[str]:
    """Arguments de l'exécution machine : mêmes cibles, sans écriture, sortie JSON."""
    kept = [a for a in args if a not in RUFF_HUMAN_ONLY]
    return [*kept, "--output-format", "json", "--no-fix"]


def collect(
    tool_id: str,
    args: Sequence[str],
    *,
    repo: Path,
    venv: Path,
    cache: Path,
    settings: Settings,
    timeout: float,
    on_start: Callable[[procs.Handle], None] | None = None,
) -> Findings:
    """Relance `tool_id` en mode machine sur le même arbre et en tire les constats.

    `on_start` reçoit le `Handle` dès le lancement : Ctrl+C arrête aussi cette exécution.
    """

    def run_machine(argv: list[str]) -> procs.ProcResult:
        try:
            handle = toolrun.spawn_tool(
                tool_id, argv, cwd=repo, venv=venv, timeout=timeout, settings=settings
            )
        except toolrun.ToolUnavailable as exc:
            return procs.ProcResult(None, error=exc.status.reason or f"{tool_id} indisponible")
        except OSError as exc:
            return procs.ProcResult(None, error=f"{tool_id} n'a pas démarré ({type(exc).__name__})")
        if on_start is not None:
            on_start(handle)
        result = toolrun.collect(handle)
        if handle.interrupted:
            return procs.ProcResult(None, error="interrompu")
        return result

    if tool_id == "ruff":
        ran = run_machine(machine_ruff_args(args))
        if ran.error or ran.timed_out or ran.returncode not in (0, 1):
            return Findings(error=ran.error or "ruff n'a pas donné de sortie machine")
        return parse_ruff(ran.stdout, repo)
    if tool_id == "gitleaks":
        # Comme le pipeline (7.4) : `--exit-code 3` distingue « secret trouvé » (3) d'un échec
        # de l'outil (1). Rapport JSON dans cache/, expurgé (`--redact`) puis effacé.
        report = cache / f"gitleaks-{uuid.uuid4().hex[:8]}.json"
        cache.mkdir(parents=True, exist_ok=True)
        extra = ["--exit-code", "3", "--redact", "--report-format", "json"]
        ran = run_machine([*args, *extra, "--report-path", str(report)])
        try:
            if ran.error or ran.timed_out or ran.returncode not in (0, 3):
                return Findings(error=ran.error or "gitleaks n'a pas donné de rapport machine")
            if ran.returncode == 0:
                return Findings()
            try:
                return parse_gitleaks(report.read_text("utf-8"), repo)
            except OSError:
                return Findings(error="gitleaks n'a pas écrit son rapport machine")
        finally:
            report.unlink(missing_ok=True)
    if tool_id == "trivy":
        # Mêmes arguments (toolrun impose l'argv d'AD-22, `--exit-code 1` compris) et rapport
        # JSON dans cache/, effacé ensuite : 0 sans constat, 1 avec constats.
        report = cache / f"trivy-{uuid.uuid4().hex[:8]}.json"
        cache.mkdir(parents=True, exist_ok=True)
        ran = run_machine([*args, "--format", "json", "--output", str(report)])
        try:
            if ran.error or ran.timed_out or ran.returncode not in (0, 1):
                return Findings(error=ran.error or "trivy n'a pas donné de rapport machine")
            try:
                return parse_trivy(report.read_text("utf-8"), repo)
            except OSError:
                return Findings(error="trivy n'a pas écrit son rapport machine")
        finally:
            report.unlink(missing_ok=True)
    if tool_id == "pytest":
        report = cache / f"junit-{uuid.uuid4().hex[:8]}.xml"
        cache.mkdir(parents=True, exist_ok=True)
        extra = ["--junitxml", str(report), "--tb=no", "-q"]
        ran = run_machine([*args, *extra])
        try:
            if ran.error or ran.timed_out:
                return Findings(error=ran.error or "pytest n'a pas donné de rapport machine")
            try:
                return parse_junit(report.read_text("utf-8"), repo)
            except OSError:
                return Findings(error="pytest n'a pas écrit son rapport machine")
        finally:
            report.unlink(missing_ok=True)
    return Findings(error=f"pas de sortie machine connue pour {tool_id}")
