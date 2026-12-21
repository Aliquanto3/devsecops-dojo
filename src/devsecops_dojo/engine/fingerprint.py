"""Empreinte canonique d'un espace (AD-6) et empreintes de référence (AD-18).

Empreinte : sha256 d'une sérialisation triée de l'état de l'espace :

- refs et cibles de `repo/` et `origin.git/`, HEAD compris (symbolique ou détaché) ;
- objets accessibles depuis les refs et le reflog ;
- entrées de l'index (mode, oid, étage, chemin) ;
- chemin et contenu (sha256) de chaque fichier suivi ou non ignoré de l'arbre de travail
  (un lien symbolique vaut sa cible écrite : il n'est jamais suivi) ;
- liste ordonnée du stash ;
- chemin et contenu de chaque fichier de `hooks/`, sans le chemin de l'interpréteur
  (`hooks.canonical_script`) ;
- `github.json` sérialisé de façon canonique, sans `checks[].output`, durées ni horodatages
  (`github_sim.canonical_digest`, son seul propriétaire).

Les dates de fichier, les fichiers ignorés, `ci/` et `cache/` en sont exclus. « Identique
octet pour octet » veut dire : même empreinte.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

from devsecops_dojo import github_sim, gitio, wsfs
from devsecops_dojo.config import Settings, get_settings
from devsecops_dojo.gitio import Git
from devsecops_dojo.hooks import canonical_script
from devsecops_dojo.wsfs import Layout

FINGERPRINTS_SCHEMA_VERSION = 1
FINGERPRINTS_FILE = "fingerprints.json"


def _digest(data: bytes | None) -> str:
    return "absent" if data is None else hashlib.sha256(data).hexdigest()


def canonical_records(layout: Layout, git: Git) -> list[str]:
    """Lignes triées de la sérialisation canonique (utile pour comparer deux espaces)."""
    records: list[str] = []
    for label, path in (("repo", layout.repo), ("origin", layout.origin)):
        records.append(f"{label} {gitio.head_record(git, path)}")
        records += [f"{label} ref {name} {target}" for name, target in gitio.refs(git, path)]
        records += [f"{label} object {oid}" for oid in gitio.reachable_objects(git, path)]
    records += [f"repo index {entry}" for entry in gitio.index_entries(git, layout.repo)]
    for rel in gitio.worktree_paths(git, layout.repo):
        records.append(f"repo worktree {rel} {_digest(wsfs.read_entry(layout.repo, rel))}")
    for position, sha in enumerate(gitio.stash_list(git, layout.repo)):
        records.append(f"repo stash {position} {sha}")
    for rel in wsfs.iter_files(layout.hooks):
        # Sans le chemin de Python du poste : la référence d'AD-18 vaut sur les trois systèmes.
        data = wsfs.read_entry(layout.hooks, rel)
        records.append(f"hooks {rel} {_digest(None if data is None else canonical_script(data))}")
    records.append(f"github {github_sim.canonical_digest(layout) or 'absent'}")
    return sorted(records)


def fingerprint(layout: Layout, git: Git) -> str:
    """Empreinte canonique de l'espace : sha256 hexadécimal."""
    payload = "\n".join(canonical_records(layout, git)) + "\n"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def reference_key(track: str, scenario_key: str) -> str:
    """Clé d'une empreinte de référence : `<parcours>/<scenario_id>.<mode>`."""
    return f"{track}/{scenario_key}"


def references_path(settings: Settings | None = None) -> Path:
    return (settings or get_settings()).content_path() / FINGERPRINTS_FILE


def load_references(settings: Settings | None = None) -> dict[str, str]:
    """Empreintes de référence de `content/fingerprints.json` (fichier absent : {})."""
    path = references_path(settings)
    if not path.is_file():
        return {}
    data = json.loads(path.read_bytes().decode("utf-8"))
    return dict(data.get("fingerprints", {}))


def share_uv_cache(source: Path, data_dir: Path) -> None:
    """Lie les dossiers du `uv-cache` de `source` (interpréteurs gérés et paquets préchargés,
    AD-12) dans `<data_dir>/uv-cache`, pour un scénario dont le setup construit et sonde de
    vraies versions (AD-21). La racine reste un vrai dossier (uv y écrit ses fichiers
    temporaires) et le cache des interpréteurs est propre à chaque espace. Sans `source`, rien."""
    if not source.is_dir():
        return
    cache = data_dir / "uv-cache"
    cache.mkdir(parents=True, exist_ok=True)
    for entry in source.iterdir():
        if not entry.is_dir() or entry.name == "interpreter-v4":
            continue
        link = cache / entry.name
        if link.exists() or link.is_symlink():
            continue
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(entry), str(link))
        else:
            link.symlink_to(entry, target_is_directory=True)


def compute_references(
    settings: Settings | None = None, git_path: Path | None = None
) -> dict[str, str]:
    """Prépare chaque scénario, pour chaque parcours, dans un dossier jetable ; rend les
    empreintes obtenues."""
    from devsecops_dojo.engine.workspace import prepare_workspace, resolve_git
    from devsecops_dojo.scenarios import load_scenario, scenario_files

    settings = settings or get_settings()
    git_path = git_path or resolve_git(settings)
    found: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="wds-fingerprints-", ignore_cleanup_errors=True) as tmp:
        scratch = settings.model_copy(update={"data_dir": Path(tmp)})
        share_uv_cache(settings.resolved_data_dir() / "uv-cache", Path(tmp))
        for path in scenario_files(settings):
            loaded = load_scenario(path, settings)
            for track in loaded.scenario.tracks:
                prepared = prepare_workspace(loaded, track, settings=scratch, git_path=git_path)
                found[reference_key(track, loaded.scenario.key)] = prepared.fingerprint
    return dict(sorted(found.items()))


def write_references(values: dict[str, str], settings: Settings | None = None) -> Path:
    """Écrit `content/fingerprints.json` (JSON trié, LF)."""
    path = references_path(settings)
    wsfs.write_json(
        path,
        {
            "schema_version": FINGERPRINTS_SCHEMA_VERSION,
            "fingerprints": dict(sorted(values.items())),
        },
    )
    return path
