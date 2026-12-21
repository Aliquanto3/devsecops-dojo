# ruff: noqa: E501
"""Onglet « Livraison » de la vue Distant + PR (story 10.2) sous Node, avec de vraies projections.

Les `views` viennent de `project` sur un vrai dépôt (tags annotés poussés ou seulement locaux) et un
vrai `github.json` ; les états de build sont écrits par `github_sim` (`start_build`, `record_build`
avec une vraie roue posée dans un dossier temporaire), sans lancer `uv build`, éprouvé par
`test_delivery_build.py`. La doublure de DOM n'a ni mise en page ni lecteur d'écran.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from test_delivery_build import LOCAL, TAGGED, WHEEL, _loaded
from test_remote_dom import MINIDOM
from test_shell_js import NODE, _run

from devsecops_dojo import github_sim
from devsecops_dojo.config import Settings
from devsecops_dojo.engine import prepare_workspace
from devsecops_dojo.gitio import Git
from devsecops_dojo.projections import project

pytestmark = pytest.mark.skipif(NODE is None, reason="Node absent : comportement JS non exécuté")


def _views(root: Path, git_path: Path, name: str, extra: str, build: str | None = None) -> dict:
    settings = Settings(data_dir=root / name)
    prepared = prepare_workspace(_loaded(extra), "no_ai", settings=settings, git_path=git_path)
    layout = prepared.layout
    git = Git.for_workspace(git_path, layout.root, settings)
    before = project(git, layout).views.model_dump(mode="json")
    if build is not None:
        candidate = github_sim.build_candidate(git, layout, "v1.2.0")
        github_sim.start_build(layout, candidate)
        wheel = root / f"{name}-dist" / WHEEL
        wheel.parent.mkdir()
        wheel.write_bytes(b"roue de test")
        github_sim.record_build(
            layout,
            "v1.2.0",
            build,
            output=f"Building wheel...\nsortie {build}\n",
            exit_code={"success": 0, "failure": 2, "error": None}[build],
            wheel=wheel if build == "success" else None,
        )
    return project(git, layout, before).views.model_dump(mode="json")


@pytest.fixture(scope="module")
def snapshots(tmp_path_factory: pytest.TempPathFactory, git_path: Path) -> dict[str, dict]:
    root = tmp_path_factory.mktemp("delivery")
    return {
        "tagged": _views(root, git_path, "tagged", TAGGED + LOCAL),
        "built": _views(root, git_path, "built", TAGGED + LOCAL, "success"),
        "failed": _views(root, git_path, "failed", TAGGED, "failure"),
        "errored": _views(root, git_path, "errored", TAGGED, "error"),
        "notag": _views(root, git_path, "notag", LOCAL),
    }


PRELUDE = f"""
import {{ installDom, makeEvent }} from "{MINIDOM}";
import fs from "node:fs";
const snaps = JSON.parse(fs.readFileSync(process.env.SNAPS, "utf8"));
const {{ document, main }} = installDom({{ width: 1920, height: 1080 }});
const posts = [];
globalThis.fetch = (url, opts) => {{ posts.push({{ url, body: JSON.parse(opts.body) }}); return Promise.resolve({{ ok: true, json: async () => ({{}}) }}); }};
await import("@JS@/views.js");
const {{ mountWorkspace }} = await import("@JS@/workspace.js");
const {{ createStore }} = await import("@JS@/store.js");
const store = createStore();
mountWorkspace(main, {{ title: "Livraison", store, storage: {{ getItem: () => null, setItem() {{}} }} }});
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
let seq = 1;
const load = (name, extra = {{}}, state = "idle") => store.applySnapshot({{ workspace_id: "w", boot_id: "b", seq: seq++, epoch: 0,
  state, views: {{ ...snaps[name], ...extra }} }});
const pane = () => $('.pane[data-pane="remote"]');
const texts = (sel, root = document) => [...root.querySelectorAll(sel)].map((n) => n.textContent);
const click = (node) => node.dispatchEvent(makeEvent("click"));
const tab = (id) => pane().querySelector(`[data-tab="${{id}}"]`);
const done = (value) => {{ console.log(JSON.stringify(value)); process.exit(0); }};
"""


def _js(tmp_path: Path, snapshots: dict, body: str) -> dict:
    snaps = tmp_path / "snaps.json"
    snaps.write_text(json.dumps(snapshots), encoding="utf-8")
    os.environ["SNAPS"] = str(snaps)
    try:
        return json.loads(_run(tmp_path, f"{PRELUDE}\n{body}"))
    finally:
        del os.environ["SNAPS"]


def test_projection_de_l_onglet(snapshots: dict) -> None:
    assert snapshots["tagged"]["remote"]["delivery_tab"] is True
    assert snapshots["notag"]["remote"]["delivery_tab"] is False
    assert (
        "v1.2.0 construite : `inventory-1.2.0-py3-none-any.whl`."
        in snapshots["built"]["announce_text"]
    )


@pytest.mark.slow
def test_onglets_et_lignes_de_version(tmp_path: Path, snapshots: dict) -> None:
    out = _js(
        tmp_path,
        snapshots,
        """
