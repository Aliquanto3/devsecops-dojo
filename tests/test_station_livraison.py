# ruff: noqa: E501
"""Story 10.5 : les scénarios de la Station 4 · Livraison dans les deux parcours.

Le scénario « Promotion sans approbation » (Flow 6, étapes 1 à 7) : contenu, empreintes et ordre du
catalogue ; la Station 4 livrée au bandeau, à la carte et au catalogue ; l'onglet Livraison ouvert
par défaut ; le terme « traçabilité » qui mène au tag SemVer et à l'approbation. Le test `slow` joue
le scénario de bout en bout : vrai git, vrai build, vraies sondes (cache d'exercice, comme
`test_delivery_rollback.py`).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from test_catalogue import _resolve_without
from test_delivery_build import _manager
from test_delivery_dom import PRELUDE, snapshots  # noqa: F401  (fixture)
from test_delivery_promote import _facts, _texts
from test_shell_js import NODE, _run

from devsecops_dojo import github_sim
from devsecops_dojo.config import Settings
from devsecops_dojo.engine import (
    OperationRefused,
    build_operation,
    prepare_workspace,
    workspace_id_for,
)
from devsecops_dojo.engine.fingerprint import load_references, reference_key, share_uv_cache
from devsecops_dojo.gitio import Git
from devsecops_dojo.progress.facts import ProgressStore
from devsecops_dojo.projections.state import read_repo_state
from devsecops_dojo.scenarios import PERSONAS, load_scenario
from devsecops_dojo.scenarios.order import STATION_ORDER
from devsecops_dojo.scenarios.steps import delivery_state, repo_state
from devsecops_dojo.scenarios.steps._base import StepContext
from devsecops_dojo.web.catalogue import chain_body
from devsecops_dojo.web.glossary import (
    DELIVERY_STATION,
    _trace,
    glossary_body,
    last_station_workspace,
    load_glossary,
)

CONTENT = Path(__file__).resolve().parents[1] / "content"
FILE = CONTENT / "scenarios" / "promotion-sans-approbation.A.yaml"
KEY = "promotion-sans-approbation.A"


def _loaded():
    return load_scenario(FILE, Settings())


# --- Le scénario -----------------------------------------------------------------------------------


def test_le_scenario_suit_le_flow_6_sans_op_nouvelle() -> None:
    scenario = _loaded().scenario
    assert (scenario.section, scenario.station, scenario.pipeline) == ("stations", 4, False)
    assert list(scenario.tracks) == ["llm", "no_ai"]
    assert [s.step_id for s in scenario.steps] == [
        "tagger_la_version",
        "construire_la_version",
        "deployer_en_staging",
        "demander_l_approbation",
        "promouvoir_en_prod",
    ]
    assert [s.type for s in scenario.steps] == [
        "repo_state",
        "delivery_state",
        "delivery_state",
        "delivery_state",
        "delivery_state",
    ]
    ops = [op.op for op in scenario.setup]
    assert {
        "tag",
        "build_release",
        "approve_delivery",
        "deploy_release",
        "colleague_reaction",
    } <= set(ops)
    assert "open_pr" not in ops and "run_pipeline" not in ops
    reaction = next(op for op in scenario.setup if op.op == "colleague_reaction")
    assert reaction.trigger == "delivery_approval_requested"
    assert [r.state for r in reaction.reviews] == ["approved"]
    # Le dernier commit passe la version à 1.2.0 sans la tagger : le tag est l'acte de l'apprenant.
    assert [op.op for op in scenario.setup[-5:-1]] == [
        "replace_in_file",
        "replace_in_file",
        "commit",
        "push",
    ]
    assert not any(op.op == "tag" and op.name == "v1.2.0" for op in scenario.setup)
    for step in scenario.steps:
        assert step.hints is not None, step.step_id


def test_chaque_parcours_a_son_empreinte_de_reference() -> None:
    references = load_references(Settings())
    for track in ("llm", "no_ai"):
        assert references[reference_key(track, KEY)], track
    # Deux parcours, une empreinte de setup chacun, distinctes (le parcours est dans l'empreinte).
    assert references[reference_key("llm", KEY)] != references[reference_key("no_ai", KEY)]


def test_le_bilan_propose_la_version_defaillante_apres_la_promotion() -> None:
    order = list(STATION_ORDER)
    assert order.index("promotion-sans-approbation") + 1 == order.index("version-defaillante")
    assert order[-1] == "version-defaillante"


# --- La Station 4 livrée -----------------------------------------------------------------------------


def test_la_station_4_est_livree_au_bandeau_et_a_la_carte(monkeypatch) -> None:
    from devsecops_dojo import toolrun

    monkeypatch.setattr(toolrun, "resolve", _resolve_without("aucun"))
    chain = chain_body(4)
    assert chain is not None and chain["current"] == 4
    station = {s["number"]: s for s in chain["stations"]}[4]
    assert station["delivered"] is True and station["text"] == "Station 4 · Livraison"
    assert [t["id"] for t in station["tools"]] == ["git", "uv"]
    assert [b["id"] for b in station["barriers"]] == [
        "tag-semver",
        "delivery-approval",
        "rollback",
    ]
    for barrier in station["barriers"]:
        assert barrier["links"], barrier["id"]
    assert all(s["delivered"] for s in chain["stations"])  # plus aucune station « Bientôt »


# --- Étapes, jugées sur de vrais états ---------------------------------------------------------------


@pytest.mark.slow
def test_les_etapes_restent_en_attente_a_l_ouverture(tmp_path: Path, git_path: Path) -> None:
    """Le setup ne livre que v1.1.0 : aucune étape n'est déjà réussie. Setup réel : cache requis."""
    settings = _exercise_settings(tmp_path)
    loaded = _loaded()
    prepared = prepare_workspace(loaded, "no_ai", settings=settings, git_path=git_path)
    deliveries = github_sim.load(prepared.layout).deliveries
    assert [r.tag for r in deliveries.releases] == ["v1.1.0"]
    assert deliveries.environments.prod.serving == "v1.1.0"
    assert deliveries.environments.staging.serving == "v1.1.0"
    assert deliveries.environments.prod.probe.state == "success"
    for step in loaded.scenario.steps[1:]:
        verdict = delivery_state.check(None, StepContext(step=step, layout=prepared.layout))
        assert verdict.status == "pending", step.step_id


