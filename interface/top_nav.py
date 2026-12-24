"""Barre de navigation globale — Design M.M.

Affichée en permanence en HAUT de chaque page (accueil, opération, espace de travail).

Structure :
    ┌──────────────────────────────────────────────────────────────────────┐
    │  🏠 Accueil  │  ★ Nouvelles fonctionnalités  │ ... actions ...  │ Thème │
    └──────────────────────────────────────────────────────────────────────┘
    [barre tricolore Bénin 5 px]

Signaux :
    home_requested()           → retour à l'accueil
    module_requested(str)      → ouvrir un module par sa clé
    theme_requested(str)       → changer le thème
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton,
    QVBoxLayout, QWidget,
)

from interface.themes import (
    THEME_ICONS, THEME_LABELS, THEME_ORDER, normalize_theme,
)

_FONT = "Times New Roman"

# Nouvelles fonctionnalités mises en avant dans la barre de navigation
NEW_FEATURES: list[tuple[str, str, str]] = [
    ("summary",   "✦ Résumé IA",    "Générer un résumé intelligent du document"),
    ("translate",  "✦ Traduire",     "Traduire le PDF avec l'IA"),
    ("sign",       "✦ Signer",       "Signer électroniquement le PDF"),
    ("ocr",        "✦ OCR",          "Rendre le PDF numérisé consultable"),
    ("comparison", "✦ Comparer",     "Comparer deux versions d'un document"),
]


class TopNavBar(QWidget):
    """Barre de navigation globale fixe au sommet de l'interface."""

    home_requested   = Signal()
    module_requested = Signal(str)
    theme_requested  = Signal(str)

    def __init__(self, theme: str = "classique", parent=None):
        super().__init__(parent)
        self.setObjectName("topNavBar")
        self._chips: dict[str, QPushButton] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── Bandeau principal ─────────────────────────────────────────────────
        bar = QFrame()
        bar.setObjectName("topNavFrame")
        bar.setFixedHeight(52)
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(14, 0, 14, 0)
        bar_lay.setSpacing(4)

        # ── Bouton Accueil ────────────────────────────────────────────────────
        home_btn = QPushButton("🏠  Accueil")
        home_btn.setObjectName("navHomeBtn")
        home_btn.setCursor(Qt.PointingHandCursor)
        home_btn.setFixedHeight(36)
        home_btn.setToolTip("Retourner à l'écran d'accueil")
        home_btn.clicked.connect(self.home_requested.emit)
        bar_lay.addWidget(home_btn)

        # ── Séparateur ────────────────────────────────────────────────────────
        bar_lay.addWidget(self._vsep())

        # ── Logo / titre de l'application ────────────────────────────────────
        app_lbl = QLabel("PDF & WORD PRO")
        app_lbl.setObjectName("navAppTitle")
        bar_lay.addWidget(app_lbl)

        bar_lay.addWidget(self._vsep())

        # ── Nouvelles fonctionnalités ─────────────────────────────────────────
        for key, label, tip in NEW_FEATURES:
            btn = QPushButton(label)
            btn.setObjectName("navFeatureBtn")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(32)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _c=False, k=key: self.module_requested.emit(k))
            bar_lay.addWidget(btn)

        bar_lay.addStretch(1)

        # ── Séparateur ────────────────────────────────────────────────────────
        bar_lay.addWidget(self._vsep())

        # ── Sélecteur de thème ────────────────────────────────────────────────
        theme_lbl = QLabel("Thème :")
        theme_lbl.setObjectName("navThemeLbl")
        bar_lay.addWidget(theme_lbl)

        group = QButtonGroup(self)
        group.setExclusive(True)
        for key in THEME_ORDER:
            chip = QPushButton(f"{THEME_ICONS[key]}  {THEME_LABELS[key]}")
            chip.setObjectName("navThemeChip")
            chip.setCheckable(True)
            chip.setCursor(Qt.PointingHandCursor)
            chip.setFixedHeight(30)
            chip.clicked.connect(lambda _c=False, k=key: self.theme_requested.emit(k))
            group.addButton(chip)
            self._chips[key] = chip
            bar_lay.addWidget(chip)

        outer.addWidget(bar)

        # ── Barre tricolore Bénin fine ─────────────────────────────────────────
        outer.addWidget(self._tricolor(5))

        self.set_theme(theme)

    # ── Helpers ───────────────────────────────────────────────────────────────
    @staticmethod
    def _vsep() -> QFrame:
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setFixedWidth(1)
        sep.setObjectName("navVSep")
        return sep

    @staticmethod
    def _tricolor(height: int = 5) -> QFrame:
        bar = QFrame()
        bar.setObjectName("topNavTricolor")
        bar.setFixedHeight(height)
        bar.setStyleSheet(
            "background: qlineargradient("
            "x1:0,y1:0,x2:1,y2:0,"
            "stop:0.000 #008751,"
            "stop:0.333 #008751,"
            "stop:0.333 #FCD116,"
            "stop:0.666 #FCD116,"
            "stop:0.666 #E8112D,"
            "stop:1.000 #E8112D"
            "); border: none;"
        )
        return bar

    def set_theme(self, theme: str) -> None:
        """Marque le chip actif et met à jour la couleur du bandeau."""
        key = normalize_theme(theme)
        for k, chip in self._chips.items():
            chip.setChecked(k == key)