load("tagged");
const before = {
  problems: store.state.problems,
  tabs: $$('.pane[data-pane="remote"] [role="tab"]').map((t) => [t.textContent, t.getAttribute("aria-selected"), t.getAttribute("aria-controls")]),
  panel: pane().querySelector('[role="tabpanel"]').getAttribute("aria-labelledby"),
  prShown: Boolean(pane().querySelector(".remote-refs")),
  rowsShown: pane().querySelectorAll(".release-row").length,
};
click(tab("delivery"));
const buttons = $$('[data-action="delivery-build"]');
done({
  before,
  selected: tab("delivery").getAttribute("aria-selected"),
  focused: document.activeElement.getAttribute("data-key"),
  panel: pane().querySelector('[role="tabpanel"]').getAttribute("aria-labelledby"),
  prShown: Boolean(pane().querySelector(".remote-refs")),
  title: $(".delivery-view .remote-title").textContent,
  tags: texts(".release-tag .ref-name"),
  origin: texts(".release-origin"),
  labels: buttons.map((b) => b.textContent),
  disabled: buttons.map((b) => b.getAttribute("aria-disabled")),
  reason: buttons[0].nextElementSibling.textContent,
  reasonCode: texts("code", buttons[0].nextElementSibling),
  tagIds: $$(".release-tag").map((b) => b.getAttribute("data-element-id")),
});
""",
    )
    assert out["before"]["problems"] == []
    assert out["before"]["tabs"] == [
        ["PR", "true", "remote-panel"],
        ["Livraison", "false", "remote-panel"],
    ]
    assert out["before"]["panel"] == "remote-tab-pr"
    assert out["before"]["prShown"] and out["before"]["rowsShown"] == 0
    assert out["selected"] == "true" and out["focused"] == "tab:delivery"
    assert out["panel"] == "remote-tab-delivery" and not out["prShown"]
    assert out["title"] == "Versions"
    assert out["tags"] == ["v1.3.0", "v1.2.0"]  # du plus récent au plus ancien
    assert out["origin"] == ["pas encore sur origin"]
    assert out["labels"] == ["Construire la version taguée"] * 2
    assert out["disabled"] == ["true", None]
    assert out["reason"] == "Poussez d'abord le tag : git push origin v1.3.0."
    assert out["reasonCode"] == ["git push origin v1.3.0"]
    assert out["tagIds"] == ["tag:v1.3.0", "tag:v1.2.0"]


@pytest.mark.slow
def test_construire_affiche_en_cours_puis_la_roue(tmp_path: Path, snapshots: dict) -> None:
    out = _js(
        tmp_path,
        snapshots,
        """
load("tagged");
click(tab("delivery"));
const build = $$('[data-action="delivery-build"]').find((b) => b.getAttribute("data-tag") === "v1.2.0");
click(build);
const running = {
  posts: posts.map((p) => [p.url, p.body]),
  state: texts(".build-artifact .check-state"),
  dot: $$(".build-artifact .pending-dot").length,
  clock: texts(".build-elapsed"),
  other: $$('[data-action="delivery-build"]').map((b) => b.getAttribute("aria-disabled")),
};
load("tagged", {}, "command");
load("built");
const card = $(".build-artifact");
click(card.querySelector('[data-action="toggle-build-output"]'));
const output = $(".build-output");
done({
  running,
  stillRunning: $$(".build-elapsed").length,
  classes: card.className,
  glyph: card.querySelector(".check-glyph").textContent,
  state: card.querySelector(".check-state").textContent,
  file: card.querySelector(".build-file").textContent,
  meta: card.querySelector(".build-meta").textContent,
  digest: card.querySelector(".build-digest").textContent,
  id: card.querySelector(".build-state").getAttribute("data-element-id"),
  output: output.querySelector("pre").textContent,
  label: output.getAttribute("aria-label"),
  expanded: $('.build-artifact [data-action="toggle-build-output"]').getAttribute("aria-expanded"),
  rebuild: $$('[data-action="delivery-build"]').length,
});
""",
    )
    running = out["running"]
    assert running["posts"] == [["/api/ws/w/delivery_build", {"tag": "v1.2.0"}]]
    assert running["state"] == ["En cours"] and running["dot"] == 1
    assert running["clock"] == ["0 s"]
    assert running["other"] == ["true"]  # v1.3.0 reste inactif
    assert out["stillRunning"] == 0
    assert out["classes"] == "build-artifact is-success"
    assert (out["glyph"], out["state"], out["file"]) == (
        "✓",
        "Réussi",
        "inventory-1.2.0-py3-none-any.whl",
    )
    assert out["meta"].startswith("tag v1.2.0 · commit ")
    assert out["digest"].startswith("sha256:") and len(out["digest"]) == len("sha256:") + 12
    assert out["meta"].endswith(out["digest"])
    assert out["id"] == "artifact:v1.2.0"
    assert out["output"] == "Building wheel...\nsortie success\n"
    assert out["label"] == "Sortie de uv build" and out["expanded"] == "true"
    assert out["rebuild"] == 1  # seul v1.3.0 garde son bouton : v1.2.0 ne se reconstruit pas


@pytest.mark.slow
def test_onglet_cache_qui_change_porte_nouveau(tmp_path: Path, snapshots: dict) -> None:
    out = _js(
        tmp_path,
        snapshots,
        """