def _exercise_settings(tmp_path: Path) -> Settings:
    if not os.environ.get("DEVSECOPS_DOJO_EXERCISE_DATA"):
        if os.environ.get("CI"):
            pytest.fail("DEVSECOPS_DOJO_EXERCISE_DATA est requis en CI pour les builds réels")
        pytest.skip("pas de cache d'exercice préchargé (DEVSECOPS_DOJO_EXERCISE_DATA)")
    data = tmp_path / "data"
    share_uv_cache(Path(os.environ["DEVSECOPS_DOJO_EXERCISE_DATA"]) / "uv-cache", data)
    return Settings(data_dir=data, delivery_probe_timeout_s=120)


@pytest.mark.slow
@pytest.mark.parametrize("track", ["no_ai", "llm"])
def test_de_bout_en_bout_flow_6_promotion_refusee_puis_approuvee(
    track: str, tmp_path: Path, git_path: Path
) -> None:
    settings = _exercise_settings(tmp_path)
    loaded = _loaded()
    prepared = prepare_workspace(loaded, track, settings=settings, git_path=git_path)
    layout = prepared.layout
    git = Git.for_workspace(git_path, layout.root, settings)
    steps = {s.step_id: s for s in loaded.scenario.steps}

    def verdict(step_id: str) -> str:
        return delivery_state.check(None, StepContext(step=steps[step_id], layout=layout)).status

    # 2. Le tag annoté, puis son envoi sur origin (pre-receive actif).
    env = {
        f"GIT_{who}_{what}": value
        for who in ("AUTHOR", "COMMITTER")
        for what, value in (("NAME", "Camille"), ("EMAIL", "camille@exemple.test"))
    }
    tag_step = StepContext(step=steps["tagger_la_version"], layout=layout)
    assert repo_state.check(read_repo_state(git, layout.repo), tag_step).status != "passed"
    git.internal("tag", "-a", "-m", "Version 1.2.0", "v1.2.0", cwd=layout.repo, extra_env=env)
    assert repo_state.check(read_repo_state(git, layout.repo), tag_step).status == "passed"
    assert git.run("push", "origin", "v1.2.0", cwd=layout.repo).ok
    manager = _manager(settings, git_path)
    events: list = []
    try:
        engine = _engine(manager, track)
        manager.events(workspace_id_for(track, KEY)).attach(None, events.append)
        # Promouvoir avant que staging serve la version : refusé, avec la raison du GitHub simulé.
        with pytest.raises(OperationRefused):
            build_operation(engine, "delivery_promote", {"tag": "v1.2.0"})
        # 3. Build, 4. staging.
        for intent in ("delivery_build", "delivery_deploy"):
            op = build_operation(engine, intent, {"tag": "v1.2.0"})
            assert engine.submit(op).result(300.0).code == 0, intent
        assert verdict("construire_la_version") == "passed"
        assert verdict("deployer_en_staging") == "passed"
        # 5. Promotion refusée : approbation 0 sur 1, rien n'est servi en prod.
        with pytest.raises(OperationRefused) as refused:
            build_operation(engine, "delivery_promote", {"tag": "v1.2.0"})
        assert refused.value.reason_text == (
            "Promotion refusée par le GitHub simulé : approbation de livraison 0 sur 1."
        )
        assert github_sim.load(layout).deliveries.environments.prod.serving == "v1.1.0"
        assert verdict("demander_l_approbation") == "pending"
        assert verdict("promouvoir_en_prod") == "pending"
        # 6. La réaction du scénario approuve à la demande.
        op = build_operation(engine, "delivery_request_approval", {"tag": "v1.2.0"})
        assert engine.submit(op).result(300.0).code == 0
        assert verdict("demander_l_approbation") == "passed"
        # 7. Climax : la promotion réussit.
        op = build_operation(engine, "delivery_promote", {"tag": "v1.2.0"})
        assert engine.submit(op).result(300.0).code == 0
    finally:
        manager.close()
    assert verdict("promouvoir_en_prod") == "passed"
    deliveries = github_sim.load(layout).deliveries
    release = deliveries.release("v1.2.0")
    assert release is not None and release.project_version == "1.2.0"
    assert (
        release.artifact is not None
        and release.artifact.file_name == "inventory-1.2.0-py3-none-any.whl"
    )
    assert [(r.action, r.author) for r in release.reviews] == [
        ("requested", release.reviews[0].author),
        ("approved", PERSONAS["release_manager"].name),
    ]
    prod = deliveries.environments.prod
    assert prod.probe is not None and prod.probe.state == "success"
    assert prod.probe.output.strip() == "inventory répond (prod)."
    assert [(e.tag, e.action) for e in prod.history] == [
        ("v1.1.0", "promote"),
        ("v1.2.0", "promote"),
    ]
    texts = _texts(events)
    assert "La prod simulée sert v1.2.0. Sonde : répond." in texts
    assert _facts(settings).count("delivery-approval") >= 1


