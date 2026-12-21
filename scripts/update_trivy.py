"""Met à jour la version de Trivy, ses sommes et ses règles embarquées (AD-15, AD-16).

À lancer par le mainteneur, jamais par l'application : c'est le seul endroit qui télécharge
les archives de Trivy pour en relever les sommes. Aucune base de vulnérabilités n'est
téléchargée (option B du cadrage, règles embarquées dans le binaire).

    uv run python scripts/update_trivy.py [--version X.Y.Z]

Sans `--version` : la dernière release publiée (non préliminaire). Pour chacune des cinq
archives : téléchargement, vérification de sa signature Sigstore (identité du workflow de
release de Trivy, à l'étiquette de la version) par `uv tool run --from sigstore==4.6.0`
(aucune dépendance ajoutée au projet), puis calcul de sa somme SHA-256. La version de
trivy-checks est relevée dans le `go.mod` de l'étiquette (commit et date).

Rien n'est écrit si une seule vérification échoue. Sinon, les lignes visées sont remplacées
sur place (les commentaires restent) : `provisioned_version`, `min_version`, `bundled_rules`
et `[tool.sha256]` de l'entrée `trivy` de `tools.toml`, la ligne Trivy de la table Stack et
celle du tableau d'AD-16 du spine.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPINE_GLOB = "_bmad-output/planning-artifacts/architecture/*/ARCHITECTURE-SPINE.md"
TIMEOUT_S = 300
ARCHIVES = {
    "windows_x64": "windows-64bit.zip",
    "macos_x64": "macOS-64bit.tar.gz",
    "macos_arm64": "macOS-ARM64.tar.gz",
    "linux_x64": "Linux-64bit.tar.gz",
    "linux_arm64": "Linux-ARM64.tar.gz",
}
LATEST_URL = "https://api.github.com/repos/aquasecurity/trivy/releases/latest"
DOWNLOAD_URL = "https://github.com/aquasecurity/trivy/releases/download/v{version}/{name}"
GO_MOD_URL = "https://raw.githubusercontent.com/aquasecurity/trivy/v{version}/go.mod"
CHECKS_TAGS_URL = "https://api.github.com/repos/aquasecurity/trivy-checks/tags?per_page=100"
CHECKS_COMMIT_URL = "https://api.github.com/repos/aquasecurity/trivy-checks/commits/{ref}"
ISSUER = "https://token.actions.githubusercontent.com"
IDENTITY = (
    "https://github.com/aquasecurity/trivy/.github/workflows/reusable-release.yaml"
    "@refs/tags/v{version}"
)
SIGSTORE = "sigstore==4.6.0"
VERSION = re.compile(r"^\d+\.\d+\.\d+$")
CHECKS_MODULE = re.compile(r"github\.com/aquasecurity/trivy-checks\s+(v\S+)")
# Pseudo-version Go : vX.Y.Z-0.AAAAMMJJhhmmss-<12 hexadécimaux> (ou -pre.0.…).
PSEUDO = re.compile(r"[.-](?P<stamp>\d{14})-(?P<commit>[0-9a-f]{12})$")

Fetch = Callable[[str], bytes]
Verify = Callable[[Path, Path, str], None]


class UpdateError(Exception):
    """Vérification ou relevé impossible : aucun fichier n'est modifié."""


@dataclass(frozen=True)
class Release:
    version: str
    sha256: dict[str, str]
    bundled_rules: str


def fetch_url(url: str) -> bytes:
    """Téléchargement réel (frontière réseau, remplacée dans les tests)."""
    request = urllib.request.Request(url, headers={"User-Agent": "update-trivy"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:  # noqa: S310
        return response.read()


def sigstore_command(archive: Path, bundle: Path, version: str) -> list[str]:
    """Commande de vérification Sigstore d'une archive (identité de la release de Trivy)."""
    return [
        "uv",
        "tool",
        "run",
        "--from",
        SIGSTORE,
        "sigstore",
        "verify",
        "identity",
        "--bundle",
        str(bundle),
        "--cert-oidc-issuer",
        ISSUER,
        "--cert-identity",
        IDENTITY.format(version=version),
        str(archive),
    ]


def verify_sigstore(archive: Path, bundle: Path, version: str) -> None:
    """Vérifie la signature Sigstore d'une archive (frontière : sous-processus `uv tool run`)."""
    try:
        result = subprocess.run(  # noqa: S603 - commande fixe, arguments sans shell
            sigstore_command(archive, bundle, version),
            capture_output=True,
            text=True,
            check=False,
            timeout=TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:  # uv absent, délai dépassé
        raise UpdateError(f"vérification Sigstore impossible pour {archive.name} : {exc}") from exc
    if result.returncode != 0:
        raise UpdateError(f"signature Sigstore refusée pour {archive.name} : {result.stderr}")


def _fetch(fetch: Fetch, url: str) -> bytes:
    try:
        return fetch(url)
    except UpdateError:
        raise
    except Exception as exc:  # noqa: BLE001 - toute erreur réseau devient une erreur de relevé
        raise UpdateError(f"téléchargement impossible : {url} ({exc})") from exc


def latest_version(fetch: Fetch) -> str:
    """Dernière release publiée de Trivy (l'API exclut les préversions et les brouillons)."""
    tag = json.loads(_fetch(fetch, LATEST_URL))["tag_name"]
    return str(tag).removeprefix("v")


def bundled_rules(go_mod: str, fetch: Fetch) -> str:
    """« trivy-checks 2.3.1 (commit 671ed08f, 2026-11-30) », d'après le go.mod de Trivy."""
    match = CHECKS_MODULE.search(go_mod)
    if match is None:
        raise UpdateError("trivy-checks introuvable dans le go.mod de Trivy")
    module = match.group(1)
    tags = json.loads(_fetch(fetch, CHECKS_TAGS_URL))
    pseudo = PSEUDO.search(module)
    if pseudo:
        commit = pseudo["commit"]
        stamp = pseudo["stamp"]
        day = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}"
        tag = next((t["name"] for t in tags if t["commit"]["sha"].startswith(commit)), None)
    else:
        tag = module
        found = next((t for t in tags if t["name"] == module), None)
        if found is None:
            raise UpdateError(f"étiquette {module} de trivy-checks introuvable")
        commit = found["commit"]["sha"]
        detail = json.loads(_fetch(fetch, CHECKS_COMMIT_URL.format(ref=commit)))
        day = str(detail["commit"]["committer"]["date"])[:10]
    version = f"{tag.removeprefix('v')} " if tag else ""
    return f"trivy-checks {version}(commit {commit[:8]}, {day})"


def collect(version: str, fetch: Fetch, verify: Verify) -> Release:
    """Télécharge, vérifie et mesure les cinq archives ; lève `UpdateError` au premier échec."""
    if not VERSION.match(version):
        raise UpdateError(f"version illisible : {version}")
    sums: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="update-trivy-") as tmp:
        for key, suffix in ARCHIVES.items():
            name = f"trivy_{version}_{suffix}"
            url = DOWNLOAD_URL.format(version=version, name=name)
            archive = Path(tmp) / name
            bundle = Path(tmp) / f"{name}.sigstore.json"
            archive.write_bytes(_fetch(fetch, url))
            bundle.write_bytes(_fetch(fetch, f"{url}.sigstore.json"))
            verify(archive, bundle, version)
            sums[key] = hashlib.sha256(archive.read_bytes()).hexdigest()
            print(f"{name} : signature vérifiée, sha256 {sums[key]}")
    go_mod = _fetch(fetch, GO_MOD_URL.format(version=version)).decode("utf-8")
    return Release(version, sums, bundled_rules(go_mod, fetch))


def _replace_once(text: str, pattern: str, replacement: str, where: str) -> str:
    new, count = re.subn(pattern, replacement, text, count=2, flags=re.MULTILINE)
    if count != 1:
        raise UpdateError(f"{where} : {count} ligne(s) au lieu d'une pour « {pattern} »")
    return new


def rewrite_tools(text: str, release: Release) -> str:
    """Entrée `trivy` de `tools.toml` mise à jour, le reste du fichier intact."""
    start = text.find('id = "trivy"')
    if start < 0:
        raise UpdateError("tools.toml : entrée trivy introuvable")
    start = text.rfind("[[tool]]", 0, start)
    end = text.find("[[tool]]", start + len("[[tool]]"))
    end = len(text) if end < 0 else end
    block = text[start:end]
    where = "tools.toml (trivy)"
    for key in ("provisioned_version", "min_version"):
        block = _replace_once(block, rf'^{key} = ".*"$', f'{key} = "{release.version}"', where)
    block = _replace_once(
        block, r'^bundled_rules = ".*"$', f'bundled_rules = "{release.bundled_rules}"', where
    )
    for key, digest in release.sha256.items():
        block = _replace_once(block, rf'^{key} = "[0-9a-f]{{64}}"$', f'{key} = "{digest}"', where)
    return text[:start] + block + text[end:]


def rewrite_spine(text: str, release: Release) -> str:
    """Ligne Trivy de la table Stack et ligne trivy du tableau d'AD-16."""
    text = _replace_once(text, r"^\| Trivy \| .* \|$", f"| Trivy | {release.version} |", "Stack")
    return _replace_once(
        text,
        r"^(\s*)\| trivy \| = [^|]* \|(.*)$",
        rf"\g<1>| trivy | = {release.version} |\g<2>",
        "AD-16",
    )


def spine_path(root: Path) -> Path:
    candidates = sorted(root.glob(SPINE_GLOB))
    if not candidates:
        raise UpdateError(f"spine introuvable ({SPINE_GLOB})")
    return candidates[-1]


def update(
    version: str | None,
    root: Path = ROOT,
    fetch: Fetch = fetch_url,
    verify: Verify = verify_sigstore,
) -> Release:
    """Relève puis écrit ; aucun fichier n'est touché si une vérification échoue."""
    release = collect(version or latest_version(fetch), fetch, verify)
    tools = root / "tools.toml"
    spine = spine_path(root)
    # Tous les textes sont calculés avant la première écriture.
    new_tools = rewrite_tools(tools.read_text(encoding="utf-8"), release)
    new_spine = rewrite_spine(spine.read_text(encoding="utf-8"), release)
    tools.write_bytes(new_tools.encode("utf-8"))
    spine.write_bytes(new_spine.encode("utf-8"))
    return release


def main(
    argv: list[str] | None = None,
    root: Path = ROOT,
    fetch: Fetch = fetch_url,
    verify: Verify = verify_sigstore,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", help="version X.Y.Z (défaut : la dernière release)")
    args = parser.parse_args(argv)
    try:
        release = update(args.version, root, fetch, verify)
    except UpdateError as exc:
        print(f"Rien n'a été modifié : {exc}", file=sys.stderr)
        return 1
    print(f"Trivy {release.version}, {release.bundled_rules} : tools.toml et spine à jour.")
    print("À revoir à la main avant de committer :")
    print("  - le scénario Trivy, content/scenarios/conteneur-en-root.A.yaml (version, date) ;")
    print("  - les empreintes : uv run python scripts/update_fingerprints.py ;")
    print("  - le constat attendu du test « Constat exact » (règles changées) et NOTICE.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
