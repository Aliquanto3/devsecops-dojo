// Vue « Distant + PR » : refs de `origin`, PR courante, checks, `merge-blocked`, journal de revue.
// Le front dessine ce que le serveur projette (`state_projected.views.remote`, AD-2) : états en mots,
// durées, compteurs, disponibilité de « Merger » et raisons de blocage viennent du serveur. Seuls les
// glyphes et l'ordre des blocs d'une carte (DESIGN.md > pr-card) sont décidés ici.
//
// `element_id` sélectionnables (partagés avec les autres vues, 2.10) : `ref:refs/remotes/origin/<b>`
// (branche), `pr:<n>` (titre de la carte), `check:<n>:<job_id>:<sha>` (ligne de check) et
// `review:<n>:<review_id>` (entrée du journal). Les raisons de `merge-blocked` ne portent pas d'`element_id`
// propre : leur bouton porte `data-link` (l'élément en cause) et le sélectionne.
//
// Onglets « PR » et « Livraison » (story 10.2, AD-21) : l'onglet Livraison n'existe que si le serveur
// le dit (`delivery_tab`). Il liste les versions taguées (`tag:<nom>`) et leur `build-artifact`
// (`artifact:<tag>`) ; « Construire la version taguée » envoie `delivery_build{tag}`.
//
// Story 10.3 : sous les lignes de version, `env-card` Staging (`env:staging`), `promotion-gate` et
// `review-log` de la livraison (`approval:<tag>:<n>`), `env-card` Prod simulée (`env:prod`). Le front
// ne calcule rien : la promotion, ses raisons et le refus annoncé viennent de `remote.delivery`.
// « Déployer en staging » envoie `delivery_deploy`, le gate `delivery_promote`, « Demander
// l'approbation » `delivery_request_approval` ; aucun bouton n'approuve.
import { bindAction } from "./actions.js";
import { markCorrection } from "./correction.js";
import { designationFor, flagByKind } from "./designation.js";
import { el, richText } from "./dom.js";
import { pipelineFocusFor } from "./pipeline-focus.js";
import { postIntent } from "./quiz.js";
import { selectionFor } from "./selection.js";
import { splitSpans, TOOL_OUTPUT_LABEL } from "./terminal.js";

export const REFS_TITLE = "Refs de origin";
export const NO_REFS_TEXT = "Rien n'a encore été poussé sur origin.";
export const OPEN_PR_LABEL = "Ouvrir une PR";
export const MERGE_LABEL = "Merger";
export const REQUEST_REVIEW_LABEL = "Demander une revue";
export const BUSY_TEXT = "Une action est en cours.";
export const NO_REVIEW_TEXT = "Aucune revue pour l'instant.";
export const REQUIRED_TEXT = "Obligatoire";
export const COLLEAGUE_TEXT = "Collègue";
export const AGENT_TEXT = "Agent";
export const BLOCKED_TITLE = "Pourquoi Merger est inactif";
export const REVIEW_TITLE = "Revue";
export const CHECKS_TITLE = "Checks";
export const GLYPHS = { success: "✓", failure: "✗", error: "⚠", queued: "○", running: "" };
export const SHOW_OUTPUT_LABEL = "Voir la sortie";
export const HIDE_OUTPUT_LABEL = "Masquer la sortie";
export const RERUN_LABEL = "Relancer le check";
export const VIEW_PIPELINE_LABEL = "Voir dans le pipeline";
export const NO_OUTPUT_TEXT = "L'outil n'a rien affiché.";
export const SHOW_SBOM_LABEL = "Voir le SBOM";
export const HIDE_SBOM_LABEL = "Masquer le SBOM";
export const READONLY_TEXT = "Lecture seule";
export const SBOM_COLUMNS = ["Composant", "Version", "Licence", "Vulnérabilités"];
export const SBOM_CLEAN_TEXT = "aucune";
export const SBOM_TITLE = (job) => `SBOM de ${job}`;
const FINISHED = new Set(["success", "failure", "error"]);
export const REVIEW_MARKS = { approved: "✓", changes_requested: "✗", commented: "•" };
export const TABS_LABEL = "Distant + PR";
export const PR_TAB_LABEL = "PR";
export const DELIVERY_TAB_LABEL = "Livraison";
export const NEW_MARK = " · nouveau";
export const RELEASES_TITLE = "Versions";
export const BUILD_LABEL = "Construire la version taguée";
export const REBUILD_LABEL = "Relancer le build";
export const BUILD_TOOL = "uv build";
export const RUNNING_TEXT = "En cours";
export const BUILDING_TEXT = "Une construction est déjà en cours.";
export const BUILD_GLYPHS = { success: "✓", failure: "✗", error: "⚠", running: "" };
export const DEPLOY_LABEL = "Déployer en staging";
export const REQUEST_APPROVAL_LABEL = "Demander l'approbation";
export const PROBE_LABEL = "Sonde";
export const PROBE_TOOL = "inventory.health";
export const GATE_TITLE = "Promotion vers la prod simulée";
export const GATE_BLOCKED_TITLE = "Pourquoi la promotion est bloquée";
export const DELIVERY_REVIEW_TITLE = "Approbation de livraison";
export const NO_APPROVAL_TEXT = "Aucune approbation pour l'instant.";
export const ARROW = "→";
export const HISTORY_LABEL = (env) => `Historique de ${env}`;
export const HISTORY_VISIBLE = 3;
export const SHOW_HISTORY_LABEL = "Voir tout l'historique";
export const HIDE_HISTORY_LABEL = "Réduire l'historique";
export const CONFIRM_ROLLBACK_LABEL = "Confirmer le rollback";
export const CANCEL_LABEL = "Annuler";

/** Chronomètre d'un build en cours : « 8 s », « 1 min 05 s ». */
export function elapsedText(ms) {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  if (seconds < 60) return `${seconds} s`;
  return `${Math.floor(seconds / 60)} min ${String(seconds % 60).padStart(2, "0")} s`;
}

function text(tag, className, value) {
  const node = el(tag, className);
  node.textContent = value;
  return node;
}

/** Marque ● d'un élément sélectionné (visible seulement quand il l'est, CSS) : décorative. */
function dot() {
  const node = text("span", "sel-dot", "●");
  node.setAttribute("aria-hidden", "true");
  return node;
}

function selectable(tag, className, id, label) {
  return el(tag, className, {
    type: tag === "button" ? "button" : false,
    "data-select": true,
    "data-element-id": id,
    "data-key": id,
    "aria-label": label,
    "aria-pressed": "false",
  });
}

// --- refs de origin --------------------------------------------------------------------------

