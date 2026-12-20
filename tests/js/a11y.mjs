// Contrôle ARIA statique d'un DOM rendu sur la doublure (`minidom.mjs`), sans dépendance (Story
// 12.3). Il remplace un outil comme axe-core, exclu par AD-13 et par les versions épinglées : les
// règles sont celles de WAI-ARIA 1.2 et de WCAG 2.2 AA qui se vérifient sans mise en page.
// `auditA11y(root)` rend la liste des écarts, en texte, vide quand tout passe.

const ROLES = new Set(
  `alert alertdialog application article banner blockquote button caption cell checkbox code
  columnheader combobox complementary contentinfo definition deletion dialog document emphasis
  feed figure form generic grid gridcell group heading img insertion link list listbox listitem log
  main mark marquee math menu menubar menuitem menuitemcheckbox menuitemradio meter navigation none
  note option paragraph presentation progressbar radio radiogroup region row rowgroup rowheader
  scrollbar search searchbox separator slider spinbutton status strong subscript superscript switch
  tab table tablist tabpanel term textbox time timer toolbar tooltip tree treegrid treeitem`.split(/\s+/),
);

const ARIA = new Set(
  `activedescendant atomic autocomplete braillelabel brailleroledescription busy checked colcount
  colindex colindextext colspan controls current describedby description details disabled
  errormessage expanded flowto haspopup hidden invalid keyshortcuts label labelledby level live
  modal multiline multiselectable orientation owns placeholder posinset pressed readonly relevant
  required roledescription rowcount rowindex rowindextext rowspan selected setsize sort valuemax
  valuemin valuenow valuetext`.split(/\s+/),
);

const BOOL = ["true", "false"];
const TOKENS = {
  "aria-atomic": BOOL,
  "aria-busy": BOOL,
  "aria-disabled": BOOL,
  "aria-hidden": BOOL,
  "aria-modal": BOOL,
  "aria-multiline": BOOL,
  "aria-multiselectable": BOOL,
  "aria-readonly": BOOL,
  "aria-required": BOOL,
  "aria-selected": BOOL,
  "aria-expanded": BOOL,
  "aria-checked": [...BOOL, "mixed"],
  "aria-pressed": [...BOOL, "mixed"],
  "aria-current": [...BOOL, "page", "step", "location", "date", "time"],
  "aria-live": ["off", "polite", "assertive"],
  "aria-haspopup": [...BOOL, "menu", "listbox", "tree", "grid", "dialog"],
  "aria-invalid": [...BOOL, "grammar", "spelling"],
  "aria-orientation": ["horizontal", "vertical"],
  "aria-autocomplete": ["inline", "list", "both", "none"],
  "aria-sort": ["ascending", "descending", "none", "other"],
};

const ID_REFS = [
  "aria-labelledby",
  "aria-describedby",
  "aria-controls",
  "aria-owns",
  "aria-flowto",
  "aria-details",
  "aria-errormessage",
  "aria-activedescendant",
];

// Rôles dont le nom vient du contenu (WAI-ARIA 1.2, « Name From: contents »).
const NAME_FROM_CONTENT = new Set(
  `button cell checkbox columnheader gridcell heading link menuitem menuitemcheckbox menuitemradio
  option radio row rowheader switch tab tooltip treeitem`.split(/\s+/),
);

// Rôles qui exigent un nom accessible (WAI-ARIA 1.2, « Accessible Name Required: True »).
const NAME_REQUIRED = new Set(
  `alertdialog button checkbox combobox dialog grid img link listbox menuitem menuitemcheckbox
  menuitemradio meter option progressbar radio radiogroup region searchbox slider spinbutton switch
  tab textbox tree treegrid treeitem`.split(/\s+/),
);

// Contexte requis (parent de rôle donné, au travers des éléments génériques).
const CONTEXT = {
  tab: ["tablist"],
  option: ["listbox", "group"],
  treeitem: ["tree", "group"],
  listitem: ["list", "group"],
  menuitem: ["menu", "menubar", "group"],
  row: ["table", "grid", "treegrid", "rowgroup"],
  cell: ["row"],
  gridcell: ["row"],
};

const FOCUSABLE_TAGS = new Set(["BUTTON", "INPUT", "SELECT", "TEXTAREA"]);
const PHRASING = new Set(["SPAN", "CODE", "STRONG", "EM", "B", "I", "SVG", "KBD", "SMALL", "ABBR"]);

const attr = (el, name) => el.getAttribute(name);

