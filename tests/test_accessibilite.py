"""Accessibilité vérifiable sans navigateur (Story 12.3) : feuilles de style lues telles quelles.

- contraste : toutes les couleurs de texte et de fond réellement employées dans `css/*.css`, dans
  les deux thèmes, croisées selon leur usage (texte courant sur fonds doux, texte `on-*` sur son
  aplat, terminal sur ses fonds) ; marques non textuelles (anneaux, contours) à 3:1 ;
- réflexion à 400 % (320 px CSS) : aucune largeur imposée au-delà de la colonne, hors des boîtes
  qui défilent d'elles-mêmes (vues, terminal, code), et aucun `nowrap` hors d'une liste justifiée ;
- focus visible, mouvement réduit, cibles de 24 px au moins.

La mise en page réelle, le rendu des polices et le lecteur d'écran restent à l'audit manuel.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from static_rules import STATIC
from test_shell_ui import _palettes, _ratio

CSS = STATIC / "css"
JS = STATIC / "js"
VAR = re.compile(r"var\(--color-([a-z0-9-]+)\)")
SHEETS = [p for p in sorted(CSS.glob("*.css")) if p.name != "tokens.css"]


def _rules(path: Path) -> list[tuple[str, str, dict[str, str]]]:
    """(média englobant, sélecteur, déclarations) de chaque règle, `@media` compris."""
    text = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
    out: list[tuple[str, str, dict[str, str]]] = []
    stack: list[str] = []
    buf = ""
    for ch in text:
        if ch == "{":
            stack.append(buf.strip())
            buf = ""
        elif ch == "}":
            selector = stack.pop()
            if buf.strip() and not selector.startswith("@"):
                media = " ".join(s for s in stack if s.startswith("@"))
                decls = {
                    k.strip(): v.strip()
                    for k, v in (d.split(":", 1) for d in buf.split(";") if ":" in d)
                }
                out.append((media, " ".join(selector.split()), decls))
            buf = ""
        else:
            buf += ch
    return out


@pytest.fixture(scope="module")
def palettes() -> dict[str, dict[str, str]]:
    return _palettes((CSS / "tokens.css").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def rules() -> list[tuple[str, str, str, dict[str, str]]]:
    return [(p.name, m, s, d) for p in SHEETS for m, s, d in _rules(p)]


def _first(value: str) -> str | None:
    found = VAR.findall(value)
    return found[0] if found else None


# --- syntaxe : une accolade oubliée imbrique la suite du fichier (CSS Nesting) ---------------


@pytest.mark.parametrize("path", sorted(CSS.glob("*.css")), ids=lambda p: p.name)
def test_feuilles_equilibrees(path: Path) -> None:
    text = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
    assert "/*" not in text and "*/" not in text
    depth = 0
    for line_no, line in enumerate(text.splitlines(), 1):
        depth += line.count("{") - line.count("}")
        assert depth >= 0, f"{path.name}:{line_no} accolade fermante en trop"
        # Une règle ouverte (hors `@media`) ne contient jamais d'autre règle.
        assert depth <= 2, f"{path.name}:{line_no} règle imbriquée"
    assert depth == 0


def test_aucune_regle_imbriquee_hors_media() -> None:
    for path in sorted(CSS.glob("*.css")):
        text = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
        stack: list[str] = []
        buf = ""
        for ch in text:
            if ch == "{":
                selector = buf.strip().split(";")[-1].strip()
                assert all(s.startswith("@") for s in stack), f"{path.name} : {selector} imbriqué"
                stack.append(selector)
                buf = ""
            elif ch == "}":
                stack.pop()
                buf = ""
            else:
                buf += ch


# --- contrastes : paires réellement employées ------------------------------------------------

# Aplats vifs : le texte posé dessus porte sa propre couleur `on-*` (ou il n'y a pas de texte).
VIVID = {"button", "button-hover", "danger", "focus", "rule", "state-active", "ink-fill", "primary"}
# Aplats vifs sans texte : décor seulement, le sens est porté ailleurs.
DECORATIVE_FILLS = {
    "main h1::after": "filet or sous le titre",
    ".pending-dot": "point « en cours », suivi du mot « En cours »",
    ".pane-resize-handle::after": "trait de la poignée, nommée par aria-label",
    ".btn-primary:hover": "survol : garde la couleur on-button de .btn-primary",
}
# Couleur héritée d'une autre règle (survol, état) : (texte, fond).
INHERITED = [("on-button", "button-hover")]


def _text_usage(rules: list) -> tuple[set[str], set[str], set[tuple[str, str]]]:
    texts, backgrounds, pairs = set(), set(), set()
    for _, _, _, decls in rules:
        fg = _first(decls.get("color", ""))
        bg = _first(decls.get("background", "") + decls.get("background-color", ""))
        if fg:
            texts.add(fg)
        if bg:
            backgrounds.add(bg)
        if fg and bg:
            pairs.add((fg, bg))
    return texts, backgrounds, pairs


def test_inventaire_des_couleurs_employees(rules: list) -> None:
    """Garde-fou : le croisement ci-dessous porte bien sur l'usage réel."""
    texts, backgrounds, _ = _text_usage(rules)
    assert {"ink", "ink-soft", "primary", "primary-deep", "danger", "on-button", "on-ink"} <= texts
    assert {"surface", "surface-raised", "primary-soft", "danger-soft"} <= backgrounds
    assert "muted" not in texts  # `muted` n'est jamais un texte (A-17)