load("tagged");
const first = texts('[role="tab"]');
load("built");
const flagged = texts('[role="tab"]');
click(tab("delivery"));
const opened = texts('[role="tab"]');
click(tab("pr"));
done({ first, flagged, opened, back: texts('[role="tab"]') });
""",
    )
    assert out["first"] == ["PR", "Livraison"]
    assert out["flagged"] == ["PR", "Livraison · nouveau"]
    assert out["opened"] == ["PR", "Livraison"]
    assert out["back"] == ["PR", "Livraison"]


@pytest.mark.slow
def test_echec_erreur_et_onglet_vide(tmp_path: Path, snapshots: dict) -> None:
    out = _js(
        tmp_path,
        snapshots,
        """
load("failed");
click(tab("delivery"));
const failed = {
  glyph: $(".build-artifact .check-glyph").textContent,
  state: $(".build-artifact .check-state").textContent,
  file: $$(".build-file").length,
  digest: $$(".build-digest").length,
  none: $(".build-none").textContent,
  code: texts(".build-none code"),
  rebuild: $$('[data-action="delivery-build"]').length,
};
load("errored");
const errored = {
  glyph: $(".build-artifact .check-glyph").textContent,
  state: $(".build-artifact .check-state").textContent,
  why: $(".build-artifact .check-tool-error").textContent,
  rebuild: texts('[data-action="delivery-build"]'),
};
click($('[data-action="delivery-build"]'));
errored.posts = posts.map((p) => p.body);
const empty = { ...snaps.tagged.remote, delivery: { rows: [], empty_text: snaps.tagged.remote.delivery.empty_text } };
load("tagged", { remote: empty });
const vide = { text: $(".delivery-empty").textContent, code: texts(".delivery-empty code") };
load("notag");
done({ failed, errored, vide, notabs: $$('[role="tab"]').length, prShown: Boolean(pane().querySelector(".remote-refs")) });
""",
    )
    failed = out["failed"]
    assert (failed["glyph"], failed["state"], failed["file"], failed["digest"]) == (
        "✗",
        "Échec",
        0,
        0,
    )
    assert failed["none"] == (
        "Aucun artefact n'a été créé. Corrigez, puis publiez une nouvelle version (v1.2.1) : "
        "une version publiée ne se réécrit pas."
    )
    assert failed["code"] == ["v1.2.1"] and failed["rebuild"] == 0
    errored = out["errored"]
    assert (errored["glyph"], errored["state"]) == ("⚠", "Erreur de l'outil")
    assert errored["why"] == "Ce n'est pas un défaut de votre code."
    assert errored["rebuild"] == ["Relancer le build"]
    assert errored["posts"] == [{"tag": "v1.2.0"}]
    assert out["vide"]["text"] == (
        'Aucune version. Posez un tag annoté SemVer, puis poussez-le : git tag -a v1.2.0 -m "…", '
        "puis git push origin v1.2.0."
    )
    assert out["vide"]["code"] == ['git tag -a v1.2.0 -m "…"', "git push origin v1.2.0"]
    assert out["notabs"] == 0 and out["prShown"]


# --- Story 10.3 : env-card, promotion-gate, review-log de la livraison -----------------------------


def _delivered(root: Path, git_path: Path, name: str, extra: str, act) -> dict:  # noqa: ANN001
    """Vues d'un espace dont v1.2.0 est construite (roue de test), puis `act(layout)`."""
    from test_delivery_promote import _wheel

    settings = Settings(data_dir=root / name)
    prepared = prepare_workspace(_loaded(extra), "no_ai", settings=settings, git_path=git_path)
    layout = prepared.layout
    git = Git.for_workspace(git_path, layout.root, settings)
    github_sim.start_build(layout, github_sim.build_candidate(git, layout, "v1.2.0"))
    github_sim.record_build(
        layout, "v1.2.0", "success", exit_code=0, wheel=_wheel(root / f"{name}-dist")
    )
    before = project(git, layout).views.model_dump(mode="json")
    act(layout)
    return project(git, layout, before).views.model_dump(mode="json")