export function buildRefs(remote, busy = false) {
  const section = el("section", "remote-refs", { "aria-labelledby": "remote-refs-title" });
  const heading = text("h3", "remote-title", REFS_TITLE);
  heading.id = "remote-refs-title";
  section.append(heading);
  if (remote.branches.length === 0) {
    section.append(text("p", "remote-none", NO_REFS_TEXT));
    return section;
  }
  const list = el("ul", "remote-branches");
  for (const branch of remote.branches) {
    const item = el("li", "remote-branch");
    const pick = selectable("button", "remote-ref graph-remote-ref", branch.element_id, branch.a11y_name_text);
    pick.append(dot(), text("code", "ref-name", branch.name_text), text("code", "graph-sha", branch.short_sha));
    if (branch.protection_text) pick.append(text("span", "tag tag-protected", branch.protection_text));
    if (branch.pr_number) pick.append(text("span", "tag tag-pr", `PR n°${branch.pr_number}`));
    item.append(pick);
    if (branch.can_open_pr) {
      const open = el("button", "btn btn-secondary btn-small", {
        type: "button",
        "data-action": "open-pr",
        "data-head": branch.name_text.replace(/^origin\//, ""),
        "data-key": `open:${branch.name_text}`,
        "aria-label": `${OPEN_PR_LABEL} pour ${branch.name_text}`,
      });
      open.textContent = OPEN_PR_LABEL;
      item.append(open); // dans le DOM d'abord, comme Merger : sa raison se place après lui
      bindAction(open, busy ? BUSY_TEXT : null);
    }
    list.append(item);
  }
  section.append(list);
  return section;
}

// --- checks ----------------------------------------------------------------------------------

/** Bloc `tool-output` (UX-DR20) d'un check : sortie verbatim, fichier:ligne liés, désignable. */
export function buildCheckOutput(check) {
  const block = el("div", "tool-output check-output", {
    role: "group",
    tabindex: "-1",
    "data-roving": true,
    "data-element-id": check.output_element_id,
    "data-key": check.output_element_id,
    "aria-label": TOOL_OUTPUT_LABEL(check.job_id),
  });
  block.id = `out-${check.element_id}`;
  const label = text("span", "tool-output-label", check.job_id);
  label.setAttribute("aria-hidden", "true");
  const body = el("pre", "tool-output-text", { lang: "en" });
  if (!check.output_text) body.textContent = NO_OUTPUT_TEXT;
  for (const part of splitSpans(check.output_text, check.output_spans)) {
    if (!part.elementId) {
      body.append(document.createTextNode(part.text));
      continue;
    }
    // data-link : le clic sélectionne le fichier (lien vers Code), comme dans le terminal.
    const link = el("button", "terminal-link", { type: "button", "data-link": part.elementId, "aria-pressed": "false" });
    link.textContent = part.text;
    body.append(link);
  }
  block.append(label, body);
  return block;
}

/** `sbom-view` (UX-DR22) : le SBOM du check, en lecture seule ; ligne vulnérable ✗ + identifiant. */
export function buildSbom(check) {
  const wrap = el("div", "sbom-view", { "data-sbom": check.element_id });
  wrap.id = `sbom-${check.element_id}`;
  const head = el("div", "sbom-head");
  head.append(text("span", "sbom-title", SBOM_TITLE(check.job_id)), text("span", "pipeline-readonly", READONLY_TEXT));
  wrap.append(head);
  const table = el("table", "sbom-table", { "aria-label": SBOM_TITLE(check.job_id) });
  const header = el("tr");
  for (const label of SBOM_COLUMNS) header.append(text("th", "", label));
  const thead = el("thead");
  thead.append(header);
  table.append(thead);
  const body = el("tbody");
  for (const row of check.sbom) {
    const line = el("tr", `sbom-row${row.vulnerable ? " is-vulnerable" : ""}`);
    const name = el("td", "sbom-name");
    const pick = selectable("button", "sbom-pick", row.element_id, row.a11y_name_text);
    pick.append(dot(), text("code", "sbom-component", row.name));
    name.append(pick);
    if (row.declared_text) name.append(text("span", "sbom-declared", row.declared_text));
    const vulns = el("td", "sbom-vulns");
    if (row.vulnerable) {
      for (const vuln of row.vulns) {
        const item = el("span", "sbom-vuln");
        item.append(text("span", "sbom-mark", "✗"), text("code", "sbom-vuln-id", vuln.text || vuln.vuln_id));
        vulns.append(item);
      }
    } else {
      vulns.append(text("span", "sbom-clean", SBOM_CLEAN_TEXT));
    }
    line.append(name, text("td", "sbom-version", row.version), text("td", "sbom-license", row.license_text), vulns);
    body.append(line);
  }
  table.append(body);
  wrap.append(table);
  return wrap;
}

function buildDetails(check) {
  const list = el("ul", "check-details");
  check.details.forEach((detail, index) => {
    const item = el("li", "check-detail");
    if (detail.location_text && detail.link) {
      const link = el("button", "check-detail-link", {
        type: "button",
        "data-link": detail.link,
        "data-key": `detail:${check.element_id}:${index}`,
        "aria-pressed": "false",
      });
      link.textContent = detail.location_text;
      item.append(link);
    } else if (detail.location_text) {
      item.append(text("code", "check-detail-where", detail.location_text));
    }
    if (detail.rule_id) item.append(text("code", "check-detail-rule", detail.rule_id));
    if (detail.message_text) item.append(text("span", "check-detail-text", detail.message_text));
    list.append(item);
  });
  return list;
}

/** Ligne de détail d'un check terminé : erreur de l'outil, constats, Voir la sortie, Relancer. */
function buildCheckExtra(check, item, opts) {
  const done = FINISHED.has(check.state) && check.output_text !== undefined;
  if (done && check.tool_error_text) item.append(text("p", "check-tool-error", check.tool_error_text));
  if (done && check.details.length > 0) item.append(buildDetails(check));
  const open = done && Boolean(check.output_text) && opts.expanded.has(check.element_id);
  const hasOutput = done && Boolean(check.output_text);
  const hasRerun = done && check.can_rerun;
  const hasSbom = done && (check.sbom || []).length > 0;
  const sbomOpen = hasSbom && opts.expanded.has(sbomKey(check));
  if (!hasOutput && !hasRerun && !hasSbom && !check.in_pipeline) return;
  const actions = el("div", "check-actions");
  item.append(actions);
  if (hasOutput) actions.append(outputToggle(check, opts, open));
  if (hasSbom) actions.append(sbomToggle(check, opts, sbomOpen));
  if (check.in_pipeline) actions.append(pipelineButton(check, opts));
  if (hasRerun) {
    const rerun = el("button", "btn btn-secondary btn-small", {
      type: "button",
      "data-action": "check-rerun",
      "data-number": opts.number,
      "data-job": check.job_id,
      "data-key": `rerun:${check.element_id}`,
    });
    rerun.textContent = RERUN_LABEL;
    actions.append(rerun); // dans le DOM d'abord : la raison d'un bouton inactif se place après lui
    bindAction(rerun, opts.busy ? BUSY_TEXT : null);
  }
  if (open) item.append(buildCheckOutput(check));
  if (sbomOpen) item.append(buildSbom(check));
}

/** Clé de l'ensemble `expanded` pour le SBOM d'un check (distincte de celle de sa sortie). */
function sbomKey(check) {
  return `sbom:${check.element_id}`;
}

function sbomToggle(check, opts, open) {
  const toggle = el("button", "btn btn-secondary btn-small", {
    type: "button",
    "data-action": "toggle-sbom",
    "data-check": check.element_id,
    "data-number": opts.number,
    "data-job": check.job_id,
    "data-key": `sbom-toggle:${check.element_id}`,
    "aria-expanded": String(open),
    "aria-controls": `sbom-${check.element_id}`,
  });
  toggle.textContent = open ? HIDE_SBOM_LABEL : SHOW_SBOM_LABEL;
  return toggle;
}

/** « Voir dans le pipeline » : ouvre `pipeline-tabs` (vue Code) sur la tâche de ce check. */
function pipelineButton(check, opts) {
  const view = el("button", "btn btn-secondary btn-small", {
    type: "button",
    "data-action": "view-pipeline",
    "data-number": opts.number,
    "data-job": check.job_id,
    "data-key": `pipeline:${check.element_id}`,
    "aria-label": `${VIEW_PIPELINE_LABEL} : ${check.job_id}`,
  });
  view.textContent = VIEW_PIPELINE_LABEL;
  return view;
}

function outputToggle(check, opts, open) {
  const toggle = el("button", "btn btn-secondary btn-small", {
    type: "button",
    "data-action": "toggle-output",
    "data-check": check.element_id,
    "data-number": opts.number,
    "data-job": check.job_id,
    "data-key": `toggle:${check.element_id}`,
    "aria-expanded": String(open),
    "aria-controls": `out-${check.element_id}`,
  });
  toggle.textContent = open ? HIDE_OUTPUT_LABEL : SHOW_OUTPUT_LABEL;
  return toggle;
}

export function buildCheck(check, opts = { expanded: new Set(), busy: false, number: 0 }) {
  const row = selectable("button", `pr-check is-${check.state}${check.stale ? " is-stale" : ""}`, check.element_id, check.a11y_name_text);
  row.setAttribute("data-job", check.job_id); // survol : éclaire les lignes de la tâche (pipeline-tabs)
  const glyph = el("span", check.state === "running" ? "check-glyph pending-dot" : "check-glyph");
  glyph.setAttribute("aria-hidden", "true");
  glyph.textContent = GLYPHS[check.state] || "";
  row.append(dot(), glyph, text("code", "check-job", check.job_id), text("span", "check-state", check.state_text));
  if (check.stale) row.append(text("span", "check-stale", "ancien commit"));
  if (check.required) row.append(text("span", "tag tag-required", REQUIRED_TEXT));
  row.append(text("span", "check-duration", check.duration_text));
  const item = el("li", "pr-check-item");
  item.append(row);
  buildCheckExtra(check, item, opts);
  return item;
}

function buildChecks(checks, wanted, className, opts) {
  const rows = checks.filter(wanted);
  if (rows.length === 0) return null;
  const list = el("ul", `pr-checks ${className}`);
  for (const check of rows) list.append(buildCheck(check, opts));
  return list;
}

// --- merge-blocked ---------------------------------------------------------------------------

function buildMerge(card, busy) {
  const zone = el("div", `merge-zone${card.merge.enabled ? "" : " merge-blocked"}`, { "data-zone": "merge" });
  if (card.state === "merged") {
    zone.append(text("p", "merge-done", card.merge.done_text));
    return zone;
  }
  const button = el("button", "btn btn-primary", {
    type: "button",
    "data-action": "merge",
    "data-number": card.number,
    "data-key": `merge:${card.number}`,
  });
  button.textContent = MERGE_LABEL;
  zone.append(button); // dans le DOM d'abord : la raison d'un bouton inactif se place après lui
  bindAction(button, card.merge.enabled ? (busy ? BUSY_TEXT : null) : card.merge.disabled_text);
  if (card.merge.reasons.length > 0) {
    const list = el("ul", "merge-reasons", { "aria-label": BLOCKED_TITLE });
    for (const reason of card.merge.reasons) {
      const item = el("li", "merge-reason");
      const pick = el("button", `merge-reason-link is-${reason.kind}`, {
        type: "button",
        "data-link": reason.element_id,
        "data-key": `reason:${card.number}:${reason.kind}:${reason.element_id}`,
        "aria-pressed": "false",
      });
      pick.append(dot(), text("span", "reason-text", reason.text));
      item.append(pick);
      list.append(item);
    }
    zone.append(list);
  }
  return zone;
}

// --- journal de revue ------------------------------------------------------------------------

export function buildReviewLog(card, busy = false) {
  const log = card.review;
  const section = el("section", "review-log", { "aria-label": REVIEW_TITLE });
  const head = el("div", "review-head");
  head.append(text("h4", "review-title", REVIEW_TITLE));
  const counter = el("p", "review-counter");
  counter.append(text("span", "number", log.counter_text), " ", text("span", "review-required", log.required_text));
  head.append(counter);
  if (log.can_request) {
    const ask = el("button", "btn", {
      type: "button",
      "data-action": "request-review",
      "data-number": card.number,
      "data-key": `request-review:${card.number}`,
    });
    ask.textContent = REQUEST_REVIEW_LABEL;
    head.append(ask);
    bindAction(ask, log.request_enabled ? (busy ? BUSY_TEXT : null) : log.request_disabled_text);
  }
  section.append(head);
  if (log.entries.length === 0) {
    section.append(text("p", "review-none", NO_REVIEW_TEXT));
    return section;
  }
  const list = el("ol", "review-entries");
  for (const entry of log.entries) {
    const item = el("li", `review-entry is-${entry.state}`);
    const pick = selectable("button", "review-pick", entry.element_id, entry.a11y_name_text);
    const mark = text("span", "review-mark", REVIEW_MARKS[entry.state] || "•");
    mark.setAttribute("aria-hidden", "true");
    pick.append(dot(), mark, text("span", "review-author", entry.author));
    const badge = entry.actor === "agent" ? AGENT_TEXT : COLLEAGUE_TEXT;
    pick.append(text("span", `graph-actor is-${entry.actor}`, badge), text("span", "review-action", entry.action_text));
    if (entry.time_text) pick.append(text("span", "review-time", entry.time_text));
    if (entry.stale) pick.append(text("span", "review-stale", entry.stale_text));
    if (entry.body_text) pick.append(text("span", "review-body", entry.body_text));
    item.append(pick);
    list.append(item);
  }
  section.append(list);
  return section;
}

// --- carte de PR -----------------------------------------------------------------------------

export function buildCard(card, busy, expanded = new Set()) {
  const opts = { expanded, busy, number: card.number };
  const article = el("article", `pr-card${card.current ? " is-current" : ""} is-${card.state}`, {
    "data-pr": card.number,
  });
  const head = el("header", "pr-head");
  const title = el("h3", "pr-title");
  const pick = selectable("button", "pr-pick", card.element_id, card.a11y_name_text);
  pick.append(dot(), text("span", "pr-title-text", card.title_text));
  title.append(pick);
  head.append(title, text("span", `tag tag-state is-${card.state}`, card.state_text));
  const branches = el("p", "pr-branches");
  branches.append(text("code", "", card.branches_text));
  article.append(head, branches);
  const failing = buildChecks(card.checks, (c) => c.state === "failure" || c.state === "error", "is-failing", opts);
  if (failing) article.append(failing);
  article.append(buildMerge(card, busy));
  const others = buildChecks(card.checks, (c) => c.state !== "failure" && c.state !== "error", "is-others", opts);
  if (others) article.append(others);
  article.append(buildReviewLog(card, busy));
  return article;
}

// --- onglet Livraison (story 10.2) ----------------------------------------------------------

/** Carte « En cours » d'un build lancé : son état vient de la file, le chronomètre d'ici. */
function runningArtifact(row, started) {
  return {
    element_id: row.element_id.replace(/^tag:/, "artifact:"), // même encodage que le serveur
    tag: row.tag,
    state: "running",
    state_text: RUNNING_TEXT,
    file_name: "",
    commit_short: row.short_sha,
    digest_text: "",
    output_text: "",
    no_artifact_text: "",
    tool_error_text: "",
    can_rebuild: false,
    a11y_name_text: `Version ${row.tag}, construction en cours, commit ${row.short_sha}`,
    started,
  };
}

/** `build-artifact` : état du build, roue, tag, commit, empreinte abrégée, Voir la sortie. */
export function buildArtifact(artifact, opts = { expanded: new Set(), busy: false, now: Date.now() }) {
  const card = el("div", `build-artifact is-${artifact.state}`, { "data-artifact": artifact.tag });
  const pick = selectable("button", `build-state is-${artifact.state}`, artifact.element_id, artifact.a11y_name_text);
  const glyph = el("span", artifact.state === "running" ? "check-glyph pending-dot" : "check-glyph");
  glyph.setAttribute("aria-hidden", "true");
  glyph.textContent = BUILD_GLYPHS[artifact.state] || "";
  pick.append(dot(), glyph, text("span", "check-state", artifact.state_text));
  if (artifact.state === "running") {
    const started = artifact.started ?? opts.now;
    const clock = text("span", "build-elapsed check-duration", elapsedText(opts.now - started));
    clock.setAttribute("data-started", String(started));
    pick.append(clock);
  }
  card.append(pick);
  if (artifact.file_name) card.append(text("code", "build-file", artifact.file_name));
  const meta = el("p", "build-meta");
  meta.append("tag ", text("code", "", artifact.tag), " · commit ", text("code", "", artifact.commit_short));
  if (artifact.digest_text) meta.append(" · ", text("code", "build-digest", artifact.digest_text));
  card.append(meta);
  if (artifact.no_artifact_text) card.append(richText(el("p", "build-none"), artifact.no_artifact_text));
  if (artifact.tool_error_text) card.append(text("p", "check-tool-error", artifact.tool_error_text));
  const key = `build:${artifact.tag}`;
  const open = Boolean(artifact.output_text) && opts.expanded.has(key);
  if (artifact.output_text || artifact.can_rebuild || artifact.can_deploy) {
    const actions = el("div", "check-actions");
    card.append(actions);
    if (artifact.output_text) {
      const toggle = el("button", "btn btn-secondary btn-small", {
        type: "button",
        "data-action": "toggle-build-output",
        "data-tag": artifact.tag,
        "data-key": `build-toggle:${artifact.tag}`,
        "aria-expanded": String(open),
        "aria-controls": `build-out-${artifact.tag}`,
      });
      toggle.textContent = open ? HIDE_OUTPUT_LABEL : SHOW_OUTPUT_LABEL;
      actions.append(toggle);
    }
    if (artifact.can_deploy) {
      const deploy = el("button", "btn btn-secondary btn-small", {
        type: "button",
        "data-action": "delivery-deploy",
        "data-tag": artifact.tag,
        "data-key": `deploy:${artifact.tag}`,
      });
      deploy.textContent = DEPLOY_LABEL;
      actions.append(deploy); // dans le DOM d'abord : la raison d'un bouton inactif se place après lui
      bindAction(deploy, opts.busy ? BUSY_TEXT : null);
    }
    if (artifact.can_rebuild) {
      const again = el("button", "btn btn-secondary btn-small", {
        type: "button",
        "data-action": "delivery-build",
        "data-tag": artifact.tag,
        "data-key": `rebuild:${artifact.tag}`,
      });
      again.textContent = REBUILD_LABEL;
      actions.append(again); // dans le DOM d'abord : la raison d'un bouton inactif se place après lui
      bindAction(again, opts.busy ? BUSY_TEXT : null);
    }
  }
  if (open) {
    const block = el("div", "tool-output build-output", {
      role: "group",
      tabindex: "-1",
      "data-roving": true,
      "aria-label": TOOL_OUTPUT_LABEL(BUILD_TOOL),
    });
    block.id = `build-out-${artifact.tag}`;
    const label = text("span", "tool-output-label", BUILD_TOOL);
    label.setAttribute("aria-hidden", "true");
    const body = el("pre", "tool-output-text", { lang: "en" });
    body.textContent = artifact.output_text;
    block.append(label, body);
    card.append(block);
  }
  return card;
}

/** Ligne de version : tag (forme de `graph-tag`), commit, puis la carte ou le bouton de build. */
export function buildRelease(row, opts) {
  const item = el("li", `release-row${row.on_origin ? "" : " is-local"}`);
  const head = el("div", "release-head");
  const tag = selectable("button", "release-tag graph-tag", row.element_id, row.a11y_name_text);
  tag.append(dot(), text("code", "ref-name", row.tag));
  head.append(tag, text("code", "graph-sha", row.short_sha));
  if (row.origin_text) head.append(text("span", "release-origin", row.origin_text));
  item.append(head);
  const started = opts.pending.get(row.tag);
  let artifact = row.artifact;
  if (artifact && artifact.state === "running") artifact = { ...artifact, started: started?.start ?? opts.firstSeen(row.tag) };
  else if (!artifact && started) artifact = runningArtifact(row, started.start);
  if (artifact) {
    item.append(buildArtifact(artifact, opts));
    return item;
  }
  const build = el("button", "btn btn-primary", {
    type: "button",
    "data-action": "delivery-build",
    "data-tag": row.tag,
    "data-key": `build:${row.tag}`,
  });
  build.textContent = BUILD_LABEL;
  item.append(build); // dans le DOM d'abord : la raison d'un bouton inactif se place après lui
  const running = opts.pending.size > 0;
  const reason = row.can_build ? (running ? BUILDING_TEXT : opts.busy ? BUSY_TEXT : null) : row.build_disabled_text;
  bindAction(build, reason || null);
  // La raison cite la commande à taper (« Poussez d'abord le tag : `git push origin v1.3.0`. ») : en code.
  const why = build.nextElementSibling;
  if (reason && why && why.classList.contains("btn-reason")) richText(why, reason);
  return item;
}

// --- env-card, promotion-gate, review-log de la livraison (story 10.3) ---------------------------

/** Bloc de sortie de la sonde (`tool-output`), déplié par « Voir la sortie ». */
function buildProbeOutput(card, probe) {
  const block = el("div", "tool-output env-output", {
    role: "group",
    tabindex: "-1",
    "data-roving": true,
    "aria-label": TOOL_OUTPUT_LABEL(PROBE_TOOL),
  });
  block.id = `env-out-${card.env}`;
  const label = text("span", "tool-output-label", PROBE_TOOL);
  label.setAttribute("aria-hidden", "true");
  const body = el("pre", "tool-output-text", { lang: "en" });
  body.textContent = probe.output_text || NO_OUTPUT_TEXT;
  block.append(label, body);
  return block;
}

/** `env-card` : titre, version servie en code (ou « Aucune version servie »), ligne de sonde. */
export function buildEnvCard(card, opts) {
  const section = el("section", `env-card is-${card.env}`, {
    "aria-labelledby": `env-title-${card.env}`,
    "data-env": card.env,
  });
  const title = el("h4", "env-title");
  title.id = `env-title-${card.env}`;
  const pick = selectable("button", "env-pick", card.element_id, card.a11y_name_text);
  pick.append(dot(), text("span", "env-name", card.title_text));
  title.append(pick);
  section.append(title);
  if (card.serving) section.append(text("code", "env-serving", card.serving));
  else section.append(text("p", "env-none", card.serving_text));
  if (card.probe) appendProbe(section, card, opts);
  if (card.history && card.history.length > 0) section.append(buildHistory(card, opts));
  if (card.rollback) section.append(buildRollback(card.rollback, opts));
  return section;
}

/** Ligne de sonde de l'`env-card`, « Voir la sortie » et sa sortie dépliée. */
function appendProbe(section, card, opts) {
  const probe = card.probe;
  const row = el("div", `env-probe is-${probe.state}`, { "data-probe": card.env });
  const glyph = el("span", "check-glyph");
  glyph.setAttribute("aria-hidden", "true");
  glyph.textContent = BUILD_GLYPHS[probe.state] || "";
  const words = text("span", "env-probe-words");
  words.append(text("span", "env-probe-label", PROBE_LABEL), " ", glyph, " ", text("span", "check-state", probe.state_text));
  row.append(words);
  if (probe.duration_text) row.append(text("span", "check-duration", probe.duration_text));
  section.append(row);
  const key = `env:${card.env}`;
  const open = opts.expanded.has(key);
  const actions = el("div", "check-actions");
  const toggle = el("button", "btn btn-secondary btn-small", {
    type: "button",
    "data-action": "toggle-env-output",
    "data-env": card.env,
    "data-key": `env-toggle:${card.env}`,
    "aria-expanded": String(open),
    "aria-controls": `env-out-${card.env}`,
  });
  toggle.textContent = open ? HIDE_OUTPUT_LABEL : SHOW_OUTPUT_LABEL;
  actions.append(toggle);
  section.append(actions);
  if (open) section.append(buildProbeOutput(card, probe));
}

/** Historique d'une `env-card` : la plus récente en haut, trois entrées, puis « Voir tout ». */
function buildHistory(card, opts) {
  const key = `history:${card.env}`;
  const all = opts.expanded.has(key);
  const wrap = el("div", "env-history");
  const list = el("ol", "env-history-list", { "aria-label": HISTORY_LABEL(card.title_text) });
  const shown = all ? card.history : card.history.slice(0, HISTORY_VISIBLE);
  for (const entry of shown) {
    const item = el("li", `env-history-entry is-${entry.action}${entry.retired ? " is-retired" : ""}`);
    item.append(text("code", "env-history-tag", entry.tag), " ", text("span", "env-history-action", entry.action_text));
    if (entry.time_text) item.append(" ", text("span", "env-history-time", entry.time_text));
    if (entry.retired) item.append(" ", text("span", "env-history-retired", entry.retired_text));
    list.append(item);
  }
  wrap.append(list);
  if (card.history.length > HISTORY_VISIBLE) {
    const more = el("button", "btn btn-secondary btn-small", {
      type: "button",
      "data-action": "toggle-history",
      "data-env": card.env,
      "data-key": `history-toggle:${card.env}`,
      "aria-expanded": String(all),
    });
    more.textContent = all ? HIDE_HISTORY_LABEL : SHOW_HISTORY_LABEL;
    wrap.append(more);
  }
  return wrap;
}

/** Pied de la prod simulée : « Rollback vers vX » (`button-danger`), ou sa confirmation en ligne. */
function buildRollback(rollback, opts) {
  const foot = el("div", "env-foot");
  const button = el("button", "btn btn-danger", {
    type: "button",
    "data-action": "delivery-rollback",
    "data-key": "rollback",
    "data-target": rollback.target,
  });
  button.textContent = rollback.label_text;
  foot.append(button);
  if (!rollback.can_rollback) {
    // Inactif mais focalisable (aria-disabled) : sa raison est visible et reliée au bouton.
    button.setAttribute("aria-disabled", "true");
    const reason = text("p", "btn-reason rollback-reason", rollback.disabled_text);
    reason.id = "rollback-reason";
    button.setAttribute("aria-describedby", reason.id);
    foot.append(reason);
    return foot;
  }
  if (opts.busy) bindAction(button, BUSY_TEXT);
  if (!opts.confirming) return foot;
  const group = el("div", "rollback-confirm", {
    role: "group",
    tabindex: "-1",
    "data-roving": true,
    "data-key": "rollback-confirm",
    "aria-labelledby": "rollback-question",
  });
  const question = text("p", "rollback-question", rollback.confirm_text);
  question.id = "rollback-question";
  const confirm = el("button", "btn btn-danger", {
    type: "button",
    "data-action": "rollback-confirm",
    "data-key": "rollback-confirm-yes",
  });
  confirm.textContent = CONFIRM_ROLLBACK_LABEL;
  const cancel = el("button", "btn btn-secondary", {
    type: "button",
    "data-action": "rollback-cancel",
    "data-key": "rollback-cancel",
  });
  cancel.textContent = CANCEL_LABEL;
  const actions = el("div", "rollback-actions");
  actions.append(confirm, cancel);
  group.append(question, actions);
  foot.append(group);
  return foot;
}

/** `promotion-gate` : le bouton de promotion, ses raisons (liens) ou l'approbation acquise. */
export function buildGate(gate, busy) {
  const blocked = !gate.mergeable;
  const section = el("section", `promotion-gate${blocked ? " merge-blocked" : " is-open"}`, {
    "aria-label": GATE_TITLE,
    "data-gate": gate.tag || "none",
  });
  const arrow = text("span", "gate-arrow", ARROW);
  arrow.setAttribute("aria-hidden", "true");
  section.append(arrow);
  if (!blocked) section.append(text("p", "gate-open", gate.open_text));
  const button = el("button", "btn btn-primary", {
    type: "button",
    "data-action": "delivery-promote",
    "data-tag": gate.tag,
    "data-key": "promote",
  });
  button.textContent = gate.label_text;
  section.append(button); // dans le DOM d'abord : la raison d'un bouton inactif se place après lui
  if (!blocked) {
    bindAction(button, busy ? BUSY_TEXT : null);
    return section;
  }
  // Bloqué : le bouton reste focalisable (aria-disabled, pas disabled) ; son clic annonce le refus.
  button.setAttribute("aria-disabled", "true");
  button.setAttribute("data-refusal", gate.refusal_text);
  const list = el("ul", "merge-reasons", { "aria-label": GATE_BLOCKED_TITLE });
  list.id = "gate-reasons";
  button.setAttribute("aria-describedby", list.id);
  for (const reason of gate.reasons) {
    const item = el("li", "merge-reason");
    const pick = el("button", "merge-reason-link", {
      type: "button",
      "data-link": reason.element_id,
      "data-key": `gate-reason:${reason.element_id}`,
      "aria-pressed": "false",
    });
    pick.append(dot(), text("span", "reason-text", reason.text));
    item.append(pick);
    list.append(item);
  }
  section.append(list);
  return section;
}

/** `review-log` de la livraison : compteur, « Demander l'approbation », une entrée par événement. */
export function buildDeliveryReview(log, busy) {
  const section = el("section", "review-log delivery-log", { "aria-label": DELIVERY_REVIEW_TITLE });
  const head = el("div", "review-head");
  head.append(text("h4", "review-title", DELIVERY_REVIEW_TITLE));
  if (log.counter_text) {
    const counter = el("p", "review-counter");
    counter.append(text("span", "number", log.counter_text), " ", text("span", "review-required", log.required_text));
    head.append(counter);
  }
  if (log.can_request) {
    const ask = el("button", "btn btn-secondary", {
      type: "button",
      "data-action": "delivery-request-approval",
      "data-tag": log.tag,
      "data-key": `request-approval:${log.tag}`,
    });
    ask.textContent = REQUEST_APPROVAL_LABEL;
    head.append(ask);
    bindAction(ask, busy ? BUSY_TEXT : null);
  }
  section.append(head);
  if (log.entries.length === 0) {
    section.append(text("p", "review-none", NO_APPROVAL_TEXT));
    return section;
  }
  const list = el("ol", "review-entries");
  for (const entry of log.entries) {
    const item = el("li", `review-entry is-${entry.state}`);
    const pick = selectable("button", "review-pick", entry.element_id, entry.a11y_name_text);
    const mark = text("span", "review-mark", REVIEW_MARKS[entry.state] || "•");
    mark.setAttribute("aria-hidden", "true");
    pick.append(dot(), mark, text("span", "review-author", entry.author), text("span", "review-action", entry.action_text));
    if (entry.time_text) pick.append(text("span", "review-time", entry.time_text));
    if (entry.body_text) pick.append(text("span", "review-body", entry.body_text));
    item.append(pick);
    list.append(item);
  }
  section.append(list);
  return section;
}

/** Staging, le gate (avec le journal), puis la prod simulée : côte à côte à 560 px, sinon en pile. */
function buildFlow(delivery, opts) {
  const flow = el("div", "delivery-flow");
  const middle = el("div", "delivery-gate-col");
  middle.append(buildGate(delivery.promotion_gate, opts.busy));
  if (delivery.review_log) middle.append(buildDeliveryReview(delivery.review_log, opts.busy));
  flow.append(buildEnvCard(delivery.staging, opts), middle, buildEnvCard(delivery.prod, opts));
  return flow;
}

/** Contenu de l'onglet Livraison : les versions, du plus récent au plus ancien, ou l'onglet vide. */
export function buildDelivery(delivery, opts) {
  const section = el("section", "delivery-view", { "aria-labelledby": "delivery-title" });
  const heading = text("h3", "remote-title", RELEASES_TITLE);
  heading.id = "delivery-title";
  section.append(heading);
  if (delivery.rows.length === 0) {
    section.append(richText(el("p", "remote-none delivery-empty"), delivery.empty_text));
    return section;
  }
  const list = el("ul", "release-rows");
  for (const row of delivery.rows) list.append(buildRelease(row, opts));
  section.append(list);
  if (delivery.staging && delivery.prod && delivery.promotion_gate) section.append(buildFlow(delivery, opts));
  return section;
}

/** Onglets « PR » et « Livraison », dessinés comme `pipeline-tabs` ; « · nouveau » sur l'autre. */
export function buildTabs(current, fresh) {
  const tabs = el("div", "delivery-tabs", { role: "tablist", "aria-label": TABS_LABEL });
  for (const [id, label] of [["pr", PR_TAB_LABEL], ["delivery", DELIVERY_TAB_LABEL]]) {
    const on = id === current;
    const tab = el("button", "delivery-tab", {
      type: "button",
      role: "tab",
      id: `remote-tab-${id}`,
      "data-action": "remote-tab",
      "data-tab": id,
      "data-key": `tab:${id}`,
      "aria-selected": String(on),
      "aria-controls": "remote-panel",
    });
    tab.append(text("span", "delivery-tab-name", label));
    if (!on && fresh[id]) tab.append(text("span", "delivery-tab-new", NEW_MARK));
    tabs.append(tab);
  }
  return tabs;
}

/** Station dont les scénarios s'ouvrent sur l'onglet Livraison (chain.yaml). */
const DELIVERY_STATION = 4;

// --- volet -----------------------------------------------------------------------------------

/** Élément qui reçoit le focus quand un bouton d'action disparaît après son action. */
export function fallbackKey(key) {
  if (!key) return null;
  if (key.startsWith("merge:")) return `pr:${key.slice("merge:".length)}`;
  if (key.startsWith("open:origin/")) return `ref:refs/remotes/origin/${key.slice("open:origin/".length)}`;
  return null;
}

/** Remplit le corps du volet « Distant + PR » et le tient à jour d'après le magasin. */
export function renderRemote(body, ctx, renderEmpty) {
  const { store, pane } = ctx;
  const selection = selectionFor(store);
  const pipelineFocus = pipelineFocusFor(store);
  const designation = designationFor(store);
  const root = el("div", "remote-view");
  body.replaceChildren(root);
  let drawn; // dernière vue dessinée
  let drawnBusy;
  const expanded = new Set(); // checks dont la sortie est dépliée (element_id), gardés entre deux dessins
  const seen = new Set(); // sorties déjà ouvertes : la preuve n'est envoyée qu'une fois
  let confirming = false; // confirmation du rollback ouverte (en ligne, jamais modale)
  let tab = "pr"; // onglet affiché quand l'onglet Livraison existe
  // Un scénario de la Station 4 ouvre l'onglet Livraison (story 10.5) ; le choix de l'apprenant prime ensuite.
  let openOnDelivery = ctx.station === DELIVERY_STATION;
  const shown = { pr: null, delivery: null }; // contenu de chaque onglet la dernière fois qu'il a été vu
  const fresh = { pr: false, delivery: false }; // onglet caché dont le contenu a changé (« · nouveau »)
  const pending = new Map(); // tag → { start, seenBusy } : build demandé, pas encore projeté
  const firstSeen = new Map(); // tag → début du chronomètre d'un build déjà en cours au dessin
  let clock = null;

  function tick() {
    const now = Date.now();
    const clocks = [...root.querySelectorAll(".build-elapsed")];
    for (const node of clocks) node.textContent = elapsedText(now - Number(node.getAttribute("data-started")));
    if (clocks.length === 0 && clock !== null) {
      globalThis.clearInterval(clock);
      clock = null;
    }
  }

  function startClock() {
    if (clock === null && root.querySelector(".build-elapsed")) clock = globalThis.setInterval(tick, 1000);
  }

  /** Oublie un build demandé dès que la file l'a traité (projection finie, ou refus). */
  function settlePending(remote, busy) {
    const rows = new Map(((remote && remote.delivery && remote.delivery.rows) || []).map((r) => [r.tag, r]));
    for (const [name, entry] of pending) {
      if (busy) entry.seenBusy = true;
      const artifact = rows.get(name)?.artifact;
      const done = artifact && artifact.state !== "running";
      if (done || (!busy && entry.seenBusy)) pending.delete(name);
    }
    for (const name of firstSeen.keys()) {
      if (rows.get(name)?.artifact?.state !== "running") firstSeen.delete(name);
    }
  }

  function seenAt(name) {
    if (!firstSeen.has(name)) firstSeen.set(name, Date.now());
    return firstSeen.get(name);
  }

  function signatures(remote) {
    return { pr: JSON.stringify([remote.branches, remote.pulls]), delivery: JSON.stringify(remote.delivery) };
  }

  function refreshSelection() {
    for (const node of root.querySelectorAll("[data-element-id], [data-link]")) {
      const id = node.getAttribute("data-element-id") || node.getAttribute("data-link");
      const on = id === selection.value;
      if (on) node.classList.add("is-selected");
      else node.classList.remove("is-selected");
      if (node.tagName === "BUTTON") node.setAttribute("aria-pressed", String(on));
    }
  }

  /** Un seul arrêt de tabulation par vue (workspace.js) : le nôtre ne l'est que si nul autre ne l'est. */
  function settleRoving(preferred) {
    const mine = [...root.querySelectorAll("button, [data-roving]")];
    for (const button of mine) button.setAttribute("tabindex", "-1");
    const section = body.parentElement;
    const others = section
      ? [...section.querySelectorAll("button, [data-roving]")].filter((node) => !root.contains(node))
      : [];
    if (others.some((node) => node.getAttribute("tabindex") === "0") || mine.length === 0) return;
    const chosen = mine.find((b) => b.getAttribute("data-key") === preferred) || mine[0];
    chosen.setAttribute("tabindex", "0");
  }

  // Checks, sorties d'outil, journal de revue, SBOM : désignables selon les types de l'étape
  // (preuve d'une question du RSSI, story 11.2), avec les marques de la correction.
  function flagDesignation() {
    flagByKind(root, designation);
    markCorrection(root, designation);
  }

  function draw(state, force = false) {
    const remote = state.views.remote;
    const busy = state.engineState !== "idle";
    if (!force && remote === drawn && busy === drawnBusy) return;
    drawn = remote;
    drawnBusy = busy;
    const active = document.activeElement;
    const focusedKey = active && root.contains(active) ? active.getAttribute("data-key") : null;
    root.replaceChildren();
    if (!remote) {
      renderEmpty(root, pane.empty);
      return;
    }
    if (remote.error_text) root.append(text("p", "remote-error", remote.error_text));
    settlePending(remote, busy);
    let target = root;
    if (remote.delivery_tab) {
      if (openOnDelivery) {
        tab = "delivery";
        openOnDelivery = false;
      }
      const sig = signatures(remote);
      for (const id of ["pr", "delivery"]) {
        if (shown[id] === null || id === tab) shown[id] = sig[id];
        else if (shown[id] !== sig[id]) fresh[id] = true;
      }
      fresh[tab] = false;
      root.append(buildTabs(tab, fresh));
      target = el("div", "remote-panel", { role: "tabpanel", id: "remote-panel", "aria-labelledby": `remote-tab-${tab}` });
      root.append(target);
    } else {
      tab = "pr";
    }
    if (tab === "delivery") {
      const opts = { expanded, busy, confirming, pending, now: Date.now(), firstSeen: seenAt };
      target.append(buildDelivery(remote.delivery || { rows: [], empty_text: "" }, opts));
    } else if (remote.branches.length === 0 && remote.pulls.length === 0 && !remote.error_text) {
      renderEmpty(target, pane.empty);
    } else {
      target.append(buildRefs(remote, busy));
      if (remote.pulls.length === 0) {
        const none = el("div", "remote-empty");
        renderEmpty(none, pane.empty);
        target.append(none);
      }
      for (const card of remote.pulls) target.append(buildCard(card, busy, expanded));
    }
    startClock();
    refreshSelection();
    flagDesignation();
    // Le check survolé a pu disparaître au redessin (sans « mouseout ») : son éclairage aussi.
    const hovered = pipelineFocus.hover;
    if (hovered && !root.querySelector(`.pr-check[data-job="${hovered}"]`)) pipelineFocus.setHover(null);
    const buttons = [...root.querySelectorAll("button, [data-roving]")];
    const byKey = (key) => key && buttons.find((b) => b.getAttribute("data-key") === key);
    // Merger (PR mergée) ou Ouvrir une PR (PR ouverte) disparaissent après leur action : le focus
    // passe au titre de la carte, ou à la branche, plutôt que de tomber sur la page.
    const again = byKey(focusedKey) || byKey(fallbackKey(focusedKey));
    settleRoving(again ? again.getAttribute("data-key") : focusedKey);
    if (again) again.focus();
  }

  function focusRollback() {
    const button = root.querySelector('[data-key="rollback"]');
    if (button) button.focus();
  }

  /** Échap ou « Annuler » : la confirmation se ferme, le focus revient au bouton de rollback. */
  function closeConfirmation() {
    confirming = false;
    draw(store.state, true);
    focusRollback();
  }

  /** Raison d'un rollback impossible, lue sur le texte relié au bouton (`aria-describedby`). */
  function reasonOf(button) {
    const node = root.querySelector(`#${button.getAttribute("aria-describedby")}`);
    return node ? node.textContent : "";
  }

  // Un clic (ou Entrée, Espace) sélectionne ; Merger et Ouvrir une PR envoient leur intention.
  function toggleOutput(target) {
    const id = target.getAttribute("data-check");
    if (expanded.has(id)) {
      expanded.delete(id);
    } else {
      expanded.add(id);
      if (!seen.has(id)) {
        seen.add(id);
        postIntent(store, "check_output_seen", {
          number: Number(target.getAttribute("data-number")),
          job_id: target.getAttribute("data-job"),
        });
      }
    }
    draw(store.state, true);
  }

  // « Voir le SBOM » : lire le SBOM d'un check pip-audit vaut aussi lire sa sortie (preuve
  // `evidence_seen` de la même barrière, soumise une fois par check).
  function toggleSbom(target) {
    const id = target.getAttribute("data-check");
    const key = `sbom:${id}`;
    if (expanded.has(key)) {
      expanded.delete(key);
    } else {
      expanded.add(key);
      if (!seen.has(id)) {
        seen.add(id);
        postIntent(store, "check_output_seen", {
          number: Number(target.getAttribute("data-number")),
          job_id: target.getAttribute("data-job"),
        });
      }
    }
    draw(store.state, true);
  }

  root.addEventListener("click", (event) => {
    const target = event.target.closest && event.target.closest("button");
    if (!target) {
      // Un clic dans le bloc tool-output le désigne, sauf s'il sert à sélectionner du texte.
      const block = event.target.closest && event.target.closest(".check-output");
      if (block && !String(globalThis.getSelection?.() ?? "")) {
        event.preventDefault(); // traité ici : la sélection générique (linking.js) n'y revient pas
        selection.toggle(block.getAttribute("data-element-id"));
      }
      return;
    }
    const action = target.getAttribute("data-action");
    if (target.getAttribute("aria-disabled") === "true") {
      // Le gate bloqué reste focalisable : son clic ne promeut rien et annonce le refus (role="alert").
      if (action === "delivery-promote") store.fail(target.getAttribute("data-refusal"));
      if (action === "delivery-rollback") store.fail(reasonOf(target));
      return;
    }
    if (action === "remote-tab") {
      tab = target.getAttribute("data-tab");
      draw(store.state, true);
      const again = root.querySelector(`[data-key="tab:${tab}"]`);
      if (again) again.focus();
    } else if (action === "delivery-build") {
      const name = target.getAttribute("data-tag");
      pending.set(name, { start: Date.now(), seenBusy: false });
      draw(store.state, true);
      postIntent(store, "delivery_build", { tag: name }).then((ok) => {
        if (!ok && pending.delete(name)) draw(store.state, true);
      });
    } else if (action === "delivery-deploy") {
      postIntent(store, "delivery_deploy", { tag: target.getAttribute("data-tag") });
    } else if (action === "delivery-promote") {
      postIntent(store, "delivery_promote", { tag: target.getAttribute("data-tag") });
    } else if (action === "delivery-request-approval") {
      postIntent(store, "delivery_request_approval", { tag: target.getAttribute("data-tag") });
    } else if (action === "delivery-rollback") {
      confirming = true;
      draw(store.state, true);
      const group = root.querySelector('[data-key="rollback-confirm"]');
      if (group) group.focus();
    } else if (action === "rollback-confirm") {
      confirming = false;
      draw(store.state, true);
      postIntent(store, "delivery_rollback", { env: "prod" });
      focusRollback();
    } else if (action === "rollback-cancel") {
      closeConfirmation();
    } else if (action === "toggle-history") {
      const key = `history:${target.getAttribute("data-env")}`;
      if (expanded.has(key)) expanded.delete(key);
      else expanded.add(key);
      draw(store.state, true);
    } else if (action === "toggle-env-output") {
      const key = `env:${target.getAttribute("data-env")}`;
      if (expanded.has(key)) expanded.delete(key);
      else expanded.add(key);
      draw(store.state, true);
    } else if (action === "toggle-build-output") {
      const key = `build:${target.getAttribute("data-tag")}`;
      if (expanded.has(key)) expanded.delete(key);
      else expanded.add(key);
      draw(store.state, true);
    } else if (action === "toggle-output") {
      toggleOutput(target);
    } else if (action === "toggle-sbom") {
      toggleSbom(target);
    } else if (action === "view-pipeline") {
      pipelineFocus.open(target.getAttribute("data-number"), target.getAttribute("data-job"));
    } else if (action === "check-rerun") {
      postIntent(store, "check_rerun", {
        number: Number(target.getAttribute("data-number")),
        job_id: target.getAttribute("data-job"),
      });
    } else if (action === "request-review") {
      postIntent(store, "pr_request_review", { number: Number(target.getAttribute("data-number")) });
    } else if (action === "merge") {
      postIntent(store, "pr_merge", { number: Number(target.getAttribute("data-number")) });
    } else if (action === "open-pr") {
      postIntent(store, "pr_open", { head: target.getAttribute("data-head") });
    } else if (target.hasAttribute("data-link")) {
      selection.toggle(target.getAttribute("data-link"));
    } else if (target.hasAttribute("data-select")) {
      selection.toggle(target.getAttribute("data-element-id"));
    }
  });
  root.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && confirming) {
      event.preventDefault();
      closeConfirmation();
      return;
    }
    const block = event.target;
    if (!block.classList || !block.classList.contains("check-output")) return;
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      selection.toggle(block.getAttribute("data-element-id"));
    }
  });
  // Survoler (ou focaliser) un check éclaire les lignes de sa tâche dans `pipeline-tabs`.
  const checkOf = (event) => event.target.closest && event.target.closest(".pr-check");
  const hoverJob = (event) => {
    const row = checkOf(event);
    if (row) pipelineFocus.setHover(row.getAttribute("data-job"));
  };
  const leaveJob = (event) => {
    const row = checkOf(event);
    if (!row) return;
    const into = event.relatedTarget;
    if (into && into.closest && into.closest(".pr-check") === row) return;
    pipelineFocus.setHover(null);
  };
  root.addEventListener("mouseover", hoverJob);
  root.addEventListener("focusin", hoverJob);
  root.addEventListener("mouseout", leaveJob);
  root.addEventListener("focusout", leaveJob);
  selection.subscribe(refreshSelection);
  designation.subscribe(flagDesignation);
  store.subscribe((state) => draw(state));
}
