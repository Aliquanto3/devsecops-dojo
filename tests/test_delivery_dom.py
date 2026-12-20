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
