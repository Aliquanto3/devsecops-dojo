"""Story 13.3 (D7) : `scripts/update_trivy.py`, testé sans réseau.

Le téléchargement et la vérification Sigstore sont remplacés à la frontière (fonctions
injectées) ; les fichiers réécrits sont des copies de `tools.toml` et du spine.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
import tomllib
from pathlib import Path

import pytest

from devsecops_dojo.registry import load_registry

ROOT = Path(__file__).resolve().parents[1]
SPINE = next(
    iter(sorted(ROOT.glob("_bmad-output/planning-artifacts/architecture/*/ARCHITECTURE-SPINE.md")))
)
_spec = importlib.util.spec_from_file_location("update_trivy", ROOT / "scripts" / "update_trivy.py")
assert _spec and _spec.loader
script = importlib.util.module_from_spec(_spec)
sys.modules["update_trivy"] = script  # dataclasses retrouve le module par son nom
_spec.loader.exec_module(script)

COMMIT = "0123456789abcdef0123456789abcdef01234567"
GO_MOD = (
    "module github.com/aquasecurity/trivy\n\nrequire (\n"
    "\tgithub.com/aquasecurity/trivy-checks v2.4.1-0.20270115093000-0123456789ab\n)\n"
)
TAGS = [
    {"name": "v2.4.1", "commit": {"sha": COMMIT}},
    {"name": "v2.4.0", "commit": {"sha": "f" * 40}},
]


def _archive(key: str) -> bytes:
    return f"archive factice {key}".encode()


class FakeNet:
    """Réponses de GitHub pour Trivy 0.78.0 ; `missing` : URL qui répond 404."""

    def __init__(self, missing: str = "") -> None:
        self.missing = missing
        self.urls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.urls.append(url)
        if self.missing and url.endswith(self.missing):
            raise OSError("HTTP Error 404: Not Found")
        if url == script.LATEST_URL:
            return json.dumps({"tag_name": "v0.78.0"}).encode()
        if url == script.GO_MOD_URL.format(version="0.78.0"):
            return GO_MOD.encode()
        if url == script.CHECKS_TAGS_URL:
            return json.dumps(TAGS).encode()
        for key, suffix in script.ARCHIVES.items():
            name = f"trivy_0.78.0_{suffix}"
            if url == script.DOWNLOAD_URL.format(version="0.78.0", name=name):
                return _archive(key)
            if url.endswith(f"{name}.sigstore.json"):
                return b"{}"
        raise AssertionError(f"URL inattendue : {url}")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    shutil.copy(ROOT / "tools.toml", tmp_path / "tools.toml")
    spine = tmp_path / SPINE.relative_to(ROOT)
    spine.parent.mkdir(parents=True)
    shutil.copy(SPINE, spine)
    return tmp_path


def _snapshot(root: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in (root / "tools.toml", root / SPINE.relative_to(ROOT))}


def test_mise_a_jour_reecrit_les_lignes_et_garde_les_commentaires(root: Path) -> None:
    verified: list[tuple[str, str, str]] = []
    release = script.update(
        None,
        root,
        fetch=FakeNet(),
        verify=lambda archive, bundle, version: verified.append(
            (archive.name, bundle.name, version)
        ),
    )
    assert release.version == "0.78.0"
    assert release.bundled_rules == "trivy-checks 2.4.1 (commit 01234567, 2027-01-15)"
    # Chaque archive est vérifiée par sa propre signature, à la version relevée.
    assert sorted(verified) == sorted(
        (f"trivy_0.78.0_{s}", f"trivy_0.78.0_{s}.sigstore.json", "0.78.0")
        for s in script.ARCHIVES.values()
    )
    trivy = load_registry(root / "tools.toml").get("trivy")
    assert trivy.provisioned_version == trivy.min_version == "0.78.0"
    assert trivy.bundled_rules == release.bundled_rules
    assert trivy.sha256 == {k: hashlib.sha256(_archive(k)).hexdigest() for k in script.ARCHIVES}
    # Le reste du fichier, commentaires compris, est identique ligne à ligne.
    before = (ROOT / "tools.toml").read_text("utf-8").splitlines()
    after = (root / "tools.toml").read_text("utf-8").splitlines()
    assert len(before) == len(after)
    changed = [b for b, a in zip(before, after, strict=True) if b != a]
    assert len(changed) == 8  # deux versions, règles, cinq sommes
    assert [line for line in after if line.startswith("#")] == [
        line for line in before if line.startswith("#")
    ]
    gitleaks = tomllib.loads("\n".join(after))["tool"]
    assert {t["id"]: t["provisioned_version"] for t in gitleaks}["gitleaks"] == "8.30.1"
    spine = (root / SPINE.relative_to(ROOT)).read_text("utf-8")
    assert "| Trivy | 0.78.0 |" in spine and "| Trivy | 0.77.0 |" not in spine
    assert "    | trivy | = 0.78.0 | règles embarquées liées à la version |" in spine


def test_signature_refusee_aucun_fichier_modifie(root: Path) -> None:
    before = _snapshot(root)

    def verify(archive: Path, bundle: Path, version: str) -> None:
        if "macOS-ARM64" in archive.name:
            raise script.UpdateError(f"signature Sigstore refusée pour {archive.name}")

    with pytest.raises(script.UpdateError, match="macOS-ARM64"):
        script.update("0.78.0", root, fetch=FakeNet(), verify=verify)
    assert _snapshot(root) == before


def test_archive_manquante_aucun_fichier_modifie(root: Path) -> None:
    before = _snapshot(root)
    net = FakeNet(missing="trivy_0.78.0_Linux-ARM64.tar.gz")
    with pytest.raises(script.UpdateError, match="Linux-ARM64.tar.gz"):
        script.update("0.78.0", root, fetch=net, verify=lambda *_: None)
    assert _snapshot(root) == before
    assert not any("go.mod" in url for url in net.urls)  # arrêt au premier échec


def test_main_rend_1_et_ne_modifie_rien_sur_echec(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _snapshot(root)
    net = FakeNet(missing=".sigstore.json")
    assert script.main(["--version", "0.78.0"], root, net, lambda *_: None) == 1
    assert "Rien n'a été modifié" in capsys.readouterr().err
    assert _snapshot(root) == before


def test_main_rappelle_les_textes_a_revoir(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert script.main([], root, FakeNet(), lambda *_: None) == 0
    out = capsys.readouterr().out
    assert "Trivy 0.78.0, trivy-checks 2.4.1" in out
    assert "scénario Trivy" in out and "update_fingerprints.py" in out


def test_version_illisible_refusee(root: Path) -> None:
    with pytest.raises(script.UpdateError, match="illisible"):
        script.update("latest", root, fetch=FakeNet(), verify=lambda *_: None)


def test_regles_depuis_une_etiquette_simple() -> None:
    def fetch(url: str) -> bytes:
        if url == script.CHECKS_TAGS_URL:
            return json.dumps(TAGS).encode()
        assert url == script.CHECKS_COMMIT_URL.format(ref=COMMIT)
        return json.dumps({"commit": {"committer": {"date": "2027-02-03T10:00:00Z"}}}).encode()

    go_mod = "require github.com/aquasecurity/trivy-checks v2.4.1\n"
    assert script.bundled_rules(go_mod, fetch) == "trivy-checks 2.4.1 (commit 01234567, 2027-02-03)"


def test_regles_d_un_commit_sans_etiquette() -> None:
    go_mod = "\tgithub.com/aquasecurity/trivy-checks v1.12.2-0.20261130103318-671ed08f30d4\n"
    fetch = lambda url: json.dumps(TAGS).encode()  # noqa: E731
    assert script.bundled_rules(go_mod, fetch) == "trivy-checks (commit 671ed08f, 2026-11-30)"
    with pytest.raises(script.UpdateError, match="go.mod"):
        script.bundled_rules("module x\n", fetch)


def test_commande_sigstore_identite_de_la_release() -> None:
    command = script.sigstore_command(Path("a.zip"), Path("a.zip.sigstore.json"), "0.77.0")
    assert command[:6] == ["uv", "tool", "run", "--from", "sigstore==4.6.0", "sigstore"]
    assert command[6:] == [
        "verify",
        "identity",
        "--bundle",
        "a.zip.sigstore.json",
        "--cert-oidc-issuer",
        "https://token.actions.githubusercontent.com",
        "--cert-identity",
        "https://github.com/aquasecurity/trivy/.github/workflows/reusable-release.yaml"
        "@refs/tags/v0.77.0",
        "a.zip",
    ]


def test_sigstore_sans_uv_erreur_de_releve(monkeypatch: pytest.MonkeyPatch) -> None:
    # uv absent (ou délai dépassé) : `UpdateError`, donc « Rien n'a été modifié », pas une trace.
    def missing(*args: object, **kwargs: object) -> None:
        raise FileNotFoundError("uv")

    monkeypatch.setattr(script.subprocess, "run", missing)
    with pytest.raises(script.UpdateError, match="Sigstore impossible"):
        script.verify_sigstore(Path("a.zip"), Path("a.zip.sigstore.json"), "0.77.0")


def test_valeurs_actuelles_reproduites() -> None:
    """Réécrire avec les valeurs du dépôt ne change rien (remplacements idempotents)."""
    trivy = load_registry(ROOT / "tools.toml").get("trivy")
    release = script.Release(trivy.provisioned_version, dict(trivy.sha256), trivy.bundled_rules)
    text = (ROOT / "tools.toml").read_text("utf-8")
    assert script.rewrite_tools(text, release) == text
    spine = SPINE.read_text("utf-8")
    assert script.rewrite_spine(spine, release) == spine
