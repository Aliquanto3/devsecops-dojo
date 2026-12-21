# ruff: noqa: E501
"""Entretien RSSI (Story 11.3) : le scénario « Passer l'entretien RSSI », les alias dynamiques de
preuves, l'étape `tool_run`, la section « Savoir en parler » du catalogue et le bilan « Ouvrir la
fiche » (FR-34, AD-2, AD-7, AD-10, AD-14).

Les tests `slow` jouent le scénario de bout en bout sur un vrai git, un vrai `github.json` et le
vrai pipeline simulé ; seuls les outils (ruff, pytest, gitleaks… et le build d'uv) sont remplacés
par de petits Python, comme `test_stations_pr.py`."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
import yaml
from test_catalogue_dom import NODE
from test_catalogue_dom import _js as catalogue_js
from test_stations_pr import Box, Fakes, fakes, make_box  # noqa: F401 - fixtures partagées

from devsecops_dojo import github_sim, procs, toolrun
from devsecops_dojo.barriers import barrier_ids
from devsecops_dojo.config import Settings
from devsecops_dojo.contracts.github import Check, GithubState, PullRequest
from devsecops_dojo.engine import OperationRefused, designation, load_run
from devsecops_dojo.engine.runfile import save_run
from devsecops_dojo.projections import EXPLAIN_REFS
from devsecops_dojo.scenarios import (
    PERSONAS,
    ScenarioError,
    dynamic_alias,
    load_scenario,
    parse_scenario,
)
from devsecops_dojo.scenarios.steps import STEP_TYPES
from devsecops_dojo.scenarios.steps._base import StepContext
from devsecops_dojo.scenarios.steps.tool_run import TOOL_RUN_KEY, Args
from devsecops_dojo.terminal import tools
from devsecops_dojo.terminal.allowlist import get_allowlist
from devsecops_dojo.terminal.parse import Refused, ToolCommand, parse_line
from devsecops_dojo.web.catalogue import catalogue_body
from devsecops_dojo.wsfs import Layout

TRACKS = ("llm", "no_ai")
SCENARIO_ID = "entretien-rssi"
SHA_A, SHA_B = "a" * 40, "b" * 40
SCENARIO_PATH = Settings().scenarios_path() / f"{SCENARIO_ID}.A.yaml"


def _load():  # noqa: ANN202
    settings = Settings()
    return load_scenario(
        settings.scenarios_path() / f"{SCENARIO_ID}.A.yaml",
        settings,
        explain_keys=EXPLAIN_REFS,
        sheet_barriers=barrier_ids(settings),
    ).scenario


# ----------------------------------------------------------------------------- contenu
def test_le_scenario_est_complet_et_sans_avertissement() -> None:
    scenario = _load()
    assert (scenario.section, scenario.mode, scenario.pipeline) == ("savoir-en-parler", "A", True)
    assert sorted(scenario.tracks) == ["llm", "no_ai"] and scenario.sheet_link is True
    assert not scenario.authoring_warnings()
    kinds = [s.type for s in scenario.steps]
    # Préparation (push, PR, pipeline, gitleaks au terminal), puis les questions.
    assert kinds[:4] == ["repo_state", "pr_state", "pr_state", "tool_run"]
    assert set(kinds[4:]) == {"rssi_question"}
    assert next(s for s in scenario.steps if s.type == "tool_run").tool == "gitleaks"


def test_six_a_huit_questions_sur_des_barrieres_distinctes_de_la_fiche() -> None:
    scenario = _load()
    questions = [s for s in scenario.steps if s.type == "rssi_question"]
    barriers = [q.barrier_id for q in questions]
    assert 6 <= len(questions) <= 8
    assert len(set(barriers)) == len(barriers)
    assert set(barriers) <= barrier_ids(Settings())
    secret = next(q for q in questions if q.barrier_id == "secret-scan")
    assert secret.question_text == "Qu'est-ce qui empêche une clé d'API d'arriver sur `main` ?"
    for q in questions:
        # Des mauvaises réponses réalistes : au moins deux, une seule juste.
        assert len(q.choices) >= 3 and sum(c.correct for c in q.choices) == 1, q.step_id


def test_le_setup_pose_tag_build_et_approbation_sans_lancer_le_pipeline() -> None:
    scenario = _load()
    ops = [op.op for op in scenario.setup]
    # AD-7 : aucune op ne lance `ci` hors build de la version ; ni PR ni check au setup.
    assert {"open_pr", "deploy_release"}.isdisjoint(ops)
    assert ops.index("install_hooks") < ops.index("tag") < ops.index("build_release")
    assert ops.index("build_release") < ops.index("approve_delivery")
    tag = next(op for op in scenario.setup if op.op == "tag")
    assert (tag.name, tag.annotated, tag.push) == ("v1.0.0", True, True)
    approval = next(op for op in scenario.setup if op.op == "approve_delivery")
    assert (approval.tag, approval.author) == ("v1.0.0", "release_manager")
    assert ops.index("install_hooks") < ops.index("set_protection")


def test_les_preuves_sont_des_alias_dynamiques_ou_des_litteraux_du_setup() -> None:
    for step in _load().steps:
        if step.type != "rssi_question":
            continue
        for answer in step.proof.answers:
            if answer.startswith("@") and dynamic_alias.is_dynamic(answer[1:]):
                assert dynamic_alias.split(answer[1:]) is not None, answer
            else:
                assert answer in ("tag:v1.0.0", "@version"), answer


# ------------------------------------------------------------------- alias dynamiques
@pytest.mark.parametrize(
    ("alias", "expected"),
    [
        ("check:gitleaks", ("check", "gitleaks")),
        ("check:pip_audit", ("check", "pip_audit")),
        ("check-output:quality_gate", ("check-output", "quality_gate")),
        ("output:gitleaks", ("output", "gitleaks")),
        ("check:", None),
        ("check:Gitleaks", None),
        ("check:a-b", None),
        ("checks:gitleaks", None),
        ("sortie:gitleaks", None),
        ("output:", None),
        ("a:b:c", None),
    ],
)
def test_forme_des_alias_dynamiques(alias: str, expected: tuple[str, str] | None) -> None:
    assert dynamic_alias.is_dynamic(alias)
    assert dynamic_alias.split(alias) == expected


QUESTION = """\
schema_version: 1
scenario_id: essai-alias
mode: A
title_text: Essai
catalogue: false
tracks: [no_ai]
setup:
  - op: write_file
    path: a.txt
    content: "x\\n"
  - op: commit
    message: Premier
    as: premier