def _engine(manager, track: str):  # noqa: ANN001, ANN202
    return manager.get(workspace_id_for(track, KEY))


# --- Onglet Livraison ouvert par défaut -------------------------------------------------------------

STATION_4 = {
    "label": "Chaîne de livraison",
    "current": 4,
    "here_text": "Vous êtes ici",
    "boundary_text": "CI | CD",
    "boundary_after": 3,
    "stations": [
        {"number": n, "name": name, "text": f"Station {n} · {name}"}
        for n, name in ((1, "Poste local"), (2, "PR et CI"), (3, "Sécurité"), (4, "Livraison"))
    ],
}


def _station_js(tmp_path: Path, snaps: dict, chain: dict | None, body: str) -> dict:
    prelude = PRELUDE.replace(
        'title: "Livraison", store,', f'title: "Livraison", chain: {json.dumps(chain)}, store,'
    )
    path = tmp_path / "snaps.json"
    path.write_text(json.dumps(snaps), encoding="utf-8")
    os.environ["SNAPS"] = str(path)
    try:
        return json.loads(_run(tmp_path, f"{prelude}\n{body}"))
    finally:
        del os.environ["SNAPS"]


@pytest.mark.skipif(NODE is None, reason="Node absent : comportement JS non exécuté")
@pytest.mark.slow
def test_un_scenario_de_la_station_4_ouvre_l_onglet_livraison(
    tmp_path: Path,
    snapshots: dict,  # noqa: F811
) -> None:  # noqa: F811
    body = """
load("tagged");
const selected = () => $$('.pane[data-pane="remote"] [role="tab"]').map((t) => [t.dataset.tab, t.getAttribute("aria-selected")]);
const r = { opened: selected(), delivery: Boolean(pane().querySelector(".delivery-view")), refs: Boolean(pane().querySelector(".remote-refs")) };
click(tab("pr"));
r.afterChoice = selected();
load("built");  // un nouveau dessin ne ramène pas l'onglet par défaut
r.afterRedraw = selected();
done(r);
"""
    out = _station_js(tmp_path, snapshots, STATION_4, body)
    assert out["opened"] == [["pr", "false"], ["delivery", "true"]]
    assert out["delivery"] is True and out["refs"] is False
    assert out["afterChoice"] == [["pr", "true"], ["delivery", "false"]]
    assert out["afterRedraw"] == [["pr", "true"], ["delivery", "false"]]


