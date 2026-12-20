// Fiche barrière → risque → preuve (Story 11.4, `barrier-sheet`). Le serveur calcule la fiche et
// tous ses textes (AD-2) : le front les affiche, avec « explicite » en trait plein et
// « interprétation » en tirets (étiquette écrite aussi : jamais la forme seule), et propose les
// exports HTML et CSV. Rien n'est envoyé : l'apprenant enregistre le fichier, puis choisit à qui le
// transmettre.
import { el } from "./dom.js";
import { RETRY_TEXT, failureText, saveBlob } from "./report.js";

export const SHEET_URL = "/api/fiche";
export const FORMATS = [
  { key: "html", label: "Exporter la fiche en HTML" },
  { key: "csv", label: "Exporter la fiche en CSV" },
];
const LOAD_FAILED = "La fiche n'a pas pu être lue. Rechargez la page.";

async function reasonOf(response, fallback) {
  try {
    return (await response.json()).reason_text || fallback;
  } catch (err) {
    return fallback;
  }
}

/** Fiche du serveur ; lève une erreur en français si la lecture échoue. */
export async function loadSheet({ fetchImpl = (...a) => fetch(...a) } = {}) {
  let response;
  try {
    response = await fetchImpl(SHEET_URL, { cache: "no-store", credentials: "same-origin" });
  } catch (err) {
    throw new Error(LOAD_FAILED);
  }
  if (!response.ok) throw new Error(await reasonOf(response, LOAD_FAILED));
  return response.json();
}

/** Demande le fichier au serveur puis l'enregistre ; lève une erreur dont le message est la cause. */
export async function exportSheet(format, { fetchImpl = (...a) => fetch(...a), save = saveBlob } = {}) {
  let response;
  try {
    response = await fetchImpl(`${SHEET_URL}/export?format=${encodeURIComponent(format)}`, {
      cache: "no-store",
      credentials: "same-origin",
    });
  } catch (err) {
    throw new Error("l'application ne répond pas");
  }
  if (!response.ok) throw new Error(await reasonOf(response, `réponse ${response.status}`));
  const disposition = response.headers && response.headers.get("Content-Disposition");
  const named = /filename="([^"]+)"/.exec(disposition || "");
  return save(await response.blob(), named ? named[1] : `fiche-devsecops-dojo.${format}`);
}

function mappingCell(items, noneText) {
  const cell = el("td", "sheet-mappings");
  if (items.length === 0) {
    cell.textContent = noneText;
    return cell;
  }
  const list = el("ul", "sheet-mapping-list");
  for (const item of items) {
    const entry = el("li", "sheet-mapping", { "data-mention": item.mention });
    const label = el("span", item.mention === "explicite" ? "sheet-tag-explicit" : "sheet-tag-interpretation");
    label.textContent = `${item.ref} ${item.title}`;
    entry.append(label, document.createTextNode(` (${item.mention})`));
    list.append(entry);
  }
  cell.append(list);
  return cell;
}

/** `barrier-sheet` : une ligne par barrière ; fichier des barrières absent : le message du serveur. */
export function renderSheet(container, sheet, { fetchImpl, save } = {}) {
  container.replaceChildren();
  const section = el("section", "barrier-sheet", { "aria-labelledby": "sheet-title" });
  const title = el("h2", "sheet-title", { id: "sheet-title" });
  title.textContent = sheet.title;
  const privacy = el("p", "sheet-privacy");
  privacy.textContent = sheet.privacy_text;
  section.append(title, privacy);
  if (!sheet.available) {
    const alert = el("p", "sheet-error", { role: "alert" });
    alert.textContent = sheet.error_text;
    section.append(alert);
    container.append(section);
    return section;
  }
  const table = el("table", "sheet-table");
  const head = el("tr");
  for (const name of sheet.columns) {
    const th = el("th", null, { scope: "col" });
    th.textContent = name;
    head.append(th);
  }
  for (const framework of sheet.frameworks) {
    const th = el("th", null, { scope: "col", title: framework.label });
    th.textContent = framework.name;
    head.append(th);
  }
  const thead = el("thead");
  thead.append(head);
  const body = el("tbody");
  for (const row of sheet.rows) {
    const tr = el("tr", "sheet-row", { "data-barrier": row.id });
    const name = el("th", "sheet-name", { scope: "row" });
    name.textContent = row.name_text;
    const risk = el("td", "sheet-risk");
    risk.textContent = row.risk_text;
    const proof = el("td", row.evidence_seen ? "sheet-proof" : "sheet-proof sheet-proof-missing");
    proof.textContent = row.proof_text;
    tr.append(name, risk, proof);
    for (const framework of sheet.frameworks) tr.append(mappingCell(row.mappings[framework.key], sheet.none_text));
    body.append(tr);
  }
  table.append(thead, body);
  const wrap = el("div", "sheet-scroll", { tabindex: "0", role: "region", "aria-label": "Tableau de la fiche" });
  wrap.append(table);
  const legend = el("p", "sheet-legend");
  legend.textContent = "« explicite » : trait plein. « interprétation » : tirets.";
  const sources = el("p", "sheet-frameworks");
  sources.textContent = `Référentiels : ${sheet.frameworks.map((f) => `${f.name} : ${f.label}`).join(" ; ")}.`;
  const notice = el("div", "sheet-notice");
  const actions = el("div", "sheet-actions");
  let last = null;
  const run = async (format) => {
    last = format;
    notice.replaceChildren();
    try {
      await exportSheet(format, { fetchImpl, save });
    } catch (err) {
      const card = el("div", "notice-card notice-error", { role: "alert" });
      const text = el("p", "notice-text");
      text.textContent = failureText(err && err.message);
      const retry = el("button", "btn btn-secondary", { type: "button" });
      retry.textContent = RETRY_TEXT;
      retry.addEventListener("click", () => run(last));
      card.append(text, retry);
      notice.replaceChildren(card);
      retry.focus();
    }
  };
  for (const format of FORMATS) {
    const button = el("button", "btn btn-secondary", { type: "button", "data-format": format.key });
    button.textContent = format.label;
    button.addEventListener("click", () => run(format.key));
    actions.append(button);
  }
  section.append(legend, wrap, sources, actions, notice);
  container.append(section);
  return section;
}

/** Page « Fiche » : lit la fiche et l'affiche, ou dit pourquoi elle manque. */
export async function showSheet(container, { fetchImpl, save } = {}) {
  try {
    renderSheet(container, await loadSheet({ fetchImpl }), { fetchImpl, save });
  } catch (err) {
    const alert = el("p", "sheet-error", { role: "alert" });
    alert.textContent = (err && err.message) || LOAD_FAILED;
    container.replaceChildren(alert);
  }
}
