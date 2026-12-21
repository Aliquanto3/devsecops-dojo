"""Projection de la vue « Distant + PR » (AD-2, AD-17) : refs de `origin`, PR, checks, revues.

Le serveur calcule tout : textes d'état, durées, raisons de blocage liées à leur élément,
compteurs d'approbations, disponibilité de « Merger » et d'« Ouvrir une PR ». Le front met en
forme. `element_id` émis (et lisibles par 2.10) : `ref:refs/remotes/origin/<branche>`,
`pr:<n>`, `check:<n>:<job_id>:<head_sha40>`, `review:<n>:<review_id>`, et pour l'onglet Livraison
(AD-21) `tag:<nom>` et `artifact:<tag>`. Ajouts seulement (AD-17).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

ReviewActor = Literal["colleague", "agent"]
# Mêmes valeurs que `contracts.github` (importé après ce module : pas d'import circulaire).
CheckState = Literal["queued", "running", "success", "failure", "error"]
PrState = Literal["open", "merged", "closed"]
ReviewState = Literal["approved", "changes_requested", "commented"]
BlockKind = Literal["check", "approvals", "conflict", "head_missing"]
BuildState = Literal["running", "success", "failure", "error"]
ProbeState = Literal["success", "failure", "error"]
DeliveryEntryState = Literal["requested", "approved", "changes_requested"]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RemoteBranch(_Model):
    """Une branche de `origin` (`graph-remote-ref` du volet Distant)."""

    element_id: str
    """Le même que celui de l'étiquette du graphe : `ref:refs/remotes/origin/<branche>`."""
    name_text: str
    """`origin/feature`."""
    sha: str
    short_sha: str
    a11y_name_text: str
    protection_text: str = ""
    """« protégée · 2 approbations requises » ; vide si la branche n'est pas protégée."""
    pr_number: int | None = None
    """Numéro de la PR ouverte dont c'est la branche de tête."""
    can_open_pr: bool = False
    """Vrai : branche poussée, sans PR ouverte et avec du travail à merger (« Ouvrir une PR »)."""
    links: list[str] = []
    designable: bool = True
    """Désignable à l'étape courante (story 5.2, `engine.designation.mark_views`)."""


class CheckSpan(_Model):
    """Passage liable de la sortie d'un check (positions UTF-16, comme `terminal_output`)."""

    start: int
    end: int
    text: str
    element_id: str


class CheckDetail(_Model):
    """Ligne de détail d'un check (story 7.4) : règle, message, fichier:ligne lié à Code."""

    rule_id: str = ""
    message_text: str = ""
    location_text: str = ""
    """« src/app.py:12 » ; vide si le constat ne nomme pas de fichier."""
    link: str = ""
    """`element_id` du fichier dans le bac à sable ; vide s'il n'y existe pas."""


class SbomVulnRow(_Model):
    """Vulnérabilité d'un composant dans `sbom-view` : l'identifiant, affiché avec ✗."""

    vuln_id: str
    text: str = ""
    """« PYSEC-2026-1471 (CVE-2025-27516) » ; l'identifiant seul si aucun alias n'est connu."""


class SbomRow(_Model):
    """Ligne de `sbom-view` (UX-DR22), en lecture seule : un composant du SBOM du check."""

    element_id: str
    """`sbom:<paquet>@<version>` : liable et désignable comme preuve."""
    name: str
    version: str
    license_text: str
    """Licence du SBOM, ou « non indiquée » : pip-audit n'en lit pas sans résolution."""
    vulnerable: bool = False
    vulns: list[SbomVulnRow] = []
    declared_text: str = ""
    """« requirements.txt:3 » ; vide si la ligne n'est pas connue."""
    a11y_name_text: str
    links: list[str] = []
    """Le check, le fichier d'exigences et `pyproject.toml` (dépendance déclarée)."""
    designable: bool = True
    """Désignable à l'étape courante (story 5.2, `engine.designation.mark_views`)."""


