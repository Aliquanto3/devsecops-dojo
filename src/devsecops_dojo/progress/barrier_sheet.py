# ruff: noqa: E501
"""Fiche barrière → risque → preuve, exportable (Story 11.4, FR-35, AD-14).

La fiche est calculée à la lecture : les textes viennent de `content/barriers.yaml`
(`devsecops_dojo.barriers`, source unique), la preuve « vue » des faits `evidence_seen` de
`progress.json`. Rien n'est écrit. `web` ne fait que la servir (AD-1) : il passe le catalogue lu et
les titres des scénarios qui prouvent chaque barrière. Rendus : HTML autonome (Jinja2, styles et
polices en ligne, aucune ressource externe, AD-13) et CSV UTF-8 avec BOM, séparateur `;`.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, select_autoescape

from devsecops_dojo.barriers import FRAMEWORKS, BarrierCatalogue
from devsecops_dojo.progress.facts import ProgressStore
from devsecops_dojo.progress.report import _cell, when_text

SHEET_TITLE = "Fiche barrière, risque et preuve DevSecOps Dojo"
PRIVACY_TEXT = "Rien n'est envoyé : vous choisissez à qui transmettre le fichier."
EXPLICIT = "explicite"
INTERPRETATION = "interprétation"
NO_SCENARIO_TEXT = "aucun scénario livré ne la prouve encore"
COLUMNS = ("Barrière", "Risque", "Preuve")
FRAMEWORK_NAMES = {
    "iso27001": "ISO 27001",
    "nis2": "NIS2",
    "dora": "DORA",
    "cra": "CRA",
}
NO_MAPPING_TEXT = "Aucune correspondance"
EXPORT_NAMES = {"html": "fiche-devsecops-dojo.html", "csv": "fiche-devsecops-dojo.csv"}
EXPORT_TYPES = {
    "html": "text/html; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
}


def missing_proof_text(scenario_title: str | None) -> str:
    """« Preuve pas encore vue : scénario <nom> » ; sans scénario livré, un texte honnête."""
    target = f"scénario {scenario_title}" if scenario_title else NO_SCENARIO_TEXT
    return f"Preuve pas encore vue : {target}"


def mapping_text(item: dict[str, str]) -> str:
    """« 8.28 Codage sécurisé (explicite) » : une correspondance, mention comprise."""
    return f"{item['ref']} {item['title']} ({item['mention']})"


def proving_scenarios(
    titles: dict[str, str], links: Iterable[tuple[str | None, str | None]]
) -> dict[str, str]:
    """`barrier_id` → titre du scénario qui la prouve : premier lien `(barrier_id, scenario_id)`
    dont le scénario est au catalogue (`titles` : `scenario_id` → titre). L'ordre des liens fait
    la règle ; `web` les donne (vocabulaire d'abord, puis `blocked_by` des scénarios)."""
    found: dict[str, str] = {}
    for barrier_id, scenario_id in links:
        if barrier_id and scenario_id in titles:
            found.setdefault(barrier_id, titles[scenario_id])
    return found


def _frameworks(labels: dict[str, str]) -> list[dict[str, str]]:
    """En-têtes courts du critère (`name`) ; libellé long du catalogue (`label`) en légende."""
    return [
        {"key": key, "name": FRAMEWORK_NAMES[key], "label": labels.get(key, FRAMEWORK_NAMES[key])}
        for key in FRAMEWORKS
    ]


def build_sheet(
    data_dir: Path,
    catalogue: BarrierCatalogue | None,
    *,
    scenarios: dict[str, str] | None = None,
    error_text: str = "",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Fiche JSON : une ligne par barrière de l'addendum, dans l'ordre du fichier.

    `scenarios` : `barrier_id` → titre du scénario qui prouve la barrière (donné par `web`) ;
    une barrière absente n'a pas de scénario livré. `catalogue` vide (fichier absent ou invalide) :
    aucune ligne et `error_text` dit en français ce qui manque.
    """
    scenarios = scenarios or {}
    stamp = (now or datetime.now().astimezone()).isoformat(timespec="seconds")
    base: dict[str, Any] = {
        "title": SHEET_TITLE,
        "generated_at": stamp,
        "generated_text": when_text(stamp),
        "privacy_text": PRIVACY_TEXT,
        "columns": list(COLUMNS),
        "legend": {EXPLICIT: "trait plein", INTERPRETATION: "tirets"},
        "none_text": NO_MAPPING_TEXT,
    }
    if catalogue is None:
        return {
            **base,
            "available": False,
            "error_text": error_text or "Le fichier des barrières n'est pas disponible.",
            "frameworks": _frameworks({}),
            "rows": [],
        }
    seen = {
        str(f.get("barrier_id"))
        for f in ProgressStore.for_dir(data_dir).facts()
        if f.get("kind") == "evidence_seen" and f.get("barrier_id")
    }
    rows = []
    for barrier in catalogue.sheet():
        title = scenarios.get(barrier.id)
        proof_seen = barrier.id in seen
        rows.append(
            {
                "id": barrier.id,
                "name_text": barrier.name_text,
                "risk_text": barrier.risk_text,
                "evidence_text": barrier.evidence_text,
                "evidence_seen": proof_seen,
                "scenario_title": title,
                "proof_text": barrier.evidence_text if proof_seen else missing_proof_text(title),
                "mappings": {
                    key: [item.model_dump() for item in barrier.mappings[key]] for key in FRAMEWORKS
                },
            }
        )
    return {
        **base,
        "available": True,
        "error_text": "",
        "frameworks": _frameworks(dict(catalogue.frameworks)),
        "rows": rows,
    }


_TEMPLATE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ s.title }}</title>
<style>
{{ font_css|safe }}
:root { color-scheme: light dark; --ink: #E8ECF2; --bg: #0F1318; --line: #67717E; --soft: #1E242C; }
@media (prefers-color-scheme: light) {
  :root { --ink: #121821; --bg: #F6F8FB; --line: #808A97; --soft: #ECF0F5; }
}
@media print { :root { --ink: #121821; --bg: #FFFFFF; --line: #808A97; --soft: #FFFFFF; } }
body { margin: 0 auto; max-width: 90rem; padding: 1.5rem 1rem; color: var(--ink);
  background: var(--bg);
  font: 1rem/1.5 "Atkinson Hyperlegible", system-ui, 'Segoe UI', Roboto, sans-serif; }
h1 { font: 600 1.6rem/1.3 Sora, system-ui, 'Segoe UI', Roboto, sans-serif; margin: 0 0 .25rem; }
table { width: 100%; border-collapse: collapse; font-size: .9rem; }
th, td { text-align: left; vertical-align: top; padding: .4rem .6rem; border: 1px solid var(--line); }
thead th { background: var(--soft); }
ul { margin: 0; padding: 0; list-style: none; }
li { margin: 0 0 .35rem; }
.explicit { border-bottom: 2px solid var(--ink); }
.interpretation { border-bottom: 2px dashed var(--ink); }
.none { color: var(--ink); }
.privacy, .error { background: var(--soft); border-left: 4px solid var(--line);
  padding: .5rem .75rem; }
@media print {
  body { max-width: none; padding: 0; background: #FFFFFF; color: #121821; }
  table { font-size: 8pt; }
  tr { break-inside: avoid; }
  * { box-shadow: none !important; text-shadow: none !important; background-image: none !important; }
}
</style>
</head>
<body>
<h1>{{ s.title }}</h1>
<p>Établie le {{ s.generated_text }}.</p>
<p class="privacy">{{ s.privacy_text }}</p>
{% if not s.available %}<p class="error" role="alert">{{ s.error_text }}</p>{% else %}
<p>Étiquettes : « explicite » en trait plein, « interprétation » en tirets.</p>
<table>
<thead><tr>{% for c in s.columns %}<th scope="col">{{ c }}</th>{% endfor %}
{% for f in s.frameworks %}<th scope="col" title="{{ f.label }}">{{ f.name }}</th>{% endfor %}</tr></thead>
<tbody>
{% for row in s.rows %}<tr><th scope="row">{{ row.name_text }}</th><td>{{ row.risk_text }}</td>
<td>{{ row.proof_text }}</td>
{% for f in s.frameworks %}<td>{% set items = row.mappings[f.key] %}
{% if items %}<ul>{% for m in items %}<li><span class="{{ 'explicit' if m.mention == 'explicite' else 'interpretation' }}">{{ m.ref }} {{ m.title }}</span> ({{ m.mention }})</li>{% endfor %}</ul>{% else %}<span class="none">{{ s.none_text }}</span>{% endif %}</td>
{% endfor %}</tr>
{% endfor %}</tbody>
</table>
<p class="frameworks">Référentiels : {% for f in s.frameworks %}{{ f.name }} : {{ f.label }}{{ " ; " if not loop.last else "." }}{% endfor %}</p>
{% endif %}
</body>
</html>
"""
_HTML = Environment(autoescape=select_autoescape(default=True)).from_string(_TEMPLATE)


def render_html(sheet: dict[str, Any], font_css: str = "") -> str:
    """HTML autonome : styles et polices (`font_css`, `@font-face` en data URI) dans le fichier."""
    return _HTML.render(s=sheet, font_css=font_css)


def render_csv(sheet: dict[str, Any]) -> bytes:
    """CSV UTF-8 avec BOM, séparateur `;` : une ligne par barrière, une colonne par référentiel
    (une correspondance par ligne de cellule, avec sa mention).

    Les cellules passent par `_cell` (une valeur qui ressemble à une formule est neutralisée).
    Fichier des barrières absent : seule la ligne d'explication est écrite.
    """
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";", lineterminator="\r\n")
    if not sheet["available"]:
        writer.writerow([_cell(sheet["error_text"])])
        return out.getvalue().encode("utf-8-sig")
    writer.writerow(
        [_cell(c) for c in [*sheet["columns"], *(f["name"] for f in sheet["frameworks"])]]
    )
    for row in sheet["rows"]:
        cells = [row["name_text"], row["risk_text"], row["proof_text"]]
        for framework in sheet["frameworks"]:
            items = row["mappings"][framework["key"]]
            cells.append("\n".join(mapping_text(m) for m in items) if items else sheet["none_text"])
        writer.writerow([_cell(value) for value in cells])
    return out.getvalue().encode("utf-8-sig")
