"""Fiche barrière → risque → preuve (Story 11.4, FR-35, AD-14) : la couche web ne fait que servir.

`progress.barrier_sheet` calcule et rend la fiche ; ce module lit le catalogue des barrières, dit en
français ce qui manque, et résout « quel scénario prouve quelle barrière » depuis le contenu.

Règle du scénario cité (« Preuve pas encore vue : scénario <nom> ») : le premier scénario du
vocabulaire (`content/glossary.yaml`, `barrier_id` + `scenario_id`) présent au catalogue ; à défaut,
le `scenario_id` d'un `blocked_by` d'un scénario du catalogue. Aucun des deux : pas de nom inventé,
la fiche écrit « aucun scénario livré ne la prouve encore ».
"""

from __future__ import annotations

import asyncio
from typing import Any

import yaml
from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError

from devsecops_dojo.barriers import FILE_NAME, BarrierCatalogue, read_barriers
from devsecops_dojo.config import Settings
from devsecops_dojo.contracts import AppError
from devsecops_dojo.progress import barrier_sheet
from devsecops_dojo.web.catalogue import load_catalogue, report_font_css
from devsecops_dojo.web.glossary import load_glossary

MISSING_TEXT = (
    f"Le fichier des barrières (content/{FILE_NAME}) est introuvable : la fiche ne peut pas "
    "être établie. Réinstallez DevSecOps Dojo ou restaurez ce fichier."
)
INVALID_TEXT = (
    f"Le fichier des barrières (content/{FILE_NAME}) est invalide : la fiche ne peut pas être "
    "établie. Corrigez-le ou restaurez-le (détail dans le journal)."
)


def load_sheet_catalogue(settings: Settings) -> tuple[BarrierCatalogue | None, str]:
    """Catalogue des barrières et, s'il manque ou est invalide, la phrase qui le dit."""
    try:
        return read_barriers(settings), ""
    except FileNotFoundError:
        return None, MISSING_TEXT
    except OSError, UnicodeDecodeError, yaml.YAMLError, ValidationError:
        return None, INVALID_TEXT


def proving_scenarios(settings: Settings) -> dict[str, str]:
    """`barrier_id` → titre du scénario du catalogue qui la prouve (règle dans l'en-tête).

    `web` lit le contenu (catalogue, vocabulaire : chargeurs de `web`, que `progress` ne peut pas
    importer, AD-1) ; la règle elle-même est dans `progress.barrier_sheet` (AD-14)."""
    loaded_all = load_catalogue(settings)
    titles = {
        loaded.scenario.scenario_id: loaded.scenario.title_text
        for loaded in loaded_all
        if loaded.scenario.catalogue
    }
    glossary = load_glossary(settings)
    links: list[tuple[str | None, str | None]] = [
        (term.barrier_id, term.scenario_id) for term in (glossary.terms if glossary else ())
    ]
    links += [
        (blocker.barrier_id, blocker.scenario_id)
        for loaded in loaded_all
        for blocker in loaded.scenario.blocked_by
    ]
    return barrier_sheet.proving_scenarios(titles, links)


def sheet_data(settings: Settings) -> dict[str, Any]:
    """Fiche calculée à la lecture. Lit le disque : à appeler hors de la boucle d'événements."""
    catalogue, error_text = load_sheet_catalogue(settings)
    scenarios = proving_scenarios(settings) if catalogue is not None else {}
    return barrier_sheet.build_sheet(
        settings.resolved_data_dir(), catalogue, scenarios=scenarios, error_text=error_text
    )


def _refusal(status: int, reason_text: str) -> JSONResponse:
    return JSONResponse({"reason_text": reason_text}, status_code=status)


def install_sheet_routes(app: FastAPI, settings: Settings) -> None:
    @app.get("/api/fiche")
    async def sheet() -> Response:
        """`barrier-sheet` : la fiche et ses textes (jamais d'erreur muette : `error_text`)."""
        try:
            return JSONResponse(await asyncio.to_thread(sheet_data, settings))
        except AppError as error:  # progress.json illisible ou d'une version future
            return _refusal(500, f"{error.cause_text} {error.action_text}")

    @app.get("/api/fiche/export")
    async def sheet_export(format: str = "html") -> Response:
        """Fichier de la fiche (`html` ou `csv`) que l'apprenant enregistre : rien n'est envoyé."""
        if format not in barrier_sheet.EXPORT_NAMES:
            return _refusal(422, "Ce format n'existe pas. Choisissez HTML ou CSV.")

        def render() -> bytes:
            data = sheet_data(settings)
            if format == "csv":
                return barrier_sheet.render_csv(data)
            return barrier_sheet.render_html(data, report_font_css()).encode("utf-8")

        try:
            content = await asyncio.to_thread(render)
        except AppError as error:
            return _refusal(500, f"{error.cause_text} {error.action_text}")
        name = barrier_sheet.EXPORT_NAMES[format]
        return Response(
            content,
            media_type=barrier_sheet.EXPORT_TYPES[format],
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )
