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
    return _parse(path.read_text(encoding="utf-8"))


def _parse(text: str) -> list[tuple[str, str, dict[str, str]]]:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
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


def _same_selector_twice(text: str) -> list[str]:
    """Sélecteurs complets définis deux fois dans le même contexte `@media` d'une feuille.

    Deux définitions d'un même sélecteur se cachent l'une l'autre : la seconde écrase la première
    propriété par propriété, et l'intention d'une story se perd (cas de `.sha-preview`, 12.3).
    Limite connue : un sélecteur groupé (`.a, .b`) suivi de `.b` seul n'est pas relevé (motif
    courant et légitime de surcharge) ; le cas `.sha-preview` de 12.3 était de cette forme et
    reste à la charge de la relecture.
    """
    seen: set[tuple[str, str]] = set()
    twice = []
    for media, selector, _ in _parse(text):
        if (media, selector) in seen:
            twice.append(f"{media} {selector}".strip())
        seen.add((media, selector))
    return twice


@pytest.mark.parametrize("path", SHEETS, ids=lambda p: p.name)
def test_une_seule_definition_par_selecteur(path: Path) -> None:
    assert _same_selector_twice(path.read_text(encoding="utf-8")) == []


def test_le_controle_des_doublons_releve_un_selecteur_redefini() -> None:
    text = """
.a, .b { margin: 0; }
.b { padding: 0; }
.c { margin: 0; }
.c { padding: 0; }
@media (max-width: 640px) { .c { margin: 1px; } }
"""
    assert _same_selector_twice(text) == [".c"]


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


COLOR_PROPS = re.compile(r"^(color|background(-color)?|border.*|outline.*|box-shadow|fill|stroke)$")
# Ce que les contrôles de contraste ne savent pas lire : refusé plutôt qu'ignoré en silence.
UNREADABLE = re.compile(
    r"#[0-9a-fA-F]{3,8}\b|\b(rgba?|hsla?|hwb|lab|lch|oklab|oklch|color-mix|light-dark)\("
    r"|var\(--color-[a-z0-9-]+\s*,|var\(--(?!color-|shadow|stroke|focus-ring|space-|radius)"
    r"|\b(white|black|red|green|blue|gray|grey|yellow|orange|purple|silver)\b",
    re.I,
)


def _unreadable_colors(rules: list) -> list[str]:
    return sorted(
        f"{name}: {selector} {prop}: {value}"
        for name, _, selector, decls in rules
        for prop, value in decls.items()
        if COLOR_PROPS.match(prop) and UNREADABLE.search(value)
    )


def test_toute_couleur_passe_par_un_jeton(rules: list) -> None:
    """Une couleur en dur, un repli ou une fonction de couleur échapperait aux contrastes."""
    assert _unreadable_colors(rules) == []


def test_une_couleur_illisible_est_refusee() -> None:
    probes = [
        ("x.css", "", ".a", {"color": "#fff"}),
        ("x.css", "", ".b", {"background": "var(--color-surface, #000)"}),
        ("x.css", "", ".c", {"border": "1px solid rgb(0 0 0)"}),
        ("x.css", "", ".d", {"outline": "2px solid white"}),
        ("x.css", "", ".e", {"color": "var(--brand-ink)"}),
        ("x.css", "", ".ok", {"color": "var(--color-ink)", "border": "var(--stroke-min) solid"}),
    ]
    assert [line.split(":")[1].split()[0] for line in _unreadable_colors(probes)] == [
        ".a",
        ".b",
        ".c",
        ".d",
        ".e",
    ]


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


BORDER_PROPS = tuple(p for p in MARK_PROPS if p.startswith("border")) + (
    "border-top",
    "border-left",
    "border-right",
    "border-left-color",
    "border-inline",
)
# Filets de séparation : décor, jamais seul porteur d'un sens (1.4.11 ne les vise pas).
DECORATIVE_BORDER_TOKENS = {"line"}
# Fond des volets et des cartes : là où sont posés les champs et boutons bordés sans fond propre.
PAGE_GROUNDS = {"surface", "surface-raised"}
TERMINAL_GROUNDS = {"terminal-bg", "ink-fill"}


