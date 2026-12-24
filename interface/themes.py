"""Thèmes de l'application — Design inspiré du projet M.M (rdpy).

Police : Times New Roman (identique au projet M.M)
Couleurs : palette vert foncé / orange / bleu / violet / multicolore

API publique :
    THEME_ORDER, THEME_LABELS, THEME_DESCRIPTIONS, THEME_ICONS
    PALETTES, normalize_theme, theme_font, build_palette, build_stylesheet
"""
from __future__ import annotations

THEME_ORDER = ["classique", "moderne", "festif"]

THEME_LABELS = {
    "classique": "Classique",
    "moderne":   "Moderne",
    "festif":    "Festif",
}

THEME_DESCRIPTIONS = {
    "classique": "Vert profond et blanc — style sobre et institutionnel.",
    "moderne":   "Fond clair, liserés colorés — style épuré.",
    "festif":    "Multicolore vif — style énergique.",
}

THEME_ICONS = {
    "classique": "🌿",
    "moderne":   "☀️",
    "festif":    "🎨",
}

# Police unique : Times New Roman (projet M.M)
THEME_FONTS = {
    "classique": "Times New Roman",
    "moderne":   "Times New Roman",
    "festif":    "Times New Roman",
}

# ── Palette des couleurs M.M ──────────────────────────────────────────────────
# Reprise exacte de interface/widgets.py du projet rdpy
PALETTES: dict[str, dict[str, str]] = {
    "classique": {
        # Fond général : vert très clair (C['BG'] = #eef2ee)
        "bg":           "#eef2ee",
        "surface":      "#ffffff",
        "surface_alt":  "#f0f9f4",   # ROW1
        "border":       "#d5e0d7",   # BD
        "text":         "#1d2b22",   # TXT
        "muted":        "#7f8c8d",   # GR
        "accent":       "#0f4d2e",   # G (vert foncé principal)
        "accent_hover": "#145a32",   # HDR
        "accent_text":  "#ffffff",
        "header":       "#0f4d2e",   # G
        "header_text":  "#ffffff",
        "sidebar":      "#0f4d2e",
        "selection":    "#e7f3ea",   # CL
        "selection_text":"#1d2b22",
        "danger":       "#c0392b",   # RD
        "success":      "#1b6b3f",   # G2
        "warning":      "#e67e22",   # OR
        "scroll":       "#d5e0d7",
        "scroll_handle":"#1b6b3f",
        # Couleurs multicolores pour les cartes (arc-en-ciel M.M)
        "c_red":    "#c0392b",
        "c_orange": "#e67e22",
        "c_yellow": "#f39c12",
        "c_green":  "#1b6b3f",
        "c_teal":   "#0e7490",
        "c_blue":   "#2980b9",
        "c_violet": "#8e44ad",
        "c_pink":   "#c2185b",
    },
    "moderne": {
        "bg":           "#f3f6fb",
        "surface":      "#ffffff",
        "surface_alt":  "#f8fafc",
        "border":       "#dbe3ef",
        "text":         "#16233a",
        "muted":        "#5f6f86",
        "accent":       "#1d4ed8",   # bleu M.M (sélection Treeview)
        "accent_hover": "#1e3a8a",
        "accent_text":  "#ffffff",
        "header":       "#1d4ed8",
        "header_text":  "#ffffff",
        "sidebar":      "#1d4ed8",
        "selection":    "#dbeafe",
        "selection_text":"#16233a",
        "danger":       "#c0392b",
        "success":      "#0f6e4f",
        "warning":      "#b45309",
        "scroll":       "#dbe3ef",
        "scroll_handle":"#1d4ed8",
        "c_red":    "#dc2626",
        "c_orange": "#ea580c",
        "c_yellow": "#ca8a04",
        "c_green":  "#0f6e4f",
        "c_teal":   "#0e7490",
        "c_blue":   "#1d4ed8",
        "c_violet": "#7c3aed",
        "c_pink":   "#db2777",
    },
    "festif": {
        "bg":           "#fdf6ea",
        "surface":      "#ffffff",
        "surface_alt":  "#fef9f0",
        "border":       "#e8d5b0",
        "text":         "#2f2a20",
        "muted":        "#7a6a4f",
        "accent":       "#1f3d2b",
        "accent_hover": "#162c1f",
        "accent_text":  "#f7f1e3",
        "header":       "#1f3d2b",
        "header_text":  "#f7f1e3",
        "sidebar":      "#1f3d2b",
        "selection":    "#efe1c4",
        "selection_text":"#2f2a20",
        "danger":       "#9b2c2c",
        "success":      "#276749",
        "warning":      "#975a16",
        "scroll":       "#ece0c8",
        "scroll_handle":"#b49a64",
        "c_red":    "#e53e3e",
        "c_orange": "#dd6b20",
        "c_yellow": "#d69e2e",
        "c_green":  "#276749",
        "c_teal":   "#2c7a7b",
        "c_blue":   "#2b6cb0",
        "c_violet": "#6b46c1",
        "c_pink":   "#b83280",
    },
}

