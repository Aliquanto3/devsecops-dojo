# ruff: noqa: E501, F811
"""Fiche barrière → risque → preuve (Story 11.4) : contenu, preuve vue, HTML autonome, CSV, routes,
lien d'en-tête selon le jalon, fichier des barrières absent ou invalide."""

from __future__ import annotations

import csv
import functools
import http.client
import io
import json
import re
import shutil
from pathlib import Path

import pytest
from test_catalogue import call, cookie, instance  # noqa: F401  (fixtures)
from test_report import fact
from test_shell_js import NODE, _run
from test_shell_ui import get
from test_workspace_dom import MINIDOM

from devsecops_dojo import cli
from devsecops_dojo.barriers import FRAMEWORKS, load_barriers, parse_barriers
from devsecops_dojo.config import Settings
from devsecops_dojo.progress import write_json_atomic
from devsecops_dojo.progress.barrier_sheet import (
    NO_MAPPING_TEXT,
    NO_SCENARIO_TEXT,
    build_sheet,
    missing_proof_text,
    render_csv,
    render_html,
)
from devsecops_dojo.progress.facts import ProgressStore
from devsecops_dojo.web.barrier_sheet import (
    INVALID_TEXT,
    MISSING_TEXT,
    proving_scenarios,
    sheet_data,
)
from devsecops_dojo.web.catalogue import report_font_css
from devsecops_dojo.web.shell import delivered_surfaces