def _stage(layout, state: str = "success") -> None:  # noqa: ANN001
    github_sim.deploy(layout, "v1.2.0")
    github_sim.record_probe(
        layout, "staging", "v1.2.0", state, output=f"sonde {state}\n", duration_ms=420
    )


def _prod(layout, state: str = "success") -> None:  # noqa: ANN001
    github_sim.promote(layout, "v1.2.0")
    github_sim.record_probe(
        layout, "prod", "v1.2.0", state, output=f"sonde prod {state}\n", duration_ms=380
    )


@pytest.fixture(scope="module")
def delivered(tmp_path_factory: pytest.TempPathFactory, git_path: Path) -> dict[str, dict]:
    from test_delivery_promote import APPROVAL

    root = tmp_path_factory.mktemp("promotion")

    def approve(layout) -> None:  # noqa: ANN001
        github_sim.request_approval(layout, "v1.2.0", "Camille Durand")

    return {
        "built": _delivered(root, git_path, "built", TAGGED, lambda layout: None),
        "staged": _delivered(root, git_path, "staged", TAGGED + APPROVAL, _stage),
        "failed": _delivered(
            root, git_path, "failed", TAGGED, lambda layout: _stage(layout, "failure")
        ),
        "open": _delivered(
            root,
            git_path,
            "open",
            TAGGED + APPROVAL,
            lambda layout: (_stage(layout), approve(layout)),
        ),
        "promoted": _delivered(
            root,
            git_path,
            "promoted",
            TAGGED + APPROVAL,
            lambda layout: (_stage(layout), approve(layout), _prod(layout)),
        ),
    }


def test_projection_de_la_livraison_et_annonces(delivered: dict) -> None:
    staged = delivered["staged"]
    assert "Staging sert v1.2.0. Sonde : répond." in staged["announce_text"]
    assert "La prod simulée sert v1.2.0. Sonde : répond." in delivered["promoted"]["announce_text"]
    assert "Sonde : en échec." in delivered["failed"]["announce_text"]
    gate = delivered["open"]["remote"]["delivery"]["promotion_gate"]
    assert (
        gate["mergeable"] is True and gate["open_text"] == "✓ Approuvée · sonde de staging : répond"
    )
    assert delivered["staged"]["remote"]["delivery"]["review_log"]["can_request"] is True