def _low_marks(rules: list, palette: dict[str, str]) -> list[str]:
    """Marques non textuelles sous 3:1 sur leur fond.

    Une bordure délimite l'élément sur ce qui l'entoure : elle se mesure sur le fond des volets
    (ou du terminal), pas sur l'aplat qu'elle entoure.
    """
    _, backgrounds, _ = _text_usage(rules)
    soft = {b for b in backgrounds if b not in VIVID and not b.startswith("terminal-")}
    low = set()
    for name, _, selector, decls in rules:
        terminal = name == "terminal.css" or "terminal" in selector or "on-ink" in selector
        own = _first(decls.get("background", "") + decls.get("background-color", ""))
        for prop in ("outline", "outline-color", "box-shadow", *BORDER_PROPS):
            mark = _first(decls.get(prop, ""))
            if not mark or mark.startswith("shadow"):
                continue
            border = prop.startswith("border")
            if border and mark in DECORATIVE_BORDER_TOKENS:
                continue
            if border and mark == own:
                continue  # bordure fondue dans l'aplat : c'est l'aplat qui marque, pas elle
            if terminal or mark in {"focus-on-ink", "terminal-lit-ring"}:
                grounds = TERMINAL_GROUNDS
            else:
                grounds = PAGE_GROUNDS if border else soft
            for bg in grounds:
                ratio = _ratio(palette[mark], palette[bg])
                if ratio < 3:
                    low.add(f"{selector} {prop} {mark}/{bg} {ratio:.2f}")
    return sorted(low)


@pytest.mark.parametrize("theme", ["clair", "sombre"])
def test_anneaux_et_marques_a_3_pour_1(rules: list, palettes: dict, theme: str) -> None:
    assert _low_marks(rules, palettes[theme]) == []


def test_une_marque_en_bordure_sous_3_pour_1_est_relevee(palettes: dict) -> None:
    probes = [
        ("x.css", "", ".probe", {"border": "1px solid var(--color-danger-soft)"}),
        ("x.css", "", ".probe-2", {"border-left-color": "var(--color-terminal-accent)"}),
        (
            "x.css",
            "",
            ".probe-3",
            {"border": "1px solid var(--color-line)", "background": "var(--color-surface)"},
        ),
        ("x.css", "", ".probe-4", {"outline": "2px solid var(--color-line)"}),
        (
            "x.css",
            "",
            ".probe-5",
            {"border": "2px solid var(--color-button)", "background": "var(--color-button)"},
        ),
        ("x.css", "", ".probe-6", {"border": "1px solid var(--color-line-strong)"}),
    ]
    low = _low_marks(probes, palettes["clair"])
    assert {line.split()[0] for line in low} == {".probe", ".probe-2", ".probe-4"}


def test_bordure_warning_ancien_jeton_relevee_nouveau_jeton_accepte(palettes: dict) -> None:
    rule = {"border": "1px solid var(--color-warning)"}
    probes = [("x.css", "", ".probe", rule)]
    old = {**palettes["clair"], "warning": "#E8892A"}
    assert {line.split()[0] for line in _low_marks(probes, old)} == {".probe"}
    assert palettes["clair"]["warning"] == "#B45F06"
    assert _low_marks(probes, palettes["clair"]) == []
    assert _ratio("#B45F06", palettes["clair"]["surface-raised"]) >= 3
    assert _ratio("#B45F06", palettes["clair"]["warning-soft"]) >= 3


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
VIEWPORT_PX = 320
# Boîtes qui défilent d'elles-mêmes (UX A-16 : graphe, diff, terminal, code) : largeur libre.
SCROLL_BOXES = {
    ".code-main": "vue Code : 40 caractères au moins, défile dans son volet",
}
WIDTH_PROPS = ("width", "min-width", "flex-basis", "flex", "grid-template-columns")


def _split(value: str, sep: str) -> list[str]:
    """Découpe `value` sur `sep` (espace ou virgule) hors des parenthèses."""
    parts, depth, buf = [], 0, ""
    for ch in value:
        depth += (ch == "(") - (ch == ")")
        if depth == 0 and (ch.isspace() if sep == " " else ch == sep):
            parts.append(buf)
            buf = ""
        else:
            buf += ch
    parts.append(buf)
    return [p.strip() for p in parts if p.strip()]