steps:
  - step_id: preuve
    type: rssi_question
    barrier_id: secret-scan
    title_text: T
    instruction_text: I
    explanation_text: E
    question_text: Q ?
    choices:
      - {{choice_id: oui, answer_text: Oui, correct: true}}
      - {{choice_id: non, answer_text: Non}}
    accept: [check, output, commit]
    proof:
      answers: [{answers}]
      primary: "{primary}"
"""


def _question(answers: str, primary: str) -> str:
    return QUESTION.format(answers=answers, primary=primary)


def test_le_lint_accepte_les_formes_connues_et_les_alias_du_setup() -> None:
    parse_scenario(
        _question('"@check:gitleaks", "@output:gitleaks", "@premier"', "@check:gitleaks"),
        "essai-alias.A.yaml",
    )


@pytest.mark.parametrize(
    "alias", ["@checks:gitleaks", "@check:", "@output:Gitleaks", "@sortie:x:y"]
)
def test_le_lint_refuse_une_forme_inconnue(alias: str) -> None:
    with pytest.raises(ScenarioError) as info:
        parse_scenario(_question(f'"{alias}"', alias), "essai-alias.A.yaml")
    messages = {e.field: e.message for e in info.value.errors}
    expected = dynamic_alias.unknown_form_text(alias[1:])
    assert expected in messages.values()
    assert (
        "formes dynamiques admises : @check:<nom>, @check-output:<nom>, @output:<nom>" in expected
    )


def test_un_alias_de_setup_manquant_reste_refuse() -> None:
    with pytest.raises(ScenarioError) as info:
        parse_scenario(_question('"@fantome"', "@fantome"), "essai-alias.A.yaml")
    assert "l'alias « @fantome » n'est défini par aucune op du setup" in " ".join(
        e.message for e in info.value.errors
    )


def _layout(tmp_path: Path) -> Layout:
    layout = Layout.for_scenario(tmp_path / "ws", "no_ai", "essai", "A")
    save_run(layout, {"scenario_id": "essai", "mode": "A", "step_id": "preuve", "aliases": {}})
    return layout


def _pull(number: int, state: str, head: str, jobs: dict[str, str]) -> PullRequest:
    return PullRequest(
        number=number,
        head="f",
        base="main",
        state=state,  # type: ignore[arg-type]
        head_sha=head,
        base_sha=SHA_B,
        checks=[
            Check(job_id=job, head_sha=sha, base_sha=SHA_B, state="success")
            for job, sha in jobs.items()
        ],
    )


def test_resolution_du_check_sur_la_tete_de_la_pr_ouverte(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    github_sim._save(
        layout,
        GithubState(
            pulls=[
                _pull(1, "merged", SHA_B, {"ruff": SHA_B}),
                # PR ouverte : `ruff` a un résultat de l'ancien commit, `pytest` de la tête.
                _pull(2, "open", SHA_A, {"ruff": SHA_B, "pytest": SHA_A}),
            ],
            next_number=3,
        ),
    )
    resolve = designation.dynamic_resolver(layout)
    assert resolve("check:pytest") == f"check:2:pytest:{SHA_A}"
    assert resolve("check-output:pytest") == f"output:check-2-pytest-{SHA_A}"
    assert resolve("check:ruff") == ""  # résultat d'un commit périmé : rien à désigner
    assert resolve("check:bandit") == ""  # check absent
    assert resolve("check:Mal-forme") == ""


def test_resolution_sans_pr_ni_sortie(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    resolve = designation.dynamic_resolver(layout)
    assert resolve("check:pytest") == ""
    assert resolve("output:gitleaks") == ""


def test_la_derniere_sortie_de_l_outil_est_retenue(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    designation.remember_output(layout, "gitleaks", "op-un")
    designation.remember_output(layout, "ruff", "op-ruff")
    designation.remember_output(layout, "gitleaks", "op-deux")
    assert load_run(layout)[designation.OUTPUTS_KEY] == {"gitleaks": "op-deux", "ruff": "op-ruff"}
    assert load_run(layout)["step_id"] == "preuve"  # le reste de run.json est gardé
    resolve = designation.dynamic_resolver(layout)
    assert resolve("output:gitleaks") == "output:op-deux"
    assert resolve("output:pytest") == ""


def test_un_alias_dynamique_sans_resolveur_ne_designe_rien() -> None:
    step = parse_scenario(
        _question('"@check:gitleaks", "@premier"', "@check:gitleaks"), "essai-alias.A.yaml"
    ).steps[0]
    commit = "commit:" + SHA_A
    # Sans résolveur la preuve principale est absente : refus plutôt qu'une bonne réponse vide.
    with pytest.raises(designation.OperationRefused):
        designation.correct(step, {"premier": commit}, ["check:1:gitleaks:" + SHA_A], None)
    right = f"check:1:gitleaks:{SHA_A}"
    mark = designation.correct_rssi(
        step, {"premier": commit}, "oui", [right], None, lambda alias: right
    )
    assert mark.correct is True
    wrong = designation.correct_rssi(
        step, {"premier": commit}, "oui", ["check:1:ruff:" + SHA_A], None, lambda alias: right
    )
    assert wrong.correct is False
    assert wrong.slots[0].expected_element_id == right


# --------------------------------------------------------------------------- tool_run
def _tool_step() -> Args:
    return Args(
        step_id="lancer",
        type="tool_run",
        tool="gitleaks",
        title_text="T",
        instruction_text="I",
        explanation_text="E",
    )


def test_tool_run_ne_se_valide_que_par_le_lancement_de_l_outil() -> None:
    assert "tool_run" in STEP_TYPES

    def verdict(**data) -> str:
        return STEP_TYPES["tool_run"].check(None, StepContext(step=_tool_step(), data=data)).status

    assert verdict() == "pending"
    assert verdict(**{TOOL_RUN_KEY: "ruff"}) == "pending"
    assert verdict(**{TOOL_RUN_KEY: "gitleaks"}) == "passed"


def test_la_liste_blanche_accepte_gitleaks_dir_et_refuse_le_reste() -> None:
    allow = get_allowlist(Settings())
    command = parse_line("gitleaks dir .", allow)
    assert isinstance(command, ToolCommand)
    assert (command.name, command.args, command.barrier_id) == (
        "gitleaks",
        ("dir", "."),
        "secret-scan",
    )
    assert not command.write
    assert isinstance(parse_line("gitleaks dir --no-banner --redact .", allow), ToolCommand)
    for line, needle in [
        ("gitleaks", "attend une sous-commande parmi : dir"),
        ("gitleaks git .", "attend une sous-commande parmi : dir"),
        ("gitleaks dir --config evil.toml .", "L'option « --config » n'est pas acceptée"),
        ("gitleaks dir --report-path x.json .", "L'option « --report-path » n'est pas acceptée"),
        ("gitleaks dir /etc", "n'est pas un chemin du dépôt"),
    ]:
        with pytest.raises(Refused) as refused:
            parse_line(line, allow)
        assert needle in refused.value.text, line


def test_tool_run_exige_l_outil_dans_tools() -> None:
    text = SCENARIO_PATH.read_text("utf-8").replace("tools: [git, gitleaks]", "tools: [git]")
    with pytest.raises(ScenarioError) as info:
        parse_scenario(text, SCENARIO_PATH.name)
    assert any(
        "l'outil « gitleaks » n'est pas déclaré dans `tools`" in e.message
        for e in info.value.errors
    )


def test_gitleaks_au_terminal_garde_les_regles_du_check() -> None:
    """Revue 11.3 : ni `.gitleaks.toml` du dépôt ni `gitleaks:allow` ne font taire le terminal."""
    settings = Settings()
    forced = tools.forced_args("gitleaks", settings)
    job = next(
        j
        for j in yaml.safe_load(settings.pipeline_path().read_text("utf-8"))["jobs"]
        if j["job_id"] == "gitleaks"
    )
    assert "--ignore-gitleaks-allow" in forced and "--ignore-gitleaks-allow" in job["human"]
    config = Path(forced[forced.index("--config") + 1])
    assert config.is_file() and config.name == "gitleaks.toml"
    assert tools.forced_args("ruff", settings) == []


# -------------------------------------------------------------------------- catalogue
def test_section_savoir_en_parler_visible_en_v0_3_seulement(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    before = catalogue_body(settings, "no_ai", "v0.2")
    assert "savoir-en-parler" not in [s["key"] for s in before["sections"]]
    # Le jalon courant reste v0.2 : sans jalon explicite, la section n'apparaît pas.
    assert "savoir-en-parler" not in [
        s["key"] for s in catalogue_body(settings, "no_ai")["sections"]
    ]
    after = catalogue_body(settings, "no_ai", "v0.3")
    keys = [s["key"] for s in after["sections"]]
    assert keys[-1] == "savoir-en-parler" and keys.index("stations") < keys.index(
        "savoir-en-parler"
    )
    section = after["sections"][-1]
    assert section["title"] == "Savoir en parler"
    assert [s["scenario_id"] for s in section["scenarios"]] == [SCENARIO_ID]
    (mode,) = section["scenarios"][0]["modes"]
    assert mode["workspace_id"] == "no_ai.entretien-rssi.A" and mode["state"] == "todo"
    # Vocabulaire et Fiche existent déjà dans l'en-tête : la section les relie, sans les déplacer.
    assert section["links"] == [
        {"label": "Vocabulaire", "path": "/vocabulaire"},
        {"label": "Fiche", "path": "/fiche"},
    ]
    assert [s["links"] for s in catalogue_body(settings, "llm", "v0.3")["sections"][-1:]][0]


def test_le_milestone_courant_n_est_pas_passe_a_v0_3() -> None:
    from devsecops_dojo.web.shell import CURRENT_MILESTONE

    assert CURRENT_MILESTONE == "v0.2"  # 11.5 le fait passer à v0.3


@pytest.mark.skipif(NODE is None, reason="Node absent : comportement JS non exécuté")
def test_rendu_de_la_section_et_de_ses_liens(tmp_path: Path) -> None:
    mode = {
        "mode": "A", "track": "no_ai", "workspace_id": "no_ai.entretien-rssi.A", "state": "todo",
        "state_text": "À faire", "detail_text": "", "available": True,
    }  # fmt: skip
    section = {
        "key": "savoir-en-parler", "title": "Savoir en parler", "subtitle": "Sous-titre.",
        "compact": True,
        "scenarios": [
            {"scenario_id": SCENARIO_ID, "title": "Passer l'entretien RSSI", "description": "Une phrase.",
             "station": None, "modes": [mode]}
        ],
        "links": [{"label": "Vocabulaire", "path": "/vocabulaire"}, {"label": "Fiche", "path": "/fiche"}],
    }  # fmt: skip
    out = catalogue_js(
        tmp_path,
        f"""
