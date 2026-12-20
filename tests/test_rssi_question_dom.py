# ruff: noqa: E501
"""Question du RSSI (Story 11.2) sous Node, sur la doublure de DOM : cases « Réponse » et
« Preuve » dans l'ordre libre, « Valider ma réponse » inactif avec ce qui manque, envoi de
`answer_submit{slots, choice_id, step_id}`, correction dans le panneau et dans les vues
(« ✓ Attendu »). Le serveur corrige (`tests/test_rssi_question.py`) ; le rendu réel (radios,
tirets, lecteur d'écran) se vérifie dans un navigateur."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_shell_js import NODE, _run

pytestmark = pytest.mark.skipif(NODE is None, reason="Node absent : comportement JS non exécuté")

MINIDOM = (Path(__file__).resolve().parent / "js" / "minidom.mjs").as_uri()

PRELUDE = f"""
import {{ installDom, makeEvent, memoryStorage }} from "{MINIDOM}";
const {{ document, main }} = installDom({{ width: 1920, height: 1080 }});
await import("@JS@/views.js");
const {{ mountWorkspace }} = await import("@JS@/workspace.js");
const {{ createStore }} = await import("@JS@/store.js");
const D = await import("@JS@/designation.js");
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const A = "commit:" + "a".repeat(40);
const B = "commit:" + "b".repeat(40);
const tag = (name, designable = true) => ({{ element_id: "tag:" + name, kind: "tag", name_text: name,
  a11y_name_text: "tag " + name, explain_ref: "", current: false, new: false, designable, links: [] }});
const mk = (id, short, row, refs = []) => ({{
  element_id: id, sha: id.slice(7), short_sha: short, subject: "Sujet " + short, actor: "learner",
  column: 0, row, parents: [], refs, head: false, detached_head: false, lost: false, new: false,
  restored: false, designable: true, a11y_name_text: "Commit " + short, explain_ref: "", links: [] }});
const VIEWS = {{
  graph: {{ columns: 1, head_text: "", edges: [], nodes: [mk(B, "bbbbbbb", 1, [tag("v1.0.0")]), mk(A, "aaaaaaa", 0, [tag("v0.9.0")])] }},
  staging: {{ staged: [], unstaged: [], untracked: [] }},
}};
const rssi = {{ answer_label_text: "Réponse", choices: [
  {{ choice_id: "tag_annote", answer_text: "Le tag annoté v1.0.0" }},
  {{ choice_id: "branche_main", answer_text: "Le sommet de main" }} ] }};
const designate = {{ question_text: "Quelle version part en production ?", accept: ["tag", "commit"],
  slots: [{{ slot_id: "proof", label_text: "Preuve" }}] }};
const PANEL = {{ title_text: "RSSI", mode: "A", mode_text: "Mode A.", current_step_id: "q", quiz_altered: null, restore_failed: null,
  steps: [
    {{ step_id: "q", title_text: "Version livrée", instruction_text: "Répondez.", state: "current", explanation_text: "", explain_ref: "", designate, rssi }},
    {{ step_id: "suite", title_text: "Suite", instruction_text: "Fin.", state: "todo", explanation_text: "", explain_ref: "" }},
  ] }};
const posts = [];
globalThis.fetch = async (url, init) => {{
  if (init && init.method === "POST") {{ posts.push([url, JSON.parse(init.body)]); return {{ ok: true, status: 202, json: async () => ({{}}) }}; }}
  return {{ ok: false, status: 404, json: async () => ({{}}) }};
}};
const store = createStore();
store.applySnapshot({{ workspace_id: "w", boot_id: "b", seq: 1, epoch: 0, state: "idle", reason_text: "",
  fingerprint: "", views: VIEWS, step_panel: PANEL }});