def test_la_station_de_livraison_est_la_meme_cote_serveur_et_cote_navigateur(monkeypatch) -> None:
    from devsecops_dojo import toolrun

    monkeypatch.setattr(toolrun, "resolve", _resolve_without("aucun"))
    js = CONTENT.parent / "src" / "devsecops_dojo" / "web" / "static" / "js" / "remote.js"
    remote_js = js.read_text(encoding="utf-8")
    assert f"const DELIVERY_STATION = {DELIVERY_STATION};" in remote_js
    chain = chain_body(DELIVERY_STATION)
    assert chain is not None
    station = {s["number"]: s for s in chain["stations"]}[DELIVERY_STATION]
    assert station["name"] == "Livraison"


@pytest.mark.skipif(NODE is None, reason="Node absent : comportement JS non exécuté")
@pytest.mark.slow
def test_hors_station_4_l_onglet_pr_reste_le_defaut(tmp_path: Path, snapshots: dict) -> None:  # noqa: F811
    body = """
load("tagged");
done($$('.pane[data-pane="remote"] [role="tab"]').map((t) => [t.dataset.tab, t.getAttribute("aria-selected")]));
"""
    for chain in (None, {**STATION_4, "current": 2}):
        out = _station_js(tmp_path, snapshots, chain, body)
        assert out == [["pr", "true"], ["delivery", "false"]], chain


# --- Traçabilité --------------------------------------------------------------------------------------


def test_la_tracabilite_mene_aussi_au_tag_semver_et_a_l_approbation() -> None:
    glossary = load_glossary(Settings(content_dir=CONTENT))
    assert glossary is not None
    term = next(t for t in glossary.terms if t.id == "traceability")
    for text in (term.definition_text, term.trace_text):
        assert "tag SemVer" in text and "approbation de livraison" in text
    assert term.trace_delivery_link_text == (
        "Voir le tag SemVer et l'approbation de livraison de votre espace"
    )
    # Un espace de la Station 4 : même route (vue Distant + PR, qui s'ouvre sur « Livraison »),
    # libellé propre ; un espace à PR garde le libellé des PR et des checks.
    href = "/espace/no_ai.promotion-sans-approbation.A?vue=remote"
    assert _trace(term, "no_ai.promotion-sans-approbation.A", delivery=True) == {
        "link": {"href": href, "text": term.trace_delivery_link_text}
    }
    assert _trace(term, "sans-ia.revue-humaine.A") == {
        "link": {
            "href": "/espace/sans-ia.revue-humaine.A?vue=remote",
            "text": term.trace_link_text,
        }
    }
    body = glossary_body(Settings(content_dir=CONTENT), "w.x.A", delivery=True)
    by_id = {t["id"]: t for t in body["terms"]}
    assert by_id["traceability"]["trace"]["link"]["text"] == term.trace_delivery_link_text
    assert "tag" in by_id["traceability"]["trace"]["link"]["text"]
    assert (
        by_id["traceability"]["barrier"] is None
    )  # aucune barrière unique : `delivered` seul décide


def test_le_dernier_espace_de_la_station_4_donne_un_lien_meme_sans_pipeline(tmp_path: Path) -> None:
    settings = Settings(content_dir=CONTENT, data_dir=tmp_path)
    ProgressStore.for_dir(tmp_path).set_last_opened("no_ai", "promotion-sans-approbation", "A")
    assert last_station_workspace(settings, lambda _id: True) == (
        "no_ai.promotion-sans-approbation.A",
        DELIVERY_STATION,
    )
    assert last_station_workspace(settings, lambda _id: False) is None  # espace disparu
    # Poste local (station 1, sans pipeline) : ni PR, ni tag, ni approbation.
    ProgressStore.for_dir(tmp_path).set_last_opened("no_ai", "defaut-de-lint", "A")
    assert last_station_workspace(settings, lambda _id: True) is None