const opened = [];
renderCatalogue(main, {{ track: "no_ai", tracks, picker, sections: [{json.dumps(section)}] }}, async (s, m) => {{ opened.push([s.scenario_id, m.mode]); }});
$$(".station-card button[data-mode]")[0].dispatchEvent(makeEvent("click"));
console.log(JSON.stringify({{
  title: $(".catalogue-title").textContent,
  card: $(".station-card .scenario-card-title").textContent,
  level: $(".station-card .scenario-card-title").tagName.toLowerCase(),
  links: $$(".catalogue-links a").map((a) => [a.textContent, a.getAttribute("href")]),
  opened,
}}));
""",
    )
    assert out["title"] == "Savoir en parler" and out["card"] == "Passer l'entretien RSSI"
    assert out["level"] == "h3"
    assert out["links"] == [["Vocabulaire", "/vocabulaire"], ["Fiche", "/fiche"]]
    assert out["opened"] == [[SCENARIO_ID, "A"]]


@pytest.mark.skipif(NODE is None, reason="Node absent : comportement JS non exécuté")
def test_le_bilan_propose_ouvrir_la_fiche_seulement_si_le_serveur_le_dit(tmp_path: Path) -> None:
    from test_summary_dom import _js as summary_js

    sheet = {"label_text": "Ouvrir la fiche", "path": "/fiche"}
    out = summary_js(
        tmp_path,
        f"""
