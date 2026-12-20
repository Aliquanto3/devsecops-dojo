"""Faits du premier passage : ajout seulement, idempotents, états dérivés (AD-14).

`progress.json` porte une liste `facts`. Un fait est identifié par ce qu'il constate :
`(kind, parcours, scenario_id, mode, step_id[, palier])`. Le premier fait d'une identité reste
et n'est jamais remplacé : un Recommencer qui refait l'étape, ou une soumission rejouée après
un arrêt brutal, est ignoré. La clé d'idempotence `(workspace_id, epoch, op_id)` est consignée
dans le fait ; elle désigne l'opération qui l'a produit.

Le moteur écrit `run.json` d'abord, puis soumet les faits (`ProgressStore.submit`) ; au
démarrage il soumet ceux qui manquent. Tout passe par un verrou unique par dossier de données
et une écriture atomique.
"""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from devsecops_dojo.progress import FILENAME, ensure_progress, load_progress, write_json_atomic

FactKind = Literal[
    "step_validated",
    "quiz_first_attempt",
    "hint_opened",
    "scenario_completed",
    "scenario_reset",
    "evidence_seen",
]
ScenarioState = Literal["todo", "in_progress", "done"]
RESTART_KIND = "scenario_reset"
"""Fait « remise à zéro » émis par Recommencer (story 4.4) : un fait par remise (`op_id` dans
l'identité). Le rapport (6.5) les compte ; `derive` les ignore pour l'état, et ne retient pour le
score et les indices que les faits d'avant la première remise. Contrat partagé : ne pas renommer
sans aligner `derive` et `progress.report`."""


class Fact(BaseModel):
    """Un fait du premier passage. Les champs facultatifs dépendent du `kind`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: FactKind
    track: str
    scenario_id: str
    mode: str
    step_id: str = ""
    """Vide pour `scenario_completed`."""
    workspace_id: str
    epoch: int
    op_id: str
    at: str = ""
    """Horodatage ISO 8601 (renseigné à l'ajout s'il manque)."""
    correct: bool | None = None
    """`quiz_first_attempt` : le premier essai était-il juste ?"""
    tier: int | None = None
    """`hint_opened` : palier de l'indice."""
    delay_ms: int | None = None
    """`hint_opened` : temps écoulé avant la demande."""
    read_ms: int | None = None
    """`hint_opened` : temps de lecture."""
    barrier_id: str = ""
    """`evidence_seen` : la barrière (`content/chain.yaml`) dont la preuve s'est affichée."""

    @property
    def identity(self) -> tuple[Any, ...]:
        base = (self.kind, self.track, self.scenario_id, self.mode)
        if self.kind == "scenario_completed":
            return base
        if self.kind == "evidence_seen":
            return (*base, self.barrier_id)
        if self.kind == "hint_opened":
            return (*base, self.step_id, self.tier)
        if self.kind == RESTART_KIND:
            return (*base, self.op_id)  # un fait par remise à zéro (story 4.4)
        return (*base, self.step_id)


class ScenarioProgress(BaseModel):
    """États dérivés d'un scénario (jamais écrits dans `progress.json`)."""

    state: ScenarioState = "todo"
    steps_validated: list[str] = Field(default_factory=list)
    quiz_total: int = 0
    quiz_correct: int = 0
    first_try_score: int | None = None
    """Pourcentage de premiers essais justes ; `None` sans quiz ni désignation."""
    hints: int = 0
    """Nombre d'indices ouverts (un par palier et par étape)."""


def derive(
    facts: list[dict[str, Any]], track: str, scenario_id: str, mode: str
) -> ScenarioProgress:
    """« À faire », « En cours » ou « Terminé », score du premier coup et indices."""
    mine = [
        f
        for f in facts
        if (f.get("track"), f.get("scenario_id"), f.get("mode")) == (track, scenario_id, mode)
        # Une remise à zéro ne fait ni commencer ni avancer un scénario (premier passage = foi).
        and f.get("kind") != RESTART_KIND
    ]
    validated = [f["step_id"] for f in mine if f.get("kind") == "step_validated"]
    # Score du premier coup et indices : seuls les faits antérieurs à la première remise à zéro
    # comptent (story 4.4, « mon premier passage reste la mesure »). `facts` est dans l'ordre
    # d'ajout de `progress.json` (ajout seulement).
    first_pass = _before_first_reset(facts, track, scenario_id, mode)
    quizzes = [f for f in first_pass if f.get("kind") == "quiz_first_attempt"]
    correct = sum(1 for f in quizzes if f.get("correct") is True)
    done = any(f.get("kind") == "scenario_completed" for f in mine)
    return ScenarioProgress(
        state="done" if done else ("in_progress" if mine else "todo"),
        steps_validated=validated,
        quiz_total=len(quizzes),
        quiz_correct=correct,
        first_try_score=round(100 * correct / len(quizzes)) if quizzes else None,
        hints=sum(1 for f in first_pass if f.get("kind") == "hint_opened"),
    )


