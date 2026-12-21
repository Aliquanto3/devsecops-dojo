"""Pose Trivy (archive officielle, somme lue dans `tools.toml`) dans `tools/trivy/`.

Équivalent, pour la CI des tests (story 13.3), de ce que font les installeurs : la somme
SHA-256 de l'archive vient de `[tool.sha256]` de `tools.toml`, jamais du `checksums.txt` de
la release (AD-15). Seule étape réseau ; les tests tournent ensuite hors ligne.

Usage : python provisionner_trivy.py <dossier de données>
"""

from __future__ import annotations

import hashlib
import io
import platform
import sys
import tarfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARCHIVES = {
    "windows_x64": "windows-64bit.zip",
    "macos_x64": "macOS-64bit.tar.gz",
    "macos_arm64": "macOS-ARM64.tar.gz",
    "linux_x64": "Linux-64bit.tar.gz",
    "linux_arm64": "Linux-ARM64.tar.gz",
}


def platform_key() -> str:
    """Clé de `[tool.sha256]` du poste ; Windows ARM64 prend l'archive x64 (émulation)."""
    if sys.platform == "win32":
        return "windows_x64"
    system = "macos" if sys.platform == "darwin" else "linux"
    arch = "arm64" if platform.machine().lower() in {"arm64", "aarch64"} else "x64"
    return f"{system}_{arch}"


def main(data: Path) -> int:
    registry = tomllib.loads((ROOT / "tools.toml").read_text(encoding="utf-8"))
    tool = next(t for t in registry["tool"] if t["id"] == "trivy")
    version = tool["provisioned_version"]
    key = platform_key()
    name = f"trivy_{version}_{ARCHIVES[key]}"
    url = f"https://github.com/aquasecurity/trivy/releases/download/v{version}/{name}"
    archive = urllib.request.urlopen(url, timeout=300).read()  # noqa: S310
    if hashlib.sha256(archive).hexdigest() != tool["sha256"][key]:
        print(f"Somme fausse pour {name} (attendue : celle de tools.toml)", file=sys.stderr)
        return 1
    target = data / "tools" / "trivy"
    target.mkdir(parents=True, exist_ok=True)
    exe = "trivy.exe" if key.startswith("windows") else "trivy"
    if name.endswith(".zip"):
        content = zipfile.ZipFile(io.BytesIO(archive)).read(exe)
    else:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            member = tar.extractfile(exe)
            assert member is not None
            content = member.read()
    (target / exe).write_bytes(content)
    (target / exe).chmod(0o755)
    print(f"Trivy {version} posé dans {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