CONTENT = Path(__file__).resolve().parent.parent / "content"
SECRET_TITLE = "Voir un secret refusé avant le commit"
SHORT_NAMES = ["ISO 27001", "NIS2", "DORA", "CRA"]
SHEET_IDS = [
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


def _catalogue():
    catalogue = load_barriers(Settings(content_dir=CONTENT))
    assert catalogue is not None
    return catalogue


def _evidence(barrier_id: str):
    return fact("evidence_seen", "", scenario="secret-dans-un-commit", barrier_id=barrier_id)


def test_une_ligne_par_barriere_dans_l_ordre_de_l_addendum(tmp_path: Path) -> None:
    sheet = build_sheet(tmp_path, _catalogue(), scenarios={"secret-scan": "Un secret"})
    assert [r["id"] for r in sheet["rows"]] == SHEET_IDS
    assert sheet["columns"] == ["Barrière", "Risque", "Preuve"]
    assert [f["key"] for f in sheet["frameworks"]] == list(FRAMEWORKS)
    first = sheet["rows"][0]
    barrier = _catalogue().get("secret-scan")
    assert first["name_text"] == barrier.name_text
    assert first["risk_text"] == barrier.risk_text
    assert {m["mention"] for r in sheet["rows"] for k in FRAMEWORKS for m in r["mappings"][k]} == {
        "explicite",
        "interprétation",
    }


def test_preuve_vue_ou_pas_encore_vue(tmp_path: Path) -> None:
    write_json_atomic(tmp_path / "progress.json", {"schema_version": 1, "facts": []})
    ProgressStore.for_dir(tmp_path).submit([_evidence("secret-scan")])
    sheet = build_sheet(
        tmp_path,
        _catalogue(),
        scenarios={"secret-scan": "Un secret", "protection": "Push direct"},
    )
    rows = {r["id"]: r for r in sheet["rows"]}
    assert rows["secret-scan"]["evidence_seen"] is True
    assert rows["secret-scan"]["proof_text"] == _catalogue().get("secret-scan").evidence_text
    assert rows["protection"]["evidence_seen"] is False
    assert rows["protection"]["proof_text"] == "Preuve pas encore vue : scénario Push direct"
    assert rows["rollback"]["proof_text"] == f"Preuve pas encore vue : {NO_SCENARIO_TEXT}"
    assert missing_proof_text(None) == f"Preuve pas encore vue : {NO_SCENARIO_TEXT}"


def test_sans_progress_json_aucune_preuve_vue(tmp_path: Path) -> None:
    sheet = build_sheet(tmp_path, _catalogue())
    assert not any(r["evidence_seen"] for r in sheet["rows"])
    assert not (tmp_path / "progress.json").exists()


def test_scenario_cite_deduit_du_contenu() -> None:
    found = proving_scenarios(Settings(content_dir=CONTENT))
    assert found["secret-scan"] == SECRET_TITLE
    assert {"static-analysis", "dependencies", "coverage", "review", "protection"} <= set(found)
    assert found["static-analysis"] == "Bloquer une PR sur du code vulnérable"
    for barrier in ("tag-semver", "delivery-approval", "rollback"):
        assert barrier not in found


def test_html_autonome_hors_ligne_et_impression(tmp_path: Path) -> None:
    sheet = sheet_data(Settings(content_dir=CONTENT, data_dir=tmp_path))
    html = render_html(sheet, report_font_css())
    assert "http://" not in html and "https://" not in html
    assert "<link" not in html and "<script" not in html and "@import" not in html
    assert not re.search(r"""url\((?!["']?data:)""", html)
    assert "@media print" in html and "#FFFFFF" in html
    assert "box-shadow: none" in html and "background-image: none" in html
    assert html.count("<tr>") == 1 + len(SHEET_IDS)
    heads = re.findall(r'<th scope="col"(?: title="([^"]*)")?>([^<]*)</th>', html)
    assert [name for _, name in heads] == ["Barrière", "Risque", "Preuve", *SHORT_NAMES]
    assert [title for title, _ in heads[3:]] == [
        "ISO 27001:2022, annexe A",
        *(f["label"] for f in sheet["frameworks"][1:]),
    ]
    assert "Référentiels : ISO 27001 : ISO 27001:2022, annexe A ; NIS2 : " in html
    assert 'class="explicit"' in html and 'class="interpretation"' in html
    assert "(interprétation)" in html and "(explicite)" in html
    assert f"Preuve pas encore vue : scénario {SECRET_TITLE}" in html
    assert "Rien n&#39;est envoyé" in html


def test_html_echappe_les_textes() -> None:
    sheet = {
        "title": "t",
        "generated_text": "x",
        "privacy_text": "p",
        "available": True,
        "none_text": NO_MAPPING_TEXT,
        "columns": ["Barrière", "Risque", "Preuve"],
        "frameworks": [{"key": "iso27001", "name": "ISO 27001", "label": "<i>ISO</i>"}],
        "rows": [
            {
                "name_text": "<b>x</b>",
                "risk_text": "r",
                "proof_text": "p",
                "mappings": {"iso27001": []},
            }
        ],
    }
    html = render_html(sheet)
    assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt;" in html
    assert "Aucune correspondance" in html
    assert "<i>ISO</i>" not in html and 'title="&lt;i&gt;ISO&lt;/i&gt;"' in html


def test_csv_bom_point_virgule_accents_et_une_ligne_par_barriere(tmp_path: Path) -> None:
    sheet = sheet_data(Settings(content_dir=CONTENT, data_dir=tmp_path))
    raw = render_csv(sheet)
    assert raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    assert "\r\n" in text
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    assert rows[0][:3] == ["Barrière", "Risque", "Preuve"]
    assert rows[0][3:] == SHORT_NAMES
    assert len(rows) == 1 + len(SHEET_IDS)
    assert all(len(r) == 7 for r in rows)
    barrier = _catalogue().get("secret-scan")
    assert rows[1][0] == barrier.name_text and rows[1][1] == barrier.risk_text
    assert "é" in text
    item = barrier.mappings["iso27001"][0]
    assert f"{item.ref} {item.title} ({item.mention})" in rows[1][3].splitlines()
    assert rows[1][3].count("(interprétation)") == len(barrier.mappings["iso27001"])


def test_csv_met_entre_guillemets_un_texte_avec_point_virgule(tmp_path: Path) -> None:
    sheet = build_sheet(tmp_path, _catalogue())
    sheet["rows"][0]["risk_text"] = "a ; b"
    raw = render_csv(sheet).decode("utf-8-sig")
    assert '"a ; b"' in raw
    assert list(csv.reader(io.StringIO(raw), delimiter=";"))[1][1] == "a ; b"


def test_csv_neutralise_une_formule(tmp_path: Path) -> None:
    sheet = build_sheet(tmp_path, _catalogue())
    sheet["rows"][0]["name_text"] = "=1+1"
    sheet["rows"][0]["mappings"]["nis2"] = [
        {"ref": "@SUM(A1)", "title": "t", "mention": "explicite"}
    ]
    sheet["rows"][1]["mappings"]["dora"] = []
    sheet["frameworks"][3]["name"] = "+CRA"
    rows = list(csv.reader(io.StringIO(render_csv(sheet).decode("utf-8-sig")), delimiter=";"))
    assert rows[1][0] == "'=1+1"
    assert rows[1][4] == "'@SUM(A1) t (explicite)"
    assert rows[0][6] == "'+CRA"
    assert rows[2][5] == NO_MAPPING_TEXT


def test_facts_mal_formes_ignores_sans_erreur(tmp_path: Path) -> None:
    from devsecops_dojo.progress.report import build_report

    seen = {"kind": "evidence_seen", "barrier_id": "secret-scan"}
    for facts in ("abc", {"a": 1}, ["x", 3, None, seen]):
        write_json_atomic(tmp_path / "progress.json", {"schema_version": 1, "facts": facts})
        rows = {r["id"]: r for r in build_sheet(tmp_path, _catalogue())["rows"]}
        assert rows["secret-scan"]["evidence_seen"] is (facts == ["x", 3, None, seen])
        assert build_report(tmp_path)["empty"] is True


def _broken_content(tmp_path: Path, text: str | None) -> Settings:
    content = tmp_path / "content"
    shutil.copytree(CONTENT, content)
    if text is None:
        (content / "barriers.yaml").unlink()
    else:
        (content / "barriers.yaml").write_text(text, encoding="utf-8")
    return Settings(content_dir=content, data_dir=tmp_path / "data")


@pytest.mark.parametrize(
    ("text", "expected"),
    [(None, MISSING_TEXT), ("schema_version: 9\n", INVALID_TEXT), ("a: [", INVALID_TEXT)],
)
def test_fichier_des_barrieres_absent_ou_invalide(
    tmp_path: Path, text: str | None, expected: str
) -> None:
    settings = _broken_content(tmp_path, text)
    sheet = sheet_data(settings)
    assert sheet["available"] is False and sheet["rows"] == []
    assert sheet["error_text"] == expected
    assert expected in render_html(sheet)
    assert expected in render_csv(sheet).decode("utf-8-sig")
    assert render_csv(sheet).startswith(b"\xef\xbb\xbf")


def test_schema_valide_par_le_module_des_barrieres() -> None:
    text = (CONTENT / "barriers.yaml").read_text(encoding="utf-8")
    assert len(parse_barriers(text).sheet()) == 9


def test_routes_fiche_et_exports(instance: cli.Instance, cookie: dict) -> None:  # noqa: F811
    status, body = call(instance, "GET", "/api/fiche", cookie)
    assert status == 200 and body["available"] is True
    assert [r["id"] for r in body["rows"]] == SHEET_IDS
    conn = http.client.HTTPConnection(cli.HOST, instance.port, timeout=10)
    conn.request("GET", "/api/fiche/export?format=csv", headers=cookie)
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    assert resp.status == 200
    assert resp.getheader("Content-Type") == "text/csv; charset=utf-8"
    assert (
        resp.getheader("Content-Disposition") == 'attachment; filename="fiche-devsecops-dojo.csv"'
    )
    assert raw.startswith(b"\xef\xbb\xbf")
    status, body = call(instance, "GET", "/api/fiche/export?format=html", cookie)
    assert status == 200 and body.startswith(b"<!doctype html>")
    status, body = call(instance, "GET", "/api/fiche/export?format=pdf", cookie)
    assert (
        status == 422 and body["reason_text"] == "Ce format n'existe pas. Choisissez HTML ou CSV."
    )


def test_route_fiche_avec_progress_illisible(
    tmp_path: Path, instance: cli.Instance, cookie: dict
) -> None:  # noqa: F811
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data" / "progress.json").write_text("{", encoding="utf-8")
    status, body = call(instance, "GET", "/api/fiche", cookie)
    assert status == 500 and "progress.json" in body["reason_text"]


@pytest.mark.parametrize(("milestone", "shown"), [("v0.2", False), ("v0.3", True)])
def test_lien_fiche_de_l_entete_selon_le_jalon(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, milestone: str, shown: bool
) -> None:
    from devsecops_dojo.web import create_app

    assert ("fiche" in [s.key for s in delivered_surfaces(milestone)]) is shown
    monkeypatch.setattr(cli, "create_app", functools.partial(create_app, milestone=milestone))
    inst = cli.start_instance(Settings(data_dir=tmp_path / "data"))
    try:
        resp, _ = get(inst, f"/?t={inst.token}")
        jar = {"Cookie": resp.getheader("Set-Cookie", "").split(";")[0]}
        _, body = get(inst, "/api/shell", jar)
        surfaces = {s["path"]: s["label"] for s in json.loads(body)["surfaces"]}
        assert ("/fiche" in surfaces) is shown
        if shown:
            assert surfaces["/fiche"] == "Fiche"
        resp, _ = get(inst, "/fiche", jar)
        assert resp.status == (200 if shown else 404)
        resp, _ = get(inst, "/api/fiche", jar)  # l'API existe sous les deux jalons
        assert resp.status == 200
    finally:
        inst.stop()


pytestmark_dom = pytest.mark.skipif(
    NODE is None, reason="Node absent : comportement JS non exécuté"
)


@pytestmark_dom
def test_page_fiche_sous_node(tmp_path: Path) -> None:
    sheet = build_sheet(tmp_path, _catalogue(), scenarios={"secret-scan": "Un secret"})
    sheet["rows"][0]["mappings"]["cra"] = []  # sans correspondance : même texte qu'à l'export
    script = f"""
import {{ installDom, makeEvent }} from "{MINIDOM}";
const {{ document, main }} = installDom();
const {{ renderSheet }} = await import("@JS@/fiche.js");
const $$ = (s) => [...document.querySelectorAll(s)];
renderSheet(main, {json.dumps(sheet)});
console.log(JSON.stringify({{
  titles: $$("thead th").slice(3).map((t) => t.getAttribute("title")),
  none: $$(".sheet-mappings").filter((c) => !c.querySelector("ul")).map((c) => c.textContent),
  sources: $$(".sheet-frameworks")[0].textContent,
  rows: $$(".sheet-row").length,
  heads: $$("thead th").map((t) => t.textContent),
  proof: $$(".sheet-proof")[0].textContent,
  buttons: $$(".sheet-actions button").map((b) => b.textContent),
  tags: [$$(".sheet-tag-explicit").length, $$(".sheet-tag-interpretation").length],
}}));
"""
    out = json.loads(_run(tmp_path, script))
    assert out["rows"] == 9
    assert out["heads"] == ["Barrière", "Risque", "Preuve", *SHORT_NAMES]
    assert out["titles"] == [f["label"] for f in sheet["frameworks"]]
    assert out["none"] and set(out["none"]) == {NO_MAPPING_TEXT}
    assert out["sources"].startswith("Référentiels : ISO 27001 : ISO 27001:2022, annexe A ; ")
    assert out["proof"] == "Preuve pas encore vue : scénario Un secret"
    assert out["buttons"] == ["Exporter la fiche en HTML", "Exporter la fiche en CSV"]
    mentions = [m["mention"] for r in sheet["rows"] for k in FRAMEWORKS for m in r["mappings"][k]]
    assert out["tags"] == [mentions.count("explicite"), mentions.count("interprétation")]
    assert out["tags"][0] > 0 and out["tags"][1] > 0


@pytestmark_dom
def test_page_fiche_sans_fichier_des_barrieres_sous_node(tmp_path: Path) -> None:
    sheet = build_sheet(tmp_path, None, error_text=MISSING_TEXT)
    script = f"""
import {{ installDom }} from "{MINIDOM}";
const {{ document, main }} = installDom();
const {{ renderSheet }} = await import("@JS@/fiche.js");
renderSheet(main, {json.dumps(sheet)});
console.log(JSON.stringify({{ alert: document.querySelector(".sheet-error").textContent,
  table: !!document.querySelector(".sheet-table") }}));
"""
    out = json.loads(_run(tmp_path, script))
    assert out == {"alert": MISSING_TEXT, "table": False}