mountWorkspace(main, {{ title: "RSSI", store, storage: memoryStorage() }});
let seq = 1;
const event = (kind, payload) => store.applyEvent({{ kind, boot_id: "b", seq: ++seq, epoch: 0, payload }});
const tick = () => new Promise((r) => setTimeout(r, 0));
const submit = () => $(".designate-submit");
const reason = () => {{ const n = submit().nextElementSibling; return n && n.classList.contains("btn-reason") ? n.textContent : null; }};
const radio = (id) => $$(".answer-radio").find((r) => r.getAttribute("value") === id);
const choose = (id) => {{ const r = radio(id); r.checked = true; r.dispatchEvent(makeEvent("change")); }};
const tagNode = (name) => $$("[data-designate-id]").find((n) => n.getAttribute("data-designate-id") === "tag:" + name);
"""


def _js(tmp_path: Path, body: str) -> dict:
    return json.loads(_run(tmp_path, f"{PRELUDE}\n{body}"))


def test_reponse_d_abord_le_bouton_dit_qu_il_manque_la_preuve(tmp_path: Path) -> None:
    out = _js(
        tmp_path,
        """
const empty = [submit().getAttribute("aria-disabled"), reason()];
const legend = $(".answer-choices legend").textContent;
const labels = $$(".answer-choice-text").map((l) => l.textContent);
choose("branche_main");
const afterAnswer = [submit().getAttribute("aria-disabled"), reason()];
submit().click();
await tick();
const early = posts.length;
$(".designate-button").click();
tagNode("v1.0.0").click();
const ready = [submit().getAttribute("aria-disabled"), reason(), $(".answer-slot").textContent];
submit().click();
await tick();
console.log(JSON.stringify({ empty, legend, labels, afterAnswer, early, ready, posts,
  checked: $$(".answer-radio").filter((r) => r.checked).map((r) => r.getAttribute("value")) }));
""",
    )
    assert out["empty"] == [
        "true",
        "Il manque la réponse et la preuve. Choisissez une réponse, puis désignez sa preuve dans les vues.",
    ]
    assert out["legend"] == "Réponse"
    assert out["labels"] == ["Le tag annoté v1.0.0", "Le sommet de main"]
    assert out["afterAnswer"] == ["true", "Il manque la preuve. Désignez-la dans les vues."]
    assert out["early"] == 0
    assert out["ready"][:2] == [None, None] and "Preuve" in out["ready"][2]
    assert out["posts"] == [
        [
            "/api/ws/w/answer_submit",
            {"step_id": "q", "slots": ["tag:v1.0.0"], "choice_id": "branche_main"},
        ]
    ]
    assert out["checked"] == ["branche_main"]


def test_preuve_d_abord_le_bouton_dit_qu_il_manque_la_reponse(tmp_path: Path) -> None:
    out = _js(
        tmp_path,
        """
$(".designate-button").click();
tagNode("v0.9.0").click();
const afterProof = [submit().getAttribute("aria-disabled"), reason()];
choose("tag_annote");
const ready = [submit().getAttribute("aria-disabled"), reason()];
// Un autre choix remplace le premier, sans rien envoyer.
choose("branche_main");
choose("tag_annote");
submit().click();
await tick();
console.log(JSON.stringify({ afterProof, ready, posts }));
""",
    )
    assert out["afterProof"] == [
        "true",
        "Il manque la réponse. Choisissez-la parmi les propositions.",
    ]
    assert out["ready"] == [None, None]
    assert out["posts"] == [
        [
            "/api/ws/w/answer_submit",
            {"step_id": "q", "slots": ["tag:v0.9.0"], "choice_id": "tag_annote"},
        ]
    ]


def test_bon_outil_mauvaise_barriere_la_preuve_attendue_porte_attendu(tmp_path: Path) -> None:
    out = _js(
        tmp_path,
        """