@pytest.mark.slow
def test_env_cards_gate_bloque_et_deploiement(tmp_path: Path, delivered: dict) -> None:
    out = _js(
        tmp_path,
        delivered,
        """
load("built");
click(tab("delivery"));
const deploy = $$('[data-action="delivery-deploy"]');
click(deploy[0]);
const cards = $$(".env-card");
const gate = $(".promotion-gate");
const button = gate.querySelector('[data-action="delivery-promote"]');
click(button);
const alerts = [$(".scenario-error").textContent, $(".scenario-error").getAttribute("role")];
const posts1 = posts.map((p) => [p.url, p.body]);
const reason = gate.querySelector(".merge-reason-link");
click(reason);
done({
  problems: store.state.problems,
  deployLabels: deploy.map((b) => b.textContent),
  deployClasses: deploy.map((b) => b.className),
  titles: cards.map((c) => c.querySelector(".env-name").textContent),
  names: cards.map((c) => c.getAttribute("aria-labelledby")),
  none: texts(".env-none"),
  serving: $$(".env-serving").length,
  probes: $$(".env-probe").length,
  ids: cards.map((c) => c.querySelector(".env-pick").getAttribute("data-element-id")),
  gateClass: gate.className,
  label: button.textContent,
  ariaDisabled: button.getAttribute("aria-disabled"),
  disabled: button.hasAttribute("disabled"),
  describedBy: button.getAttribute("aria-describedby"),
  reasonsId: gate.querySelector(".merge-reasons").id,
  reasons: texts(".merge-reason .reason-text", gate),
  links: $$(".merge-reason-link", gate).map((b) => b.getAttribute("data-link")),
  selected: reason.getAttribute("aria-pressed"),
  arrow: [gate.querySelector(".gate-arrow").textContent, gate.querySelector(".gate-arrow").getAttribute("aria-hidden")],
  alerts,
  posts1,
  postsAfterReason: posts.length,
  log: texts(".delivery-log .review-title"),
  counter: texts(".delivery-log .review-counter .number"),
  request: texts('.delivery-log [data-action="delivery-request-approval"]'),
  none_log: texts(".delivery-log .review-none"),
  rollback: $$("button").filter((b) => /Rollback/.test(b.textContent)).length,
  danger: $$(".btn-danger").length,
  tabsFocusable: button.getAttribute("tabindex"),
});
""",
    )
    assert out["problems"] == []
    assert out["deployLabels"] == ["Déployer en staging"]
    assert out["deployClasses"] == ["btn btn-secondary btn-small"]
    assert out["titles"] == ["Staging", "Prod simulée"]
    assert out["names"] == ["env-title-staging", "env-title-prod"]
    assert out["none"] == ["Aucune version servie", "Aucune version servie"]
    assert out["serving"] == 0 and out["probes"] == 0
    assert out["ids"] == ["env:staging", "env:prod"]
    assert "merge-blocked" in out["gateClass"] and "is-open" not in out["gateClass"]
    assert out["label"] == "Promouvoir vers la prod simulée"
    # Bloqué : focalisable (aria-disabled, jamais disabled), décrit par la liste des raisons.
    assert out["ariaDisabled"] == "true" and out["disabled"] is False
    assert out["describedBy"] == out["reasonsId"]
    assert out["reasons"] == ["Staging ne sert aucune version : déployez d'abord un artefact."]
    assert out["links"] == ["env:staging"]
    assert out["arrow"] == ["→", "true"]
    assert out["alerts"] == [
        "Promotion refusée par le GitHub simulé : staging ne sert aucune version.",
        "alert",
    ]
    assert out["posts1"] == [
        ["/api/ws/w/delivery_deploy", {"tag": "v1.2.0"}]
    ]  # le gate n'envoie rien
    assert out["postsAfterReason"] == 1 and out["selected"] == "true"
    assert out["log"] == ["Approbation de livraison"]
    assert out["rollback"] == 0 and out["danger"] == 0  # ni historique ni Rollback (10.4)


@pytest.mark.slow
def test_env_card_staging_sonde_sortie_et_gate_sans_approbation(
    tmp_path: Path, delivered: dict
) -> None:
    out = _js(
        tmp_path,
        delivered,
        """
load("staged");
click(tab("delivery"));
const card = $('.env-card[data-env="staging"]');
const before = {
  serving: card.querySelector(".env-serving").tagName + ":" + card.querySelector(".env-serving").textContent,
  probe: card.querySelector(".env-probe").textContent,
  probeClass: card.querySelector(".env-probe").className,
  glyph: card.querySelector(".check-glyph").getAttribute("aria-hidden"),
  duration: card.querySelector(".check-duration").textContent,
  open: $$(".env-output").length,
  deploy: $$('[data-action="delivery-deploy"]').length,
};
const toggle = card.querySelector('[data-action="toggle-env-output"]');
const label0 = toggle.textContent;
click(toggle);
const block = $('.env-card[data-env="staging"] .env-output');
const gate = $(".promotion-gate");
done({
  before,
  label0,
  label1: $('.env-card[data-env="staging"] [data-action="toggle-env-output"]').textContent,
  output: block.querySelector("pre").textContent,
  outputLabel: block.getAttribute("aria-label"),
  gateReasons: texts(".merge-reason .reason-text", gate),
  gateLinks: $$(".merge-reason-link", gate).map((b) => b.getAttribute("data-link")),
  counter: texts(".delivery-log .review-counter .number"),
  request: $$('.delivery-log [data-action="delivery-request-approval"]').map((b) => [b.textContent, b.className]),
  prod: $('.env-card[data-env="prod"] .env-none').textContent,
});
""",
    )
    before = out["before"]
    assert before["serving"] == "CODE:v1.2.0"
    assert before["probe"] == "Sonde ✓ Répond0,4 s"
    assert before["probeClass"] == "env-probe is-success" and before["glyph"] == "true"
    assert before["duration"] == "0,4 s" and before["open"] == 0 and before["deploy"] == 0
    assert (out["label0"], out["label1"]) == ("Voir la sortie", "Masquer la sortie")
    assert out["output"] == "sonde success\n"
    assert out["outputLabel"] == "Sortie de inventory.health"
    assert out["gateReasons"] == ["Approbation de livraison : 0 sur 1."]
    assert out["gateLinks"] == ["artifact:v1.2.0"]
    assert out["counter"] == ["Approbations : 0 sur 1"]
    assert out["request"] == [["Demander l'approbation", "btn btn-secondary"]]
    assert out["prod"] == "Aucune version servie"