function implicitRole(el) {
  switch (el.tagName) {
    case "BUTTON":
      return "button";
    case "A":
      return href(el) ? "link" : "generic";
    case "INPUT": {
      const type = (attr(el, "type") || el.type || "text").toLowerCase();
      if (type === "hidden") return null;
      if (type === "checkbox") return "checkbox";
      if (type === "radio") return "radio";
      if (["button", "submit", "reset"].includes(type)) return "button";
      return "textbox";
    }
    case "SELECT":
      return "combobox";
    case "TEXTAREA":
      return "textbox";
    case "NAV":
      return "navigation";
    case "MAIN":
      return "main";
    case "UL":
    case "OL":
      return "list";
    case "LI":
      return "listitem";
    case "TABLE":
      return "table";
    case "TR":
      return "row";
    case "TD":
      return "cell";
    case "TH":
      return "columnheader";
    case "OPTION":
      return "option";
    case "IMG":
      return attr(el, "alt") === "" ? "presentation" : "img";
    case "SECTION":
      return attr(el, "aria-label") || attr(el, "aria-labelledby") ? "region" : null;
    default:
      return /^H[1-6]$/.test(el.tagName) ? "heading" : null;
  }
}

const href = (el) => attr(el, "href") ?? (el.href || null);
const roleOf = (el) => (attr(el, "role") || "").trim().split(/\s+/)[0] || implicitRole(el);

function isHidden(el) {
  for (let node = el; node && node.tagName; node = node.parentNode) {
    if (node.hasAttribute("hidden") || attr(node, "aria-hidden") === "true") return true;
  }
  return false;
}

function isDisabled(el) {
  return el.disabled === true || el.hasAttribute("disabled");
}

function tabIndex(el) {
  const raw = attr(el, "tabindex");
  if (raw !== null) return Number(raw);
  if (FOCUSABLE_TAGS.has(el.tagName)) return isDisabled(el) ? null : 0;
  if (el.tagName === "A" && href(el)) return 0;
  return null;
}

const isFocusable = (el) => tabIndex(el) !== null;

function* walk(root) {
  for (const child of root.children) {
    yield child;
    yield* walk(child);
  }
}

function contentText(el) {
  let text = "";
  for (const child of el.childNodes) {
    if (!child.tagName) text += child.textContent;
    else if (attr(child, "aria-hidden") === "true" || child.hasAttribute("hidden")) continue;
    else if (attr(child, "aria-label")) text += ` ${attr(child, "aria-label")} `;
    else if (child.tagName === "IMG") text += attr(child, "alt") || "";
    else text += contentText(child);
  }
  return text;
}

function labelFor(el, doc) {
  const id = el.id;
  const labels = id ? [...walk(doc)].filter((l) => l.tagName === "LABEL" && (attr(l, "for") || l.htmlFor) === id) : [];
  for (let node = el.parentNode; node && node.tagName; node = node.parentNode) {
    if (node.tagName === "LABEL") labels.push(node);
  }
  return labels.map(contentText).join(" ");
}

/** Nom accessible simplifié (AccName 1.2 sans les cas de récursion rares). */
export function accessibleName(el, doc = globalThis.document) {
  const ids = (attr(el, "aria-labelledby") || "").split(/\s+/).filter(Boolean);
  if (ids.length) {
    const text = ids.map((id) => doc.getElementById(id)).filter(Boolean).map(contentText).join(" ");
    if (text.trim()) return text.trim().replace(/\s+/g, " ");
  }
  const label = (attr(el, "aria-label") || "").trim();
  if (label) return label;
  if (["INPUT", "SELECT", "TEXTAREA"].includes(el.tagName)) {
    const text = labelFor(el, doc).trim();
    if (text) return text.replace(/\s+/g, " ");
  }
  if (el.tagName === "IMG" && attr(el, "alt")) return attr(el, "alt");
  if (NAME_FROM_CONTENT.has(roleOf(el)) || el.tagName === "BUTTON" || el.tagName === "A") {
    const text = contentText(el).trim();
    if (text) return text.replace(/\s+/g, " ");
  }
  return (attr(el, "title") || el.title || attr(el, "placeholder") || "").trim();
}

function describe(el) {
  const id = el.id ? `#${el.id}` : "";
  const cls = (attr(el, "class") || "").split(/\s+/).filter(Boolean).slice(0, 2).map((c) => `.${c}`).join("");
  return `${el.tagName.toLowerCase()}${id}${cls}`;
}

function hasRoleAncestor(el, wanted) {
  for (let node = el.parentNode; node && node.tagName; node = node.parentNode) {
    const role = roleOf(node);
    if (wanted.includes(role)) return true;
    if (role && !["generic", "none", "presentation"].includes(role)) return false;
  }
  return false;
}

