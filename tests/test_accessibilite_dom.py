# ruff: noqa: E501
"""Accessibilité des pages réelles (Story 12.3) : contrôle ARIA et clavier, sous Node.

`main.js` tourne tel quel sur la doublure de DOM, dans la coquille réelle (`index.html`), contre
le vrai serveur (jalon v0.3, pour couvrir la Fiche) : aucune donnée n'est inventée. Le contrôle
(`tests/js/a11y.mjs`) suit WAI-ARIA 1.2 : rôles et attributs connus, valeurs permises, références
résolues, `id` uniques, nom accessible, contexte requis, aucun clic sans accès au clavier, aucun
élément focalisable sous `aria-hidden`. La mise en page, le rendu des couleurs et la lecture réelle
par NVDA restent à l'audit manuel (fiche de la story, « Audit manuel d'Anaël »).
"""

from __future__ import annotations

import functools
import http.client
import json
import time
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path

import pytest
from static_rules import STATIC
from test_catalogue import call
from test_shell_js import NODE, _run

from devsecops_dojo import cli
from devsecops_dojo.config import Settings

pytestmark = pytest.mark.skipif(NODE is None, reason="Node absent : comportement JS non exécuté")

JS_DIR = Path(__file__).resolve().parent / "js"
MINIDOM = (JS_DIR / "minidom.mjs").as_uri()
A11Y = (JS_DIR / "a11y.mjs").as_uri()
WORKSPACE = "no_ai.pr-merge.A"
WAIT_S = 60.0


class _Tree(HTMLParser):
    """`<body>` de `index.html` en arbre JSON : [balise, attributs, enfants] ou texte."""

    VOID = {"meta", "link", "input", "br", "img", "rect", "path", "circle"}

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[list] = []
        self.body: list | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = [tag, {k: v or "" for k, v in attrs}, []]
        if tag == "body":
            self.body = node
        if self.stack:
            self.stack[-1][2].append(node)
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.stack:
            self.stack[-1][2].append([tag, {k: v or "" for k, v in attrs}, []])

    def handle_endtag(self, tag: str) -> None:
        if tag not in self.VOID and self.stack and self.stack[-1][0] == tag:
            self.stack.pop()

    def handle_data(self, data: str) -> None:
        if self.stack and data.strip():
            self.stack[-1][2].append(data)


def _index_body() -> list:
    parser = _Tree()
    parser.feed((STATIC / "index.html").read_text(encoding="utf-8"))
    assert parser.body is not None
    return parser.body


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory, git_path: Path) -> Iterator[dict]:
    """Vrai serveur au jalon v0.3, un espace `pr-merge` ouvert et prêt."""
    from devsecops_dojo.web import create_app

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(cli, "create_app", functools.partial(create_app, milestone="v0.3"))
        data = tmp_path_factory.mktemp("a11y") / "data"
        inst = cli.start_instance(Settings(data_dir=data))
    try:
        conn = http.client.HTTPConnection(cli.HOST, inst.port, timeout=10)
        conn.request("GET", f"/?t={inst.token}")
        resp = conn.getresponse()
        resp.read()
        conn.close()
        cookie = {"Cookie": resp.getheader("Set-Cookie", "").split(";")[0]}
        status, _ = call(
            inst,
            "POST",
            "/api/open",
            cookie,
            {"scenario_id": "pr-merge", "mode": "A", "track": "no_ai"},
        )
        assert status in (200, 202)
        deadline = time.monotonic() + WAIT_S
        while True:
            status, state = call(inst, "GET", f"/api/ws/{WORKSPACE}/state", cookie)
            if status == 200 and state["state"] == "idle" and state["epoch"] >= 1:
                break
            assert time.monotonic() < deadline, state
            time.sleep(0.1)
        yield {"port": inst.port, "cookie": cookie["Cookie"]}
    finally:
        inst.stop()