class CheckRow(_Model):
    """`pr-check` : un check de la PR."""

    element_id: str
    job_id: str
    state: CheckState
    state_text: str
    """« En attente », « En cours », « Réussi », « Échec », « Erreur de l'outil »."""
    duration_text: str = ""
    """« 2,4 s » ; vide si la durée n'est pas connue."""
    required: bool = False
    stale: bool = False
    """Calculé pour un ancien `head_sha`/`base_sha` de la PR."""
    a11y_name_text: str
    links: list[str] = []
    designable: bool = True
    """Désignable à l'étape courante (story 5.2, `engine.designation.mark_views`)."""
    output_text: str = ""
    """Sortie humaine de l'outil, verbatim (bloc `tool-output` de « Voir la sortie », 7.4)."""
    output_spans: list[CheckSpan] = []
    details: list[CheckDetail] = []
    """Constats de l'exécution machine (hors erreur de l'outil), dans l'ordre de l'outil."""
    tool_error_text: str = ""
    """« gitleaks s'est arrêté sans résultat (code 1). Ce n'est pas un défaut de votre code. »"""
    can_rerun: bool = False
    """« Relancer le check » (`check_rerun`) : erreur de l'outil sur les SHA courants."""
    in_pipeline: bool = False
    """La tâche est dans `content/pipeline.yaml` : « Voir dans le pipeline » est proposé (7.6)."""
    output_element_id: str = ""
    """`output:check:<n>:<job_id>:<sha>` : le bloc `tool-output` déplié, désignable."""
    output_designable: bool = True
    """Le bloc de sortie est désignable à l'étape courante (preuve du RSSI, story 11.2)."""
    sbom: list[SbomRow] = []
    """SBOM du check (« Voir le SBOM », 8.3) ; vide pour un check sans SBOM."""


class ReviewEntry(_Model):
    """Une entrée du `review-log`."""

    element_id: str
    author: str
    actor: ReviewActor = "colleague"
    state: ReviewState
    action_text: str
    """« a approuvé », « a demandé des modifications », « a commenté »."""
    body_text: str = ""
    time_text: str = ""
    """« 14:32 UTC » ; vide si la revue a été déclarée à l'ouverture, sans horodatage."""
    stale: bool = False
    """Revue faite sur un commit remplacé."""
    stale_text: str = ""
    a11y_name_text: str
    links: list[str] = []
    designable: bool = True
    """Désignable à l'étape courante (story 5.2, `engine.designation.mark_views`)."""


class ReviewLog(_Model):
    entries: list[ReviewEntry] = []
    approvals: int = 0
    required: int = 0
    counter_text: str = ""
    """« Approbations : 1 sur 2 »."""
    required_text: str = ""
    """« 2 approbations requises » ou « Aucune approbation requise »."""
    can_request: bool = False
    """Une réaction du collègue attend qu'on lui demande la revue (« Demander une revue », 7.5)."""
    request_enabled: bool = False
    """Les checks obligatoires sont verts : la demande est possible."""
    request_disabled_text: str = ""
    """Pourquoi « Demander une revue » est inactif."""


class MergeReason(_Model):
    """Une raison de blocage (`merge-blocked`), liée à l'élément en cause."""

    kind: BlockKind
    text: str
    element_id: str


class MergeState(_Model):
    enabled: bool
    """Vrai seulement pour une PR ouverte et mergeable : « Merger » est actif."""
    disabled_text: str = ""
    """Raison courte quand le bouton est inactif."""
    reasons: list[MergeReason] = []
    done_text: str = ""
    """PR déjà mergée : « Mergée dans main (a1b2c3d) »."""


class PrCard(_Model):
    """`pr-card`."""

    element_id: str
    number: int
    title_text: str
    head: str
    base: str
    branches_text: str
    """« feature → main », affiché en code."""
    state: PrState
    state_text: str
    current: bool = False
    """La PR courante : celle de la branche locale courante, sinon la plus récente ouverte."""
    checks: list[CheckRow] = []
    """Dans l'ordre d'affichage : échecs et erreurs, puis en attente et en cours, puis réussis."""
    review: ReviewLog
    merge: MergeState
    a11y_name_text: str
    links: list[str] = []
    designable: bool = True
    """Désignable à l'étape courante (story 5.2, `engine.designation.mark_views`)."""


