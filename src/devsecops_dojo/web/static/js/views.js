// Les quatre vues de la disposition principale. Chacune s'enregistre avec ses sous-titres, ses
// types d'`element_id`, sa place et son état vide titré ; leur contenu réel (graphe, PR, éditeur,
// terminal) arrive avec leurs stories ; la disposition ne connaît aucune de ces vues.
import { richText } from "./dom.js";
import { registerPane } from "./panes.js";
import { renderCode } from "./code.js";
import { renderRemote } from "./remote.js";
import { renderRepo } from "./repo.js";
import { EMPTY, renderTerminal } from "./terminal.js";

/** Corps d'un volet tant qu'il n'a rien à montrer : un titre et une phrase, jamais un spinner. */
export function renderEmpty(body, empty) {
  const title = document.createElement("p");
  title.className = "empty-title";
  richText(title, empty.title);
  const text = document.createElement("p");
  text.className = "empty";
  richText(text, empty.text);
  body.replaceChildren(title, text);
}

const render = (body, ctx) => renderEmpty(body, ctx.pane.empty);

registerPane({
  id: "repo",
  title: "Dépôt local",
  subtitle: "Graphe des commits et index, comme `git log --all` et `git status`",
  elementTypes: ["commit", "ref", "tag", "path"],
  // Vues de state_projected affichées ici, avec leurs element_id (le magasin en contrôle les types).
  projection: {
    graph: (graph) => graph.nodes.flatMap((n) => [n.element_id, ...n.refs.map((r) => r.element_id)]),
    staging: (staging) =>
      [...staging.staged, ...staging.unstaged, ...staging.untracked, ...(staging.stash || [])].map((i) => i.element_id),
  },
  row: 1,
  rowShare: 40,
  scroll: "both",
  share: 55,
  empty: {
    title: "Aucun commit pour l'instant.",
    text: "Créez un fichier puis tapez `git add` et `git commit`.",
  },
  render: (body, ctx) => renderRepo(body, ctx, renderEmpty),
});

registerPane({
  id: "remote",
  title: "Distant + PR",
  subtitle: "Refs de origin et PR du GitHub simulé",
  elementTypes: ["ref", "pr", "check", "review", "sbom", "tag", "artifact", "env", "approval"],
  // Vue `remote` de state_projected : branches de origin, cartes de PR, checks, SBOM et revues.
  projection: {
    remote: (remote) => [
      ...remote.branches.map((b) => b.element_id),
      ...remote.pulls.flatMap((pr) => [
        pr.element_id,
        ...pr.checks.flatMap((c) => [c.element_id, ...(c.sbom || []).map((s) => s.element_id)]),
        ...pr.review.entries.map((r) => r.element_id),
      ]),
      // Onglet Livraison (10.2) : lignes de version (`tag:`) et `build-artifact` (`artifact:`).
      ...((remote.delivery && remote.delivery.rows) || []).flatMap((row) => [
        row.element_id,
        ...(row.artifact ? [row.artifact.element_id] : []),
      ]),
      // Environnements et journal d'approbation de la livraison (10.3) : `env:` et `approval:`.
      ...[(remote.delivery || {}).staging, (remote.delivery || {}).prod]
        .filter(Boolean)
        .map((card) => card.element_id),
      ...(((remote.delivery || {}).review_log || {}).entries || []).map((e) => e.element_id),
    ],
  },
  row: 1,
  share: 45,
  foldRank: 1,
  empty: {
    title: "Aucune PR.",
    text: "Poussez une branche, puis ouvrez une PR.",
  },
  render: (body, ctx) => renderRemote(body, ctx, renderEmpty),
});

registerPane({
  id: "code",
  title: "Code",
  subtitle: "Fichiers du bac à sable, diff et éditeur",
  elementTypes: ["path", "commit", "pr", "diffline"],
  row: 2,
  rowShare: 33,
  scroll: "both",
  foldRank: 2,
  empty: {
    title: "Rien à afficher.",
    text: "Sélectionnez un fichier, un commit ou une PR pour voir son contenu.",
  },
  render: (body, ctx) => renderCode(body, ctx, renderEmpty),
});

registerPane({
  id: "terminal",
  title: "Terminal",
  subtitle: "Vrai git, dans le bac à sable",
  elementTypes: [],
  row: 3,
  rowShare: 27,
  scroll: "both",
  terminal: true,
  empty: EMPTY,
  render: renderTerminal,
});