def _floor_px(value: str) -> float:
    """Largeur minimale imposée par une valeur, en px ; 0 si elle suit la place disponible."""
    value = value.strip()
    call = re.fullmatch(r"([a-z-]+)\((.*)\)", value, flags=re.S)
    if call:
        fn, args = call.group(1), _split(call.group(2), ",")
        if fn == "min":
            return min(_floor_px(a) for a in args)
        if fn == "max":
            return max(_floor_px(a) for a in args)
        if fn in {"clamp", "minmax"}:
            return _floor_px(args[0])  # plancher
        if fn == "repeat":
            count = int(args[0]) if args[0].isdigit() else 1  # auto-fill : une piste au moins
            return count * sum(_floor_px(t) for t in _split(args[1], " "))
        if fn == "calc":
            inner = call.group(2)
            if re.search(r"%|vw|vi\b|fr\b", inner):
                return 0.0
            return max((_floor_px(t) for t in re.findall(r"[\d.]+[a-z]+", inner)), default=0.0)
        return 0.0  # fit-content(), etc. : suit le contenu, borné par le conteneur
    unit = re.fullmatch(r"(\d+(?:\.\d+)?)(px|ch|r?em)", value)
    if unit:
        return float(unit.group(1)) * {"px": 1, "ch": 9.6, "em": 16, "rem": 16}[unit.group(2)]
    return 0.0  # %, vw, fr, auto, nombres sans unité (flex-grow), mots-clés


def _px(value: str, tokens: dict[str, str], prop: str = "width") -> float:
    """Largeur minimale imposée par `prop: value` (pistes d'une grille additionnées)."""

    def resolve(match: re.Match[str]) -> str:
        return tokens.get(match.group(1), match.group(2) or "0")

    for _ in range(3):
        value = re.sub(r"var\(--([a-z0-9-]+)(?:,\s*([^)]+))?\)", resolve, value)
    value = re.sub(r"\[[^\]]*\]", " ", value)  # noms de lignes d'une grille
    parts = _split(value, " ")
    if prop == "grid-template-columns":
        return sum(_floor_px(p) for p in parts)
    return max((_floor_px(p) for p in parts), default=0.0)


def _applies_at(media: str, width: int) -> bool:
    """Le contexte `@media` s'applique-t-il à une fenêtre de `width` px ?"""
    if re.search(r"\bprint\b", media):
        return False
    for bound, n in re.findall(r"\((max|min)-width:\s*(\d+)px\)", media):
        if (bound == "max" and width > int(n)) or (bound == "min" and width < int(n)):
            return False
    return True


def _tokens() -> dict[str, str]:
    root = (CSS / "tokens.css").read_text(encoding="utf-8").split("}")[0]
    return dict(re.findall(r"--([a-z0-9-]+):\s*([^;]+);", root))


def _too_wide(rules: list, tokens: dict[str, str]) -> list[str]:
    """Largeurs imposées au-delà de la colonne à 320 px, après les remplacements applicables."""
    live = [(i, r) for i, r in enumerate(rules) if _applies_at(r[1], VIEWPORT_PX)]
    too_wide = []
    for i, (name, _, selector, decls) in live:
        if selector in SCROLL_BOXES:
            continue
        for prop in WIDTH_PROPS:
            if prop not in decls or _px(decls[prop], tokens, prop) <= COLUMN_PX:
                continue
            # Le dernier mot revient à une règle plus loin de la même feuille, même sélecteur.
            later = [
                d[prop]
                for j, (n, _, s, d) in live
                if j > i and n == name and s == selector and prop in d
            ]
            if later and _px(later[-1], tokens, prop) <= COLUMN_PX:
                continue
            too_wide.append(f"{name}: {selector} {prop}: {decls[prop]}")
    return too_wide


def test_rien_ne_depasse_une_colonne_de_320_px(rules: list) -> None:
    assert _too_wide(rules, _tokens()) == []


def test_le_controle_de_largeur_releve_chaque_ecart() -> None:
    tokens = {"wide": "400px"}
    narrow = "@media (max-width: 640px)"
    probes = [
        ("x.css", "", ".grid-auto", {"grid-template-columns": "360px auto"}),
        ("x.css", "", ".grid-repeat", {"grid-template-columns": "repeat(2, minmax(160px, 1fr))"}),
        (
            "x.css",
            "",
            ".grid-ok",
            {"grid-template-columns": "repeat(auto-fill, minmax(200px, 1fr))"},
        ),
        ("x.css", "", ".min-ok", {"width": "min(360px, 100%)"}),
        ("x.css", "", ".max", {"width": "max(360px, 50%)"}),
        ("x.css", "", ".clamp", {"width": "clamp(320px, 50vw, 600px)"}),
        ("x.css", "", ".token", {"min-width": "var(--wide)"}),
        ("x.css", "", ".flex", {"flex": "0 0 300px"}),
        ("x.css", "@media (max-width: 1279px)", ".wide-media", {"width": "400px"}),
        ("x.css", "@media (min-width: 1280px)", ".desktop", {"width": "900px"}),
        ("x.css", "", ".fixed", {"width": "400px"}),
        ("x.css", narrow, ".fixed", {"width": "auto"}),
        ("x.css", "", ".still", {"width": "400px"}),
        ("x.css", narrow, ".still", {"width": "380px"}),
    ]
    found = [line.split()[1] for line in _too_wide(probes, tokens)]
    assert found == [
        ".grid-auto",
        ".grid-repeat",
        ".max",
        ".clamp",
        ".token",
        ".flex",
        ".wide-media",
        ".still",
        ".still",
    ]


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