@pytest.mark.slow
def test_sonde_en_echec_et_gate_lie_a_l_env_card(tmp_path: Path, delivered: dict) -> None:
    out = _js(
        tmp_path,
        delivered,
        """
load("failed");
click(tab("delivery"));
const probe = $('.env-card[data-env="staging"] .env-probe');
const gate = $(".promotion-gate");
click(gate.querySelector('[data-action="delivery-promote"]'));
done({
  probe: probe.textContent,
  cls: probe.className,
  reasons: texts(".merge-reason .reason-text", gate),
  links: $$(".merge-reason-link", gate).map((b) => b.getAttribute("data-link")),
  alert: [$(".scenario-error").textContent, $(".scenario-error").getAttribute("role")],
});
""",
    )
    assert out["probe"] == "Sonde ✗ En échec0,4 s" and out["cls"] == "env-probe is-failure"
    assert out["reasons"] == [
        "Approbation de livraison : 0 sur 1.",
        "La sonde de staging est en échec pour v1.2.0.",
    ]
    assert out["links"] == ["artifact:v1.2.0", "env:staging"]
    assert out["alert"] == [
        "Promotion refusée par le GitHub simulé : approbation de livraison 0 sur 1 ; "
        "la sonde de staging est en échec pour v1.2.0.",
        "alert",
    ]


@pytest.mark.slow
def test_gate_ouvert_demande_d_approbation_et_promotion(tmp_path: Path, delivered: dict) -> None:
    out = _js(
        tmp_path,
        delivered,
        """
load("staged");
click(tab("delivery"));
click($('[data-action="delivery-request-approval"]'));
const asked = posts.map((p) => [p.url, p.body]);
load("open");
const gate = $(".promotion-gate");
const button = gate.querySelector('[data-action="delivery-promote"]');
const open = {
  cls: gate.className,
  text: gate.querySelector(".gate-open").textContent,
  aria: button.getAttribute("aria-disabled"),
  btn: button.className,
  reasons: $$(".merge-reasons", gate).length,
  entries: texts(".delivery-log .review-entry .review-author"),
  actions: texts(".delivery-log .review-entry .review-action"),
  marks: texts(".delivery-log .review-mark"),
  body: texts(".delivery-log .review-body"),
  ids: $$(".delivery-log .review-pick").map((b) => b.getAttribute("data-element-id")),
  counter: texts(".delivery-log .review-counter .number"),
  request: $$('.delivery-log [data-action="delivery-request-approval"]').length,
};
click(button);
const promoted = posts.map((p) => [p.url, p.body]);
load("promoted");
done({
  asked,
  open,
  promoted,
  prod: $('.env-card[data-env="prod"] .env-serving').textContent,
  prodProbe: $('.env-card[data-env="prod"] .env-probe').textContent,
  stagingProbe: $('.env-card[data-env="staging"] .env-probe').textContent,
  gate: $(".promotion-gate").className,
  gateReasons: texts(".promotion-gate .merge-reason .reason-text"),
  problems: store.state.problems,
});
""",
    )
    assert out["asked"] == [["/api/ws/w/delivery_request_approval", {"tag": "v1.2.0"}]]
    opened = out["open"]
    assert "is-open" in opened["cls"] and "merge-blocked" not in opened["cls"]
    assert opened["text"] == "✓ Approuvée · sonde de staging : répond"
    assert opened["aria"] is None and opened["btn"] == "btn btn-primary"
    assert opened["reasons"] == 0
    assert opened["entries"][0] == "Camille Durand" and len(opened["entries"]) == 2
    assert opened["actions"] == ["a demandé l'approbation", "a approuvé"]
    assert opened["marks"] == ["•", "✓"]
    assert opened["body"] == ["Accord pour la livraison."]
    assert opened["ids"] == ["approval:v1.2.0:1", "approval:v1.2.0:2"]
    assert opened["counter"] == ["Approbations : 1 sur 1"] and opened["request"] == 0
    assert out["promoted"][-1] == ["/api/ws/w/delivery_promote", {"tag": "v1.2.0"}]
    assert out["prod"] == "v1.2.0" and out["prodProbe"] == "Sonde ✓ Répond0,4 s"
    assert out["stagingProbe"] == "Sonde ✓ Répond0,4 s"
    assert "merge-blocked" in out["gate"]  # la prod sert déjà la version : plus rien à promouvoir
    assert out["gateReasons"] == ["La prod simulée sert déjà v1.2.0."]
    assert out["problems"] == []