mount({{ ...SUMMARY, score_text: "5 sur 7 du premier coup", sheet: {json.dumps(sheet)} }});
const link = $('.score-summary [data-action="sheet"]');
console.log(JSON.stringify({{ score: text(".score-summary-score"), label: link.textContent,
  href: link.getAttribute("href"), tag: link.tagName.toLowerCase() }}));
""",
    )
    assert out == {
        "score": "5 sur 7 du premier coup",
        "label": "Ouvrir la fiche",
        "href": "/fiche",
        "tag": "a",
    }
    absent = summary_js(
        tmp_path,
        """
mount(SUMMARY);
console.log(JSON.stringify({ none: $('.score-summary [data-action="sheet"]') === null }));
""",
    )
    assert absent == {"none": True}


# ------------------------------------------------------------------- de bout en bout
@pytest.fixture
def uv_build(monkeypatch: pytest.MonkeyPatch, fakes: Fakes):  # noqa: ANN201, F811
    """Le build d'`uv` (setup `build_release`) : une roue minimale écrite hors ligne."""
    fallback = toolrun.spawn_tool
    python = getattr(sys, "_base_executable", sys.executable)

    def spawn(tool_id, args, *, cwd, venv, timeout, settings=None):  # noqa: ANN001, ANN202
        args = list(args)
        if tool_id != "uv" or "--out-dir" not in args:
            return fallback(tool_id, args, cwd=cwd, venv=venv, timeout=timeout, settings=settings)
        wheel = Path(args[args.index("--out-dir") + 1]) / "inventory-1.0.0-py3-none-any.whl"
        script = (
            f"import zipfile; z = zipfile.ZipFile({str(wheel)!r}, 'w'); "
            "z.writestr('inventory/__init__.py', ''); z.close()"
        )
        return procs.spawn([python, "-c", script], env=dict(os.environ), cwd=cwd, timeout=timeout)

    monkeypatch.setattr(toolrun, "spawn_tool", spawn)
    monkeypatch.setattr(tools, "prepare_environment", lambda *a, **k: True)
    designation.register_intents()