@pytest.mark.parametrize("theme", ["clair", "sombre"])
def test_texte_courant_sur_chaque_fond_doux(rules: list, palettes: dict, theme: str) -> None:
    palette = palettes[theme]
    texts, backgrounds, _ = _text_usage(rules)
    plain = {t for t in texts if not t.startswith(("on-", "terminal-"))}
    soft = {b for b in backgrounds if b not in VIVID and not b.startswith("terminal-")}
    low = sorted(
        f"{fg}/{bg} {_ratio(palette[fg], palette[bg]):.2f}"
        for fg in plain
        for bg in soft
        if _ratio(palette[fg], palette[bg]) < 4.5
    )
    assert low == []


@pytest.mark.parametrize("theme", ["clair", "sombre"])
def test_texte_sur_aplat_et_dans_le_terminal(rules: list, palettes: dict, theme: str) -> None:
    palette = palettes[theme]
    texts, backgrounds, pairs = _text_usage(rules)
    checked = set(pairs) | set(INHERITED)
    terminal_texts = {t for t in texts if t.startswith("terminal-")}
    terminal_bgs = {b for b in backgrounds if b.startswith("terminal-")} | {"terminal-bg"}
    checked |= {(fg, bg) for fg in terminal_texts for bg in terminal_bgs}
    low = sorted(
        f"{fg}/{bg} {_ratio(palette[fg], palette[bg]):.2f}"
        for fg, bg in checked
        if _ratio(palette[fg], palette[bg]) < 4.5
    )
    assert low == []


def test_tout_aplat_vif_porte_sa_couleur_de_texte(rules: list) -> None:
    offenders = []
    for name, _, selector, decls in rules:
        bg = _first(decls.get("background", "") + decls.get("background-color", ""))
        if bg not in VIVID:
            continue
        fg = _first(decls.get("color", ""))
        if fg is None and selector not in DECORATIVE_FILLS:
            offenders.append(f"{name}: {selector} sur {bg} sans couleur de texte")
        elif fg is not None and not fg.startswith("on-"):
            offenders.append(f"{name}: {selector} {fg} sur {bg}")
    assert offenders == []


# Marques non textuelles (anneau de focus, sélection, désignation, verdict) : 3:1 sur le fond.
MARK_PROPS = ("outline", "outline-color", "box-shadow", "border", "border-color", "border-bottom")