# --- Story 10.4 : historique, « Rollback vers vX », confirmation en ligne ----------------------------


@pytest.fixture(scope="module")
def rollbacks(tmp_path_factory: pytest.TempPathFactory, git_path: Path) -> dict[str, dict]:
    """Vues d'un espace aux versions v1.2.0 et v1.3.0 : la prod simulée sert v1.3.0 en échec
    (`failing`), puis revient à v1.2.0 (`back`) ; staging a quatre entrées d'historique."""
    from test_delivery_promote import _wheel
    from test_delivery_rollback import BAD, GOOD, SECOND, live, serve

    root = tmp_path_factory.mktemp("rollback")
    settings = Settings(data_dir=root / "data")
    prepared = prepare_workspace(
        _loaded(TAGGED + SECOND), "no_ai", settings=settings, git_path=git_path
    )
    layout = prepared.layout
    git = Git.for_workspace(git_path, layout.root, settings)
    for tag in (GOOD, BAD):
        github_sim.start_build(layout, github_sim.build_candidate(git, layout, tag))
        github_sim.record_build(
            layout, tag, "success", exit_code=0, wheel=_wheel(root / f"dist-{tag}", tag=tag)
        )
    live(layout)
    serve(layout, GOOD, "staging")
    serve(layout, BAD, "staging")  # quatre entrées à staging : trois visibles, puis « Voir tout »
    failing = project(git, layout).views.model_dump(mode="json")
    github_sim.rollback(layout, "prod")
    github_sim.record_probe(layout, "prod", GOOD, "success", output="ok\n", duration_ms=400)
    back = project(git, layout, failing).views.model_dump(mode="json")
    return {"failing": failing, "back": back}


def test_projection_de_l_annonce_du_rollback(rollbacks: dict) -> None:
    assert "La prod simulée sert de nouveau v1.2.0." in rollbacks["back"]["announce_text"]


@pytest.mark.slow
def test_historique_trois_entrees_puis_voir_tout(tmp_path: Path, rollbacks: dict) -> None:
    out = _js(
        tmp_path,
        rollbacks,
        """
load("failing");
click(tab("delivery"));
const lists = () => $$(".env-card").map((c) => [...c.querySelectorAll(".env-history-entry")].map((i) => i.textContent));
const toggle = () => $('[data-action="toggle-history"]');
const before = lists();
const label = toggle().textContent;
const expandedBefore = toggle().getAttribute("aria-expanded");
click(toggle());
const after = lists();
const labelAfter = toggle().textContent;
const expandedAfter = toggle().getAttribute("aria-expanded");
click(toggle());
done({
  problems: store.state.problems,
  before, after, label, labelAfter, expandedBefore, expandedAfter,
  collapsed: lists()[0].length,
  toggles: $$('[data-action="toggle-history"]').length,
  names: $$(".env-history-list").map((l) => l.getAttribute("aria-label")),
  focus: document.activeElement && document.activeElement.getAttribute("data-key"),
});
""",
    )
    assert out["problems"] == []
    staging, prod = out["before"]
    strip_time = lambda e: e.split(" UTC")[0].rsplit(" ", 1)[0]  # noqa: E731
    # La plus récente en haut ; trois entrées visibles à staging (quatre au total).
    assert [strip_time(e) for e in staging] == [
        "v1.3.0 déployée",
        "v1.2.0 déployée",
        "v1.3.0 déployée",
    ]
    assert len(out["after"][0]) == 4 and out["collapsed"] == 3
    assert [strip_time(e) for e in prod] == ["v1.3.0 promue", "v1.2.0 promue"]
    assert out["toggles"] == 1  # la prod n'a que deux entrées : pas de « Voir tout »
    assert out["label"] == "Voir tout l'historique" and out["labelAfter"] == "Réduire l'historique"
    assert (out["expandedBefore"], out["expandedAfter"]) == ("false", "true")
    assert out["names"] == ["Historique de Staging", "Historique de Prod simulée"]


