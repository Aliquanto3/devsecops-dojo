"""Barrières de la chaîne : risque, preuve attendue et correspondances (story 11.1, AD-14, FR-35).

`content/barriers.yaml` est la seule source qui décrit une barrière : le risque qu'elle couvre, la
preuve attendue et ses correspondances ISO 27001:2022, NIS2, DORA et CRA, chacune « explicite »
ou « interprétation ». L'entretien RSSI (11.2), la fiche (11.4) et le vocabulaire la lisent par
`load_barriers`. `content/chain.yaml` reste la seule source « station livrée » : il ne fait que
citer des `barrier_id` de ce fichier (le lint de contenu le vérifie, `tests/test_barriers.py`).

Module bas niveau : il n'importe que `config`, pour que `scenarios`, `progress` et `web` le
lisent sans dépendre les uns des autres (AD-1).

Contrat :

```yaml
schema_version: 1
frameworks: {iso27001: "…", nis2: "…", dora: "…", cra: "…"}   # libellés, dans cet ordre
barriers:
  - id: secret-scan                 # kebab-case, unique ; cité par `barrier:<id>` (AD-2)
    name_text: "Détection de secrets (gitleaks)"
    addendum: true                  # une des neuf barrières de la fiche (addendum du PRD)
    risk_text: "…"
    evidence_text: "…"
    mappings:                       # les quatre référentiels, liste vide : aucune correspondance
      iso27001: [{ref: "5.17", title: "Informations d'authentification", mention: interprétation}]
      nis2: […]
      dora: […]
      cra: […]
```
"""

from __future__ import annotations

import logging
import re
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from devsecops_dojo.config import Settings, get_settings

log = logging.getLogger(__name__)

FILE_NAME = "barriers.yaml"

Framework = Literal["iso27001", "nis2", "dora", "cra"]
FRAMEWORKS: tuple[Framework, ...] = ("iso27001", "nis2", "dora", "cra")
"""Référentiels de la fiche, dans l'ordre des colonnes."""

Mention = Literal["explicite", "interprétation"]

BARRIER_ID_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
ISO_REF_PATTERN = r"^[5-8]\.\d{1,2}$"
"""Contrôle de l'annexe A d'ISO 27001:2022, cité par son numéro seul."""
TITLE_MAX = 60
"""Intitulé court : jamais le texte de la norme (protégé), seulement son nom."""


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Correspondence(_Strict):
    """Une correspondance réglementaire d'une barrière."""

    ref: str = Field(min_length=1, max_length=30)
    """Référence : `8.28` (ISO), `art. 21§2 (e)` ou `IR 6.4` (NIS2), `RTS 16(3)` (DORA)…"""
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    mention: Mention


class Barrier(_Strict):
    id: str = Field(pattern=BARRIER_ID_PATTERN)
    name_text: str = Field(min_length=1)
    addendum: bool
    """Vrai : une des neuf barrières de la fiche ; faux : barrière de la chaîne hors fiche."""
    risk_text: str = Field(min_length=1)
    evidence_text: str = Field(min_length=1)
    mappings: dict[Framework, tuple[Correspondence, ...]]

    @model_validator(mode="after")
    def _all_frameworks(self) -> Barrier:
        missing = [f for f in FRAMEWORKS if f not in self.mappings]
        if missing:
            raise ValueError(f"référentiels manquants : {', '.join(missing)}")
        for item in self.mappings["iso27001"]:
            if not _matches(ISO_REF_PATTERN, item.ref):
                raise ValueError(f"contrôle ISO à citer par son numéro : « {item.ref} »")
        if self.addendum and not any(self.mappings.values()):
            raise ValueError("une barrière de la fiche a au moins une correspondance")
        return self


class BarrierCatalogue(_Strict):
    schema_version: Literal[1]
    frameworks: dict[Framework, str]
    barriers: tuple[Barrier, ...]

    @model_validator(mode="after")
    def _coherent(self) -> BarrierCatalogue:
        if tuple(self.frameworks) != FRAMEWORKS:
            raise ValueError(f"frameworks : attendu {', '.join(FRAMEWORKS)}, dans cet ordre")
        seen: set[str] = set()
        for barrier in self.barriers:
            if barrier.id in seen:
                raise ValueError(f"barrière « {barrier.id} » en double")
            seen.add(barrier.id)
        return self

    def ids(self) -> frozenset[str]:
        return frozenset(b.id for b in self.barriers)

    def get(self, barrier_id: str) -> Barrier | None:
        return next((b for b in self.barriers if b.id == barrier_id), None)

    def sheet(self) -> tuple[Barrier, ...]:
        """Les barrières de la fiche (addendum), dans l'ordre du fichier."""
        return tuple(b for b in self.barriers if b.addendum)


def _matches(pattern: str, value: str) -> bool:
    return re.fullmatch(pattern, value) is not None


class _UniqueKeyLoader(yaml.SafeLoader):
    """`SafeLoader` qui refuse une clé en double : PyYAML garderait la dernière sans rien dire
    (une seconde clé `cra:` effacerait les correspondances de la première)."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict:
        seen: set[str] = set()
        for key_node, _ in node.value:
            if not isinstance(key_node, yaml.ScalarNode):
                continue
            key = key_node.value
            if key in seen:
                raise yaml.constructor.ConstructorError(
                    None, None, f"clé « {key} » en double", key_node.start_mark
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def parse_barriers(text: str) -> BarrierCatalogue:
    """Catalogue validé depuis le texte YAML ; lève `yaml.YAMLError` (syntaxe, clé en double) ou
    `ValidationError` (schéma). Le lint de contenu l'appelle pour montrer la vraie erreur."""
    loader = _UniqueKeyLoader(text)
    try:
        data = loader.get_single_data()
    finally:
        loader.dispose()
    return BarrierCatalogue.model_validate(data)


def read_barriers(settings: Settings | None = None) -> BarrierCatalogue:
    """Comme `load_barriers`, mais lève l'erreur (`OSError`, `UnicodeDecodeError`,
    `yaml.YAMLError`, `ValidationError`) au lieu de la journaliser."""
    path = (settings or get_settings()).content_path() / FILE_NAME
    return parse_barriers(path.read_text(encoding="utf-8"))


def load_barriers(settings: Settings | None = None) -> BarrierCatalogue | None:
    """Catalogue validé ; rien s'il manque ou est invalide (journalisé)."""
    path = (settings or get_settings()).content_path() / FILE_NAME
    try:
        return read_barriers(settings)
    except ValidationError as error:
        log.warning("Barrières ignorées (%s) : contenu invalide (%s)", path.name, error)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        log.warning("Barrières ignorées (%s) : %s", path.name, error)
    return None


def barrier_ids(settings: Settings | None = None) -> frozenset[str]:
    """Identifiants connus ; vide si le fichier manque ou est invalide."""
    catalogue = load_barriers(settings)
    return catalogue.ids() if catalogue is not None else frozenset()
