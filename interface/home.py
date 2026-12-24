"""Écran d'accueil — Design M.M.

Grille 5 colonnes de cartes multicolores.
Police : Times New Roman (identique projet M.M).
Couleurs : arc-en-ciel M.M (rouge, orange, jaune, vert, cyan, bleu, violet, rose).
Aucune icône emoji — fond coloré plein sur toute la carte.

Structure :
    ┌─────────────────────────────────────────────────────────┐
    │  🏠 Accueil │ ★ Nouvelles fonctionnalités │ Thème       │  ← TopNavBar
    │  [barre tricolore Bénin 5 px]                           │
    ├─────────────────────────────────────────────────────────┤
    │  Sous-titre de page                                     │
    │  [barre de recherche]                                   │
    │  [grille 5 colonnes de cartes multicolores]             │
    └─────────────────────────────────────────────────────────┘
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

_FONT = "Times New Roman"

# ── Arc-en-ciel exact du projet M.M ──────────────────────────────────────────
_ARC = [
    "#c0392b",   # rouge
    "#e67e22",   # orange
    "#f39c12",   # jaune/doré
    "#1b6b3f",   # vert M.M
    "#0e7490",   # cyan
    "#2980b9",   # bleu M.M
    "#8e44ad",   # violet M.M
    "#c2185b",   # rose
]

# ── Catalogue des 28 outils (clé, titre, description) ────────────────────────
ALL_TOOLS: list[tuple[str, str, str]] = [
    ("merge",      "Fusionner PDF",          "Combinez plusieurs PDF en un seul fichier."),
    ("split",      "Fractionner PDF",        "Séparez un PDF en plusieurs fichiers indépendants."),
    ("compress",   "Compresser PDF",         "Réduisez la taille en optimisant pour la qualité max."),
    ("p2w",        "PDF vers Word",          "Convertissez en document DOCX facilement modifiable."),
    ("p2ppt",      "De PDF vers PowerPoint", "Transformez les pages en diapositives PPTX."),
    ("p2x",        "PDF vers Excel",         "Extrayez les tableaux directement vers un classeur."),
    ("w2p",        "Word vers PDF",          "Rendez les fichiers DOC et DOCX lisibles en PDF."),
    ("office",     "PowerPoint vers PDF",    "Transformez les diaporamas PPT/PPTX en PDF."),
    ("html",       "Excel vers PDF",         "Rendez les feuilles de calcul Excel en PDF."),
    ("edit",       "Modifier le PDF",        "Ajoutez du texte, des images, des formes ou annotations."),
    ("p2i",        "PDF vers JPG",           "Convertissez chaque page PDF en image JPG."),
    ("i2p",        "JPG vers PDF",           "Convertissez des images JPG en PDF en quelques secondes."),
    ("sign",       "Signer PDF",             "Signez vous-même ou demandez des signatures électroniques."),
    ("watermark",  "Filigrane",              "Apposez une image ou un texte par-dessus votre PDF."),
    ("rotate",     "Pivoter le PDF",         "Faites pivoter vos PDF comme vous en avez besoin."),
    ("html2pdf",   "HTML vers PDF",          "Convertir des pages web locales ou des URLs."),
    ("protect",    "Protéger le PDF",        "Protégez les fichiers PDF avec un mot de passe."),
    ("unlock",     "Déverrouiller PDF",      "Supprimez la sécurité des mots de passe PDF."),
    ("ocr",        "OCR PDF",                "Rendre un PDF numérisé consultable et sélectionnable."),
    ("comparison", "Comparer le PDF",        "Repérez les changements entre différentes versions."),
    ("numbers",    "Numéros de page",        "Ajoutez facilement des numéros de page dans des PDF."),
    ("crop",       "Recadrer PDF",           "Recadrez les marges ou sélectionnez des zones spécifiques."),
    ("repair",     "Réparation PDF",         "Réparez un PDF endommagé et récupérez les données."),
    ("scan",       "Numériser en PDF",       "Capturez les numérisations et envoyez-les instantanément."),
    ("forms",      "Formulaires PDF",        "Détectez, créez ou remplissez des champs de formulaire."),
    ("summary",    "Résumé IA",              "Générez rapidement des résumés concis à partir d'articles."),
    ("translate",  "Traduire PDF",           "Traduisez facilement des fichiers PDF avec l'IA."),
    ("pdfa",       "De PDF vers PDF/A",      "Version standardisée ISO pour l'archivage long terme."),
    # ── Fonctionnalités Pro ───────────────────────────────────────────────────
    ("batch",        "✦ Traitement par lots",    "Traitez des dossiers entiers en une seule opération."),
    ("analysis",     "✦ Analyse avancée",        "Statistiques complètes, lisibilité, carte de densité."),
    ("multi_export", "✦ Export multi-formats",   "Exportez vers Word, Excel, PPT, Images et MD en une fois."),
    ("smart_merge",  "✦ Fusion intelligente",    "Tri, doublons, page de garde et signets automatiques."),
    ("pdf_editor",   "✦ Éditeur PDF avancé",     "Métadonnées, en-têtes/pieds de page, tampons, numérotation."),
    ("security",     "✦ Audit & Sécurité",       "Auditez et rédactez automatiquement les données sensibles."),
    ("template",     "✦ Modèles de documents",   "Contrats, factures, lettres générés en masse depuis CSV."),
]

COLS = 5  # cartes par ligne


# ── Carte entièrement colorée ─────────────────────────────────────────────────
class ModuleCard(QPushButton):
    """Carte dont le fond ENTIER est coloré — design M.M."""

    selected = Signal(str)

    def __init__(self, key: str, title: str, description: str,
                 color: str, parent=None):
        super().__init__(parent)
        self.key          = key
        self._color       = color
        self._search_text = f"{title} {description} {key}".casefold()

        self.setObjectName("moduleCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(130)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFlat(True)

        # Détecter si cette carte est Pro
        from config.settings import PREMIUM_FEATURES
        self._is_premium = key in PREMIUM_FEATURES

        darker = self._darken(color)
        self.setStyleSheet(f"""
            QPushButton#moduleCard {{
                background: {color};
                border: none;
                border-radius: 12px;
                text-align: left;
            }}
            QPushButton#moduleCard:hover  {{ background: {darker}; }}
            QPushButton#moduleCard:pressed {{ background: {darker}; }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 14)
        layout.setSpacing(7)

        # Barre tricolore fine en haut de chaque carte
        tricolor = QFrame()
        tricolor.setFixedHeight(4)
        tricolor.setStyleSheet(
            "background: qlineargradient("
            "x1:0,y1:0,x2:1,y2:0,"
            "stop:0 #008751, stop:0.5 #FCD116, stop:1 #E8112D"
            "); border-radius: 2px;"
        )
        layout.addWidget(tricolor)

        # Ligne titre + badge Pro
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        t = QLabel(title)
        t.setObjectName("cardTitle")
        t.setWordWrap(False)
        t.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        t.setStyleSheet(
            f"color: #ffffff; font-family: '{_FONT}'; "
            "font-size: 14pt; font-weight: bold; background: transparent;"
        )
        title_row.addWidget(t)
        if self._is_premium:
            badge = QLabel("PRO")
            badge.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            badge.setStyleSheet(
                "color: #0f4d2e; background: #fcd116; border-radius: 4px;"
                f"padding: 1px 6px; font-family: '{_FONT}'; font-size: 8pt; font-weight: bold;"
            )
            title_row.addWidget(badge)
        title_row.addStretch(1)
        layout.addLayout(title_row)

        d = QLabel(description)
        d.setObjectName("cardDesc")
        d.setWordWrap(True)
        d.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        d.setStyleSheet(
            f"color: rgba(255,255,255,0.90); font-family: '{_FONT}'; "
            "font-size: 10pt; background: transparent;"
        )
        layout.addWidget(d)
        layout.addStretch(1)

        self.clicked.connect(lambda: self.selected.emit(self.key))

    @staticmethod
    def _darken(hex_color: str) -> str:
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        f = 0.80
        return f"#{int(r*f):02x}{int(g*f):02x}{int(b*f):02x}"

    def matches(self, needle: str) -> bool:
        return not needle or needle in self._search_text