@pytest.mark.parametrize("theme", ["clair", "sombre"])
def test_anneaux_et_marques_a_3_pour_1(rules: list, palettes: dict, theme: str) -> None:
    palette = palettes[theme]
    _, backgrounds, _ = _text_usage(rules)
    soft = {b for b in backgrounds if b not in VIVID and not b.startswith("terminal-")}
    low = set()
    for name, _, selector, decls in rules:
        terminal = name == "terminal.css" or "terminal" in selector or "on-ink" in selector
        for prop in ("outline", "outline-color", "box-shadow"):
            mark = _first(decls.get(prop, ""))
            if not mark or mark.startswith("shadow"):
                continue
            grounds = (
                {"terminal-bg", "ink-fill"}
                if terminal or mark in {"focus-on-ink", "terminal-lit-ring"}
                else soft
            )
            for bg in grounds:
                ratio = _ratio(palette[mark], palette[bg])
                if ratio < 3:
                    low.add(f"{selector} {mark}/{bg} {ratio:.2f}")
    assert sorted(low) == []


def test_anneau_de_focus_partout() -> None:
    shell = (CSS / "shell.css").read_text(encoding="utf-8")
    assert re.search(r"(?m)^:focus-visible \{[^}]*outline: var\(--focus-ring-width\) solid", shell)
    assert ".terminal :focus-visible" in shell  # anneau blanc sur le fond sombre du terminal
    for path in sorted(CSS.glob("*.css")):
        for _, selector, decls in _rules(path):
            if re.match(r"(none|0)\b", decls.get("outline", "x")):
                # Un contour retiré est remplacé dans la même règle (anneau intérieur, bordure).
                assert "box-shadow" in decls or "border" in decls, f"{path.name}: {selector}"


ANIMATED = ["remote.css: .pending-dot", "shell.css: .btn, .site-nav a, .menu-trigger"]


# --- mouvement réduit -------------------------------------------------------------------------


def test_toute_animation_est_coupee_par_le_mouvement_reduit() -> None:
    shell = (CSS / "shell.css").read_text(encoding="utf-8")
    media = shell[shell.index("@media (prefers-reduced-motion: reduce)") :].split("}\n}")[0]
    assert "animation: none !important" in media and "transition: none !important" in media
    manual = shell[shell.index(':root[data-motion="reduced"] *') :].split("}")[0]
    assert "animation: none !important" in manual and "transition: none !important" in manual
    animated = [
        f"{p.name}: {s}"
        for p in SHEETS
        for _, s, d in _rules(p)
        if ("animation" in d or "transition" in d)
        and "none" not in d.get("animation", "") + d.get("transition", "")
    ]
    # Les règles globales ci-dessus couvrent tout sélecteur ; la liste reste courte et connue.
    assert animated == ANIMATED


# --- réflexion à 400 % : 320 px CSS ----------------------------------------------------------

COLUMN_PX = 296  # 320 px moins les marges de `main` à 640 px (12 px de chaque côté)
NARROW = re.compile(r"@media \(max-width: (\d+)px\)")
# Boîtes qui défilent d'elles-mêmes (UX A-16 : graphe, diff, terminal, code) : largeur libre.
SCROLL_BOXES = {
    ".code-main": "vue Code : 40 caractères au moins, défile dans son volet",
}


def _px(value: str, tokens: dict[str, str]) -> float:
    """Plus grande longueur fixe de `value`, en px (0 si bornée par la fenêtre ou relative)."""
    if re.search(r"\b(min|clamp)\(|%|vw|max-content|auto", value):
        return 0.0

    def resolve(match: re.Match[str]) -> str:
        return tokens.get(match.group(1), match.group(2) or "0")

    for _ in range(3):
        value = re.sub(r"var\(--([a-z0-9-]+)(?:,\s*([^)]+))?\)", resolve, value)
    sizes = [float(n) for n in re.findall(r"(\d+(?:\.\d+)?)px", value)]
    sizes += [float(n) * 9.6 for n in re.findall(r"(\d+(?:\.\d+)?)ch", value)]
    sizes += [float(n) * 16 for n in re.findall(r"(\d+(?:\.\d+)?)r?em", value)]
    return max(sizes, default=0.0)


def _tokens() -> dict[str, str]:
    root = (CSS / "tokens.css").read_text(encoding="utf-8").split("}")[0]
    return dict(re.findall(r"--([a-z0-9-]+):\s*([^;]+);", root))