def _checks(box: Box) -> dict[str, str]:
    return {c.job_id: c.element(1) for c in box.pr().checks}


def _answer(box: Box, step_id: str, choice: str, proof: str) -> dict:
    start = len(box.events)
    box.intent("answer_submit", slots=[proof], choice_id=choice, step_id=step_id)
    return next(e for e in box.events[start:] if e.kind == "answer_corrected").payload


@pytest.mark.slow
@pytest.mark.parametrize("track", TRACKS)
def test_l_entretien_de_la_preparation_au_bilan(uv_build, make_box, track: str) -> None:  # noqa: ANN001, F811
    box = make_box(SCENARIO_ID, track)
    layout = box.engine.layout
    # Le setup a posé le tag, le build et l'approbation, sans PR ni check (AD-7).
    state = github_sim.load(layout)
    assert state.pulls == []
    release = state.deliveries.release("v1.0.0")
    assert release is not None and release.build.state == "success"
    assert (
        release.approvals() == 1 and release.reviews[0].author == PERSONAS["release_manager"].name
    )
    assert "v1.0.0" in github_sim.origin_tags(box.git, layout)
    assert box.current() == "pousser_la_branche"

    # Préparation : push, PR (le pipeline tourne pour de vrai), gitleaks au terminal.
    box.line("git push -u origin test-quantite")
    assert box.current() == "ouvrir_la_pr"
    box.intent("pr_open", head="test-quantite")
    box.wait_step("lancer_gitleaks")
    assert {c.state for c in box.pr().checks} == {"success"}
    box.line("git status")  # une autre commande ne valide pas l'étape
    assert box.current() == "lancer_gitleaks"
    box.line("gitleaks dir .")
    assert box.current() == "cle_api_bloquee"
    assert "Tout est en ordre." in box.outputs()
    run = load_run(layout)
    output = f"output:{run[designation.OUTPUTS_KEY]['gitleaks']}"
    assert "secret-scan" in box.evidence()

    # Questions : chaque preuve se résout par alias sur l'état réel (check, sortie, tag).
    checks = _checks(box)
    first = _answer(box, "cle_api_bloquee", "gitleaks", output)  # la sortie du terminal
    assert (
        first["correct"] is True and first["slots"][0]["expected_element_id"] == checks["gitleaks"]
    )
    assert first["slots"][0]["equivalent"] is True
    assert _answer(box, "code_mal_forme", "ruff", checks["ruff"])["correct"] is True
    # Mauvaise réponse avec la bonne preuve : question échouée, preuve attendue montrée.
    wrong_choice = _answer(box, "comportement_casse", "ruff", checks["pytest"])
    assert wrong_choice["correct"] is False and wrong_choice["choice"]["correct"] is False
    assert wrong_choice["slots"][0]["correct"] is True
    # Bonne réponse avec la preuve d'un autre check : échouée, « ✓ Attendu » sur le bon.
    wrong_proof = _answer(box, "faille_dans_le_code", "bandit", checks["ruff"])
    assert wrong_proof["correct"] is False and wrong_proof["slots"][0]["correct"] is False
    assert wrong_proof["slots"][0]["expected_element_id"] == checks["bandit"]
    assert _answer(box, "dependance_vulnerable", "pip_audit", checks["pip_audit"])["correct"]
    assert _answer(box, "code_sans_test", "quality_gate", checks["quality_gate"])["correct"]
    assert box.current() == "version_livree"
    assert _answer(box, "version_livree", "tag_annote", "tag:v1.0.0")["correct"] is True

    # Bilan : « n sur m du premier coup » et « Ouvrir la fiche ».
    assert box.current() is None
    summary = box.engine.snapshot()["step_panel"]["summary"]
    assert summary["score_text"] == "5 sur 7 du premier coup"
    assert (summary["quiz_correct"], summary["quiz_total"]) == (5, 7)
    assert summary["sheet"] == {"label_text": "Ouvrir la fiche", "path": "/fiche"}


