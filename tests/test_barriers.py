"""Barrières (story 11.1, AD-14, AD-7, FR-35) : schéma de `content/barriers.yaml`, chargeur et lint
croisé des `barrier_id` cités par le contenu et par `src/`."""

from __future__ import annotations

import ast
import logging
import re
import shutil
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from devsecops_dojo.barriers import (
    FRAMEWORKS,
    TITLE_MAX,
    BarrierCatalogue,
    barrier_ids,
    load_barriers,
    parse_barriers,
    read_barriers,
)
from devsecops_dojo.config import Settings

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
SRC = ROOT / "src" / "devsecops_dojo"

ADDENDUM = [
    "secret-scan",
    "static-analysis",
    "dependencies",
    "coverage",
    "review",
    "protection",
    "tag-semver",
    "delivery-approval",
    "rollback",
]
ID_KEYS = ("barrier_id", "barrier")
"""Clés YAML qui citent une barrière (`barrier` : tâches de `pipeline.yaml`)."""
ELEMENT_REF = re.compile(r"^barrier:([a-z0-9]+(?:-[a-z0-9]+)*)$")
"""Désignation d'une barrière (`element_id`, AD-2), quelle que soit sa clé."""
TUTOIEMENT = re.compile(r"\b(tu|toi|ton|ta|tes|te)\b", re.IGNORECASE)


# --- lint croisé -------------------------------------------------------------------------------


def _walk(node: object, path: str, found: dict[str, set[str]]) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ID_KEYS and isinstance(value, str) and value:
                found.setdefault(value, set()).add(path)
            _walk(value, path, found)
    elif isinstance(node, str) and (match := ELEMENT_REF.match(node)):
        found.setdefault(match.group(1), set()).add(path)
    elif isinstance(node, list):
        for item in node:
            _walk(item, path, found)


def content_citations(content: Path) -> dict[str, set[str]]:
    """`barrier_id` -> fichiers de `content/` qui le citent (hors `barriers.yaml`)."""
    found: dict[str, set[str]] = {}
    for path in sorted([*content.rglob("*.yaml"), *content.rglob("*.yml")]):
        if path.name == "barriers.yaml" or "exercise" in path.relative_to(content).parts:
            continue
        name = path.relative_to(content).as_posix()
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        _walk(data, name, found)
        if name == "chain.yaml":
            for station in data.get("stations", []):
                for barrier in station.get("barriers", []):
                    found.setdefault(barrier["id"], set()).add(name)
        if name == "terminal-allowlist.yaml":
            for value in (data.get("hook_barriers") or {}).values():
                found.setdefault(value, set()).add(name)
    return found


def _string_constants(tree: ast.Module) -> dict[str, str]:
    constants = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            if isinstance(node.value.value, str):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        constants[target.id] = node.value.value
    return constants