class BuildArtifact(_Model):
    """`build-artifact` (DESIGN.md > Livraison) : le build d'une version taguée."""

    element_id: str
    """`artifact:<tag>`."""
    tag: str
    state: BuildState
    state_text: str
    """« En cours », « Réussi », « Échec », « Erreur de l'outil »."""
    file_name: str = ""
    """`inventory-1.2.0-py3-none-any.whl` ; vide sans artefact."""
    commit_short: str
    digest_text: str = ""
    """Empreinte sha256 abrégée (`sha256:1a2b3c4d5e6f`) ; vide sans artefact."""
    sha256: str = ""
    output_text: str = ""
    """Sortie de l'outil, verbatim (« Voir la sortie », bloc `tool-output`)."""
    no_artifact_text: str = ""
    """Échec : « Aucun artefact n'a été créé. Corrigez, puis publiez… »."""
    tool_error_text: str = ""
    """Erreur de l'outil : « Ce n'est pas un défaut de votre code. »."""
    can_rebuild: bool = False
    """« Relancer le build » : seulement après une erreur de l'outil."""
    can_deploy: bool = False
    """« Déployer en staging » est proposé : le build a réussi et staging n'a pas encore le
    verdict de sonde de cette version (10.3)."""
    a11y_name_text: str
    links: list[str] = []
    designable: bool = True
    """Désignable à l'étape courante (`engine.designation.mark_views`)."""


class ReleaseRow(_Model):
    """Ligne de version : un tag annoté SemVer, sur `origin` ou seulement local."""

    element_id: str
    """`tag:<nom>`, le même que l'étiquette du graphe."""
    tag: str
    commit_sha: str
    short_sha: str
    on_origin: bool
    origin_text: str = ""
    """« pas encore sur origin » pour un tag seulement local."""
    can_build: bool = False
    """« Construire la version taguée » est actif."""
    build_disabled_text: str = ""
    """Pourquoi le bouton est inactif (« Poussez d'abord le tag : … »)."""
    artifact: BuildArtifact | None = None
    a11y_name_text: str


class EnvProbe(_Model):
    """Ligne de sonde d'une `env-card`, à la forme d'un `pr-check` (10.3)."""

    state: ProbeState
    state_text: str
    """« Répond », « En échec », « Erreur de l'outil »."""
    duration_text: str = ""
    """« 0,4 s » ; vide si la durée n'est pas connue."""
    output_text: str = ""
    """Sortie de la sonde, verbatim (« Voir la sortie », bloc `tool-output`)."""
    a11y_name_text: str


class EnvHistoryRow(_Model):
    """Une version servie par un environnement, dans l'historique de l'`env-card` (10.4)."""

    tag: str
    action: Literal["deploy", "promote", "rollback"]
    action_text: str
    """« déployée », « promue », « rollback »."""
    time_text: str = ""
    """« 14:05 UTC » ; vide si l'heure n'est pas connue."""
    retired: bool = False
    retired_text: str = ""
    """« retirée » quand la version a été quittée par un rollback."""
    a11y_name_text: str


class EnvRollback(_Model):
    """Pied de l'`env-card` de la prod simulée : « Rollback vers v1.1.0 » (`button-danger`),
    calculé par `github_sim.rollback_plan` : le front n'invente aucune règle (10.4)."""

    target: str = ""
    """Version cible ; vide quand le rollback n'a pas de cible à nommer."""
    label_text: str
    """« Rollback vers v1.1.0 » (« Rollback » sans cible)."""
    can_rollback: bool = False
    disabled_text: str = ""
    """Pourquoi le bouton est inactif (« La prod simulée vient de revenir à v1.1.0. … »)."""
    confirm_text: str = ""
    """Question de `rollback-confirm` : « Revenir à v1.1.0 en prod simulée ? v1.2.0 sera
    retirée de la prod ; son artefact reste construit. »."""


