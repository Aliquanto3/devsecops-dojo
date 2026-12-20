"""Story 10.3 : déployer en staging, sonde réelle, promouvoir vers la prod simulée après approbation
(AD-21, AD-8, AD-14, AD-17), sur un vrai git, un vrai `github.json` et un vrai interpréteur.

La sonde lance le Python de `cache/venv/` : il faut un interpréteur Python 3.14 géré par uv, comme
celui que l'installeur précharge dans `<data>/uv-cache/python` (AD-12). En CI,
`DEVSECOPS_DOJO_EXERCISE_DATA` le fournit ; ailleurs, sans lui, les tests de sonde sont ignorés. Les
roues des tests de sonde sont fabriquées ici (un zip, comme une roue) : le build réel est éprouvé
par `test_delivery_build.py` et par le test `slow` de bout en bout de ce fichier. Les refus, le
calcul de la promotion, les ops, l'étape et l'instantané n'en dépendent pas.
"""

from __future__ import annotations

import json
import os
import subprocess
import zipfile
from pathlib import Path

import pytest
from pydantic import ValidationError
from test_delivery_build import (
    SCENARIO,
    TAGGED,
    WAIT,
    WS,
    _link_python,
    _loaded,
    _manager,
    _prepare,
    _remote,
)

from devsecops_dojo import github_sim, toolrun
from devsecops_dojo.ci import delivery
from devsecops_dojo.config import Settings
from devsecops_dojo.contracts import parse_element_id
from devsecops_dojo.contracts.github import Check, GithubState, PullRequest, Reaction
from devsecops_dojo.engine import (
    INTENTS,
    OperationRefused,
    build_operation,
    prepare_workspace,
)
from devsecops_dojo.engine.intents import CATALOGUE
from devsecops_dojo.events import Kind
from devsecops_dojo.gitio import LEARNER_NAME, Git
from devsecops_dojo.projections.delivery import announce_delivery
from devsecops_dojo.scenarios import PERSONAS, SetupContext
from devsecops_dojo.scenarios.context import SetupError
from devsecops_dojo.scenarios.loader import ScenarioError
from devsecops_dojo.scenarios.ops import REGISTRY as OPS
from devsecops_dojo.scenarios.steps import STEP_TYPES, delivery_state
from devsecops_dojo.scenarios.steps._base import StepContext
from devsecops_dojo.wsfs import Layout

TAG = "v1.2.0"
BARRIER = "delivery-approval"
APPROVAL = (
    "  - op: colleague_reaction\n    trigger: delivery_approval_requested\n"
    "    reviews:\n      - {state: approved, body_text: 'Accord pour la livraison.'}\n"
)
CHANGES = (
    "  - op: colleague_reaction\n    trigger: delivery_approval_requested\n"
    "    reviews:\n      - {state: changes_requested, body_text: 'Il manque la note de version.'}\n"
)

HEALTH = """\
import os
import sys
import time

environment = os.environ.get("INVENTORY_ENV", "local")
time.sleep({sleep})
if environment == {fail!r}:
    print("inventory ne répond pas : " + environment, file=sys.stderr)
    sys.exit(1)
print("inventory répond (" + environment + ").")
"""


def _wheel(directory: Path, *, tag: str = TAG, fail: str | None = None, sleep: float = 0) -> Path:
    """Une roue minimale : un zip dont `inventory.health` rend 1 pour l'environnement `fail`."""
    path = directory / f"inventory-{tag.removeprefix('v')}-py3-none-any.whl"
    directory.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("inventory/__init__.py", "")
        archive.writestr("inventory/health.py", HEALTH.format(fail=fail, sleep=sleep))
    return path


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data")


@pytest.fixture
def probe_settings(tmp_path: Path) -> Settings:
    """Réglages d'un espace où `uv venv` trouve son interpréteur, hors ligne."""
    if not os.environ.get("DEVSECOPS_DOJO_EXERCISE_DATA"):
        if os.environ.get("CI"):
            pytest.fail("DEVSECOPS_DOJO_EXERCISE_DATA est requis en CI pour les sondes réelles")
        pytest.skip("pas d'interpréteur géré préchargé (DEVSECOPS_DOJO_EXERCISE_DATA)")
    data = tmp_path / "data"
    _link_python(data)
    return Settings(data_dir=data, delivery_probe_timeout_s=60)


