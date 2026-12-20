"""Question du RSSI (Story 11.2) : une réponse choisie et sa preuve désignée, corrigées côté
serveur en un seul essai (FR-34, AD-2, AD-7, AD-14, AD-17). Vrai git, file d'opérations."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from test_steps import WAIT, Box

from devsecops_dojo.barriers import barrier_ids
from devsecops_dojo.config import Settings
from devsecops_dojo.engine import (
    OperationRefused,
    WorkspaceManager,
    build_operation,
    designation,
    load_run,
)
from devsecops_dojo.engine.designation import (
    ALREADY_TEXT,
    MISSING_ANSWER_TEXT,
    NO_CHOICE_TEXT,
    UNKNOWN_CHOICE_TEXT,
    AnswerSubmit,
    _verify,
    describe,
)
from devsecops_dojo.events import Envelope, Kind
from devsecops_dojo.gitio import Git
from devsecops_dojo.progress.facts import ProgressStore
from devsecops_dojo.progress.summary import FIRST_ATTEMPT_STEP_TYPES
from devsecops_dojo.scenarios import ScenarioError, load_scenario, parse_scenario, scenario_files

SCENARIO = """\
schema_version: 1
scenario_id: rssi-essai
mode: A
title_text: Question du RSSI
catalogue: false
tracks: [llm, no_ai]
tools: [git]
setup:
  - op: write_file
    path: app.txt
    content: "v1\\n"
  - op: commit
    message: Ajoute l'application
    as: base
  - op: write_file
    path: app.txt
    content: "v2\\n"
  - op: commit
    message: Livre la version 1.0.0
    as: livre
steps:
  - step_id: version_livree
    type: rssi_question
    barrier_id: tag-semver
    title_text: Quelle version est livrée ?
    instruction_text: Choisissez une réponse et désignez sa preuve.
    explanation_text: Le tag annoté v1.0.0 nomme le commit livré.
    question_text: Comment savez-vous quelle version part en production ?
    choices:
      - choice_id: tag_annote
        answer_text: Le tag annoté v1.0.0, posé sur le commit livré
        correct: true
      - choice_id: branche_main
        answer_text: Le sommet de la branche main au moment de la livraison
      - choice_id: dernier_commit
        answer_text: Le dernier commit poussé, quel qu'il soit
    accept: [tag, commit]
    proof:
      answers: ["tag:v1.0.0", "@livre"]
      primary: "tag:v1.0.0"
  - step_id: suite
    type: repo_state
    title_text: Créer la branche fin
    instruction_text: Créez la branche `fin`.
    explanation_text: Fin.
    expect:
      branches:
        - name: fin
"""

RIGHT, WRONG = "tag_annote", "branche_main"


# ------------------------------------------------------------- YAML et lint
def test_le_yaml_declare_les_deux_cases_et_la_barriere() -> None:
    step = parse_scenario(SCENARIO, "rssi-essai.A.yaml").steps[0]
    assert step.type == "rssi_question" and step.barrier_id == "tag-semver"
    assert [c.choice_id for c in step.choices] == ["tag_annote", "branche_main", "dernier_commit"]
    assert step.accept == ["tag", "commit"]
    (slot,) = step.slots
    assert (slot.slot_id, slot.label_text) == ("proof", "Preuve")
    assert slot.answers == ["tag:v1.0.0", "@livre"] and slot.primary == "tag:v1.0.0"
    assert "rssi_question" in FIRST_ATTEMPT_STEP_TYPES


def _lint(text: str, **kwargs) -> dict[str, str]:
    with pytest.raises(ScenarioError) as info:
        parse_scenario(text, "rssi-essai.A.yaml", **kwargs)
    return {e.field: e.message for e in info.value.errors}


def test_lint_barriere_inconnue_de_barriers_yaml() -> None:
    known = barrier_ids(Settings())
    assert "tag-semver" in known
    parse_scenario(SCENARIO, "rssi-essai.A.yaml", sheet_barriers=known)
    text = SCENARIO.replace("barrier_id: tag-semver", "barrier_id: inventee")
    assert _lint(text, sheet_barriers=known) == {
        "steps[0].barrier_id": "barrière inconnue de barriers.yaml : « inventee »"
    }
    # Sans la liste des barrières, le lint de la fiche n'est pas fait (chargement à l'exécution).
    parse_scenario(text, "rssi-essai.A.yaml")
    snake = SCENARIO.replace("barrier_id: tag-semver", "barrier_id: tag_semver")
    assert "steps[0].barrier_id" in "".join(_lint(snake))


def test_lint_ensemble_de_preuves_vide_ou_incoherent() -> None:
    empty = SCENARIO.replace('answers: ["tag:v1.0.0", "@livre"]', "answers: []")
    assert any("steps[0].proof.answers" in f for f in _lint(empty))
    primary = SCENARIO.replace('primary: "tag:v1.0.0"', 'primary: "tag:v9.9.9"')
    assert any("`primary` doit figurer dans `answers`" in m for m in _lint(primary).values())
    alias = SCENARIO.replace('"@livre"]', '"@fantome"]')
    assert any("@fantome" in m for m in _lint(alias).values())


def test_lint_type_non_designable_comme_preuve() -> None:
    path = SCENARIO.replace("accept: [tag, commit]", "accept: [tag, path]")
    messages = " ".join(_lint(path).values())
    assert "type(s) non désignable(s) comme preuve : path" in messages
    outside = SCENARIO.replace("accept: [tag, commit]", "accept: [commit]")
    assert "« tag:v1.0.0 » n'est pas d'un type accepté" in " ".join(_lint(outside).values())
    for kind in ("output", "outline", "check", "review", "sbom", "tag", "commit"):
        parse_scenario(
            SCENARIO.replace("accept: [tag, commit]", f"accept: [tag, commit, {kind}]")
            if kind not in ("tag", "commit")
            else SCENARIO,
            "rssi-essai.A.yaml",
        )


def test_lint_une_seule_bonne_reponse_parmi_au_moins_deux() -> None:
    two = SCENARIO.replace(
        "      - choice_id: branche_main\n",
        "      - choice_id: branche_main\n        correct: true\n",
    )
    assert any("exactement une bonne réponse" in m for m in _lint(two).values())
    one = SCENARIO.replace(
        "      - choice_id: branche_main\n"
        "        answer_text: Le sommet de la branche main au moment de la livraison\n"
        "      - choice_id: dernier_commit\n"
        "        answer_text: Le dernier commit poussé, quel qu'il soit\n",
        "",
    )
    assert "steps[0].choices" in _lint(one)


def test_describe_nomme_les_preuves_du_rssi() -> None:
    sha = "a" * 40
    assert describe(f"check:2:gitleaks:{sha}", None) == "le check gitleaks de la PR 2"
    assert describe("review:1:2", None) == "l'entrée 2 du journal de revue de la PR 1"
    assert describe(f"output:check-1-bandit-{sha}", None) == "la sortie du check bandit de la PR 1"
    assert describe(f"outline:check-1-bandit-{sha}:3", None) == (
        "la ligne 3 de la sortie du check bandit de la PR 1"
    )
    assert describe(f"output:check-3-pip_audit-{sha}", None) == (
        "la sortie du check pip_audit de la PR 3"
    )
    assert describe(f"output:check-3-job-compose-{sha}", None) == (
        "la sortie du check job-compose de la PR 3"
    )
    assert describe("output:hook-pre-commit", None) == "la sortie d'outil"
    assert describe("sbom:pyyaml@5.3", None) == "le composant pyyaml@5.3"
    assert describe("tag:v1.0.0", None) == "le tag v1.0.0"


@pytest.mark.parametrize(
    ("choice", "proof", "correct", "summary"),
    [
        (RIGHT, "tag:v1.0.0", True, "Question réussie : la réponse est juste et la preuve"),
        (RIGHT, "tag:v0.9.0", False, "Question échouée : la réponse est juste, mais la preuve"),
        (WRONG, "tag:v1.0.0", False, "Question échouée : la preuve est juste, mais la réponse"),
        (WRONG, "tag:v0.9.0", False, "Question échouée : la réponse et la preuve sont fausses."),
    ],
)
def test_correction_rapide_reponse_et_preuve_les_quatre_cas(
    choice: str, proof: str, correct: bool, summary: str
) -> None:
    """Critère 3 sans vrai git : la correction serveur seule (la version `slow` couvre l'essai
    unique et le premier essai enregistré dans l'espace réel)."""
    step = parse_scenario(SCENARIO, "rssi-essai.A.yaml").steps[0]
    livre = "commit:" + "b" * 40
    payload = designation.correct_rssi(step, {"livre": livre}, choice, [proof], None)
    assert payload.correct is correct
    assert payload.summary_text.startswith(summary)
    assert payload.choice is not None
    assert payload.choice.correct is (choice == RIGHT)
    assert payload.choice.expected_choice_id == RIGHT
    (slot,) = payload.slots
    assert slot.correct is (proof == "tag:v1.0.0")
    assert slot.expected_element_id == "tag:v1.0.0"
    assert slot.accepted_element_ids == ["tag:v1.0.0", livre]
    # Une preuve équivalente de l'ensemble (le commit livré, par alias) réussit aussi.
    assert designation.correct_rssi(step, {"livre": livre}, RIGHT, [livre], None).correct


# --------------------------------------------------------- espace réel
@pytest.fixture
def make_box(tmp_path: Path, git_path: Path) -> Iterator:
    boxes: list[Box] = []
    designation.register_intents()

    def make() -> Box:
        content = tmp_path / "content"
        (content / "scenarios").mkdir(parents=True)
        path = content / "scenarios" / "rssi-essai.A.yaml"
        path.write_text(SCENARIO, encoding="utf-8", newline="\n")
        settings = Settings(data_dir=tmp_path / "data", content_dir=content)
        manager = WorkspaceManager(settings, git_path=git_path, watch=False)
        loaded = load_scenario(path, settings)
        events: list[Envelope] = []
        manager.events("llm.rssi-essai.A").attach(None, events.append)
        engine, setup = manager.create(loaded, "llm")
        setup.result(WAIT)
        git = Git.for_workspace(git_path, engine.layout.root, settings)
        box = Box(manager, engine, git, events, settings, path)
        box.run("tag", "-a", "v1.0.0", "-m", "Version 1.0.0")
        box.run("tag", "-a", "v0.9.0", "-m", "Version 0.9.0", "HEAD~1")
        boxes.append(box)
        return box

    yield make
    for box in boxes:
        box.manager.close()


def _commit(box: Box, subject: str) -> str:
    commits = box.engine.last_projection.views["repo"]["commits"]
    return "commit:" + next(c["sha"] for c in commits if c["subject"] == subject)


def _answer(box: Box, proof: str, choice: str | None) -> dict:
    start = len(box.events)
    body = {"slots": [proof], "step_id": "version_livree"}
    if choice is not None:
        body["choice_id"] = choice
    box.engine.submit(build_operation(box.engine, "answer_submit", body)).result(WAIT)
    return next(e for e in box.events[start:] if e.kind == Kind.ANSWER_CORRECTED).payload


def _first(box: Box) -> list[tuple]:
    facts = ProgressStore.for_dir(box.settings.resolved_data_dir()).facts()
    return [(f["step_id"], f["correct"]) for f in facts if f["kind"] == "quiz_first_attempt"]


@pytest.mark.slow
def test_le_panneau_montre_les_deux_cases_jamais_les_bonnes_reponses(make_box) -> None:
    box = make_box()
    panel = box.engine.snapshot()["step_panel"]
    current = next(s for s in panel["steps"] if s["state"] == "current")
    assert current["designate"] == {
        "question_text": "Comment savez-vous quelle version part en production ?",
        "accept": ["tag", "commit"],
        "slots": [{"slot_id": "proof", "label_text": "Preuve"}],
    }
    assert current["rssi"]["answer_label_text"] == "Réponse"
    assert [c["choice_id"] for c in current["rssi"]["choices"]] == [
        "tag_annote",
        "branche_main",
        "dernier_commit",
    ]
    dumped = json.dumps(panel)
    for secret in ("correct", "primary", "tag:v1.0.0", "tag-semver", "barrier"):
        assert secret not in dumped
    # Les vues marquent désignables les tags et les commits, pas les branches.
    nodes = box.engine.snapshot()["views"]["graph"]["nodes"]
    labels = {r["element_id"]: r["designable"] for n in nodes for r in n["refs"]}
    assert labels["tag:v1.0.0"] is True and labels["ref:refs/heads/main"] is False


@pytest.mark.slow
@pytest.mark.parametrize(
    ("choice", "proof", "correct", "summary"),
    [
        (RIGHT, "tag:v1.0.0", True, "Question réussie : la réponse est juste et la preuve"),
        (RIGHT, "tag:v0.9.0", False, "Question échouée : la réponse est juste, mais la preuve"),
        (WRONG, "tag:v1.0.0", False, "Question échouée : la preuve est juste, mais la réponse"),
        (WRONG, "tag:v0.9.0", False, "Question échouée : la réponse et la preuve sont fausses."),
    ],
)
def test_reussie_seulement_si_reponse_juste_et_preuve_dans_l_ensemble(
    make_box, choice: str, proof: str, correct: bool, summary: str
) -> None:
    box = make_box()
    payload = _answer(box, proof, choice)
    assert payload["correct"] is correct
    assert payload["summary_text"].startswith(summary)
    mark = payload["choice"]
    assert mark["choice_id"] == choice and mark["correct"] is (choice == RIGHT)
    assert mark["expected_choice_id"] == RIGHT
    assert mark["expected_text"] == "Le tag annoté v1.0.0, posé sur le commit livré"
    (slot,) = payload["slots"]
    assert slot["element_id"] == proof and slot["correct"] is (proof == "tag:v1.0.0")
    assert slot["expected_element_id"] == "tag:v1.0.0"
    # Un seul essai : l'étape est fermée et le premier essai consigné, juste ou faux (AD-14).
    assert box.step_id() == "suite"
    record = load_run(box.engine.layout)["answers"]["version_livree"]
    assert record["correct"] is correct and record["choice_id"] == choice
    assert _first(box) == [("version_livree", correct)]
    with pytest.raises(OperationRefused) as again:
        build_operation(
            box.engine,
            "answer_submit",
            {"slots": ["tag:v1.0.0"], "choice_id": RIGHT, "step_id": "version_livree"},
        )
    assert again.value.reason_text == ALREADY_TEXT
    assert _first(box) == [("version_livree", correct)]


@pytest.mark.slow
def test_le_bon_outil_pour_la_mauvaise_barriere_echoue_et_montre_l_attendu(make_box) -> None:
    box = make_box()
    # Un tag, bon type de preuve, mais celui d'une autre version : la question est échouée.
    payload = _answer(box, "tag:v0.9.0", RIGHT)
    (slot,) = payload["slots"]
    assert payload["correct"] is False and slot["correct"] is False
    assert slot["expected_element_id"] == "tag:v1.0.0"
    assert slot["accepted_element_ids"] == ["tag:v1.0.0", _commit(box, "Livre la version 1.0.0")]
    assert slot["text"] == (
        "Preuve : le tag v0.9.0 n'est pas l'élément en cause ; l'attendu est le tag v1.0.0. "
        f"Étaient aussi acceptés : {_commit(box, 'Livre la version 1.0.0')[7:14]} "
        "« Livre la version 1.0.0 »."
    )
    # La correction se relit dans le panneau (étape close), réponse comprise.
    panel = box.engine.snapshot()["step_panel"]
    done = next(s for s in panel["steps"] if s["step_id"] == "version_livree")
    assert done["correction"]["choice"]["correct"] is True
    assert done["correction"]["slots"][0]["expected_element_id"] == "tag:v1.0.0"


@pytest.mark.slow
def test_un_equivalent_de_l_ensemble_reussit(make_box) -> None:
    box = make_box()
    payload = _answer(box, _commit(box, "Livre la version 1.0.0"), RIGHT)
    assert payload["correct"] is True and payload["slots"][0]["equivalent"] is True


@pytest.mark.slow
def test_refus_avant_correction_sans_consommer_l_essai(make_box) -> None:
    box = make_box()
    cases = [
        ({"slots": ["tag:v1.0.0"]}, MISSING_ANSWER_TEXT),
        ({"slots": ["tag:v1.0.0"], "choice_id": "inventee"}, UNKNOWN_CHOICE_TEXT),
        ({"slots": ["ref:refs/heads/main"], "choice_id": RIGHT}, "Ce type d'élément n'est pas"),
        ({"slots": ["tag:v7.0.0"], "choice_id": RIGHT}, "Cet élément n'existe pas"),
    ]
    for body, text in cases:
        with pytest.raises(OperationRefused) as refused:
            build_operation(box.engine, "answer_submit", {**body, "step_id": "version_livree"})
        assert refused.value.reason_text.startswith(text)
    assert box.step_id() == "version_livree"
    assert (
        "answers" not in load_run(box.engine.layout) or not load_run(box.engine.layout)["answers"]
    )
    assert _first(box) == []


def test_une_designation_seule_refuse_un_choix() -> None:
    from test_designation import SCENARIO as DESIGNATION

    scenario = parse_scenario(DESIGNATION, "designation.B.yaml")
    body = AnswerSubmit(slots=["commit:" + "a" * 40], choice_id=RIGHT, step_id="qui_a_casse")
    with pytest.raises(OperationRefused) as refused:
        _verify(scenario, {"step_id": "qui_a_casse"}, body, {})
    assert refused.value.reason_text == NO_CHOICE_TEXT


def test_lint_du_contenu_chaque_etape_cite_une_barriere_de_la_fiche() -> None:
    """Lint de contenu (AD-7) : le `barrier_id` des étapes du dépôt existe dans barriers.yaml."""
    settings = Settings()
    known = barrier_ids(settings)
    for path in scenario_files(settings):
        load_scenario(path, settings, sheet_barriers=known)