def test_rien_ne_depasse_une_colonne_de_320_px(rules: list) -> None:
    tokens = _tokens()
    narrow = {
        (s, prop)
        for _, media, s, d in rules
        if (m := NARROW.search(media)) and int(m.group(1)) >= 320
        for prop in d
    }
    too_wide = []
    for name, media, selector, decls in rules:
        if NARROW.search(media):
            continue
        for prop in ("width", "min-width", "flex-basis", "flex", "grid-template-columns"):
            if prop not in decls or _px(decls[prop], tokens) <= COLUMN_PX:
                continue
            if (selector, prop) in narrow or selector in SCROLL_BOXES:
                continue
            too_wide.append(f"{name}: {selector} {prop}: {decls[prop]}")
    assert too_wide == []


# `nowrap` et `pre` : étiquettes courtes ou boîtes qui défilent ; le reste se replie.
NO_WRAP = {
    ".visually-hidden": "texte masqué visuellement",
    ".graph-node": "ligne du graphe (boîte qui défile)",
    ".commit-list td": "liste des commits (boîte qui défile)",
    ".code-file-name": "nom de fichier, coupé par une ellipse",
    ".editor-area": "éditeur de code (boîte qui défile)",
    ".editor-no": "numéro de ligne",
    ".diff-file-header, .diff-line": "diff (boîte qui défile)",
    ".pipeline-line": "fichier du pipeline (boîte qui défile)",
    ".terminal-prompt": "invite du terminal, courte",
    ".state": "état court du diagnostic : Prêt, Absent…",
    ".verdict-mark": "marque courte : ✓ Attendu",
}


def test_nowrap_seulement_sur_des_etiquettes_courtes(rules: list) -> None:
    found = {
        selector for _, _, selector, decls in rules if decls.get("white-space") in {"nowrap", "pre"}
    }
    assert found == set(NO_WRAP)


def test_repli_a_640_px_une_colonne() -> None:
    workspace = (CSS / "workspace.css").read_text(encoding="utf-8")
    block = workspace[workspace.index("@media (max-width: 640px)") :]
    assert "grid-template-columns: minmax(0, 1fr);" in block.split("}\n}")[0]
    shell = (CSS / "shell.css").read_text(encoding="utf-8")
    assert "@media (max-width: 640px)" in shell


# --- cibles de 24 px au moins (2.5.8) ---------------------------------------------------------

# Boutons en ligne dans une phrase ou un bloc de texte (exception « en ligne » de 2.5.8).
INLINE_TARGETS = {
    "glossary-term": "terme souligné dans une explication",
    "terminal-link": "SHA cliquable dans la sortie du terminal",
    "correction-see": "lien « Voir » dans la phrase de correction",
    "explain-link": "lien dans le texte d'une explication",
}
# Boutons qui prennent toute la hauteur de leur bandeau (`min-height: 100%`).
FILLS_PARENT = {"chain-station-open": "hauteur du bandeau de la chaîne (44 px)"}


def _button_classes() -> set[str]:
    classes: set[str] = set()
    for path in JS.glob("*.js"):
        for found in re.findall(r'el\("button", "([^"]*)"', path.read_text(encoding="utf-8")):
            classes.add(found.split()[0])
    return classes


def test_chaque_bouton_a_une_cible_de_24_px(rules: list) -> None:
    sized_by = re.compile(
        r"var\(--hit-target-(?:min|dense)\)|var\(--[a-z-]*height\)|\b(2[4-9]|[3-9]\d)px"
    )
    missing = []
    for cls in sorted(_button_classes()):
        if cls in INLINE_TARGETS or cls in FILLS_PARENT:
            continue
        pattern = re.compile(r"\." + re.escape(cls) + r"(?![\w-])")
        heights = [
            d.get("min-height", "") + d.get("height", "")
            for _, _, s, d in rules
            if pattern.search(s)
        ]
        if not any(sized_by.search(h) for h in heights):
            missing.append(cls)
    assert missing == []