@pytest.mark.slow
def test_une_mauvaise_preuve_echoue_et_un_type_refuse_ne_consomme_pas_l_essai(
    uv_build,  # noqa: ANN001
    make_box,  # noqa: ANN001, F811
) -> None:
    box = make_box(SCENARIO_ID, "no_ai")
    box.line("git push -u origin test-quantite")
    box.intent("pr_open", head="test-quantite")
    box.wait_step("lancer_gitleaks")
    box.line("gitleaks dir .")
    checks = _checks(box)
    # Un tag n'est pas d'un type accepté pour cette barrière : refus, l'essai reste entier.
    with pytest.raises(OperationRefused) as refused:
        box.intent(
            "answer_submit", slots=["tag:v1.0.0"], choice_id="gitleaks", step_id="cle_api_bloquee"
        )
    assert refused.value.reason_text.startswith("Ce type d'élément n'est pas accepté ici")
    assert box.current() == "cle_api_bloquee"
    # Le check d'un autre outil est d'un type accepté, mais ce n'est pas la preuve de la barrière.
    payload = _answer(box, "cle_api_bloquee", "gitleaks", checks["ruff"])
    assert payload["correct"] is False
    assert payload["slots"][0]["expected_element_id"] == checks["gitleaks"]
    assert payload["slots"][0]["text"].startswith("Preuve : le check ruff de la PR 1 n'est pas")