class EnvCard(_Model):
    """`env-card` : un environnement simulé, sa version servie et sa dernière sonde."""

    element_id: str
    """`env:staging` ou `env:prod`."""
    env: Literal["staging", "prod"]
    title_text: str
    """« Staging », « Prod simulée »."""
    serving: str = ""
    """Version servie ; vide : aucune."""
    serving_text: str
    """La version servie, ou « Aucune version servie »."""
    probe: EnvProbe | None = None
    """Sonde de la version servie ; `None` : pas encore de sonde."""
    history: list[EnvHistoryRow] = []
    """Versions servies, la plus récente d'abord (le front en montre trois, puis « Voir tout »)."""
    rollback: EnvRollback | None = None
    """Prod simulée seulement, une fois qu'elle sert une version : le bouton de rollback et sa
    confirmation."""
    a11y_name_text: str
    designable: bool = True
    """Désignable à l'étape courante (`engine.designation.mark_views`)."""


class GateReason(_Model):
    """Raison de blocage de `promotion-gate`, liée à l'élément en cause."""

    text: str
    element_id: str
    """`env:staging`, `env:prod` ou `artifact:<tag>`."""


class PromotionGate(_Model):
    """`promotion-gate` : la promotion de la version de staging, calculée par `github_sim`."""

    tag: str = ""
    """Version que staging sert ; vide : aucune."""
    label_text: str
    """« Promouvoir v1.2.0 vers la prod simulée »."""
    mergeable: bool = False
    reasons: list[GateReason] = []
    disabled_text: str = ""
    """Raisons du blocage, d'une seule phrase (description du bouton inactif)."""
    refusal_text: str = ""
    """Refus annoncé au clic d'un gate bloqué : « Promotion refusée par le GitHub simulé : … »."""
    open_text: str = ""
    """« ✓ Approuvée · sonde de staging : répond » quand la promotion est possible."""
    approvals: int = 0
    required: int = 1


class DeliveryEntry(_Model):
    """Entrée du `review-log` de la livraison : demande, approbation ou modifications demandées."""

    element_id: str
    """`approval:<tag>:<n>`."""
    author: str
    state: DeliveryEntryState
    action_text: str
    """« a demandé l'approbation », « a approuvé », « a demandé des modifications »."""
    body_text: str = ""
    time_text: str = ""
    a11y_name_text: str
    links: list[str] = []
    designable: bool = True


class DeliveryReviewLog(_Model):
    """`review-log` de la livraison du tag que staging sert."""

    tag: str = ""
    entries: list[DeliveryEntry] = []
    approvals: int = 0
    required: int = 1
    counter_text: str = ""
    """« Approbations : 0 sur 1 »."""
    required_text: str = ""
    """« 1 approbation requise »."""
    can_request: bool = False
    """« Demander l'approbation » est proposé et actif (jamais demandée, pas approuvée)."""
    request_disabled_text: str = ""
    """Pourquoi « Demander l'approbation » est inactif (ou vide : actif)."""


class DeliveryView(_Model):
    """Onglet « Livraison » : les lignes de version, du plus récent au plus ancien (AD-21), puis
    `env-card` Staging, `promotion-gate` avec son `review-log`, et `env-card` Prod simulée."""

    rows: list[ReleaseRow] = []
    empty_text: str = ""
    """Texte de l'onglet vide (EXPERIENCE.md > Livraison)."""
    staging: EnvCard | None = None
    prod: EnvCard | None = None
    promotion_gate: PromotionGate | None = None
    review_log: DeliveryReviewLog | None = None


class RemoteView(_Model):
    """`views.remote` : refs de `origin` et PR du GitHub simulé."""

    branches: list[RemoteBranch] = []
    pulls: list[PrCard] = []
    """La PR courante d'abord, puis les autres ouvertes (récentes d'abord), puis les mergées."""
    error_text: str = ""
    """Le GitHub simulé ou `origin` n'a pas pu être lu ; la vue le dit au lieu de rester vide."""
    delivery_tab: bool = False
    """L'onglet « Livraison » existe : `origin` porte un tag annoté (le serveur en décide)."""
    delivery: DeliveryView = DeliveryView()