def _page(tmp_path: Path, server: dict, path: str, body: str = "") -> dict:
    """Charge `path` comme le navigateur : coquille, `main.js`, attente du calme réseau."""
    script = f"""
import {{ installDom, memoryStorage, press }} from "{MINIDOM}";
const {{ auditA11y, tabOrder, describe, accessibleName, roleOf }} = await import("{A11Y}");
const realFetch = globalThis.fetch;
const {{ document }} = installDom({{ width: 1920, height: 1080 }});
const html = document.createElement("html");
html.setAttribute("lang", "fr");
document.replaceChildren(html);
html.append(document.body);
document.documentElement = html;
const build = (node) => {{
  if (typeof node === "string") return node;
  const [tag, attrs, children] = node;
  const el = ["svg", "rect", "path", "circle"].includes(tag) ? document.createElementNS("http://www.w3.org/2000/svg", tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  el.append(...children.map(build));
  return el;
}};
const shell = {json.dumps(_index_body())};
document.body.replaceChildren(...shell[2].map(build));
const storage = memoryStorage({{ "wds.track": "no_ai" }});
globalThis.localStorage = storage;
globalThis.window.localStorage = storage;
globalThis.window.location = {{ pathname: {json.dumps(path)}, search: "", assign: () => {{}} }};
let inflight = 0, last = Date.now();
const origin = "http://{cli.HOST}:{server["port"]}";
globalThis.fetch = async (url, opts = {{}}) => {{
  inflight++;
  try {{
    const headers = {{ ...(opts.headers || {{}}), Cookie: {json.dumps(server["cookie"])}, Origin: origin }};
    if (opts.method === "POST" && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
    return await realFetch(origin + url, {{ ...opts, headers }});
  }} finally {{ inflight--; last = Date.now(); }}
}};
const settle = async () => {{
  const start = Date.now();
  await new Promise((r) => setTimeout(r, 100));
  while ((inflight > 0 || Date.now() - last < 300) && Date.now() - start < 20000) await new Promise((r) => setTimeout(r, 50));
}};
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const order = () => tabOrder(document.body).map((el) => [describe(el), accessibleName(el)]);
await import("@JS@/main.js");
await settle();
const report = {{ issues: auditA11y(document.body), title: $("#page-title").textContent }};
{body}
console.log(JSON.stringify(report));
process.exit(0);
"""
    return json.loads(_run(tmp_path, script))


PAGES = [
    ("/", "Catalogue"),
    ("/diagnostic", "Diagnostic"),
    ("/vocabulaire", "Vocabulaire"),
    ("/fiche", "Fiche de barrières"),
]


@pytest.mark.slow
@pytest.mark.parametrize(("path", "title"), PAGES)
def test_pages_annexes_sans_ecart_aria(tmp_path: Path, server: dict, path: str, title: str) -> None:
    out = _page(
        tmp_path,
        server,
        path,
        """
report.order = order();
report.h1 = $$("h1").length;
report.current = $$("#surfaces a").filter((a) => a.getAttribute("aria-current") === "page").map((a) => a.textContent);
""",
    )
    assert out["issues"] == []
    assert out["h1"] == 1 and out["title"]
    # Ordre de Tab = ordre du DOM : lien d'évitement, marque, surfaces, outils, puis le contenu.
    first = [name for _, name in out["order"][:2]]
    assert first == ["Aller au contenu", "DevSecOps Dojo"]
    assert out["current"] == [out["title"]]


@pytest.mark.slow
def test_espace_de_travail_sans_ecart_aria(tmp_path: Path, server: dict) -> None:
    out = _page(
        tmp_path,
        server,
        f"/espace/{WORKSPACE}",
        """
report.order = order().map(([d, n]) => n);
report.panes = $$(".pane").length;
report.live = $$('[role="status"], [role="alert"], [role="log"], [aria-live]').map((el) => roleOf(el) || el.getAttribute("aria-live"));
""",
    )
    assert out["issues"] == []
    assert out["panes"] == 4
    assert "status" in out["live"] and "alert" in out["live"]
    # UX (F6) : en-tête, panneau Scénario, puis les vues ; la saisie du terminal ferme la marche.
    order = out["order"]
    assert order[:2] == ["Aller au contenu", "DevSecOps Dojo"]
    assert order.index("Volets") < order.index("Affichage") < order.index("À propos du mode A")
    assert order.index("Recommencer") < order.index("Masquer Dépôt local")
    assert order[-1] == "Commande git"


@pytest.mark.slow
def test_etats_ouverts_sans_ecart_aria(tmp_path: Path, server: dict) -> None:
    """Menu Affichage ouvert, aperçu du rapport ouvert : les surfaces dépliées passent aussi."""
    out = _page(
        tmp_path,
        server,
        "/",
        """
$("#display-trigger").click();
report.menu = auditA11y(document.body);
report.menuOpen = !$("#display-popup").hidden;
$("#theme-picker").focus();
press("Escape");
report.afterEscape = [$("#display-popup").hidden, document.activeElement.id];
const exportButton = $$("button").find((b) => b.textContent.includes("Exporter mon rapport"));
report.hasExport = Boolean(exportButton);
if (exportButton) { exportButton.click(); await settle(); }
report.preview = auditA11y(document.body);
""",
    )
    assert out["menu"] == []
    # Échap referme le menu et rend le focus à son bouton.
    assert out["menuOpen"] is True
    assert out["afterEscape"] == [True, "display-trigger"]
    assert out["hasExport"] is True
    assert out["preview"] == []


# --- états du panneau et des vues, sur les doublures des stories voisines -------------------
# Les données de ces états (désignation, quiz altéré, bilan, correction, question RSSI, carte de
# la chaîne…) viennent des préludes des tests voisins : on y ajoute seulement le contrôle.