def _before_first_reset(
    facts: list[dict[str, Any]], track: str, scenario_id: str, mode: str
) -> list[dict[str, Any]]:
    """Faits du scénario ajoutés avant son premier `scenario_reset` (tous s'il n'y en a pas)."""
    kept: list[dict[str, Any]] = []
    for f in facts:
        if (f.get("track"), f.get("scenario_id"), f.get("mode")) != (track, scenario_id, mode):
            continue
        if f.get("kind") == RESTART_KIND:
            break
        kept.append(f)
    return kept


def _identity(raw: dict[str, Any]) -> tuple[Any, ...]:
    try:
        return Fact.model_validate(raw).identity
    except ValueError:
        return ("invalid", repr(sorted(raw.items())))


class ProgressStore:
    """Seul écrivain de `progress.json` pour un dossier de données (verrou unique)."""

    _stores: dict[Path, ProgressStore] = {}
    _registry_lock = threading.Lock()

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self._lock = threading.Lock()

    @classmethod
    def for_dir(cls, data_dir: Path) -> ProgressStore:
        """Un seul magasin, donc un seul verrou, par dossier de données."""
        key = data_dir.resolve()
        with cls._registry_lock:
            found = cls._stores.get(key)
            if found is None:
                found = cls._stores[key] = cls(key)
            return found

    def facts(self) -> list[dict[str, Any]]:
        """Faits enregistrés (copie) ; aucun fichier : liste vide, sans rien créer.

        `facts` qui n'est pas une liste, ou entrée qui n'est pas un objet (fichier modifié à la
        main) : ignorés, comme `last_opened` ; les lecteurs n'ont que des `dict`."""
        with self._lock:
            path = self.data_dir / FILENAME
            if not path.exists():
                return []
            raw = load_progress(path).get("facts")
        if not isinstance(raw, list):
            return []
        return [dict(f) for f in raw if isinstance(f, dict)]

    def submit(self, facts: list[Fact]) -> list[Fact]:
        """Ajoute les faits nouveaux ; rend ceux qui ont été ajoutés (doublons ignorés).

        Un fichier d'une version future n'est pas modifié (`FutureSchemaError`).
        """
        if not facts:
            return []
        with self._lock:
            data = ensure_progress(self.data_dir, datetime.now().astimezone())
            stored: list[dict[str, Any]] = list(data.get("facts") or [])
            seen = {_identity(f) for f in stored}
            added: list[Fact] = []
            for fact in facts:
                if fact.identity in seen:
                    continue
                seen.add(fact.identity)
                if not fact.at:
                    now = datetime.now().astimezone().isoformat(timespec="seconds")
                    fact = fact.model_copy(update={"at": now})
                added.append(fact)
                stored.append(fact.model_dump(mode="json", exclude_none=True))
            if added:
                write_json_atomic(self.data_dir / FILENAME, {**data, "facts": stored})
            return added

    def set_last_opened(self, track: str, scenario_id: str, mode: str) -> None:
        """Consigne le dernier scénario ouvert (Story 6.4), clé de tête de `progress.json` ;
        ce n'est pas un fait du premier passage : il se remplace à chaque ouverture."""
        with self._lock:
            data = ensure_progress(self.data_dir, datetime.now().astimezone())
            current = {"track": track, "scenario_id": scenario_id, "mode": mode}
            previous = data.get("last_opened")
            if isinstance(previous, dict) and {k: previous.get(k) for k in current} == current:
                return
            stamp = datetime.now().astimezone().isoformat(timespec="seconds")
            write_json_atomic(
                self.data_dir / FILENAME, {**data, "last_opened": {**current, "at": stamp}}
            )

    def last_opened(self) -> tuple[str, str, str] | None:
        """`(parcours, scenario_id, mode)` du dernier scénario ouvert ; `None` s'il n'y en a pas."""
        with self._lock:
            path = self.data_dir / FILENAME
            if not path.exists():
                return None
            raw = load_progress(path).get("last_opened")
        if not isinstance(raw, dict):
            return None
        track, scenario_id, mode = raw.get("track"), raw.get("scenario_id"), raw.get("mode")
        if isinstance(track, str) and isinstance(scenario_id, str) and isinstance(mode, str):
            return track, scenario_id, mode
        return None

    def progress(self, track: str, scenario_id: str, mode: str) -> ScenarioProgress:
        """États dérivés d'un scénario (une lecture du fichier)."""
        return derive(self.facts(), track, scenario_id, mode)

    def all_progress(self) -> dict[tuple[str, str, str], ScenarioProgress]:
        """États dérivés de chaque `(parcours, scenario_id, mode)` ayant au moins un fait, en une
        lecture et un passage (accueil) ; un scénario absent est « À faire »."""
        groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        for raw in self.facts():
            key = (raw.get("track"), raw.get("scenario_id"), raw.get("mode"))
            if all(isinstance(part, str) for part in key):
                groups.setdefault(key, []).append(raw)  # type: ignore[arg-type]
        return {key: derive(group, *key) for key, group in groups.items()}