const corr = { step_id: "q", correct: false,
  summary_text: "Question échouée : la réponse est juste, mais la preuve désignée ne la montre pas.",
  choice: { choice_id: "tag_annote", correct: true, expected_choice_id: "tag_annote", label_text: "Réponse",
    choice_text: "Le tag annoté v1.0.0", expected_text: "Le tag annoté v1.0.0", text: "Réponse : c'est bien « Le tag annoté v1.0.0 »." },
  slots: [{ slot_id: "proof", label_text: "Preuve", element_id: "tag:v0.9.0", correct: false, equivalent: false,
    expected_element_id: "tag:v1.0.0", accepted_element_ids: ["tag:v1.0.0", B],
    element_texts: { "tag:v0.9.0": "le tag v0.9.0", "tag:v1.0.0": "le tag v1.0.0", [B]: "bbbbbbb « Sujet bbbbbbb »" },
    text: "Preuve : le tag v0.9.0 n'est pas l'élément en cause ; l'attendu est le tag v1.0.0." }] };
event("answer_corrected", corr);
event("step_verdict", { step_id: "q", status: "passed", next_step_id: "suite" });
event("step_explanation", { step_id: "q", explanation_text: "Le tag annoté nomme la livraison.", explain_ref: "" });
await tick();
const marks = (name) => [...tagNode(name).querySelectorAll(".verdict-mark")].map((m) => m.textContent);
const slots = $$(".is-correction .answer-slot").map((s) => s.getAttribute("data-slot"));
const answer = $('.is-correction [data-slot="answer"]');
const proof = $('.is-correction [data-slot="proof"]');
console.log(JSON.stringify({
  slots, summary: $(".correction-summary").textContent,
  answerLabel: answer.querySelector(".answer-label").textContent,
  answerMarks: [...answer.querySelectorAll(".verdict-mark")].map((m) => m.textContent),
  proofItems: [...proof.querySelectorAll(".correction-item")].map((i) => i.querySelector(".verdict-mark").textContent + " " + i.querySelector(".answer-text").textContent),
  expected: marks("v1.0.0"), chosen: marks("v0.9.0"),
}));
""",
    )
    assert out["slots"] == ["answer", "proof"]
    assert out["summary"].startswith("Question échouée")
    assert out["answerLabel"] == "Réponse · validée"
    assert out["answerMarks"] == ["✓ Votre choix", "✓ Attendu"]
    assert out["proofItems"] == [
        "✓ Attendu le tag v1.0.0",
        "≡ Accepté aussi bbbbbbb « Sujet bbbbbbb »",
    ]
    assert out["expected"] == ["✓ Attendu"]
    assert out["chosen"] == ["✗ Votre choix"]


def test_preuves_hors_graphe_listees_et_ouvertes_par_type(tmp_path: Path) -> None:
    out = _js(
        tmp_path,
        """
const views = { remote: { branches: [], pulls: [{ element_id: "pr:1", designable: false, title_text: "PR 1",
  checks: [{ element_id: "check:1:gitleaks:" + "c".repeat(40), designable: true, job_id: "gitleaks",
    output_element_id: "output:check-1-gitleaks-x", output_designable: true,
    sbom: [{ element_id: "sbom:pyyaml@5.3", name_text: "pyyaml", designable: true }] }],
  review: { entries: [{ element_id: "review:1:1", designable: true, name_text: "Approbation" }] } }] } };
const groups = D.collectDesignables(views).map((g) => [g.key, g.items.map((i) => i.id)]);
const box = document.createElement("div");
for (const id of ["output:check-1-gitleaks-x", "ref:refs/heads/main", "sbom:pyyaml@5.3"]) {
  const node = document.createElement("div");
  node.setAttribute("data-element-id", id);
  box.append(node);
}
const designation = D.designationFor(store);
D.flagByKind(box, designation);
const flags = [...box.children].map((n) => n.getAttribute("data-designable"));
console.log(JSON.stringify({ groups, flags }));
""",
    )
    assert out["groups"] == [
        [
            "remote",
            [
                "check:1:gitleaks:" + "c" * 40,
                "output:check-1-gitleaks-x",
                "sbom:pyyaml@5.3",
                "review:1:1",
            ],
        ]
    ]
    # L'étape accepte `tag` et `commit` : ni la sortie, ni la ref, ni le SBOM ne sont désignables.
    assert out["flags"] == ["false", "false", "false"]
