"""AD-16 : `tools.toml` est le registre unique, bien formé, et ses versions se comparent."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from devsecops_dojo.registry import (
    Tool,
    at_least,
    extract_version,
    load_registry,
    parse_version,
)

ROOT = Path(__file__).resolve().parent.parent


def test_le_registre_declare_chaque_champ_de_chaque_outil() -> None:
    registry = load_registry(ROOT / "tools.toml")
    assert {"git", "uv", "gitleaks"} <= {t.id for t in registry.tool}
    for tool in registry.tool:
        assert tool.usage and tool.milestone and tool.provisioned_version
        assert isinstance(tool.network, bool)
        assert tool.network is False or tool.network_switch


def test_versions_minimales() -> None:
    registry = load_registry(ROOT / "tools.toml")
    assert registry.get("git").min_version == "2.38"
    assert registry.get("uv").min_version == "0.11.0"
    assert registry.get("gitleaks").min_version == "8.20.0"


def test_outil_inconnu() -> None:
    with pytest.raises(KeyError):
        load_registry(ROOT / "tools.toml").get("inconnu")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("git version 2.55.0.windows.1", (2, 55, 0)),
        ("uv 0.12.23 (46b84fd0b 2026-10-03)", (0, 12, 23)),
        ("8.30.1", (8, 30, 1)),
        ("rien", None),
    ],
)
def test_parse_version(text: str, expected: tuple[int, ...] | None) -> None:
    assert parse_version(text) == expected


@pytest.mark.parametrize(
    ("found", "minimum", "expected"),
    [
        ((2, 38), "2.38", True),
        ((2, 38, 0), "2.38", True),
        ((2, 37, 9), "2.38", False),
        ((0, 11), "0.11.0", True),
        ((0, 10, 99), "0.11.0", False),
        ((3,), "2.38", True),
    ],
)
def test_at_least(found: tuple[int, ...], minimum: str, expected: bool) -> None:
    assert at_least(found, minimum) is expected


def test_extraction_par_l_expression_de_l_outil() -> None:
    tool = load_registry(ROOT / "tools.toml").get("git")
    assert extract_version(tool, "git version 2.55.0.windows.1\n") == (2, 55, 0)
    assert extract_version(tool, "autre chose 1.2.3") is None


def _tool(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": "x",
        "usage": "u",
        "milestone": "m",
        "resolution": "host",
        "provisioned_version": "1.0",
        "probe": ["--version"],
        "network": False,
    }
    return base | overrides


@pytest.mark.parametrize(
    "overrides",
    [
        {"probe": []},
        {"resolution": "provisioned"},
        {"network": True},
        {"version_regex": "("},
        {"resolution": "inconnue"},
        {"extra": 1},
        {"sha256": {"linux_x64": "0" * 63}},
        {"sha256": {"linux_x64": "A" * 64}},
        {"sha256": {"windows_arm64": "0" * 64}},
    ],
)
def test_entrees_invalides_refusees(overrides: dict[str, object]) -> None:
    with pytest.raises((ValidationError, ValueError)):
        Tool.model_validate(_tool(**overrides))


def test_identifiants_en_double_refuses(tmp_path: Path) -> None:
    entry = (
        '[[tool]]\nid="a"\nusage="u"\nmilestone="m"\nresolution="host"\n'
        'provisioned_version="1"\nprobe=["-v"]\nnetwork=false\n'
    )
    path = tmp_path / "tools.toml"
    path.write_text(entry + entry, encoding="utf-8")
    with pytest.raises(ValueError, match="double"):
        load_registry(path)


def test_trivy_sommes_par_plateforme_et_regles_embarquees() -> None:
    """Story 13.3 : cinq sommes SHA-256 (une par archive) et les règles embarquées, datées."""
    trivy = load_registry(ROOT / "tools.toml").get("trivy")
    assert (trivy.resolution, trivy.min_version, trivy.provisioned_version) == (
        "provisioned",
        "0.77.0",
        "0.77.0",
    )
    assert set(trivy.sha256) == {
        "windows_x64",
        "macos_x64",
        "macos_arm64",
        "linux_x64",
        "linux_arm64",
    }
    assert trivy.sha256["windows_x64"] == (
        "a9edb7f1fa8cc1617368dc9012a949448f37e0649f3995028bf15d0915115ceb"
    )
    assert trivy.bundled_rules == "trivy-checks 2.3.1 (commit 671ed08f, 2026-11-30)"
    assert trivy.paths == {"windows": ["trivy/trivy.exe"], "posix": ["trivy/trivy"]}
    assert extract_version(trivy, "Version: 0.77.0\n") == (0, 77, 0)
    assert "--disable-telemetry" in trivy.network_switch
    # Champs facultatifs : gitleaks n'a ni sommes ni règles embarquées.
    gitleaks = load_registry(ROOT / "tools.toml").get("gitleaks")
    assert gitleaks.sha256 == {} and gitleaks.bundled_rules == ""


def test_sommes_valides_acceptees() -> None:
    tool = Tool.model_validate(_tool(sha256={"linux_arm64": "a" * 64}, bundled_rules="r 1.0"))
    assert tool.sha256 == {"linux_arm64": "a" * 64} and tool.bundled_rules == "r 1.0"
