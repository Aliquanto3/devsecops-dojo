"""Épinglage des gabarits d'exercice (Story 13.1, FR-23, NFR-3) : actions par SHA de commit,
image par digest, uv en version exacte, les mêmes SHA que la CI du dépôt.

Chaque contrôle est une fonction pure qui renvoie des messages en français (fichier, ligne, forme
attendue) ; les cas négatifs sont prouvés sur des copies altérées.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EXERCISE = ROOT / "content" / "exercise"
PARCOURS = ("llm", "no_ai")
REPO_CI = ROOT / ".github" / "workflows" / "ci.yml"

USES = re.compile(r"^\s*-?\s*uses:\s*(?P<action>[^@\s]+)@(?P<ref>\S+)(?P<reste>.*)$")
SHA_COMMENT = re.compile(r"^\s+# v\d+\.\d+\.\d+\s*$")
IMAGE = re.compile(r"^\s*image:\s*(?P<image>\S*)(?P<reste>.*)$")
IMAGE_COMMENT = re.compile(r"^\s*# Python 3\.14\.\d+, relevé du \d{4}-\d{2}-\d{2}\b")
IMAGE_OK = re.compile(r"^python:3\.14@sha256:[0-9a-f]{64}$")
# `pip`, `pip3`, `python -m pip`, nom entre guillemets : toutes les formes d'installation d'uv.
PIP_UV = re.compile(r"pip3?\s+install\s+[\"']?uv\b(?P<spec>[^\s\"']*)")
UV_VERSION = re.compile(r"^\s*version:\s*[\"']?(?P<v>[^\"'\s]+)[\"']?\s*$")
EXACT = re.compile(r"^\d+\.\d+\.\d+$")


def _lignes(texte: str) -> list[str]:
    return texte.splitlines()


def controler_actions(nom: str, texte: str) -> list[str]:
    """Chaque `uses:` : `<action>@<sha40> # vX.Y.Z` ; chaque setup-uv : `version:` exacte."""
    erreurs: list[str] = []
    lignes = _lignes(texte)
    for i, ligne in enumerate(lignes, start=1):
        m = USES.match(ligne)
        if not m:
            continue
        if not re.fullmatch(r"[0-9a-f]{40}", m["ref"]) or not SHA_COMMENT.match(m["reste"]):
            erreurs.append(
                f"{nom}, ligne {i} : « {ligne.strip()} » n'est pas épinglée. Forme attendue : "
                f"`uses: {m['action']}@<sha de 40 caractères hexadécimaux> # vX.Y.Z`."
            )
        if m["action"] == "astral-sh/setup-uv":
            suivantes = lignes[i : i + 3]
            versions = [UV_VERSION.match(s) for s in suivantes]
            versions = [v for v in versions if v]
            if not versions or not EXACT.match(versions[0]["v"]):
                erreurs.append(
                    f"{nom}, ligne {i} : setup-uv sans version exacte d'uv. Forme attendue : "
                    '`with:` puis `version: "X.Y.Z"`.'
                )
    return erreurs


def controler_image_et_pip(nom: str, texte: str) -> list[str]:
    erreurs: list[str] = []
    lignes = _lignes(texte)
    for i, ligne in enumerate(lignes, start=1):
        m = IMAGE.match(ligne)
        if m and not IMAGE_OK.match(m["image"]):
            erreurs.append(
                f"{nom}, ligne {i} : image « {m['image']} » sans digest. Forme attendue : "
                "`image: python:3.14@sha256:<64 caractères hexadécimaux>`."
            )
        elif m and (i < 2 or not IMAGE_COMMENT.match(lignes[i - 2])):
            erreurs.append(
                f"{nom}, ligne {i} : image sans sa version en commentaire. Forme attendue, "
                "sur la ligne précédente : `# Python 3.14.N, relevé du AAAA-MM-JJ …`."
            )
        p = PIP_UV.search(ligne)
        if p and not re.fullmatch(r"==\d+\.\d+\.\d+", p["spec"]):
            erreurs.append(
                f"{nom}, ligne {i} : « {ligne.strip()} » installe uv sans version exacte. "
                "Forme attendue : `pip install uv==X.Y.Z`."
            )
    return erreurs


def versions_uv(texte: str) -> set[str]:
    trouvees = {m["v"] for ligne in _lignes(texte) if (m := UV_VERSION.match(ligne))}
    trouvees |= {p["spec"][2:] for ligne in _lignes(texte) if (p := PIP_UV.search(ligne))}
    return trouvees


def shas_depot() -> dict[str, tuple[str, str]]:
    """Action -> (sha, commentaire de version) lus dans la CI du dépôt."""
    res: dict[str, tuple[str, str]] = {}
    for ligne in REPO_CI.read_text(encoding="utf-8").splitlines():
        m = USES.match(ligne)
        if m:
            res[m["action"]] = (m["ref"], m["reste"].strip())
    return res


def _github(p: str) -> Path:
    return EXERCISE / p / ".github" / "workflows" / "ci.yml"


def _gitlab(p: str) -> Path:
    return EXERCISE / p / ".gitlab-ci.yml"


@pytest.mark.parametrize("parcours", PARCOURS)
def test_actions_epinglees(parcours: str) -> None:
    f = _github(parcours)
    assert controler_actions(f.as_posix(), f.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("parcours", PARCOURS)
def test_image_et_uv_gitlab_epingles(parcours: str) -> None:
    f = _gitlab(parcours)
    texte = f.read_text(encoding="utf-8")
    assert controler_image_et_pip(f.as_posix(), texte) == []
    assert "image: python:3.14@sha256:" in texte and "pip install uv==" in texte


@pytest.mark.parametrize("parcours", PARCOURS)
def test_memes_sha_que_la_ci_du_depot(parcours: str) -> None:
    depot = shas_depot()
    assert set(depot) == {"actions/checkout", "astral-sh/setup-uv"}
    vus: set[str] = set()
    for ligne in _github(parcours).read_text(encoding="utf-8").splitlines():
        m = USES.match(ligne)
        if m:
            vus.add(m["action"])
            assert (m["ref"], m["reste"].strip()) == depot[m["action"]], (
                f"{m['action']} : le gabarit {parcours} doit reprendre le SHA et la version de "
                f"la CI du dépôt ({depot[m['action']][0]} {depot[m['action']][1]})."
            )
    assert vus == set(depot)


def test_meme_version_uv_dans_les_deux_ecritures() -> None:
    toutes: set[str] = set()
    for p in PARCOURS:
        gh = versions_uv(_github(p).read_text(encoding="utf-8"))
        gl = versions_uv(_gitlab(p).read_text(encoding="utf-8"))
        assert len(gh) == 1 and len(gl) == 1, f"{p} : une seule version d'uv par écriture attendue."
        toutes |= gh | gl
    assert len(toutes) == 1, f"La version d'uv doit être la même partout : {sorted(toutes)}."
    assert EXACT.match(next(iter(toutes)))


def test_version_uv_de_tools_toml() -> None:
    import tomllib

    # tools.toml est lui-même confronté à la table Stack du spine par tests/test_stack_versions.py.
    tools = tomllib.loads((ROOT / "tools.toml").read_text(encoding="utf-8"))
    uv = next(t for t in tools["tool"] if t["id"] == "uv")
    attendu = uv["provisioned_version"]
    for p in PARCOURS:
        assert versions_uv(_github(p).read_text(encoding="utf-8")) == {attendu}
        assert versions_uv(_gitlab(p).read_text(encoding="utf-8")) == {attendu}


# --- cas négatifs : copies altérées ------------------------------------------------------------


def _alteree(parcours: str, ancien: str, nouveau: str, gitlab: bool = False) -> str:
    texte = (_gitlab(parcours) if gitlab else _github(parcours)).read_text(encoding="utf-8")
    assert ancien in texte
    return texte.replace(ancien, nouveau, 1)


def test_etiquette_detectee() -> None:
    sha, version = shas_depot()["actions/checkout"]
    texte = _alteree("no_ai", f"actions/checkout@{sha} {version}", "actions/checkout@v4")
    erreurs = controler_actions("ci.yml", texte)
    assert len(erreurs) == 1
    assert erreurs[0].startswith("ci.yml, ligne ")
    assert "n'est pas épinglée" in erreurs[0]
    assert "<sha de 40 caractères hexadécimaux>" in erreurs[0]


def test_sha_sans_commentaire_de_version_detecte() -> None:
    version = shas_depot()["actions/checkout"][1]
    texte = _alteree("llm", f" {version}", "")
    assert len(controler_actions("ci.yml", texte)) == 1


def test_setup_uv_sans_version_detecte() -> None:
    texte = _alteree("llm", '        with:\n          version: "0.13.1"\n', "")
    erreurs = controler_actions("ci.yml", texte)
    assert erreurs
    assert "setup-uv sans version exacte d'uv" in erreurs[0]
    texte2 = _alteree("llm", 'version: "0.13.1"', 'version: "latest"')
    assert "setup-uv sans version exacte" in controler_actions("ci.yml", texte2)[0]


def test_image_sans_digest_detectee() -> None:
    texte = _alteree(
        "llm",
        "python:3.14@sha256:bc8edbf3f626229631e7e47125380d510ac0388948aba83a9bfa0da98d4452a8",
        "python:3.14",
        gitlab=True,
    )
    erreurs = controler_image_et_pip("g.yml", texte)
    assert len(erreurs) == 1
    assert "image « python:3.14 » sans digest" in erreurs[0]
    assert "g.yml, ligne " in erreurs[0]


def test_pip_install_sans_egal_detecte() -> None:
    texte = _alteree("no_ai", "pip install uv==0.13.1", "pip install uv", gitlab=True)
    erreurs = controler_image_et_pip("g.yml", texte)
    assert erreurs
    assert "pip install uv==X.Y.Z" in erreurs[0]
    texte2 = _alteree("no_ai", "pip install uv==0.13.1", "pip install uv>=0.13", gitlab=True)
    assert controler_image_et_pip("g.yml", texte2)


def test_versions_uv_divergentes_detectees() -> None:
    texte = _alteree("llm", "pip install uv==0.13.1", "pip install uv==0.12.0", gitlab=True)
    assert versions_uv(texte) == {"0.12.0", "0.13.1"}


def test_image_sans_commentaire_de_version_detectee() -> None:
    texte = _alteree(
        "llm",
        "  # Python 3.14.11, relevé du 2026-12-21 (index multi-architecture de python:3.14).\n",
        "",
        gitlab=True,
    )
    erreurs = controler_image_et_pip("g.yml", texte)
    assert len(erreurs) == 1
    assert "sans sa version en commentaire" in erreurs[0]


def test_image_en_mapping_detectee() -> None:
    texte = _alteree(
        "llm",
        "image: python:3.14@sha256:",
        "image:\n    name: python:3.14@sha256:",
        gitlab=True,
    )
    assert any("sans digest" in e for e in controler_image_et_pip("g.yml", texte))


@pytest.mark.parametrize(
    "forme", ["pip3 install uv", 'pip install "uv"', "python -m pip install 'uv>=0.13'"]
)
def test_autres_formes_d_installation_detectees(forme: str) -> None:
    texte = _alteree("no_ai", "pip install uv==0.13.1", forme, gitlab=True)
    assert any("sans version exacte" in e for e in controler_image_et_pip("g.yml", texte))