# ── Panneau d'accueil ─────────────────────────────────────────────────────────
class HomePanel(QWidget):
    """Tableau de bord pleine largeur — grille 5 colonnes multicolore M.M.

    Le bandeau header et le sélecteur de thème sont portés par la TopNavBar
    globale (gérée par MainWindow). HomePanel se concentre sur :
      - le sous-titre de section
      - la barre de recherche
      - la grille de cartes
    """

    module_requested = Signal(str)
    theme_requested  = Signal(str)

    def __init__(self, theme: str = "classique", parent=None):
        super().__init__(parent)
        self._cards: list[ModuleCard] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── TopNavBar globale ─────────────────────────────────────────────────
        from interface.top_nav import TopNavBar
        self._nav = TopNavBar(theme=theme)
        # home_requested est Signal() sans arg → on l'ignore sur l'accueil (on y est déjà)
        self._nav.home_requested.connect(lambda: None)
        self._nav.module_requested.connect(self.module_requested.emit)
        self._nav.theme_requested.connect(self.theme_requested.emit)
        outer.addWidget(self._nav)

        # ── Sous-bandeau : titre de section + sous-titre ──────────────────────
        outer.addWidget(self._build_section_header())

        # ── Zone scrollable ───────────────────────────────────────────────────
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll, 1)

        content = QWidget()
        content.setObjectName("homeContent")
        scroll.setWidget(content)

        root = QVBoxLayout(content)
        root.setContentsMargins(24, 16, 24, 24)
        root.setSpacing(16)

        # ── Bouton principal « devant » : Nomenclature exacte tout-en-un ────────
        root.addWidget(self._build_hero_button())

        # Barre de recherche
        root.addWidget(self._build_search_bar())

        # Grille principale — construite après le premier rendu pour ne pas
        # bloquer l'affichage initial (~80 ms gagnés sur 31 cartes).
        self._grid_widget = QWidget()
        self._grid = QGridLayout(self._grid_widget)
        self._grid.setSpacing(12)
        self._grid.setContentsMargins(0, 0, 0, 0)
        for col in range(COLS):
            self._grid.setColumnStretch(col, 1)
        root.addWidget(self._grid_widget)
        root.addStretch(1)

        self._cards_built = False
        QTimer.singleShot(0, self._build_cards)

        self.set_theme(theme)

    # ── Construction différée de la grille ───────────────────────────────────
    def _build_cards(self) -> None:
        """Construit les cartes après le premier affichage (démarrage plus rapide)."""
        if self._cards_built:
            return
        self._cards_built = True
        for idx, (key, title, desc) in enumerate(ALL_TOOLS):
            color = _ARC[idx % len(_ARC)]
            row, col = divmod(idx, COLS)
            card = ModuleCard(key, title, desc, color)
            card.selected.connect(self.module_requested.emit)
            self._grid.addWidget(card, row, col)
            self._cards.append(card)

    # ── Bouton vedette en première position ───────────────────────────────────
    def _build_hero_button(self) -> QWidget:
        """Bouton « Nomenclature exacte » placé devant tous les autres outils.

        Libellé complet = 17 mots (≤ 20) et cite toutes les familles de modules.
        """
        from services.nomenclature_service import (
            NOMENCLATURE_MODULES, NOMENCLATURE_TITLE, word_count,
        )

        label = f"{NOMENCLATURE_TITLE} : {NOMENCLATURE_MODULES}"
        btn = QPushButton()
        btn.setObjectName("heroNomenclatureBtn")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setMinimumHeight(108)
        btn.setFlat(True)
        btn.setToolTip(label)
        btn.clicked.connect(lambda: self.module_requested.emit("nomenclature"))
        btn.setStyleSheet(f"""
            QPushButton#heroNomenclatureBtn {{
                background: #1b6b3f;
                border: none;
                border-radius: 12px;
                text-align: left;
                padding: 0px;
            }}
            QPushButton#heroNomenclatureBtn:hover {{ background: #155535; }}
            QPushButton#heroNomenclatureBtn:pressed {{ background: #104429; }}
        """)

        lay = QVBoxLayout(btn)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        tricolor = QFrame()
        tricolor.setFixedHeight(5)
        tricolor.setStyleSheet(
            "background: qlineargradient("
            "x1:0,y1:0,x2:1,y2:0,"
            "stop:0 #008751, stop:0.5 #FCD116, stop:1 #E8112D"
            "); border-top-left-radius: 12px; border-top-right-radius: 12px;"
        )
        lay.addWidget(tricolor)

        inner = QVBoxLayout()
        inner.setContentsMargins(20, 12, 20, 14)
        inner.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(10)
        t = QLabel(NOMENCLATURE_TITLE)
        t.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        t.setStyleSheet(
            f"color: #ffffff; font-family: '{_FONT}'; font-size: 17pt; "
            "font-weight: bold; background: transparent;"
        )
        top.addWidget(t)
        badge = QLabel(f"{word_count(label)} / 20 mots")
        badge.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        badge.setStyleSheet(
            f"color: #0f4d2e; background: #fcd116; border-radius: 4px; "
            f"padding: 2px 8px; font-family: '{_FONT}'; font-size: 8pt; font-weight: bold;"
        )
        top.addWidget(badge)
        top.addStretch(1)
        open_lbl = QLabel("OUVRIR  ▶")
        open_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        open_lbl.setStyleSheet(
            f"color: #fcd116; font-family: '{_FONT}'; font-size: 11pt; "
            "font-weight: bold; background: transparent;"
        )
        top.addWidget(open_lbl)
        inner.addLayout(top)

        d = QLabel(NOMENCLATURE_MODULES)
        d.setWordWrap(True)
        d.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        d.setStyleSheet(
            f"color: rgba(255,255,255,0.94); font-family: '{_FONT}'; "
            "font-size: 10.5pt; background: transparent;"
        )
        inner.addWidget(d)
        lay.addLayout(inner)
        return btn

    # ── Sous-bandeau section ──────────────────────────────────────────────────
    def _build_section_header(self) -> QWidget:
        """Bandeau léger sous la TopNavBar : sous-titre de la page d'accueil."""
        bar = QFrame()
        bar.setObjectName("homeSectionHeader")
        bar.setFixedHeight(44)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(24, 0, 24, 0)
        lay.setSpacing(0)

        sous = QLabel("Gestion locale de documents PDF et Word — 100 % hors ligne")
        sous.setObjectName("homeSectionSubtitle")
        sous.setStyleSheet(
            f"color: #ffffff; font-family: '{_FONT}'; "
            "font-size: 11pt; font-style: italic; background: transparent;"
        )
        lay.addWidget(sous)
        lay.addStretch(1)

        # Compteur d'outils à droite
        self.count_lbl = QLabel(f"{len(ALL_TOOLS)} outils disponibles")
        self.count_lbl.setObjectName("homeCount")
        lay.addWidget(self.count_lbl)

        return bar

    # ── Barre de recherche ────────────────────────────────────────────────────
    def _build_search_bar(self) -> QWidget:
        bar = QWidget()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        self.search_box = QLineEdit()
        self.search_box.setObjectName("homeSearch")
        self.search_box.setPlaceholderText(
            "Rechercher un outil : fusionner, OCR, compresser, signer, traduire…"
        )
        self.search_box.setClearButtonEnabled(True)
        self.search_box.textChanged.connect(self._apply_filter)

        lay.addWidget(self.search_box, 1)
        return bar

    # ── Thème / filtre ────────────────────────────────────────────────────────
    def set_theme(self, theme: str) -> None:
        """Propage le thème actif à la TopNavBar."""
        self._nav.set_theme(theme)

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().casefold()
        for card in self._cards:
            card.setVisible(card.matches(needle))
        shown = sum(1 for c in self._cards if c.isVisible())
        if not needle:
            self.count_lbl.setText(f"{len(self._cards)} outils disponibles")
        else:
            self.count_lbl.setText(f"{shown} outil(s) trouvé(s)")