def src_citations(src: Path) -> dict[str, set[str]]:
    """Identifiants en dur dans `src/` : argument littéral (ou constante du module) de
    `submit_evidence(...)`, et toute constante de module `*_BARRIER`."""
    found: dict[str, set[str]] = {}
    for path in sorted(src.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        constants = _string_constants(tree)
        name = path.relative_to(src).as_posix()
        for const, value in constants.items():
            if const.endswith("_BARRIER"):
                found.setdefault(value, set()).add(name)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            called = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            named = [k.value for k in node.keywords if k.arg == "barrier_id"]
            if called != "submit_evidence" or not (node.args or named):
                continue
            arg = node.args[0] if node.args else named[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                found.setdefault(arg.value, set()).add(name)
            elif isinstance(arg, ast.Name) and arg.id in constants:
                found.setdefault(constants[arg.id], set()).add(name)
    return found


def unknown_barriers(known: frozenset[str], *citations: dict[str, set[str]]) -> list[str]:
    """Messages du lint : un par `barrier_id` cité mais absent de `barriers.yaml`."""
    merged: dict[str, set[str]] = {}
    for citation in citations:
        for barrier, where in citation.items():
            merged.setdefault(barrier, set()).update(where)
    return [
        f"barrière inconnue de barriers.yaml : « {b} » ({', '.join(sorted(merged[b]))})"
        for b in sorted(merged)
        if b not in known
    ]


def test_lint_chaque_barrier_id_cite_existe() -> None:
    # Chargement strict : un fichier invalide montre sa vraie erreur, pas « barrière inconnue ».
    known = read_barriers(Settings(content_dir=CONTENT)).ids()
    content = content_citations(CONTENT)
    src = src_citations(SRC)
    assert unknown_barriers(known, content, src) == []
    # Le lint voit bien chaque famille de citations (sinon il passerait à vide).
    assert {"chain.yaml", "glossary.yaml", "explanations.yaml", "pipeline.yaml"} <= set().union(
        *content.values()
    )
    assert (
        "terminal-allowlist.yaml" in content["lint"]
        and "terminal-allowlist.yaml" in content["secret-scan"]
    )
    assert any(p.startswith("scenarios/") for p in content["protection"])
    assert src["review"] == {"engine/pr_intents.py"}
    assert src["protection"] == {"terminal/__init__.py"}


def test_lint_refuse_une_barriere_inconnue(tmp_path: Path) -> None:
    content = tmp_path / "content"
    shutil.copytree(CONTENT, content, ignore=shutil.ignore_patterns("exercise", "osv"))
    scenario = content / "scenarios" / "zz-invente.yaml"
    scenario.write_text(
        "blocked_by:\n  - barrier_id: inventee\nanswers: [barrier:designee, 'barrier: x']\n",
        encoding="utf-8",
    )
    src = tmp_path / "src"
    src.mkdir()
    (src / "x.py").write_text(
        'AUTRE_BARRIER = "autre"\nLOCAL = "locale"\n'
        'ctx.submit_evidence("litterale")\nctx.submit_evidence(LOCAL)\n'
        'ctx.submit_evidence(job.barrier)\nctx.submit_evidence(barrier_id="nommee")\n',
        encoding="utf-8",
    )
    known = barrier_ids(Settings(content_dir=content))
    assert unknown_barriers(known, content_citations(content), src_citations(src)) == [
        "barrière inconnue de barriers.yaml : « autre » (x.py)",
        "barrière inconnue de barriers.yaml : « designee » (scenarios/zz-invente.yaml)",
        "barrière inconnue de barriers.yaml : « inventee » (scenarios/zz-invente.yaml)",
        "barrière inconnue de barriers.yaml : « litterale » (x.py)",
        "barrière inconnue de barriers.yaml : « locale » (x.py)",
        "barrière inconnue de barriers.yaml : « nommee » (x.py)",
    ]


def test_lint_refuse_une_barriere_retiree_de_barriers_yaml(tmp_path: Path) -> None:
    content = tmp_path / "content"
    content.mkdir()
    data = yaml.safe_load((CONTENT / "barriers.yaml").read_text("utf-8"))
    data["barriers"] = [b for b in data["barriers"] if b["id"] != "review"]
    (content / "barriers.yaml").write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False), "utf-8"
    )
    known = barrier_ids(Settings(content_dir=content))
    assert "review" not in known and len(known) == 11
    assert unknown_barriers(known, {}, src_citations(SRC)) == [
        "barrière inconnue de barriers.yaml : « review » (engine/pr_intents.py)"
    ]


# --- contenu et schéma -------------------------------------------------------------------------


def _catalogue() -> BarrierCatalogue:
    catalogue = load_barriers(Settings(content_dir=CONTENT))
    assert catalogue is not None
    return catalogue


def test_les_neuf_barrieres_de_la_fiche_et_les_deux_de_la_chaine() -> None:
    catalogue = _catalogue()
    assert [b.id for b in catalogue.sheet()] == ADDENDUM
    assert catalogue.ids() == frozenset([*ADDENDUM, "lint", "tests", "container-config"])
    assert len(catalogue.barriers) == 12
    assert tuple(catalogue.frameworks) == FRAMEWORKS


def test_chaque_barriere_a_risque_preuve_et_correspondances() -> None:
    for barrier in _catalogue().barriers:
        assert set(barrier.mappings) == set(FRAMEWORKS), barrier.id
        for text in (barrier.name_text, barrier.risk_text, barrier.evidence_text):
            assert text.strip() and "http" not in text, barrier.id
            assert not TUTOIEMENT.search(text), text
        if barrier.addendum:
            assert barrier.mappings["iso27001"], barrier.id
            assert barrier.mappings["nis2"] and barrier.mappings["dora"], barrier.id
        for items in barrier.mappings.values():
            for item in items:
                assert item.mention in ("explicite", "interprétation")
                assert len(item.title) <= TITLE_MAX