/** Écarts ARIA et clavier de `root` (élément ou document). */
export function auditA11y(root = globalThis.document.body, doc = globalThis.document) {
  const issues = [];
  const all = [root, ...walk(root)].filter((n) => n.tagName);
  const ids = new Map();
  for (const el of [...walk(doc)]) {
    if (el.id) ids.set(el.id, (ids.get(el.id) || 0) + 1);
  }
  for (const [id, count] of ids) if (count > 1) issues.push(`id en double : ${id} (${count})`);

  for (const el of all) {
    const where = describe(el);
    const explicit = (attr(el, "role") || "").trim();
    if (explicit && !ROLES.has(explicit.split(/\s+/)[0])) issues.push(`${where} : rôle inconnu « ${explicit} »`);
    for (const [name, value] of el.attributes) {
      if (!name.startsWith("aria-")) continue;
      if (!ARIA.has(name.slice(5))) issues.push(`${where} : attribut inconnu ${name}`);
      if (TOKENS[name] && !TOKENS[name].includes(value)) issues.push(`${where} : ${name}="${value}" invalide`);
      if (ID_REFS.includes(name)) {
        for (const ref of value.split(/\s+/).filter(Boolean)) {
          if (!doc.getElementById(ref)) issues.push(`${where} : ${name} vers « ${ref} » introuvable`);
        }
      }
    }
    const index = attr(el, "tabindex");
    if (index !== null && Number(index) > 0) issues.push(`${where} : tabindex positif (${index})`);
    if (isHidden(el)) continue;

    const role = roleOf(el);
    const needsName =
      NAME_REQUIRED.has(role) ||
      (["INPUT", "SELECT", "TEXTAREA"].includes(el.tagName) && role !== null) ||
      (role === "separator" && isFocusable(el));
    if (needsName && !accessibleName(el, doc)) issues.push(`${where} : ${role} sans nom accessible`);
    if (explicit && CONTEXT[role] && !hasRoleAncestor(el, CONTEXT[role])) {
      issues.push(`${where} : ${role} hors de ${CONTEXT[role].join(" ou ")}`);
    }
    if (el.tagName === "svg" || el.tagName === "SVG") {
      const decorative = attr(el, "aria-hidden") === "true" || ["presentation", "none"].includes(explicit);
      if (!decorative && !accessibleName(el, doc) && !hasNamedAncestor(el, doc)) {
        issues.push(`${where} : svg ni décoratif (aria-hidden) ni nommé`);
      }
    }
    // Clic sans équivalent clavier : un écouteur de clic sur un élément que Tab n'atteint pas,
    // sans élément focalisable autour ni dedans. Seuls les éléments d'allure de commande (texte
    // propre, enfants en ligne) comptent : la délégation d'une vue entière reste permise.
    const clicks = (el._listeners || []).some((l) => l.type === "click");
    const widgetLike =
      contentText(el).trim() !== "" && el.children.every((c) => PHRASING.has(c.tagName.toUpperCase()));
    if (clicks && widgetLike && el !== root && !["BODY", "MAIN", "HTML"].includes(el.tagName) && !isFocusable(el)) {
      const inside = [...walk(el)].some(isFocusable);
      let around = false;
      for (let node = el.parentNode; node && node.tagName; node = node.parentNode) {
        if (isFocusable(node)) around = true;
      }
      if (!inside && !around) issues.push(`${where} : clic sans accès au clavier`);
    }
  }
  // aria-hidden ne cache jamais un élément focalisable (le lecteur d'écran le perdrait).
  for (const el of all) {
    if (attr(el, "aria-hidden") !== "true") continue;
    for (const inner of [el, ...walk(el)]) {
      if (isFocusable(inner) && attr(inner, "tabindex") !== "-1" && !inner.hasAttribute("hidden")) {
        issues.push(`${describe(inner)} : focalisable sous aria-hidden`);
      }
    }
  }
  return issues;
}

function hasNamedAncestor(el, doc) {
  for (let node = el.parentNode; node && node.tagName; node = node.parentNode) {
    const role = roleOf(node);
    if ((role === "img" || NAME_FROM_CONTENT.has(role)) && accessibleName(node, doc)) return true;
  }
  return false;
}

/** Ordre de tabulation : éléments visibles focalisables dans l'ordre du DOM (tabindex ≥ 0). */
export function tabOrder(root = globalThis.document.body) {
  return [...walk(root)].filter((el) => !isHidden(el) && !el.inert && (tabIndex(el) ?? -1) >= 0 && !insideInert(el));
}

function insideInert(el) {
  for (let node = el; node && node.tagName; node = node.parentNode) {
    if (node.inert || node.hasAttribute("inert")) return true;
  }
  return false;
}

export { describe, roleOf };