# Anciens noms → nouvelles clés
_ALIASES = {
    "":          "classique",
    "bleu":      "classique",
    "clair":     "moderne",
    "light":     "moderne",
    "sombre":    "classique",
    "dark":      "classique",
    "signature": "classique",
    "classique": "classique",
    "moderne":   "moderne",
    "festif":    "festif",
}


def normalize_theme(name: str | None) -> str:
    key = (name or "").strip().lower()
    key = _ALIASES.get(key, key)
    return key if key in PALETTES else "classique"


def theme_font(name: str | None = None) -> str:
    return THEME_FONTS.get(normalize_theme(name), "Times New Roman")


def build_palette(name: str | None = None):
    from PySide6.QtGui import QColor, QPalette
    p = PALETTES[normalize_theme(name)]
    pal = QPalette()
    roles = {
        QPalette.Window:          p["bg"],
        QPalette.WindowText:      p["text"],
        QPalette.Base:            p["surface"],
        QPalette.AlternateBase:   p["surface_alt"],
        QPalette.Text:            p["text"],
        QPalette.Button:          p["surface_alt"],
        QPalette.ButtonText:      p["text"],
        QPalette.BrightText:      "#ffffff",
        QPalette.Highlight:       p["accent"],
        QPalette.HighlightedText: p["accent_text"],
        QPalette.ToolTipBase:     p["surface"],
        QPalette.ToolTipText:     p["text"],
        QPalette.PlaceholderText: p["muted"],
        QPalette.Mid:             p["border"],
        QPalette.Dark:            p["border"],
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    pal.setColor(QPalette.Disabled, QPalette.Text,       QColor(p["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor(p["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(p["muted"]))
    return pal


# ── Cache QSS pour éviter de reconstruire la chaîne à chaque changement ──────
_qss_cache: dict[str, str] = {}


def invalidate_stylesheet_cache() -> None:
    """Vide le cache QSS (utile si les palettes sont modifiées à chaud)."""
    _qss_cache.clear()


def build_stylesheet(name: str | None = None) -> str:
    """Feuille de style complète — Design M.M, Times New Roman.

    La QSS est mise en cache par thème : elle n'est reconstruite que lors
    du premier appel (ou après invalidation). Gain de ~15 ms à chaque
    changement de thème et au démarrage.
    """
    key = normalize_theme(name)
    if key in _qss_cache:
        return _qss_cache[key]
    p   = PALETTES[key]
    fn  = THEME_FONTS[key]   # "Times New Roman"

    qss = f"""
/* ═══════════════ BASE ═══════════════ */
* {{
    font-family: "{fn}";
    font-size: 11pt;
}}
QMainWindow, QDialog {{
    background: {p['bg']};
    color: {p['text']};
}}
QWidget {{
    font-family: "{fn}";
    font-size: 11pt;
    color: {p['text']};
}}
QToolTip {{
    background: {p['surface']};
    color: {p['text']};
    border: 1px solid {p['accent']};
    padding: 5px 7px;
    border-radius: 5px;
    font-family: "{fn}";
    font-size: 10pt;
}}

/* ═══════════════ BARRE DE MENUS ═══════════════ */
QMenuBar {{
    background: {p['header']};
    color: {p['header_text']};
    border-bottom: 2px solid {p['accent_hover']};
    padding: 4px 8px;
    font-family: "{fn}";
    font-size: 11pt;
    font-weight: bold;
}}
QMenuBar::item {{
    background: transparent;
    padding: 5px 12px;
    border-radius: 4px;
}}
QMenuBar::item:selected {{
    background: {p['accent_hover']};
    color: #ffffff;
}}
QMenu {{
    background: {p['surface']};
    color: {p['text']};
    border: 1px solid {p['border']};
    padding: 4px;
    font-family: "{fn}";
    font-size: 11pt;
}}
QMenu::item {{ padding: 7px 24px; border-radius: 4px; }}
QMenu::item:selected {{
    background: {p['selection']};
    color: {p['selection_text']};
}}
QMenu::separator {{
    height: 1px;
    background: {p['border']};
    margin: 4px 8px;
}}

/* ═══════════════ BARRE D'OUTILS ═══════════════ */
QToolBar {{
    background: {p['surface']};
    border-bottom: 1px solid {p['border']};
    spacing: 4px;
    padding: 5px 8px;
}}
QToolBar::separator {{ width: 1px; background: {p['border']}; margin: 4px; }}
QToolBar QPushButton {{
    background: transparent;
    color: {p['text']};
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 6px 10px;
    font-family: "{fn}";
    font-size: 11pt;
    font-weight: bold;
}}
QToolBar QPushButton:hover {{
    background: {p['selection']};
    border-color: {p['accent']};
}}

/* ═══════════════ BARRE D'ÉTAT ═══════════════ */
QStatusBar {{
    background: {p['header']};
    color: {p['header_text']};
    border-top: 1px solid {p['border']};
    font-family: "{fn}";
    font-size: 10pt;
}}

/* ═══════════════ BOUTONS ═══════════════ */
QPushButton {{
    background: {p['surface_alt']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 6px;
    padding: 7px 14px;
    font-family: "{fn}";
    font-size: 11pt;
    font-weight: bold;
}}
QPushButton:hover {{
    background: {p['selection']};
    border-color: {p['accent']};
    color: {p['accent']};
}}
QPushButton:pressed {{ background: {p['selection']}; }}
QPushButton:disabled {{
    color: {p['muted']};
    background: {p['surface_alt']};
    border-color: {p['border']};
}}
QPushButton:checked {{
    background: {p['selection']};
    border-color: {p['accent']};
    color: {p['accent']};
    font-weight: bold;
}}

/* Bouton principal (action primaire) */
QPushButton#primaryButton {{
    background: {p['accent']};
    color: {p['accent_text']};
    border: none;
    border-radius: 6px;
    padding: 9px 18px;
    font-family: "{fn}";
    font-size: 12pt;
    font-weight: bold;
}}
QPushButton#primaryButton:hover {{
    background: {p['accent_hover']};
}}

/* Bouton danger */
QPushButton#dangerButton {{
    background: {p['danger']};
    color: #ffffff;
    border: none;
    font-weight: bold;
}}

/* Bouton annuler */
QPushButton#cancelButton {{
    background: {p['surface_alt']};
    color: {p['muted']};
    border: 1px solid {p['border']};
}}

/* Bouton retour accueil (bandeau opération) */
QPushButton#opBackBtn {{
    background: rgba(255,255,255,0.18);
    color: #ffffff;
    border: 1px solid rgba(255,255,255,0.40);
    border-radius: 6px;
    padding: 6px 16px;
    font-family: "{fn}";
    font-size: 11pt;
    font-weight: bold;
}}
QPushButton#opBackBtn:hover {{
    background: rgba(255,255,255,0.32);
}}

/* Chips de thème */
QPushButton#themeChip {{
    background: rgba(255,255,255,0.14);
    color: #ffffff;
    border: 1px solid rgba(255,255,255,0.35);
    border-radius: 12px;
    padding: 5px 14px;
    font-family: "{fn}";
    font-size: 10pt;
    font-weight: bold;
}}
QPushButton#themeChip:hover {{ background: rgba(255,255,255,0.26); }}
QPushButton#themeChip:checked {{
    background: #ffffff;
    color: {p['accent']};
    border-color: #ffffff;
}}

/* ═══════════════ LIBELLÉS ═══════════════ */
QLabel {{
    background: transparent;
    font-family: "{fn}";
}}
QLabel#appTitle {{
    color: {p['header_text']};
    font-size: 24pt;
    font-weight: bold;
    font-family: "{fn}";
}}
QLabel#panelTitle {{
    color: {p['accent']};
    font-size: 15pt;
    font-weight: bold;
    font-family: "{fn}";
}}
QLabel#sectionTitle {{
    color: {p['text']};
    font-size: 14pt;
    font-weight: bold;
    font-family: "{fn}";
}}
QLabel#mutedTitle {{
    color: {p['muted']};
    font-size: 10pt;
    font-weight: bold;
    letter-spacing: 1px;
    font-family: "{fn}";
}}
QLabel#muted   {{ color: {p['muted']};   font-family: "{fn}"; }}
QLabel#error   {{ color: {p['danger']};  font-family: "{fn}"; }}
QLabel#success {{ color: {p['success']}; font-family: "{fn}"; }}
QLabel#warning {{ color: {p['warning']}; font-family: "{fn}"; }}
QLabel#info    {{ color: {p['c_blue']};  font-family: "{fn}"; }}

/* ═══════════════ CHAMPS DE SAISIE ═══════════════ */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {p['surface']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 6px;
    padding: 6px 9px;
    font-family: "{fn}";
    font-size: 11pt;
    selection-background-color: {p['accent']};
    selection-color: {p['accent_text']};
}}
QLineEdit:focus, QComboBox:focus,
QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 2px solid {p['accent']};
}}
QLineEdit:disabled, QComboBox:disabled {{
    color: {p['muted']};
    background: {p['surface_alt']};
}}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{
    background: {p['surface']};
    color: {p['text']};
    border: 1px solid {p['border']};
    selection-background-color: {p['selection']};
    selection-color: {p['selection_text']};
    font-family: "{fn}";
    font-size: 11pt;
}}
QPlainTextEdit, QTextEdit {{
    background: {p['surface']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 6px;
    padding: 6px;
    font-family: "{fn}";
    font-size: 11pt;
    selection-background-color: {p['accent']};
    selection-color: {p['accent_text']};
}}

/* ═══════════════ LISTES / TABLEAUX ═══════════════ */
QListWidget, QTableWidget, QTreeWidget {{
    background: {p['surface']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 6px;
    alternate-background-color: {p['surface_alt']};
    font-family: "{fn}";
    font-size: 11pt;
}}
QListWidget::item {{ padding: 6px 8px; }}
QListWidget::item:selected,
QTableWidget::item:selected {{
    background: {p['selection']};
    color: {p['selection_text']};
}}
QHeaderView::section {{
    background: {p['header']};
    color: {p['header_text']};
    border: none;
    border-right: 1px solid {p['border']};
    padding: 7px 8px;
    font-family: "{fn}";
    font-size: 11pt;
    font-weight: bold;
}}

/* ═══════════════ CONTENEURS ═══════════════ */
QFrame#sidePanel {{
    background: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 8px;
}}
QGroupBox {{
    background: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    margin-top: 14px;
    padding-top: 10px;
    font-family: "{fn}";
    font-size: 11pt;
    font-weight: bold;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 5px;
    color: {p['accent']};
    font-family: "{fn}";
    font-size: 11pt;
    font-weight: bold;
}}

/* ═══════════════ ONGLETS ═══════════════ */
QTabWidget::pane {{
    background: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 6px;
    top: -1px;
}}
QTabBar::tab {{
    background: {p['surface_alt']};
    color: {p['muted']};
    border: 1px solid {p['border']};
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 7px 16px;
    margin-right: 2px;
    font-family: "{fn}";
    font-size: 11pt;
    font-weight: bold;
}}
QTabBar::tab:selected {{
    background: {p['surface']};
    color: {p['accent']};
    border-color: {p['accent']};
}}
QTabBar::tab:hover {{
    background: {p['selection']};
    color: {p['accent']};
}}

/* ═══════════════ SPLITTER ═══════════════ */
QSplitter::handle {{ background: {p['border']}; }}
QSplitter::handle:horizontal {{ width: 2px; }}

/* ═══════════════ PROGRESSION / CASES ═══════════════ */
QProgressBar {{
    background: {p['surface_alt']};
    border: 1px solid {p['border']};
    border-radius: 6px;
    text-align: center;
    min-height: 18px;
    font-family: "{fn}";
    font-size: 10pt;
}}
QProgressBar::chunk {{
    background: {p['accent']};
    border-radius: 5px;
}}
QCheckBox, QRadioButton {{
    spacing: 7px;
    font-family: "{fn}";
    font-size: 11pt;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px; height: 16px;
    border: 2px solid {p['border']};
    border-radius: 3px;
    background: {p['surface']};
}}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background: {p['accent']};
    border-color: {p['accent']};
}}

/* ═══════════════ DÉFILEMENT ═══════════════ */
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QTabWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{
    background: {p['scroll']};
    width: 12px;
    border-radius: 6px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {p['scroll_handle']};
    border-radius: 5px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{ background: {p['accent']}; }}
QScrollBar:horizontal {{
    background: {p['scroll']};
    height: 12px;
    border-radius: 6px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {p['scroll_handle']};
    border-radius: 5px;
    min-width: 28px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ═══════════════ ACCUEIL — SECTION HEADER ═══════════════ */
QFrame#homeSectionHeader {{
    background: {p['accent_hover']};
    border: none;
    border-bottom: 1px solid rgba(255,255,255,0.12);
}}
QLabel#homeSectionSubtitle {{
    color: rgba(255,255,255,0.80);
    font-family: "{fn}";
    font-size: 11pt;
    font-style: italic;
    background: transparent;
}}

/* ═══════════════ ACCUEIL (CARTES MULTICOLORES) ═══════════════ */
QWidget#homeContent {{ background: {p['bg']}; }}
QPushButton#moduleCard {{
    padding: 0px;
    border: none;
    border-radius: 14px;
}}
QLabel#cardTitle {{
    color: #ffffff;
    font-size: 14pt;
    font-weight: bold;
    font-family: "{fn}";
    background: transparent;
}}
QLabel#cardDesc {{
    color: rgba(255,255,255,0.92);
    font-size: 10pt;
    font-family: "{fn}";
    background: transparent;
}}
QLabel#homeSearch {{ font-family: "{fn}"; font-size: 11pt; }}
QLabel#homeCount  {{
    color: {p['muted']};
    font-family: "{fn}";
    font-size: 10pt;
}}
QLineEdit#homeSearch {{
    font-family: "{fn}";
    font-size: 12pt;
    padding: 10px 14px;
    border-radius: 8px;
    border: 2px solid {p['border']};
}}
QLineEdit#homeSearch:focus {{
    border-color: {p['accent']};
}}

/* ═══════════════ BARRE TRICOLORE (style Bénin M.M) ═══════════════ */
QFrame#tricolorBar {{
    min-height: 6px;
    max-height: 6px;
    border: none;
}}

/* ═══════════════ PAGE D'OPÉRATION ═══════════════ */
QWidget#opOuterWrapper {{ background: {p['bg']}; }}
QWidget#opWrapper      {{ background: transparent; }}
QLabel#opTitle {{
    color: #ffffff;
    font-size: 15pt;
    font-weight: bold;
    font-family: "{fn}";
}}

/* ═══════════════ BARRE DE NAVIGATION GLOBALE (TopNavBar) ═══════════════ */
QWidget#topNavBar {{
    background: {p['header']};
    border: none;
}}
QFrame#topNavFrame {{
    background: {p['header']};
    border: none;
    border-bottom: 1px solid {p['accent_hover']};
}}

/* Bouton Accueil */
QPushButton#navHomeBtn {{
    background: {p['accent_hover']};
    color: {p['header_text']};
    border: 1px solid rgba(255,255,255,0.30);
    border-radius: 6px;
    padding: 5px 16px;
    font-family: "{fn}";
    font-size: 11pt;
    font-weight: bold;
    min-width: 90px;
}}
QPushButton#navHomeBtn:hover {{
    background: rgba(255,255,255,0.22);
    border-color: rgba(255,255,255,0.55);
}}
QPushButton#navHomeBtn:pressed {{
    background: rgba(255,255,255,0.35);
}}

/* Titre application dans la nav */
QLabel#navAppTitle {{
    color: {p['header_text']};
    font-family: "{fn}";
    font-size: 13pt;
    font-weight: bold;
    background: transparent;
    padding: 0 8px;
    letter-spacing: 1px;
}}

/* Boutons nouvelles fonctionnalités */
QPushButton#navFeatureBtn {{
    background: transparent;
    color: {p['header_text']};
    border: 1px solid rgba(255,255,255,0.20);
    border-radius: 5px;
    padding: 4px 12px;
    font-family: "{fn}";
    font-size: 10pt;
    font-weight: bold;
}}
QPushButton#navFeatureBtn:hover {{
    background: rgba(255,255,255,0.18);
    border-color: rgba(255,255,255,0.50);
    color: #ffffff;
}}
QPushButton#navFeatureBtn:pressed {{
    background: rgba(255,255,255,0.28);
}}

/* Libellé "Thème :" */
QLabel#navThemeLbl {{
    color: rgba(255,255,255,0.65);
    font-family: "{fn}";
    font-size: 10pt;
    background: transparent;
    padding-right: 4px;
}}

/* Chips de thème dans la nav */
QPushButton#navThemeChip {{
    background: rgba(255,255,255,0.10);
    color: {p['header_text']};
    border: 1px solid rgba(255,255,255,0.28);
    border-radius: 10px;
    padding: 3px 12px;
    font-family: "{fn}";
    font-size: 9pt;
    font-weight: bold;
}}
QPushButton#navThemeChip:hover {{
    background: rgba(255,255,255,0.22);
    border-color: rgba(255,255,255,0.50);
}}
QPushButton#navThemeChip:checked {{
    background: #ffffff;
    color: {p['accent']};
    border-color: #ffffff;
}}

/* Séparateur vertical dans la nav */
QFrame#navVSep {{
    background: rgba(255,255,255,0.22);
    border: none;
    max-width: 1px;
    min-width: 1px;
    margin: 10px 4px;
}}
"""
    _qss_cache[key] = qss
    return qss