def test_correspondances_de_l_addendum() -> None:
    catalogue = _catalogue()
    sast = catalogue.get("static-analysis")
    assert sast is not None
    assert [(c.ref, c.mention) for c in sast.mappings["iso27001"]] == [
        ("8.25", "explicite"),
        ("8.28", "explicite"),
        ("8.29", "explicite"),
    ]
    approval = catalogue.get("delivery-approval")
    assert approval is not None and approval.mappings["cra"] == ()
    assert [(c.ref, c.mention) for c in approval.mappings["dora"]] == [
        ("RTS 17(1)(b)", "explicite")
    ]
    for local in ("lint", "tests"):
        barrier = catalogue.get(local)
        assert barrier is not None and not barrier.addendum
        assert {c.mention for cs in barrier.mappings.values() for c in cs} == {"interprétation"}
    assert catalogue.get("inconnue") is None


def test_les_barrieres_de_la_station_4_sont_livrees_dans_la_chaine() -> None:
    """Story 10.5 : la station 4 porte ses trois barrières, toutes décrites dans la fiche."""
    chain = yaml.safe_load((CONTENT / "chain.yaml").read_text("utf-8"))
    by_station = {s["number"]: [b["id"] for b in s.get("barriers", [])] for s in chain["stations"]}
    assert by_station[4] == ["tag-semver", "delivery-approval", "rollback"]
    in_chain = {b for ids in by_station.values() for b in ids}
    assert in_chain <= _catalogue().ids()


def test_le_fichier_rappelle_la_relecture_12_5() -> None:
    head = (CONTENT / "barriers.yaml").read_text("utf-8").split("schema_version")[0]
    assert "12.5" in head and "RELIRE" in head


def _valid() -> dict:
    return yaml.safe_load((CONTENT / "barriers.yaml").read_text("utf-8"))


def _first_iso(data: dict) -> dict:
    return data["barriers"][0]["mappings"]["iso27001"][0]


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d["barriers"].append(dict(d["barriers"][0])), "en double"),
        (lambda d: _first_iso(d).update(mention="probable"), "mention"),
        (lambda d: _first_iso(d).update(ref="A.5.17"), "contrôle ISO à citer par son numéro"),
        (lambda d: _first_iso(d).update(title="x" * (TITLE_MAX + 1)), "title"),
        (lambda d: d["barriers"][0]["mappings"].pop("cra"), "référentiels manquants : cra"),
        (lambda d: d["barriers"][0].pop("risk_text"), "risk_text"),
        (lambda d: d["barriers"][0].update(evidence_text=""), "evidence_text"),
        (lambda d: d["barriers"][0].update(id="tag_semver"), r"barriers\.0\.id"),
        (lambda d: d["barriers"][0].update(couleur="rouge"), "couleur"),
        (
            lambda d: d["barriers"][0].update(
                mappings={"iso27001": [], "nis2": [], "dora": [], "cra": []}
            ),
            "au moins une correspondance",
        ),
        (lambda d: d["frameworks"].pop("dora"), "frameworks"),
        (lambda d: d.update(schema_version=2), "schema_version"),
    ],
)
def test_schema_refuse(mutate, message: str) -> None:
    data = _valid()
    mutate(data)
    with pytest.raises(ValidationError, match=message):
        BarrierCatalogue.model_validate(data)


def test_fichier_absent_ou_invalide_donne_rien(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    settings = Settings(content_dir=tmp_path)
    with caplog.at_level(logging.WARNING, logger="devsecops_dojo.barriers"):
        assert load_barriers(settings) is None
        assert barrier_ids(settings) == frozenset()
        (tmp_path / "barriers.yaml").write_text("schema_version: 1\nbarriers: [\n", "utf-8")
        assert load_barriers(settings) is None
        (tmp_path / "barriers.yaml").write_text("schema_version: 1\nbarriers: []\n", "utf-8")
        assert load_barriers(settings) is None
    assert sum("Barrières ignorées (barriers.yaml)" in r.message for r in caplog.records) == 4


def test_cle_en_double_refusee(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    # PyYAML garderait la seconde clé `cra:` et effacerait la première sans rien dire.
    text = (CONTENT / "barriers.yaml").read_text("utf-8")
    doubled = text.replace("      cra: []", "      cra: []\n      cra: []", 1)
    assert doubled != text
    with pytest.raises(yaml.YAMLError, match="clé « cra » en double"):
        parse_barriers(doubled)
    (tmp_path / "barriers.yaml").write_text(doubled, "utf-8")
    with pytest.raises(yaml.YAMLError, match="en double"):
        read_barriers(Settings(content_dir=tmp_path))
    with caplog.at_level(logging.WARNING, logger="devsecops_dojo.barriers"):
        assert load_barriers(Settings(content_dir=tmp_path)) is None
    assert "en double" in caplog.text