def _make_venv(layout: Layout, settings: Settings) -> None:
    """`cache/venv/` de l'espace : un environnement vide, créé hors ligne par uv."""
    uv = toolrun.resolve("uv", settings)
    assert uv.ok and uv.path is not None, uv.reason
    venv = toolrun.venv_dir(layout.root)
    done = subprocess.run(
        [str(uv.path), "venv", "--offline", "--python", "3.14", str(venv)],
        env=toolrun.offline_environment(settings),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert toolrun.venv_python(venv) is not None


def _built(
    settings: Settings, git_path: Path, tmp_path: Path, extra: str = "", **wheel: object
) -> tuple[Layout, Git]:
    """Un espace dont la version v1.2.0 est construite (build simulé : une roue de test)."""
    layout, git = _prepare(settings, git_path, TAGGED + extra)
    github_sim.start_build(layout, github_sim.build_candidate(git, layout, TAG))
    github_sim.record_build(
        layout,
        TAG,
        "success",
        exit_code=0,
        wheel=_wheel(tmp_path / "dist", **wheel),  # type: ignore[arg-type]
    )
    return layout, git


def _release(layout: Layout):  # noqa: ANN202
    release = github_sim.load(layout).deliveries.release(TAG)
    assert release is not None
    return release


def _facts(settings: Settings) -> list[str]:
    path = settings.resolved_data_dir() / "progress.json"
    if not path.exists():
        return []
    facts = json.loads(path.read_text(encoding="utf-8")).get("facts", [])
    return [f["barrier_id"] for f in facts if f["kind"] == "evidence_seen"]


# --- Contrats : intentions, éléments, réaction -----------------------------------------------


def test_les_trois_intentions_existent_et_aucune_n_approuve() -> None:
    from devsecops_dojo.engine import delivery_intents

    delivery_intents.register_intents()
    names = {"delivery_deploy", "delivery_promote", "delivery_request_approval"}
    assert names <= set(CATALOGUE) and names <= set(INTENTS)
    # AD-21 : l'apprenant n'a aucune intention qui approuve.
    assert not [n for n in INTENTS if "approv" in n and n != "delivery_request_approval"]
    assert "delivery_approve" not in INTENTS and "delivery_approve" not in CATALOGUE


def test_element_id_des_environnements_et_des_approbations() -> None:
    from devsecops_dojo.contracts import element_id

    assert element_id("approval", TAG, "2") == "approval:v1.2.0:2"
    assert parse_element_id("approval:v1.2.0:2") == ("approval", ["v1.2.0", "2"])
    assert parse_element_id("env:prod") == ("env", ["prod"])
    with pytest.raises(ValueError):
        element_id("approval", TAG, "0")


def test_reglage_du_delai_de_sonde_distinct_et_positif() -> None:
    assert Settings().delivery_probe_timeout_s == 30
    assert Settings().probe_timeout_s == 10
    with pytest.raises(ValidationError):
        Settings(delivery_probe_timeout_s=0)


# --- Calcul de la promotion (AD-8) : refus sans sonde réelle -----------------------------------


def test_promotion_sans_version_en_staging(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path)
    gate = github_sim.promotion(github_sim.load(layout))
    assert gate.tag is None and gate.mergeable is False
    assert [(r.text, r.element_id) for r in gate.reasons] == [
        ("Staging ne sert aucune version : déployez d'abord un artefact.", "env:staging")
    ]
    assert (
        gate.refusal == "Promotion refusée par le GitHub simulé : staging ne sert aucune version."
    )
    with pytest.raises(github_sim.GithubSimError) as caught:
        github_sim.promote_candidate(layout, TAG)
    assert caught.value.cause_text == gate.refusal


def test_promotion_refusee_sans_approbation_dans_l_ordre_des_raisons(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path)
    github_sim.deploy(layout, TAG)
    github_sim.record_probe(layout, "staging", TAG, "failure", output="KO", duration_ms=12)
    gate = github_sim.promotion(github_sim.load(layout))
    assert gate.tag == TAG and gate.mergeable is False
    assert (gate.approvals, gate.required) == (0, 1)
    # Une raison par condition manquante, dans l'ordre : approbation, puis sonde.
    assert [(r.text, r.element_id) for r in gate.reasons] == [
        ("Approbation de livraison : 0 sur 1.", "artifact:v1.2.0"),
        ("La sonde de staging est en échec pour v1.2.0.", "env:staging"),
    ]
    assert gate.refusal == (
        "Promotion refusée par le GitHub simulé : approbation de livraison 0 sur 1 ; "
        "la sonde de staging est en échec pour v1.2.0."
    )
    state = github_sim.load(layout)
    assert state.deliveries.environments.prod.serving is None  # rien n'est promu


def test_sonde_sans_reponse_et_erreur_ont_leur_raison(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path)
    github_sim.approve(layout, TAG, "Alix Morel")
    github_sim.deploy(layout, TAG)
    pending = github_sim.promotion(github_sim.load(layout))
    assert [r.text for r in pending.reasons] == [
        "La sonde de staging n'a pas encore répondu pour v1.2.0."
    ]
    github_sim.record_probe(layout, "staging", TAG, "error", output="délai")
    errored = github_sim.promotion(github_sim.load(layout))
    assert [r.text for r in errored.reasons] == [
        "La sonde de staging n'a pas pu s'exécuter pour v1.2.0."
    ]
    github_sim.record_probe(layout, "staging", TAG, "success")
    assert github_sim.promotion(github_sim.load(layout)).mergeable is True


def test_une_autre_version_que_celle_de_staging_est_refusee(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path)
    github_sim.deploy(layout, TAG)
    with pytest.raises(github_sim.GithubSimError) as caught:
        github_sim.promote_candidate(layout, "v1.3.0")
    assert caught.value.cause_text == (
        "Promotion refusée par le GitHub simulé : staging sert v1.2.0, pas v1.3.0."
    )


def test_deploiement_refuse_sans_artefact_construit(settings: Settings, git_path: Path) -> None:
    layout, _ = _prepare(settings, git_path)
    with pytest.raises(github_sim.GithubSimError, match="n'a pas d'artefact construit"):
        github_sim.deploy_candidate(layout, TAG)
    github_sim.start_build(layout, github_sim.build_candidate(*_git_of(settings, git_path, layout)))
    with pytest.raises(github_sim.GithubSimError, match="n'a pas d'artefact construit"):
        github_sim.deploy_candidate(layout, TAG)  # build en cours
    assert github_sim.load(layout).deliveries.environments.staging.serving is None


def _git_of(settings: Settings, git_path: Path, layout: Layout) -> tuple[Git, Layout, str]:
    return Git.for_workspace(git_path, layout.root, settings), layout, TAG


def test_approbation_une_demande_par_version_et_par_tag(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path, CHANGES)
    written = github_sim.request_approval(layout, TAG, LEARNER_NAME)
    assert [(e.n, e.author, e.action) for e in written] == [
        (1, LEARNER_NAME, "requested"),
        (2, PERSONAS["release_manager"].name, "changes_requested"),
    ]
    assert written[1].body == "Il manque la note de version."
    release = _release(layout)
    assert release.approvals() == 0 and release.approval_requested()
    with pytest.raises(github_sim.GithubSimError, match="déjà été demandée"):
        github_sim.approval_request_candidate(layout, TAG)
    state = github_sim.load(layout)
    assert [f.head_sha for f in state.reactions[0].fired] == [
        release.commit_sha
    ]  # une fois par tag


def test_une_approbation_vaut_pour_un_tag(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path)
    github_sim.approve(layout, TAG, "Alix Morel")
    release = _release(layout)
    assert release.approvals() == 1
    # Une nouvelle version n'hérite pas de l'approbation de la précédente.
    other = release.model_copy(update={"tag": "v1.3.0", "reviews": []})
    assert other.approvals() == 0
    # Une approbation puis des modifications demandées par le même auteur : plus approuvée.
    state = github_sim.load(layout)
    entry = release.model_copy(
        update={
            "reviews": [
                *release.reviews,
                release.reviews[0].model_copy(update={"n": 2, "action": "changes_requested"}),
            ]
        }
    )
    assert entry.approvals() == 0
    assert state.deliveries.approvals_required == 1


def test_un_scenario_declare_la_reaction_et_refuse_ce_qui_n_a_pas_de_sens() -> None:
    reaction = OPS["colleague_reaction"].args
    ok = reaction.model_validate(
        {
            "op": "colleague_reaction",
            "trigger": "delivery_approval_requested",
            "reviews": [{"state": "approved"}],
        }
    )
    assert ok.author is None  # le responsable de livraison par défaut (voir l'op)
    for bad in (
        {"reviews": [{"state": "commented"}]},
        {"reviews": [{"state": "approved"}], "head": "feature"},
        {"reviews": [{"state": "approved"}], "otherwise": [{"state": "approved"}]},
    ):
        with pytest.raises(ValidationError):
            reaction.model_validate(
                {"op": "colleague_reaction", "trigger": "delivery_approval_requested", **bad}
            )
    assert Reaction.model_fields["trigger"].annotation is not None


# --- Intentions : refus 409, sans rien écrire -------------------------------------------------


def test_les_intentions_refusent_en_409_avec_le_texte_du_github_simule(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path)
    manager = _manager(settings, git_path)
    try:
        engine = manager.get(WS)
        with pytest.raises(OperationRefused) as caught:
            build_operation(engine, "delivery_promote", {"tag": TAG})
        assert caught.value.reason_text == (
            "Promotion refusée par le GitHub simulé : staging ne sert aucune version."
        )
        github_sim.deploy(layout, TAG)
        github_sim.record_probe(layout, "staging", TAG, "success")
        with pytest.raises(OperationRefused) as caught:
            build_operation(engine, "delivery_promote", {"tag": TAG})
        assert caught.value.reason_text == (
            "Promotion refusée par le GitHub simulé : approbation de livraison 0 sur 1."
        )
        with pytest.raises(OperationRefused, match="n'a pas d'artefact construit"):
            build_operation(engine, "delivery_deploy", {"tag": "v9.9.9"})
        with pytest.raises(OperationRefused):
            build_operation(engine, "delivery_deploy", {"tag": "--force"})  # corps invalide
        with pytest.raises(OperationRefused):
            build_operation(engine, "delivery_approve", {"tag": TAG})  # aucune telle intention
    finally:
        manager.close()
    assert github_sim.load(layout).deliveries.environments.prod.serving is None


# --- Sonde réelle (Python de cache/venv/) ------------------------------------------------------


def test_sonde_reelle_reponse_et_aucun_processus_restant(
    probe_settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(probe_settings, git_path, tmp_path)
    _make_venv(layout, probe_settings)
    handles: list = []
    env, result = delivery.serve_release(
        layout, probe_settings, TAG, "deploy", on_start=handles.append
    )
    assert env == "staging" and result.state == "success" and result.exit_code == 0
    assert result.output.strip() == "inventory répond (staging)."
    staging = github_sim.load(layout).deliveries.environments.staging
    assert staging.serving == TAG
    assert [(e.tag, e.action, e.retired) for e in staging.history] == [(TAG, "deploy", False)]
    assert staging.probe is not None
    assert (staging.probe.tag, staging.probe.state) == (TAG, "success")
    assert staging.probe.output == result.output
    assert staging.probe.duration_ms is not None and staging.probe.duration_ms >= 0
    # Aucun processus ni port restant : la sonde est finie et son arbre arrêté.
    assert len(handles) == 1 and handles[0].returncode == 0
    assert handles[0].tree_stopped is True
    assert github_sim.load(layout).deliveries.environments.prod.serving is None


def test_sonde_en_echec_garde_la_sortie_et_ne_vaut_que_pour_prod(
    probe_settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(probe_settings, git_path, tmp_path, fail="prod")
    _make_venv(layout, probe_settings)
    github_sim.approve(layout, TAG, PERSONAS["release_manager"].name)
    _, staging = delivery.serve_release(layout, probe_settings, TAG, "deploy")
    assert staging.state == "success"  # défaillante avec INVENTORY_ENV=prod seulement
    env, prod = delivery.serve_release(layout, probe_settings, TAG, "promote")
    assert env == "prod" and prod.state == "failure" and prod.exit_code == 1
    assert "inventory ne répond pas : prod" in prod.output
    environments = github_sim.load(layout).deliveries.environments
    assert environments.prod.serving == TAG  # servie quand même : c'est la sonde qui le dit
    assert environments.prod.probe is not None and environments.prod.probe.state == "failure"
    assert [e.action for e in environments.prod.history] == ["promote"]


def test_sonde_au_delai_est_une_erreur_et_l_arbre_est_arrete(
    probe_settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    short = probe_settings.model_copy(update={"delivery_probe_timeout_s": 1.0})
    layout, _ = _built(short, git_path, tmp_path, sleep=30)
    _make_venv(layout, short)
    handles: list = []
    _, result = delivery.serve_release(layout, short, TAG, "deploy", on_start=handles.append)
    assert result.state == "error"
    assert "n'a pas fini en 1 s et a été arrêtée" in result.output
    assert "Ce n'est pas un défaut de votre code." in result.output
    assert handles[0].returncode is not None  # le processus ne tourne plus
    probe = github_sim.load(layout).deliveries.environments.staging.probe
    assert probe is not None and probe.state == "error"


def test_sans_environnement_d_exercice_la_sonde_est_une_erreur_de_l_outil(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path)
    assert toolrun.venv_python(toolrun.venv_dir(layout.root)) is None
    _, result = delivery.serve_release(layout, settings, TAG, "deploy")
    assert result.state == "error" and "Ce n'est pas un défaut de votre code." in result.output
    probe = github_sim.load(layout).deliveries.environments.staging.probe
    assert probe is not None and probe.state == "error"


def test_une_exception_pendant_la_sonde_laisse_un_verdict(
    settings: Settings, git_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, _ = _built(settings, git_path, tmp_path)

    def broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("panne imprévue")

    monkeypatch.setattr(delivery, "run_probe", broken)
    with pytest.raises(RuntimeError):
        delivery.serve_release(layout, settings, TAG, "deploy")
    staging = github_sim.load(layout).deliveries.environments.staging
    assert staging.serving == TAG and staging.probe is not None
    assert staging.probe.state == "error" and "interrompue" in staging.probe.output


# --- Les quatre critères d'acceptation, par les intentions -----------------------------------


def _states(events: list, element: str) -> list[str]:
    return [
        e.payload["state"]
        for e in events
        if e.kind == Kind.DELIVERY_UPDATED and e.payload["element_id"] == element
    ]


def _texts(events: list) -> list[str]:
    return [e.payload.get("text", "") for e in events if e.kind == Kind.TERMINAL_OUTPUT]


def test_critere_1_deployer_en_staging_affiche_la_version_et_la_sonde(
    probe_settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(probe_settings, git_path, tmp_path)
    _make_venv(layout, probe_settings)
    manager = _manager(probe_settings, git_path)
    events: list = []
    try:
        engine = manager.get(WS)
        manager.events(WS).attach(None, events.append)
        before = _remote(probe_settings, git_path, layout)
        op = build_operation(engine, "delivery_deploy", {"tag": TAG})
        assert engine.submit(op).result(WAIT).code == 0
    finally:
        manager.close()
    assert _states(events, "env:staging") == ["serving", "success"]
    assert "Staging sert v1.2.0. Sonde : répond." in _texts(events)
    after = _remote(probe_settings, git_path, layout)
    card = after["delivery"]["staging"]
    assert (card["element_id"], card["title_text"], card["serving"]) == (
        "env:staging",
        "Staging",
        TAG,
    )
    probe = card["probe"]
    assert (probe["state"], probe["state_text"]) == ("success", "Répond")
    assert probe["output_text"].strip() == "inventory répond (staging)."
    assert probe["duration_text"].endswith(" s")
    assert after["delivery"]["prod"]["serving_text"] == "Aucune version servie"
    # L'annonce `role="status"` : avant, rien ; après, l'une et l'autre phrases d'EXPERIENCE.md.
    from devsecops_dojo.contracts.remote import DeliveryView

    assert announce_delivery(
        DeliveryView.model_validate(before["delivery"]),
        DeliveryView.model_validate(after["delivery"]),
    ) == ("Staging sert v1.2.0. Sonde : répond.")
    # « Déployer en staging » n'est plus proposé une fois le verdict rendu.
    assert after["delivery"]["rows"][0]["artifact"]["can_deploy"] is False
    assert before["delivery"]["rows"][0]["artifact"]["can_deploy"] is True


def test_critere_2_promotion_sans_approbation_refusee_et_liee(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path)
    github_sim.deploy(layout, TAG)
    github_sim.record_probe(layout, "staging", TAG, "success", output="ok", duration_ms=5)
    gate = _remote(settings, git_path, layout)["delivery"]["promotion_gate"]
    assert gate["mergeable"] is False and gate["tag"] == TAG
    assert gate["label_text"] == "Promouvoir v1.2.0 vers la prod simulée"
    assert gate["reasons"] == [
        {"text": "Approbation de livraison : 0 sur 1.", "element_id": "artifact:v1.2.0"}
    ]
    assert gate["refusal_text"] == (
        "Promotion refusée par le GitHub simulé : approbation de livraison 0 sur 1."
    )
    assert gate["open_text"] == ""
    manager = _manager(settings, git_path)
    try:
        with pytest.raises(OperationRefused) as caught:
            build_operation(manager.get(WS), "delivery_promote", {"tag": TAG})
    finally:
        manager.close()
    assert caught.value.reason_text == gate["refusal_text"]
    assert github_sim.load(layout).deliveries.environments.prod.serving is None


def test_critere_3_version_approuvee_dont_la_sonde_de_staging_echoue(
    probe_settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(probe_settings, git_path, tmp_path, fail="staging")
    _make_venv(layout, probe_settings)
    github_sim.approve(layout, TAG, PERSONAS["release_manager"].name)
    _, result = delivery.serve_release(layout, probe_settings, TAG, "deploy")
    assert result.state == "failure"
    gate = _remote(probe_settings, git_path, layout)["delivery"]["promotion_gate"]
    assert gate["reasons"] == [
        {"text": "La sonde de staging est en échec pour v1.2.0.", "element_id": "env:staging"}
    ]
    manager = _manager(probe_settings, git_path)
    try:
        with pytest.raises(OperationRefused) as caught:
            build_operation(manager.get(WS), "delivery_promote", {"tag": TAG})
    finally:
        manager.close()
    assert caught.value.reason_text == (
        "Promotion refusée par le GitHub simulé : la sonde de staging est en échec pour v1.2.0."
    )
    assert github_sim.load(layout).deliveries.environments.prod.serving is None


def test_critere_4_approbation_demandee_puis_promotion_reussie(
    probe_settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(probe_settings, git_path, tmp_path, APPROVAL)
    _make_venv(layout, probe_settings)
    manager = _manager(probe_settings, git_path)
    events: list = []
    try:
        engine = manager.get(WS)
        manager.events(WS).attach(None, events.append)
        for intent in ("delivery_deploy", "delivery_request_approval", "delivery_promote"):
            op = build_operation(engine, intent, {"tag": TAG})
            assert engine.submit(op).result(WAIT).code == 0, intent
        with pytest.raises(OperationRefused, match="la prod simulée sert déjà v1.2.0."):
            build_operation(engine, "delivery_promote", {"tag": TAG})
    finally:
        manager.close()
    release = _release(layout)
    assert [(e.n, e.action) for e in release.reviews] == [(1, "requested"), (2, "approved")]
    assert release.reviews[1].author == PERSONAS["release_manager"].name
    assert release.reviews[1].body == "Accord pour la livraison."
    environments = github_sim.load(layout).deliveries.environments
    assert environments.prod.serving == TAG
    assert [e.action for e in environments.prod.history] == ["promote"]
    assert environments.prod.probe is not None and environments.prod.probe.state == "success"
    assert environments.prod.probe.output.strip() == "inventory répond (prod)."
    texts = _texts(events)
    assert "Approbation de v1.2.0 demandée." in texts
    assert "La prod simulée sert v1.2.0. Sonde : répond." in texts
    assert _states(events, "env:prod") == ["serving", "success"]
    assert _states(events, "artifact:v1.2.0") == ["review"]
    # Preuve `evidence_seen{delivery-approval}` : à l'entrée de l'approbation au journal, une fois.
    assert _facts(probe_settings).count(BARRIER) == 1
    delivery_view = _remote(probe_settings, git_path, layout)["delivery"]
    log = delivery_view["review_log"]
    assert [e["element_id"] for e in log["entries"]] == ["approval:v1.2.0:1", "approval:v1.2.0:2"]
    assert [e["state"] for e in log["entries"]] == ["requested", "approved"]
    assert log["counter_text"] == "Approbations : 1 sur 1" and log["can_request"] is False
    assert delivery_view["prod"]["probe"]["state_text"] == "Répond"
    assert (
        delivery_view["promotion_gate"]["reasons"][0]["text"] == "La prod simulée sert déjà v1.2.0."
    )


def test_le_gate_s_ouvre_quand_l_approbation_et_la_sonde_sont_la(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path, APPROVAL)
    github_sim.deploy(layout, TAG)
    github_sim.record_probe(layout, "staging", TAG, "success")
    before = _remote(settings, git_path, layout)["delivery"]
    assert before["review_log"]["can_request"] is True
    assert before["promotion_gate"]["mergeable"] is False
    github_sim.request_approval(layout, TAG, LEARNER_NAME)
    gate = _remote(settings, git_path, layout)["delivery"]["promotion_gate"]
    assert gate["mergeable"] is True and gate["reasons"] == [] and gate["refusal_text"] == ""
    assert gate["open_text"] == "✓ Approuvée · sonde de staging : répond"
    assert github_sim.promote_candidate(layout, TAG).tag == TAG


def test_demander_l_approbation_sans_reaction_ne_repond_rien(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path)
    manager = _manager(settings, git_path)
    events: list = []
    try:
        engine = manager.get(WS)
        manager.events(WS).attach(None, events.append)
        op = build_operation(engine, "delivery_request_approval", {"tag": TAG})
        assert engine.submit(op).result(WAIT).code == 0
        with pytest.raises(OperationRefused, match="a déjà été demandée"):
            build_operation(engine, "delivery_request_approval", {"tag": TAG})
    finally:
        manager.close()
    assert [e.action for e in _release(layout).reviews] == ["requested"]
    assert BARRIER not in _facts(settings)  # rien n'est approuvé : pas de preuve
    with pytest.raises(OperationRefused, match="n'a pas d'artefact construit"):
        manager = _manager(settings, git_path)
        try:
            build_operation(manager.get(WS), "delivery_request_approval", {"tag": "v9.9.9"})
        finally:
            manager.close()


def test_approbation_du_setup_prouvee_a_la_premiere_promotion(
    probe_settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(probe_settings, git_path, tmp_path)
    _make_venv(layout, probe_settings)
    github_sim.approve(layout, TAG, PERSONAS["release_manager"].name)
    assert github_sim.approval_came_from_setup(_release(layout)) is True
    manager = _manager(probe_settings, git_path)
    try:
        engine = manager.get(WS)
        op = build_operation(engine, "delivery_deploy", {"tag": TAG})
        assert engine.submit(op).result(WAIT).code == 0
        assert BARRIER not in _facts(probe_settings)  # le déploiement ne prouve pas l'approbation
        op = build_operation(engine, "delivery_promote", {"tag": TAG})
        assert engine.submit(op).result(WAIT).code == 0
    finally:
        manager.close()
    assert _facts(probe_settings).count(BARRIER) == 1


# --- Ops de setup ----------------------------------------------------------------------------


def test_ops_de_setup_enregistrees_et_validees() -> None:
    assert {"deploy_release", "approve_delivery"} <= set(OPS)
    deploy = OPS["deploy_release"].args
    ok = deploy.model_validate({"op": "deploy_release", "tag": TAG, "env": "staging"})
    assert (ok.action, ok.expect) == ("deploy", "any")
    for bad in (
        {"tag": TAG, "env": "dev"},
        {"tag": TAG, "env": "staging", "action": "rollback"},
        {"tag": "--force", "env": "staging"},
        {"tag": TAG, "env": "staging", "inconnu": 1},
    ):
        with pytest.raises(ValidationError):
            deploy.model_validate({"op": "deploy_release", **bad})
    approve = OPS["approve_delivery"].args
    assert (
        approve.model_validate({"op": "approve_delivery", "tag": TAG}).author == "release_manager"
    )
    with pytest.raises(ValidationError):  # l'apprenant n'approuve pas sa propre livraison
        approve.model_validate({"op": "approve_delivery", "tag": TAG, "author": "learner"})


def test_op_approve_delivery_ecrit_l_approbation_et_rend_son_element(
    settings: Settings, git_path: Path
) -> None:
    extra = (
        TAGGED.replace("    as: release\n", "")
        + "  - op: approve_delivery\n    tag: v1.2.0\n    as: approbation\n"
    )
    with pytest.raises(SetupError, match="n'a pas d'artefact construit"):
        prepare_workspace(_loaded(extra), "no_ai", settings=settings, git_path=git_path)


def test_op_approve_delivery_apres_un_build(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path)
    ctx = SetupContext(layout=layout, git=Git.for_workspace(git_path, layout.root, settings))
    args = OPS["approve_delivery"].args.model_validate(
        {"op": "approve_delivery", "tag": TAG, "author": "reviewer", "body": "Vu."}
    )
    assert OPS["approve_delivery"].apply(args, ctx) == "approval:v1.2.0:1"
    entry = _release(layout).reviews[0]
    assert (entry.author, entry.action, entry.body) == (
        PERSONAS["reviewer"].name,
        "approved",
        "Vu.",
    )
    assert _release(layout).approvals() == 1


def test_op_deploy_release_refuse_une_version_non_construite(
    settings: Settings, git_path: Path
) -> None:
    extra = TAGGED + "  - op: deploy_release\n    tag: v1.2.0\n    env: staging\n"
    with pytest.raises(SetupError, match="est refusé"):
        prepare_workspace(_loaded(extra), "no_ai", settings=settings, git_path=git_path)


def test_op_deploy_release_exige_l_environnement_de_l_action(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path)
    ctx = SetupContext(
        layout=layout, git=Git.for_workspace(git_path, layout.root, settings), settings=settings
    )
    args = OPS["deploy_release"].args.model_validate(
        {"op": "deploy_release", "tag": TAG, "env": "prod", "action": "deploy"}
    )
    with pytest.raises(SetupError, match="vise l'environnement « staging »"):
        OPS["deploy_release"].apply(args, ctx)


def test_op_deploy_release_lance_la_sonde_et_verifie_le_verdict(
    probe_settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(probe_settings, git_path, tmp_path, fail="prod")
    _make_venv(layout, probe_settings)
    ctx = SetupContext(
        layout=layout,
        git=Git.for_workspace(git_path, layout.root, probe_settings),
        settings=probe_settings,
    )
    spec = OPS["deploy_release"]

    def run(**fields: object) -> str:
        args = spec.args.model_validate({"op": "deploy_release", "tag": TAG, **fields})
        return spec.apply(args, ctx)

    assert run(env="staging", expect="success") == "env:staging"
    github_sim.approve(layout, TAG, PERSONAS["release_manager"].name)
    with pytest.raises(SetupError, match="a donné « failure » au lieu de « success »"):
        run(env="prod", action="promote", expect="success")
    prod = github_sim.load(layout).deliveries.environments.prod
    assert prod.serving == TAG and prod.probe is not None and prod.probe.state == "failure"


# --- Étape delivery_state --------------------------------------------------------------------


def _step(**fields: object) -> delivery_state.Args:
    return delivery_state.Args(
        type="delivery_state",
        step_id="essai",
        title_text="t",
        instruction_text="i",
        explanation_text="e",
        **fields,  # type: ignore[arg-type]
    )


def _status(layout: Layout | None, **fields: object) -> str:
    return delivery_state.check(None, StepContext(step=_step(**fields), layout=layout)).status


def test_l_etape_delivery_state_est_enregistree_et_valide_ses_champs() -> None:
    assert STEP_TYPES["delivery_state"].args is delivery_state.Args
    for bad in (
        {},  # rien à vérifier
        {"built": "success"},  # sans tag
        {"approved": True},  # sans tag
        {"serving": TAG},  # sans env
        {"probe": "success"},  # sans env
        {"tag": TAG, "built": "pret"},
        {"env": "dev", "serving": TAG},
    ):
        with pytest.raises(ValidationError):
            _step(**bad)


def test_delivery_state_valide_au_chargement_du_scenario() -> None:
    from devsecops_dojo.scenarios.loader import parse_scenario

    def text(step: str) -> str:
        return (
            SCENARIO.format(extra=TAGGED)
            + "steps:\n  - step_id: promouvoir\n    type: delivery_state\n"
            "    title_text: Promouvoir\n    instruction_text: i\n    explanation_text: e\n" + step
        )

    good = parse_scenario(text("    tag: v1.2.0\n    built: success\n"), "livraison.A.yaml")
    assert good.steps[0].built == "success"
    with pytest.raises(ScenarioError):
        parse_scenario(text("    built: success\n"), "livraison.A.yaml")


def test_delivery_state_ne_juge_que_les_champs_fournis(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path)
    assert _status(layout, tag=TAG, built="success") == "passed"
    assert _status(layout, tag=TAG, built="failure") == "pending"
    assert _status(layout, tag="v9.9.9", built="success") == "pending"
    assert _status(layout, env="staging", serving=TAG) == "pending"  # rien n'est servi
    assert _status(layout, tag=TAG, approved=False) == "passed"
    github_sim.deploy(layout, TAG)
    assert _status(layout, env="staging", serving=TAG) == "passed"
    assert _status(layout, env="prod", serving=TAG) == "pending"
    assert _status(layout, env="staging", probe="success") == "pending"  # pas encore de sonde
    github_sim.record_probe(layout, "staging", TAG, "failure")
    assert _status(layout, env="staging", probe="failure") == "passed"
    assert _status(layout, env="staging", serving=TAG, probe="success") == "pending"
    # Plusieurs champs : tous doivent correspondre.
    assert _status(
        layout, tag=TAG, built="success", env="staging", serving=TAG, probe="failure"
    ) == ("passed")
    assert _status(layout, tag=TAG, approved=True) == "pending"
    github_sim.approve(layout, TAG, "Alix Morel")
    assert _status(layout, tag=TAG, approved=True) == "passed"
    assert _status(layout, tag=TAG, approved=False) == "pending"


def test_delivery_state_sans_espace_ou_avec_un_etat_illisible_reste_en_attente(
    tmp_path: Path,
) -> None:
    assert _status(None, tag=TAG, built="success") == "pending"
    layout = Layout(tmp_path / "ws")
    layout.root.mkdir()
    layout.github_json.write_text("{pas du json", encoding="utf-8")
    assert _status(layout, tag=TAG, built="success") == "pending"


# --- Instantanés (AD-6) : la restauration rend aussi les environnements et artifacts/ ----------


def test_la_restauration_rend_environnements_approbations_et_artefacts(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    from devsecops_dojo.engine.snapshots import restore_snapshot, take_snapshot

    layout, git = _built(settings, git_path, tmp_path)
    github_sim.deploy(layout, TAG)
    github_sim.record_probe(layout, "staging", TAG, "success", output="ok", duration_ms=3)
    github_sim.approve(layout, TAG, "Alix Morel")
    kept = take_snapshot(layout, git, settings, reason="essai")
    github_sim.promote(layout, TAG)
    github_sim.record_probe(layout, "prod", TAG, "failure")
    assert github_sim.load(layout).deliveries.environments.prod.serving == TAG
    restore_snapshot(layout, git, settings, 0)  # fin du setup : aucune version construite
    state = github_sim.load(layout).deliveries
    assert state.releases == [] and state.environments.staging.serving is None
    assert not layout.artifacts.exists()
    restore_snapshot(layout, git, settings, kept.snapshot_id)
    deliveries = github_sim.load(layout).deliveries
    assert deliveries.environments.staging.serving == TAG
    assert deliveries.environments.staging.probe is not None
    assert deliveries.environments.staging.probe.state == "success"
    assert deliveries.environments.prod.serving is None  # la promotion d'après est défaite
    assert deliveries.release(TAG).approvals() == 1
    assert (layout.artifacts / TAG / "inventory-1.2.0-py3-none-any.whl").is_file()


def test_l_empreinte_ignore_sortie_et_duree_de_sonde(
    settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    layout, _ = _built(settings, git_path, tmp_path)
    github_sim.deploy(layout, TAG)
    github_sim.record_probe(layout, "staging", TAG, "success", output="a", duration_ms=1)
    first = github_sim.canonical_digest(layout)
    github_sim.record_probe(layout, "staging", TAG, "success", output="b", duration_ms=999)
    assert github_sim.canonical_digest(layout) == first
    github_sim.record_probe(layout, "staging", TAG, "failure", output="b", duration_ms=999)
    assert github_sim.canonical_digest(layout) != first  # le verdict, lui, compte


# --- De bout en bout, builds et sondes réels -----------------------------------------------------


@pytest.mark.slow
def test_de_bout_en_bout_roue_construite_puis_sondee_en_staging_et_en_prod(
    probe_settings: Settings, git_path: Path, tmp_path: Path
) -> None:
    """Build réel (`uv build`), puis la sonde réelle du gabarit (`inventory.health`) importée de
    la roue : staging répond, et la prod échoue seulement avec `INVENTORY_ENV=prod`."""
    failing = (
        "  - op: replace_in_file\n    path: src/inventory/health.py\n"
        "    old: |-\n"
        '      environment = os.environ.get("INVENTORY_ENV", "local")\n'
        "    new: |-\n"
        '      environment = os.environ.get("INVENTORY_ENV", "local")\n'
        '          if environment == "prod":\n'
        '              raise RuntimeError("réglage de prod absent")\n'
        "  - op: commit\n    message: Réglage de prod\n"
        "  - op: replace_in_file\n    path: pyproject.toml\n"
        "    old: 'version = \"1.2.0\"'\n    new: 'version = \"1.2.1\"'\n"
        "  - op: commit\n    message: Version 1.2.1\n"
        "  - op: push\n    branch: main\n"
        "  - op: tag\n    name: v1.2.1\n    push: true\n"
        "  - op: build_release\n    tag: v1.2.1\n"
    )
    extra = TAGGED + "  - op: build_release\n    tag: v1.2.0\n" + failing
    layout, _ = _prepare(probe_settings, git_path, extra)
    _make_venv(layout, probe_settings)
    github_sim.approve(layout, "v1.2.0", PERSONAS["release_manager"].name)
    github_sim.approve(layout, "v1.2.1", PERSONAS["release_manager"].name)
    good_env, good = delivery.serve_release(layout, probe_settings, "v1.2.0", "deploy")
    assert (good_env, good.state) == ("staging", "success")
    assert good.output.strip() == "inventory répond (staging)."
    _, promoted = delivery.serve_release(layout, probe_settings, "v1.2.0", "promote")
    assert promoted.state == "success" and promoted.output.strip() == "inventory répond (prod)."
    _, staged = delivery.serve_release(layout, probe_settings, "v1.2.1", "deploy")
    assert staged.state == "success", staged.output  # la version défaillante répond en staging...
    _, broken = delivery.serve_release(layout, probe_settings, "v1.2.1", "promote")
    assert broken.state == "failure"  # ... et échoue en prod, sortie à l'appui
    assert "réglage de prod absent" in broken.output
    environments = github_sim.load(layout).deliveries.environments
    assert [e.tag for e in environments.prod.history] == ["v1.2.0", "v1.2.1"]
    assert environments.staging.serving == "v1.2.1"


def test_fixture_de_scenario_valide_la_reaction_de_livraison() -> None:
    """Le scénario déclarant la réaction se charge, auteur par défaut : le responsable."""
    assert _loaded(TAGGED + APPROVAL).scenario.setup[-1].trigger == "delivery_approval_requested"


def test_la_reaction_de_livraison_ne_joue_pas_sur_une_pr_aux_checks_verts() -> None:
    # Une réaction `delivery_approval_requested` ne répond qu'à « Demander l'approbation » :
    # une PR dont les checks passent au vert ne reçoit rien du responsable de livraison.
    sha, base = "a" * 40, "b" * 40
    check = Check(job_id="tests", head_sha=sha, base_sha=base, state="success", required=True)
    pr = PullRequest(
        number=1, head="feature", base="main", head_sha=sha, base_sha=base, checks=[check]
    )
    reaction = Reaction(
        reaction_id=1,
        trigger="delivery_approval_requested",
        author=PERSONAS["release_manager"].name,
        reviews=[{"state": "approved"}],
    )
    state = GithubState(pulls=[pr], reactions=[reaction])
    reacted, touched = github_sim._react(state, opened=1, requested=1)
    assert touched == []
    assert reacted.pulls[0].reviews == []
    assert reacted.reactions[0].fired == []
    assert not github_sim.pending_request(state, pr)