TARGET_PX = 24
# Où le front nomme les classes d'un bouton : `el("button", <expression>, …)`, l'option
# `className: "…"` d'une fabrique (catalogue) et `button(libellé, "classe", …)` (vue Code).
BUTTON_CALL = re.compile(r'el\("button",\s*')
CLASS_OPTION = re.compile(r'className:\s*"([^"]+)"')
CODE_BUTTON = re.compile(r'\bbutton\([^,()]+,\s*"([^"]+)"')


def _class_argument(source: str, start: int) -> str:
    """Expression du deuxième argument de `el("button", …)`, jusqu'à la virgule ou `)` finale."""
    depth, quote, out = 0, "", ""
    for ch in source[start:]:
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'`":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                break
            depth -= 1
        elif ch == "," and depth == 0:
            break
        out += ch
    return out


def _button_class_sets(source: str) -> set[frozenset[str]]:
    """Chaque jeu de classes qu'un bouton peut porter (une branche de l'expression chacun)."""
    literals = [
        re.sub(r"\$\{[^}]*\}", " ", lit)
        for m in BUTTON_CALL.finditer(source)
        for groups in re.findall(
            r'"([^"]*)"|\'([^\']*)\'|`([^`]*)`', _class_argument(source, m.end())
        )
        for lit in groups
        if lit
    ]
    literals += CLASS_OPTION.findall(source) + CODE_BUTTON.findall(source)
    # `is-${kind}` : fragment de classe incomplet, écarté ; la classe de base reste.
    sets = (frozenset(c for c in lit.split() if not c.endswith("-")) for lit in literals)
    return {s for s in sets if s}


def _height_px(value: str, tokens: dict[str, str]) -> float:
    for _ in range(3):
        value = re.sub(r"var\(--([a-z0-9-]+)\)", lambda m: tokens.get(m.group(1), "0"), value)
    return max((float(n) for n in re.findall(r"(?<![\w.-])(\d+(?:\.\d+)?)px", value)), default=0.0)


def _small_targets(class_sets: set[frozenset[str]], rules: list, tokens: dict) -> list[str]:
    def sized(cls: str) -> bool:
        if cls in INLINE_TARGETS or cls in FILLS_PARENT:
            return True
        pattern = re.compile(r"\." + re.escape(cls) + r"(?![\w-])")
        return any(
            _height_px(d.get(prop, ""), tokens) >= TARGET_PX
            for _, _, s, d in rules
            if pattern.search(s)
            for prop in ("min-height", "height")
        )

    return sorted(" ".join(sorted(s)) for s in class_sets if not any(sized(c) for c in s))


def test_chaque_bouton_a_une_cible_de_24_px(rules: list) -> None:
    sets = set().union(
        *(_button_class_sets(p.read_text(encoding="utf-8")) for p in JS.glob("*.js"))
    )
    assert frozenset({"btn", "btn-secondary"}) in sets  # repli de `catalogue.js` lu aussi
    assert _small_targets(sets, rules, _tokens()) == []


def test_le_controle_des_cibles_releve_un_bouton_trop_petit() -> None:
    js = """
el("button", flag ? "probe-a" : `probe-b${x ? " is-on" : ""}`, { type: "button" });
el("button", extra.className || "probe-c", {});
make({ className: "probe-d" });
button("Libellé", "probe-e", () => go());
"""
    sets = _button_class_sets(js)
    # État ajouté dans un gabarit (`${x ? " is-on" : ""}`) : la classe de base suffit.
    assert sets == {frozenset({c}) for c in ("probe-a", "probe-b", "probe-c", "probe-d", "probe-e")}
    tokens = {"badge-height": "22px", "hit-target-dense": "24px"}
    rules = [
        ("x.css", "", ".probe-a", {"min-height": "var(--hit-target-dense)"}),
        ("x.css", "", ".probe-b", {"min-height": "var(--badge-height)"}),
        ("x.css", "", ".probe-c", {"height": "20px"}),
        ("x.css", "", ".probe-d", {"min-height": "28px"}),
    ]
    assert _small_targets(sets, rules, tokens) == ["probe-b", "probe-c", "probe-e"]