@pytest.mark.slow
def test_le_bouton_de_rollback_nomme_sa_cible_et_la_confirmation_prend_le_focus(
    tmp_path: Path, rollbacks: dict
) -> None:
    out = _js(
        tmp_path,
        rollbacks,
        """
load("failing");
click(tab("delivery"));
const button = () => $('[data-action="delivery-rollback"]');
const info = {
  label: button().textContent,
  cls: button().className,
  aria: button().getAttribute("aria-disabled"),
  stagingHas: $('.env-card[data-env="staging"] [data-action="delivery-rollback"]') !== null,
  confirmBefore: $(".rollback-confirm") === null,
};
click(button());
const group = $(".rollback-confirm");
const confirmed = {
  role: group.getAttribute("role"),
  question: document.getElementById(group.getAttribute("aria-labelledby")).textContent,
  focusIsGroup: document.activeElement === group,
  buttons: $$(".rollback-actions button").map((b) => [b.textContent, b.className]),
  posts: posts.length,
};
// Échap l'annule et rend le focus au bouton.
document.activeElement.dispatchEvent(makeEvent("keydown", { key: "Escape" }));
const escaped = { gone: $(".rollback-confirm") === null, focusIsButton: document.activeElement === button(), posts: posts.length };
// Annuler fait de même.
click(button());
click($('[data-action="rollback-cancel"]'));
const cancelled = { gone: $(".rollback-confirm") === null, focusIsButton: document.activeElement === button(), posts: posts.length };
// Confirmer envoie l'intention et referme la confirmation.
click(button());
click($('[data-action="rollback-confirm"]'));
done({
  info, confirmed, escaped, cancelled,
  posted: posts.map((p) => [p.url, p.body]),
  closed: $(".rollback-confirm") === null,
  focusIsButton: document.activeElement === button(),
  problems: store.state.problems,
});
""",
    )
    assert out["problems"] == []
    assert out["info"] == {
        "label": "Rollback vers v1.2.0",
        "cls": "btn btn-danger",
        "aria": None,
        "stagingHas": False,
        "confirmBefore": True,
    }
    confirmed = out["confirmed"]
    assert confirmed["role"] == "group" and confirmed["focusIsGroup"] is True
    assert confirmed["question"] == (
        "Revenir à v1.2.0 en prod simulée ? v1.3.0 sera retirée de la prod ; "
        "son artefact reste construit."
    )
    assert confirmed["buttons"] == [
        ["Confirmer le rollback", "btn btn-danger"],
        ["Annuler", "btn btn-secondary"],
    ]
    assert confirmed["posts"] == 0  # rien ne part avant la confirmation
    assert out["escaped"] == {"gone": True, "focusIsButton": True, "posts": 0}
    assert out["cancelled"] == {"gone": True, "focusIsButton": True, "posts": 0}
    assert out["posted"] == [["/api/ws/w/delivery_rollback", {"env": "prod"}]]
    assert out["closed"] is True and out["focusIsButton"] is True


@pytest.mark.slow
def test_apres_le_rollback_le_bouton_est_inactif_avec_sa_raison_et_v1_3_0_est_retiree(
    tmp_path: Path, rollbacks: dict
) -> None:
    out = _js(
        tmp_path,
        rollbacks,
        """
load("back");
click(tab("delivery"));
const button = $('[data-action="delivery-rollback"]');
const reason = document.getElementById(button.getAttribute("aria-describedby"));
const info = {
  label: button.textContent,
  aria: button.getAttribute("aria-disabled"),
  disabled: button.hasAttribute("disabled"),
  reason: reason.textContent,
  reasonClass: reason.className,
  history: texts('.env-card[data-env="prod"] .env-history-entry'),
  retired: texts(".env-history-retired"),
  retiredClass: $(".env-history-entry.is-retired").className,
};
click(button);
done({
  info,
  confirm: $(".rollback-confirm") === null,
  alert: [$(".scenario-error").textContent, $(".scenario-error").getAttribute("role")],
  posts: posts.length,
  problems: store.state.problems,
});
""",
    )
    info = out["info"]
    assert info["label"] == "Rollback" and info["aria"] == "true" and info["disabled"] is False
    assert info["reason"] == (
        "La prod simulée vient de revenir à v1.2.0. "
        "Pour livrer de nouveau, promouvez une version corrigée depuis staging."
    )
    assert "rollback-reason" in info["reasonClass"]
    words = [h.split(" UTC")[0].rsplit(" ", 1)[0].replace(" retirée", "") for h in info["history"]]
    assert words == ["v1.2.0 rollback", "v1.3.0 promue", "v1.2.0 promue"]
    assert info["retired"] == ["retirée"] and "retirée" in info["history"][1]
    assert "is-retired" in info["retiredClass"]
    # Le clic sur le bouton inactif ne lance rien : il annonce sa raison (role="alert").
    assert out["confirm"] is True and out["posts"] == 0
    assert out["alert"] == [info["reason"], "alert"]
    assert out["problems"] == []
