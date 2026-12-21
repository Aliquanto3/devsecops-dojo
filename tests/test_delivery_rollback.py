"""Story 10.4 : revenir à la version précédente par un rollback (AD-21, AD-8, AD-6, AD-14, AD-17),
sur un vrai git, un vrai `github.json` et, pour les sondes, un vrai interpréteur.

Comme `test_delivery_promote.py`, les sondes réelles ont besoin d'un interpréteur Python 3.14 géré
par uv (`DEVSECOPS_DOJO_EXERCISE_DATA` en CI ; sans lui, ces tests sont ignorés). Les roues sont des
zips fabriqués ici (l'une d'elles échoue en prod, comme la version défaillante du scénario). Le
scénario `version-defaillante` rejoue, lui, de vrais builds et de vraies sondes (tests `slow`).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from test_delivery_build import (
    TAGGED,
    WAIT,
    WS,
    _link_python,
    _manager,
    _prepare,
    _remote,
)
from test_delivery_promote import _facts, _make_venv, _texts, _wheel

from devsecops_dojo import github_sim
from devsecops_dojo.ci import delivery
from devsecops_dojo.config import Settings
from devsecops_dojo.contracts.remote import DeliveryView
from devsecops_dojo.engine import (
    INTENTS,
    OperationRefused,
    build_operation,
    prepare_workspace,
)
from devsecops_dojo.engine.fingerprint import share_uv_cache
from devsecops_dojo.events import Kind
from devsecops_dojo.gitio import Git
from devsecops_dojo.projections import project
from devsecops_dojo.projections.delivery import announce_delivery
from devsecops_dojo.scenarios import load_scenario
from devsecops_dojo.wsfs import Layout

GOOD, BAD = "v1.2.0", "v1.3.0"
BARRIER = "rollback"
SECOND = (
    "  - op: replace_in_file\n    path: pyproject.toml\n"
    "    old: 'version = \"1.2.0\"'\n    new: 'version = \"1.3.0\"'\n"
    "  - op: commit\n    message: Version 1.3.0\n"
    "  - op: push\n    branch: main\n"
    "  - op: tag\n    name: v1.3.0\n    push: true\n"
)
AFTER_ROLLBACK = (
    "La prod simulée vient de revenir à v1.2.0. "
    "Pour livrer de nouveau, promouvez une version corrigée depuis staging."
)
NO_PREVIOUS = "Aucune version précédente en prod simulée."


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data")


@pytest.fixture
def probe_settings(tmp_path: Path) -> Settings:
    if not os.environ.get("DEVSECOPS_DOJO_EXERCISE_DATA"):
        if os.environ.get("CI"):
            pytest.fail("DEVSECOPS_DOJO_EXERCISE_DATA est requis en CI pour les sondes réelles")
        pytest.skip("pas d'interpréteur géré préchargé (DEVSECOPS_DOJO_EXERCISE_DATA)")
    data = tmp_path / "data"
    _link_python(data)
    return Settings(data_dir=data, delivery_probe_timeout_s=60)


def two_versions(
    settings: Settings, git_path: Path, tmp_path: Path, extra: str = ""
) -> tuple[Layout, Git]:
    """Un espace dont v1.2.0 (sonde de prod : répond) et v1.3.0 (échoue en prod) sont construites
    à partir de roues de test."""
    layout, git = _prepare(settings, git_path, TAGGED + SECOND + extra)
    for tag, fail in ((GOOD, None), (BAD, "prod")):
        github_sim.start_build(layout, github_sim.build_candidate(git, layout, tag))
        wheel = _wheel(tmp_path / f"dist-{tag}", tag=tag, fail=fail)
        github_sim.record_build(layout, tag, "success", exit_code=0, wheel=wheel)
    return layout, git


def serve(layout: Layout, tag: str, env: str, state: str = "success") -> None:
    """Déploie (staging) ou promeut (prod simulée) `tag` et écrit le verdict de la sonde."""
    if env == "staging":
        github_sim.deploy(layout, tag)
    else:
        github_sim.approve(layout, tag, "Alix Morel")
        github_sim.promote(layout, tag)
    github_sim.record_probe(
        layout,
        env,
        tag,
        state,
        output=f"sonde {env} {state}\n",
        duration_ms=300,  # type: ignore[arg-type]
    )


def live(layout: Layout) -> None:
    """v1.2.0 puis v1.3.0 promues : la prod simulée sert v1.3.0, dont la sonde échoue."""
    for tag, state in ((GOOD, "success"), (BAD, "failure")):
        serve(layout, tag, "staging")
        serve(layout, tag, "prod", state)


def _prod(layout: Layout):  # noqa: ANN202
    return github_sim.load(layout).deliveries.environments.prod


# --- github_sim : le calcul du rollback et son écriture ---------------------------------------


def test_le_rollback_se_calcule_depuis_l_historique(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = two_versions(settings, git_path, tmp_path)
    nothing = github_sim.rollback_plan(github_sim.load(layout))
    assert (nothing.can_rollback, nothing.target, nothing.reason_text) == (False, "", NO_PREVIOUS)
    serve(layout, GOOD, "staging")
    serve(layout, GOOD, "prod")
    alone = github_sim.rollback_plan(github_sim.load(layout))
    assert (alone.can_rollback, alone.serving, alone.reason_text) == (False, GOOD, NO_PREVIOUS)
    serve(layout, BAD, "staging")
    serve(layout, BAD, "prod", "failure")
    plan = github_sim.rollback_plan(github_sim.load(layout))
    assert (plan.env, plan.serving, plan.target, plan.can_rollback) == ("prod", BAD, GOOD, True)
    assert plan.reason_text == ""


def test_le_rollback_sert_la_version_precedente_et_retire_celle_quittee(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = two_versions(settings, git_path, tmp_path)
    live(layout)
    served = github_sim.rollback(layout, "prod")
    assert served.serving == GOOD and served.probe is None  # sa sonde est à faire
    assert [(e.tag, e.action, e.retired) for e in served.history] == [
        (GOOD, "promote", False),
        (BAD, "promote", True),
        (GOOD, "rollback", False),
    ]
    assert served.history[-1].at is not None
    assert _prod(layout) == served
    # La version quittée garde son artefact construit.
    release = github_sim.load(layout).deliveries.release(BAD)
    assert release is not None and release.artifact is not None
    assert github_sim.rollback_text(GOOD) == "La prod simulée sert de nouveau v1.2.0."


def test_un_seul_rollback_puis_refus_avec_le_texte_exact(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = two_versions(settings, git_path, tmp_path)
    live(layout)
    github_sim.rollback(layout, "prod")
    after = github_sim.rollback_plan(github_sim.load(layout))
    assert (after.can_rollback, after.target, after.reason_text) == (False, "", AFTER_ROLLBACK)
    before = github_sim.load(layout)
    with pytest.raises(github_sim.GithubSimError) as caught:
        github_sim.rollback(layout, "prod")
    assert caught.value.cause_text == AFTER_ROLLBACK
    assert github_sim.load(layout) == before  # un refus n'écrit rien


def test_sans_version_precedente_le_rollback_est_refuse(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = two_versions(settings, git_path, tmp_path)
    with pytest.raises(github_sim.GithubSimError) as caught:
        github_sim.rollback(layout, "prod")  # la prod ne sert rien
    assert caught.value.cause_text == NO_PREVIOUS
    serve(layout, GOOD, "staging")
    serve(layout, GOOD, "prod")
    with pytest.raises(github_sim.GithubSimError) as caught:
        github_sim.rollback(layout, "prod")  # une seule version servie
    assert caught.value.cause_text == NO_PREVIOUS
    assert _prod(layout).serving == GOOD


def test_staging_n_a_pas_de_rollback(settings: Settings, git_path: Path, tmp_path: Path) -> None:
    layout, _ = two_versions(settings, git_path, tmp_path)
    live(layout)
    for env in ("staging", "dev"):
        with pytest.raises(github_sim.GithubSimError) as caught:
            github_sim.rollback_candidate(layout, env)
        assert caught.value.cause_text == "Le rollback ne vise que la prod simulée."
    assert _prod(layout).serving == BAD


def test_une_nouvelle_promotion_apres_le_rollback_rouvre_un_retour(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, git = two_versions(settings, git_path, tmp_path)
    live(layout)
    github_sim.rollback(layout, "prod")
    serve(layout, BAD, "prod", "success")  # la version corrigée, promue depuis staging
    plan = github_sim.rollback_plan(github_sim.load(layout))
    assert (plan.can_rollback, plan.serving, plan.target) == (True, BAD, GOOD)


# --- Contrat de l'intention ---------------------------------------------------------------------


def test_l_intention_existe_et_refuse_en_409(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    from devsecops_dojo.engine import delivery_intents

    delivery_intents.register_intents()
    assert "delivery_rollback" in INTENTS
    layout, _ = two_versions(settings, git_path, tmp_path)
    manager = _manager(settings, git_path)
    try:
        engine = manager.get(WS)
        with pytest.raises(OperationRefused) as caught:
            build_operation(engine, "delivery_rollback", {"env": "prod"})
        assert caught.value.reason_text == NO_PREVIOUS
        live(layout)
        with pytest.raises(OperationRefused) as caught:
            build_operation(engine, "delivery_rollback", {"env": "staging"})
        assert caught.value.reason_text == "Le rollback ne vise que la prod simulée."
        for body in ({"env": "dev"}, {}):
            with pytest.raises(OperationRefused):
                build_operation(engine, "delivery_rollback", body)  # corps invalide (422)
        github_sim.rollback(layout, "prod")
        with pytest.raises(OperationRefused) as caught:
            build_operation(engine, "delivery_rollback", {"env": "prod"})
        assert caught.value.reason_text == AFTER_ROLLBACK
    finally:
        manager.close()
    assert _prod(layout).serving == GOOD


# --- Rollback de bout en bout, sonde réelle ------------------------------------------------------


def test_critere_rollback_reussi_sonde_reelle_annonce_et_preuve(
    probe_settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = two_versions(probe_settings, git_path, tmp_path)
    _make_venv(layout, probe_settings)
    for tag in (GOOD, BAD):
        github_sim.deploy(layout, tag)
        github_sim.approve(layout, tag, "Alix Morel")
    _, good = delivery.serve_release(layout, probe_settings, GOOD, "deploy")
    _, promoted = delivery.serve_release(layout, probe_settings, GOOD, "promote")
    _, staged = delivery.serve_release(layout, probe_settings, BAD, "deploy")
    _, broken = delivery.serve_release(layout, probe_settings, BAD, "promote")
    assert (good.state, promoted.state, staged.state, broken.state) == (
        "success",
        "success",
        "success",
        "failure",
    )  # la version défaillante répond en staging et échoue en prod
    manager = _manager(probe_settings, git_path)
    events: list = []
    try:
        engine = manager.get(WS)
        manager.events(WS).attach(None, events.append)
        before = _remote(probe_settings, git_path, layout)
        op = build_operation(engine, "delivery_rollback", {"env": "prod"})
        assert engine.submit(op).result(WAIT).code == 0
        with pytest.raises(OperationRefused):  # un seul rollback
            build_operation(engine, "delivery_rollback", {"env": "prod"})
    finally:
        manager.close()
    prod = _prod(layout)
    assert prod.serving == GOOD
    assert prod.probe is not None and prod.probe.state == "success"  # sonde réelle de la version
    assert prod.probe.tag == GOOD and prod.probe.output.strip() == "inventory répond (prod)."
    assert [(e.tag, e.action, e.retired) for e in prod.history] == [
        (GOOD, "promote", False),
        (BAD, "promote", True),
        (GOOD, "rollback", False),
    ]
    states = [
        e.payload["state"]
        for e in events
        if e.kind == Kind.DELIVERY_UPDATED and e.payload["element_id"] == "env:prod"
    ]
    assert states == ["serving", "success"]
    assert "La prod simulée sert de nouveau v1.2.0." in _texts(events)
    assert _facts(probe_settings).count(BARRIER) == 1  # preuve `rollback`, une fois
    after = _remote(probe_settings, git_path, layout)
    assert announce_delivery(
        DeliveryView.model_validate(before["delivery"]),
        DeliveryView.model_validate(after["delivery"]),
    ) == ("La prod simulée sert de nouveau v1.2.0.")


def test_un_rollback_dont_la_sonde_echoue_n_apporte_pas_la_preuve(
    probe_settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, git = _prepare(probe_settings, git_path, TAGGED + SECOND)
    for tag in (GOOD, BAD):  # les deux versions échouent en prod
        github_sim.start_build(layout, github_sim.build_candidate(git, layout, tag))
        wheel = _wheel(tmp_path / f"dist-{tag}", tag=tag, fail="prod")
        github_sim.record_build(layout, tag, "success", exit_code=0, wheel=wheel)
    _make_venv(layout, probe_settings)
    for tag in (GOOD, BAD):
        github_sim.approve(layout, tag, "Alix Morel")
        delivery.serve_release(layout, probe_settings, tag, "deploy")
        delivery.serve_release(layout, probe_settings, tag, "promote")
    manager = _manager(probe_settings, git_path)
    events: list = []
    try:
        engine = manager.get(WS)
        manager.events(WS).attach(None, events.append)
        op = build_operation(engine, "delivery_rollback", {"env": "prod"})
        assert engine.submit(op).result(WAIT).code == 1
    finally:
        manager.close()
    assert "La prod simulée sert v1.2.0. Sonde : en échec." in _texts(events)
    assert BARRIER not in _facts(probe_settings)


# --- Projection : historique, bouton, confirmation --------------------------------------------


def test_la_projection_dit_l_historique_la_cible_et_la_confirmation(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = two_versions(settings, git_path, tmp_path)
    live(layout)
    delivery_view = _remote(settings, git_path, layout)["delivery"]
    prod, staging = delivery_view["prod"], delivery_view["staging"]
    assert [(h["tag"], h["action_text"], h["retired"]) for h in prod["history"]] == [
        (BAD, "promue", False),
        (GOOD, "promue", False),
    ]  # la plus récente d'abord
    assert prod["history"][0]["time_text"].endswith(" UTC")
    assert staging["rollback"] is None and prod["rollback"] == {
        "target": GOOD,
        "label_text": "Rollback vers v1.2.0",
        "can_rollback": True,
        "disabled_text": "",
        "confirm_text": (
            "Revenir à v1.2.0 en prod simulée ? v1.3.0 sera retirée de la prod ; "
            "son artefact reste construit."
        ),
    }
    github_sim.rollback(layout, "prod")
    github_sim.record_probe(layout, "prod", GOOD, "success", output="ok", duration_ms=1)
    after = _remote(settings, git_path, layout)["delivery"]["prod"]
    assert [(h["tag"], h["action_text"], h["retired_text"]) for h in after["history"]] == [
        (GOOD, "rollback", ""),
        (BAD, "promue", "retirée"),
        (GOOD, "promue", ""),
    ]
    assert after["history"][1]["a11y_name_text"] == "v1.3.0, promue, retirée"
    assert after["rollback"]["can_rollback"] is False
    assert after["rollback"]["label_text"] == "Rollback"
    assert after["rollback"]["disabled_text"] == AFTER_ROLLBACK
    assert after["rollback"]["confirm_text"] == ""


def test_l_historique_d_une_env_card_neuve_est_vide(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = two_versions(settings, git_path, tmp_path)
    prod = _remote(settings, git_path, layout)["delivery"]["prod"]
    assert prod["history"] == []
    assert prod["rollback"] is None  # rien n'est servi : ni historique ni Rollback
    serve(layout, GOOD, "staging")
    serve(layout, GOOD, "prod")
    alone = _remote(settings, git_path, layout)["delivery"]["prod"]
    assert alone["rollback"]["can_rollback"] is False
    assert alone["rollback"]["disabled_text"] == NO_PREVIOUS
    assert alone["rollback"]["label_text"] == "Rollback"


# --- Instantanés (AD-6) -------------------------------------------------------------------------


def test_la_restauration_rend_l_historique_et_les_versions_retirees(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    from devsecops_dojo.engine.snapshots import restore_snapshot, take_snapshot

    layout, git = two_versions(settings, git_path, tmp_path)
    live(layout)
    kept = take_snapshot(layout, git, settings, reason="avant le rollback")
    github_sim.rollback(layout, "prod")
    assert _prod(layout).serving == GOOD
    restore_snapshot(layout, git, settings, kept.snapshot_id)
    prod = _prod(layout)
    assert prod.serving == BAD  # le rollback est défait
    assert [(e.tag, e.action, e.retired) for e in prod.history] == [
        (GOOD, "promote", False),
        (BAD, "promote", False),
    ]
    github_sim.rollback(layout, "prod")  # de nouveau possible
    restored = take_snapshot(layout, git, settings, reason="après le rollback")
    serve(layout, BAD, "prod")
    restore_snapshot(layout, git, settings, restored.snapshot_id)
    assert [(e.tag, e.retired) for e in _prod(layout).history] == [
        (GOOD, False),
        (BAD, True),
        (GOOD, False),
    ]  # `retired` survit à l'instantané


def test_l_empreinte_distingue_une_version_retiree(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = two_versions(settings, git_path, tmp_path)
    live(layout)
    before = github_sim.canonical_digest(layout)
    github_sim.rollback(layout, "prod")
    assert github_sim.canonical_digest(layout) != before


# --- Le scénario « Version défaillante en prod simulée » -----------------------------------------

SCENARIO_FILE = Path(__file__).resolve().parents[1] / "content" / "scenarios"


def _scenario_settings(tmp_path: Path) -> Settings:
    """Un `uv-cache` complet : le setup du scénario construit et sonde de vraies versions."""
    if not os.environ.get("DEVSECOPS_DOJO_EXERCISE_DATA"):
        if os.environ.get("CI"):
            pytest.fail("DEVSECOPS_DOJO_EXERCISE_DATA est requis en CI pour les builds réels")
        pytest.skip("pas de cache d'exercice préchargé (DEVSECOPS_DOJO_EXERCISE_DATA)")
    data = tmp_path / "data"
    share_uv_cache(Path(os.environ["DEVSECOPS_DOJO_EXERCISE_DATA"]) / "uv-cache", data)
    return Settings(data_dir=data, delivery_probe_timeout_s=120)


def test_le_scenario_est_au_catalogue_sans_toucher_la_chaine() -> None:
    loaded = load_scenario(SCENARIO_FILE / "version-defaillante.A.yaml", Settings())
    scenario = loaded.scenario
    assert (scenario.section, scenario.station, scenario.pipeline) == ("stations", 4, False)
    assert list(scenario.tracks) == ["llm", "no_ai"]
    assert [s.type for s in scenario.steps] == ["delivery_state", "delivery_state"]
    ops = [op.op for op in scenario.setup]
    # Aucune op du pipeline : le setup passe par les ops de livraison existantes.
    assert {"tag", "build_release", "approve_delivery", "deploy_release"} <= set(ops)
    assert "open_pr" not in ops


@pytest.mark.slow
@pytest.mark.parametrize("track", ["no_ai", "llm"])
def test_le_scenario_s_ouvre_sur_une_prod_en_echec_et_un_staging_qui_repond(
    track: str, tmp_path: Path, git_path: Path
) -> None:
    settings = _scenario_settings(tmp_path)
    loaded = load_scenario(SCENARIO_FILE / "version-defaillante.A.yaml", Settings())
    prepared = prepare_workspace(loaded, track, settings=settings, git_path=git_path)
    layout = prepared.layout
    deliveries = github_sim.load(layout).deliveries
    prod, staging = deliveries.environments.prod, deliveries.environments.staging
    assert (prod.serving, staging.serving) == ("v1.2.0", "v1.2.0")
    assert prod.probe is not None and prod.probe.state == "failure"
    assert "aucun seuil d'alerte réglé pour l'environnement prod" in prod.probe.output
    assert staging.probe is not None and staging.probe.state == "success"
    assert staging.probe.output.strip() == "inventory répond (staging)."
    assert [(e.tag, e.action) for e in prod.history] == [
        ("v1.1.0", "promote"),
        ("v1.2.0", "promote"),
    ]
    assert not any(e.retired for e in prod.history)
    plan = github_sim.rollback_plan(github_sim.load(layout))
    assert (plan.can_rollback, plan.target) == (True, "v1.1.0")
    # Les deux versions sont construites : l'artefact de v1.2.0 survit au rollback.
    assert [r.tag for r in deliveries.releases] == ["v1.1.0", "v1.2.0"]
    assert all(r.build.state == "success" for r in deliveries.releases)


@pytest.mark.slow
def test_le_scenario_se_resout_par_le_rollback(tmp_path: Path, git_path: Path) -> None:
    from devsecops_dojo.scenarios.steps import delivery_state
    from devsecops_dojo.scenarios.steps._base import StepContext

    settings = _scenario_settings(tmp_path)
    loaded = load_scenario(SCENARIO_FILE / "version-defaillante.A.yaml", Settings())
    prepared = prepare_workspace(loaded, "no_ai", settings=settings, git_path=git_path)
    layout = prepared.layout

    def verdicts() -> list[str]:
        return [
            delivery_state.check(None, StepContext(step=step, layout=layout)).status
            for step in loaded.scenario.steps
        ]

    assert verdicts() == ["passed", "pending"]  # l'échec est constaté, le rollback reste à faire
    manager = _manager(settings, git_path)
    events: list = []
    try:
        engine = manager.get("no_ai.version-defaillante.A")
        manager.events("no_ai.version-defaillante.A").attach(None, events.append)
        op = build_operation(engine, "delivery_rollback", {"env": "prod"})
        assert engine.submit(op).result(300.0).code == 0
    finally:
        manager.close()
    assert "La prod simulée sert de nouveau v1.1.0." in _texts(events)
    assert verdicts() == ["pending", "passed"]
    prod = github_sim.load(layout).deliveries.environments.prod
    assert [(e.tag, e.action, e.retired) for e in prod.history] == [
        ("v1.1.0", "promote", False),
        ("v1.2.0", "promote", True),
        ("v1.1.0", "rollback", False),
    ]
    assert _facts(settings).count(BARRIER) == 1
    git = Git.for_workspace(git_path, layout.root, settings)
    view = project(git, layout).views.model_dump(mode="json")["remote"]["delivery"]
    assert view["prod"]["rollback"]["disabled_text"].startswith(
        "La prod simulée vient de revenir à v1.1.0."
    )