STATES = [
    ("test_designation_dom", "", '$(".designate-button").click();'),
    ("test_hints_dom", "", ""),
    (
        "test_quiz_dom",
        "",
        'event(store, "engine_state", { state: "command", reason_text: "" });\nevent(store, "quiz_altered", ALTERED);\nevent(store, "engine_state", { state: "quiz_altered", reason_text: "" });',
    ),
    ("test_summary_dom", "", "mount(SUMMARY);"),
    ("test_correction_dom", "", "const store = setup(OPEN);\nanswer(store, correction(B, false));"),
    (
        "test_rssi_question_dom",
        "",
        'choose("branche_main");\n$(".designate-button").click();\ntagNode("v1.0.0").click();',
    ),
    (
        "test_restart_dom",
        "",
        "const store = mount(FIRST);\n$('[data-action=\"restart-ask\"]').click();",
    ),
    ("test_network_run_dom", "NETWORK_PRELUDE", "mountLlm();\nbutton().click();"),
    (
        "test_chain_band_dom",
        "MAP_CHAIN",
        'main.replaceChildren();\nmountWorkspace(main, { title: "Bac", store, storage, chain: MAP_CHAIN });\n$("#chain-map-toggle").click();',
    ),
]


@pytest.mark.parametrize(("module", "extra", "body"), STATES, ids=[s[0] for s in STATES])
def test_etats_du_panneau_et_des_vues_sans_ecart_aria(
    tmp_path: Path, module: str, extra: str, body: str
) -> None:
    import importlib

    mod = importlib.import_module(module)
    if module in {"test_network_run_dom", "test_chain_band_dom"}:
        from test_workspace_dom import PRELUDE as prelude
    else:
        prelude = mod.PRELUDE
    if extra == "NETWORK_PRELUDE":
        prelude += mod.NETWORK_PRELUDE
    elif extra == "MAP_CHAIN":
        prelude += f"\nconst MAP_CHAIN = {json.dumps(mod.MAP_CHAIN)};\n"
    script = f"""{prelude}
const {{ auditA11y: __audit }} = await import("{A11Y}");
{body}
await new Promise((r) => setTimeout(r, 0));
console.log(JSON.stringify(__audit(document.body)));
"""
    issues = json.loads(_run(tmp_path, script))
    assert issues == [], "\n".join(issues)


# --- le contrôle lui-même : chaque règle relève son écart ------------------------------------


def test_le_controle_aria_releve_chaque_ecart(tmp_path: Path) -> None:
    out = _run(
        tmp_path,
        f"""
import {{ installDom }} from "{MINIDOM}";
const {{ auditA11y, accessibleName }} = await import("{A11Y}");
const {{ document, main }} = installDom();
const add = (tag, attrs = {{}}, text = "") => {{
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (text) el.textContent = text;
  main.append(el);
  return el;
}};
add("div", {{ role: "bouton" }});
add("div", {{ "aria-lable": "x" }});
add("button", {{ "aria-expanded": "oui" }}, "Ouvrir");
add("button", {{ "aria-controls": "absent" }}, "Voir");
add("button");
add("input", {{ id: "champ" }});
add("p", {{ id: "double" }}); add("p", {{ id: "double" }});
add("a", {{ href: "/x", tabindex: "2" }}, "Lien");
add("div", {{ role: "tab" }}, "Onglet");
add("div", {{ class: "carte" }}, "Cliquer").addEventListener("click", () => {{}});
add("div", {{ "aria-hidden": "true" }}).append(document.createElement("button"));
add("section", {{ role: "region" }});
add("svg");
const label = add("label", {{ for: "nomme" }}, "Nom");
add("input", {{ id: "nomme" }});
const ok = add("button", {{}}, "");
ok.append(document.createTextNode("Valider "));
const icon = document.createElement("span"); icon.setAttribute("aria-hidden", "true"); icon.textContent = "✓";
ok.append(icon);
console.log(JSON.stringify({{ issues: auditA11y(main), names: [accessibleName(document.getElementById("nomme")), accessibleName(ok)] }}));
""",
    )
    data = json.loads(out)
    assert data["names"] == ["Nom", "Valider"]
    assert data["issues"] == [
        "id en double : double (2)",
        "div : rôle inconnu « bouton »",
        "div : attribut inconnu aria-lable",
        'button : aria-expanded="oui" invalide',
        "button : aria-controls vers « absent » introuvable",
        "button : button sans nom accessible",
        "input#champ : textbox sans nom accessible",
        "a : tabindex positif (2)",
        "div : tab hors de tablist",
        "div.carte : clic sans accès au clavier",
        "section : region sans nom accessible",
        "svg : svg ni décoratif (aria-hidden) ni nommé",
        "button : focalisable sous aria-hidden",
    ]
