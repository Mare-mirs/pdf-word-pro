"""Fenêtre principale unique (section 3 du rapport).

Fenêtre professionnelle en français ; barre de titre (nom app + document actif) ;
menus ; barre d'outils ; panneau gauche ; zone centrale lecteur PDF à onglets ;
panneau droit contextuel ; zone inférieure (informations / journal / progression) ;
barre d'état. Fonctionnement local / hors ligne. Fichiers originaux préservés.
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QSplitter, QStackedWidget, QTabWidget, QVBoxLayout, QWidget,
)

from config.paths import make_work_dir, cleanup_work_dir
from config.settings import APP_NAME, NAV_ITEMS
from core.document_manager import DocumentManager, OpenDocument, detect_type, DocumentType
from core.exceptions import PDFProtectedError, PDFWordProError
from core.task_manager import BackgroundTask, shutdown_tasks
from interface import dialogs
from interface.home import HomePanel
from interface.menu import about_text, build_menus
from interface.operation_page import OperationPage
from interface.sidebar import Sidebar
from interface.status_bar import build_status_bar
from interface.themes import (
    THEME_LABELS, build_palette, build_stylesheet, normalize_theme, theme_font,
)
from interface.toolbar import build_toolbar
from modules.search.widget import SearchWidget

logger = logging.getLogger(__name__)

# Nombre maximal de miniatures rendues pour un document (fluidité mémoire).
MAX_THUMBNAILS = 120

# Nombre maximal de résultats de recherche conservés (navigation utile).
MAX_SEARCH_HITS = 2000


def _viewer_class():
    """Classe du lecteur PDF, importée seulement quand un PDF est manipulé."""
    global _VIEWER_CLASS
    if _VIEWER_CLASS is None:
        from modules.pdf_viewer.viewer import PDFViewer
        _VIEWER_CLASS = PDFViewer
    return _VIEWER_CLASS


_VIEWER_CLASS = None


class MainWindow(QMainWindow):
    def __init__(self, app=None):
        super().__init__()
        self.app_context = app
        self.documents = DocumentManager()
        self.preferences = app.preferences if app else None
        self._merge_task: BackgroundTask | None = None
        self._thumb_task: BackgroundTask | None = None
        self._thumb_cache: dict[str, tuple[list[bytes], list[str]]] = {}
        self._thumb_pending: set[str] = set()

        # Modules construits à la demande : démarrage rapide et mémoire légère.
        self._merge_panel = None
        self._page_panel = None
        self._pdf_to_word_panel = None
        self._word_to_pdf_panel = None
        self._conversion_tabs = None
        self._ocr_panel = None
        self._comparison_panel = None
        self._tools_hub = None
        self._nomenclature_panel = None
        self._preferences_panel = None
        self._about_widget = None
        self._source_path: str | None = None
        self._source_password: str | None = None
        self._search_task: BackgroundTask | None = None
        self._search_needle = ""
        self._search_hits: list = []
        self._search_index = 0
        self._hit_rects_cache: dict[int, list[tuple[float, float, float, float]]] = {}

        self.setWindowTitle(APP_NAME)
        self.resize(1500, 900)
        self.setMinimumSize(1100, 700)

        self._build_central_ui()
        build_menus(self)
        self.addToolBar(build_toolbar(self))
        self._status_ctrl = build_status_bar(self)
        self.current_theme = normalize_theme(self.preferences.theme if self.preferences else "clair")
        self.apply_theme(self.current_theme, persist=False)

        # Charger la licence au démarrage
        from core.license import get_license_manager
        self._license_mgr = get_license_manager()
        self._update_title_with_license()

    # ==================================================================
    # Construction de l'interface
    # ==================================================================
    def _build_central_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QHBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)

        # _root_stack :
        #   index 0 = accueil (grille multicolore)
        #   index 1 = page d'opération pleine largeur (OperationPage)
        #   index 2 = visionneuse PDF (onglets, sidebar, journal)
        self._root_stack = QStackedWidget()
        root_layout.addWidget(self._root_stack)

        # ── PAGE 0 : ACCUEIL ─────────────────────────────────────────
        theme = normalize_theme(self.preferences.theme if self.preferences else "clair")
        self.home = HomePanel(theme=theme)
        self.home.module_requested.connect(self.open_module)
        self.home.theme_requested.connect(self.apply_theme)
        self._root_stack.addWidget(self.home)           # index 0

        # ── PAGE 1 : OPÉRATION (page unique, contenu remplacé) ─────────
        self._op_page = OperationPage()
        self._op_page.back_requested.connect(self._show_home)
        self._op_page.module_requested.connect(self.open_module)
        self._op_page.theme_requested.connect(self.apply_theme)
        self._root_stack.addWidget(self._op_page)        # index 1

        # ── PAGE 2 : VISIONNEUSE / ESPACE DE TRAVAIL ─────────────────
        workspace = QWidget()
        ws_root_layout = QVBoxLayout(workspace)
        ws_root_layout.setContentsMargins(0, 0, 0, 0)
        ws_root_layout.setSpacing(0)

        # TopNavBar globale en haut du workspace aussi
        from interface.top_nav import TopNavBar as _TopNavBar
        self._ws_nav = _TopNavBar(theme=theme)
        self._ws_nav.home_requested.connect(self._show_home)
        self._ws_nav.module_requested.connect(self.open_module)
        self._ws_nav.theme_requested.connect(self.apply_theme)
        ws_root_layout.addWidget(self._ws_nav)

        ws_body = QWidget()
        ws_layout = QHBoxLayout(ws_body)
        ws_layout.setContentsMargins(10, 10, 10, 10)
        splitter = self.splitter = QSplitter(Qt.Horizontal)
        ws_layout.addWidget(splitter)
        ws_root_layout.addWidget(ws_body, 1)

        self._root_stack.addWidget(workspace)           # index 2

        # Sidebar
        self.sidebar = Sidebar()
        self.sidebar.navigation_selected.connect(self.navigation_selected)
        self.sidebar.document_activated.connect(self.activate_document)
        splitter.addWidget(self.sidebar)

        # Zone centrale : onglets PDF + journal
        center = QWidget()
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(8, 8, 8, 0)

        # En-tête réduit : juste le titre de section + recherche
        center_heading = QHBoxLayout()
        ws_title = QLabel("Espace de consultation")
        ws_title.setObjectName("sectionTitle")
        center_heading.addWidget(ws_title)
        center_heading.addStretch(1)

        self.search = SearchWidget()
        self.search.search_requested.connect(self.do_search)
        self.search.next_requested.connect(self.search_next)
        self.search.previous_requested.connect(self.search_previous)
        self.search.ocr_suggested.connect(self.open_ocr)
        center_heading.addWidget(self.search, 1)
        center_layout.addLayout(center_heading)

        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        center_layout.addWidget(self.tabs, 1)

        self.bottom_tabs = QTabWidget()
        self.bottom_tabs.setMaximumHeight(150)
        self.info_panel = QPlainTextEdit()
        self.info_panel.setReadOnly(True)
        self.info_panel.setPlainText("Informations : aucun document sélectionné.")
        self.log_panel = QPlainTextEdit()
        self.log_panel.setReadOnly(True)
        self.log_panel.setPlainText("Journal des opérations\nL'application est prête.")
        progress_widget = QWidget()
        progress_layout = QVBoxLayout(progress_widget)
        self.progress_label = QLabel("En attente")
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        progress_layout.addWidget(self.progress_label)
        progress_layout.addWidget(self.progress_bar)
        self.bottom_tabs.addTab(self.info_panel, "Informations")
        self.bottom_tabs.addTab(self.log_panel, "Journal des opérations")
        self.bottom_tabs.addTab(progress_widget, "Progression")
        center_layout.addWidget(self.bottom_tabs)
        splitter.addWidget(center)

        # Les modules (fusion, pages, conversions, OCR, comparaison, hub,
        # préférences, à propos) sont créés à la première ouverture : voir les
        # propriétés ci-dessous. Aucun panneau lourd n'est construit au démarrage.

        splitter.setSizes([220, 1280])
        self._show_home()

    # ------------------------------------------------------------------
    # Modules construits à la demande (démarrage instantané)
    # ------------------------------------------------------------------
    def _connect_module(self, widget):
        """Branche les signaux communs d'un panneau (journal, progression…)."""
        if hasattr(widget, "log_message"):
            widget.log_message.connect(self.log)
        if hasattr(widget, "progress_changed"):
            widget.progress_changed.connect(self._on_task_progress)
        return widget

    @property
    def merge_panel(self):
        if self._merge_panel is None:
            from modules.pdf_merge.panel import MergePanel
            panel = MergePanel(self)
            panel.request_add_files.connect(self.add_merge_files)
            panel.request_merge.connect(self.merge_pdfs)
            panel.request_preview.connect(self.open_pdf)
            self._merge_panel = panel
        return self._merge_panel

    @property
    def page_panel(self):
        if self._page_panel is None:
            from modules.pdf_pages.panel import PageManagementPanel
            self._page_panel = self._connect_module(PageManagementPanel())
        return self._page_panel

    @property
    def pdf_to_word_panel(self):
        if self._pdf_to_word_panel is None:
            from modules.pdf_to_word.panel import PdfToWordPanel
            panel = self._connect_module(PdfToWordPanel())
            panel.conversion_done.connect(self._on_output_ready)
            if self._source_path:
                panel.set_source(self._source_path, self._source_password)
            self._pdf_to_word_panel = panel
        return self._pdf_to_word_panel

    @property
    def word_to_pdf_panel(self):
        if self._word_to_pdf_panel is None:
            from modules.word_to_pdf.panel import WordToPdfPanel
            panel = self._connect_module(WordToPdfPanel())
            panel.conversion_done.connect(self._on_output_ready)
            self._word_to_pdf_panel = panel
        return self._word_to_pdf_panel

    @property
    def conversion_tabs(self):
        if self._conversion_tabs is None:
            tabs = QTabWidget()
            tabs.addTab(self.pdf_to_word_panel, "PDF vers Word")
            tabs.addTab(self.word_to_pdf_panel, "Word vers PDF")
            self._conversion_tabs = tabs
        return self._conversion_tabs

    @property
    def ocr_panel(self):
        if self._ocr_panel is None:
            from modules.ocr.panel import OcrPanel
            panel = self._connect_module(OcrPanel())
            panel.ocr_done.connect(self._on_output_ready)
            if self._source_path:
                panel.set_source(self._source_path, self._source_password)
            self._ocr_panel = panel
        return self._ocr_panel

    @property
    def comparison_panel(self):
        if self._comparison_panel is None:
            from modules.comparison.panel import ComparisonPanel
            self._comparison_panel = self._connect_module(ComparisonPanel())
        return self._comparison_panel

    @property
    def tools_hub(self):
        if self._tools_hub is None:
            from modules.tools_hub.panel import ToolsHubPanel
            panel = self._connect_module(ToolsHubPanel())
            panel.open_pdf_requested.connect(self.open_pdf)
            if self._source_path:
                panel.set_source_pdf(self._source_path)
            self._tools_hub = panel
        return self._tools_hub

    @property
    def nomenclature_panel(self):
        if self._nomenclature_panel is None:
            from modules.nomenclature.panel import NomenclaturePanel
            panel = self._connect_module(NomenclaturePanel())
            panel.finished_path.connect(self._on_output_ready)
            self._nomenclature_panel = panel
        return self._nomenclature_panel

    @property
    def preferences_panel(self):
        if self._preferences_panel is None:
            from interface.preferences_panel import PreferencesPanel
            panel = PreferencesPanel(self.preferences)
            panel.theme_changed.connect(self.apply_theme)
            panel.preferences_saved.connect(self._on_preferences_saved)
            self._preferences_panel = panel
        return self._preferences_panel

    @property
    def about_widget(self):
        if self._about_widget is None:
            widget = QLabel(about_text())
            widget.setWordWrap(True)
            widget.setContentsMargins(14, 14, 14, 14)
            widget.setAlignment(Qt.AlignTop)
            self._about_widget = widget
        return self._about_widget

    # ==================================================================
    # Journal / progression
    # ==================================================================
    def log(self, message: str):
        self.log_panel.appendPlainText(message)
        if hasattr(self, "_status_ctrl"):
            self._status_ctrl.show_message(message, 5000)
        else:
            self.statusBar().showMessage(message, 5000)
        logger.info(message)

    def _on_task_progress(self, percent: int, message: str):
        # barre de progression uniquement ; le journal reçoit les messages via log_message (anti-doublon).
        self.progress_bar.setValue(percent)
        self.progress_label.setText(message or f"{percent} %")
        if hasattr(self, "_status_ctrl"):
            self._status_ctrl.task_progress(percent, message)

    def _on_output_ready(self, path):
        """Un module a produit un fichier : journal, progression et information."""
        self.progress_bar.setValue(100)
        self.progress_label.setText("Terminé")
        self.log(f"Fichier généré : {path}")
        self._update_info(f"Fichier généré :\n{path}")

    def _on_preferences_saved(self):
        self.log("Préférences enregistrées.")
        if self.preferences:
            self.current_theme = normalize_theme(self.preferences.theme)
            self.apply_theme(self.current_theme, persist=False)

    # ==================================================================
    # Navigation latérale (section 3.1)
    # ==================================================================
    def navigation_selected(self, name: str):
        """Navigation latérale : chaque entrée ouvre son interface dédiée."""
        mapping = {
            "Accueil": "home",
            "Outils PDF": "hub",
            "Conversion PDF ↔ Word": "p2w",
            "Conversion PDF \u2194 Word": "p2w",
            "OCR (Scan)": "ocr",
            "OCR": "ocr",
            "Comparaison": "comparison",
            "Paramètres": "preferences",
            "À propos": "about",
        }
        key = mapping.get(name)
        if key == "home":
            self._show_home()
        elif key:
            self.open_module(key)

    # ------------------------------------------------------------------
    # Navigation principale
    # ------------------------------------------------------------------
    def _show_home(self):
        """Revenir à la grille d'accueil multicolore."""
        self._root_stack.setCurrentIndex(0)

    def _ensure_op_page(self):
        """Garantit l'existence de la page d'opération (robuste aux rechargements)."""
        page = getattr(self, "_op_page", None)
        if page is None:
            self._op_page = OperationPage()
            self._op_page.back_requested.connect(self._show_home)
            self._op_page.module_requested.connect(self.open_module)
            self._op_page.theme_requested.connect(self.apply_theme)
            # Insérer après l'accueil dans le stack si possible.
            if hasattr(self, "_root_stack"):
                if self._root_stack.indexOf(self._op_page) == -1:
                    self._root_stack.insertWidget(1, self._op_page)
            page = self._op_page
        return page

    def _show_operation(self, title: str, color: str, content_widget: QWidget):
        """Affiche une page d'opération pleine largeur (page unique réutilisée)."""
        page = self._ensure_op_page()
        page.set_title(title)
        page.set_color(color)
        page.set_content(content_widget)
        self._root_stack.setCurrentWidget(page)

    def _show_workspace(self):
        """Espace de travail avec visionneuse PDF (index 2)."""
        self._root_stack.setCurrentIndex(2)
        self.splitter.setSizes([220, 1280])

    def open_module(self, key: str):
        """Route une carte de l'accueil vers sa page d'opération."""
        # Correspondance clé → (titre, couleur, widget)
        _ROUTES: dict[str, tuple[str, str, str]] = {
            "nomenclature":("Nomenclature exacte — Tout-en-un", "#1b6b3f", "nomenclature"),
            "merge":      ("Fusionner PDF",          "#e05252", "merge"),
            "split":      ("Fractionner PDF",        "#e07c3a", "tools:split"),
            "compress":   ("Compresser PDF",         "#4caf7d", "tools:compress"),
            "p2w":        ("PDF vers Word",          "#4a90d9", "pdf2word"),
            "p2ppt":      ("PDF vers PowerPoint",    "#9b59b6", "tools:p2ppt"),
            "p2x":        ("PDF vers Excel",         "#27ae60", "tools:p2x"),
            "w2p":        ("Word vers PDF",          "#e05252", "word2pdf"),
            "office":     ("PowerPoint vers PDF",    "#9b59b6", "tools:office"),
            "html":       ("Excel vers PDF",         "#27ae60", "tools:office"),
            "edit":       ("Modifier le PDF",        "#e07c3a", "tools:edit"),
            "p2i":        ("PDF vers JPG",           "#c0a020", "tools:p2i"),
            "i2p":        ("JPG vers PDF",           "#c0a020", "tools:i2p"),
            "sign":       ("Signer PDF",             "#4a90d9", "tools:sign"),
            "watermark":  ("Filigrane",              "#9b59b6", "tools:watermark"),
            "rotate":     ("Pivoter le PDF",         "#e07c3a", "tools:rotate"),
            "html2pdf":   ("HTML vers PDF",          "#16a085", "tools:html"),
            "protect":    ("Protéger le PDF",        "#4a90d9", "tools:protect"),
            "redact":     ("Déverrouiller PDF",      "#16a085", "tools:protect"),
            "ocr":        ("OCR PDF",                "#e05252", "ocr"),
            "comparison": ("Comparer le PDF",        "#4a90d9", "comparison"),
            "numbers":    ("Numéros de page",        "#e07c3a", "tools:numbers"),
            "crop":       ("Recadrer PDF",           "#9b59b6", "tools:crop"),
            "repair":     ("Réparation PDF",         "#e05252", "tools:repair"),
            "scan":       ("Numériser en PDF",       "#ec407a", "tools:scan"),
            "forms":      ("Formulaires PDF",        "#27ae60", "tools:forms"),
            "summary":    ("Résumé IA",              "#9b59b6", "tools:summary"),
            "translate":  ("Traduire PDF",           "#27ae60", "tools:translate"),
            "pdfa":       ("De PDF vers PDF/A",      "#16a085", "tools:pdfa"),
            "pages":      ("Gérer les pages",        "#4a90d9", "pages"),
            "preferences":("Paramètres",             "#64748b", "preferences"),
            "workflow":   ("Workflows",              "#16a085", "tools:workflow"),
            "p2md":       ("PDF vers Markdown",      "#4a90d9", "tools:p2md"),
            "hub":        ("Outils PDF",             "#2563eb", "tools"),
            "about":      ("À propos",               "#64748b", "about"),
            # ── Premium ──────────────────────────────────────────────────────
            "batch":       ("✦ Traitement par lots",    "#1b6b3f", "tools:batch"),
            "analysis":    ("✦ Analyse avancée",        "#1b6b3f", "tools:analysis"),
            "multi_export":("✦ Export multi-formats",   "#1b6b3f", "tools:multi_export"),
            "smart_merge": ("✦ Fusion intelligente",    "#1b6b3f", "tools:smart_merge"),
            "pdf_editor":  ("✦ Éditeur PDF avancé",     "#1b6b3f", "tools:pdf_editor"),
            "security":    ("✦ Audit & Sécurité",       "#1b6b3f", "tools:security"),
            "template":    ("✦ Modèles de documents",   "#1b6b3f", "tools:template"),
            "premium":     ("Plans & Licences",          "#1b6b3f", "premium"),
            # ── Alias de navigation latérale ─────────────────────────────────
            "open_pdf":   ("",    "",    "open_pdf"),
            "open_word":  ("",    "",    "open_word"),
        }

        # Actions spéciales sans page d'opération
        if key == "open_pdf":
            self.open_pdfs(); return
        if key == "open_word":
            self.open_word(); return
        if key == "search":
            self._show_workspace(); self.focus_search(); return

        route = _ROUTES.get(key)
        if route is None:
            return
        title, color, target = route

        # Choisir le widget de contenu selon la cible
        widget = self._widget_for_target(target, key)
        if widget is None:
            return
        self._show_operation(title, color, widget)

    def _active_viewer(self) -> PDFViewer | None:
        """Spectateur courant, ou premier onglet PDF ouvert."""
        viewer = self.current_viewer()
        if viewer:
            return viewer
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, _viewer_class()):
                return w
        return None

    def _prepare_hub(self, viewer: PDFViewer | None) -> QWidget:
        if viewer:
            self.tools_hub.set_source_pdf(viewer.file_path)
        return self.tools_hub

    def _widget_for_target(self, target: str, key: str) -> QWidget | None:
        """Renvoie le widget de module correspondant à la cible, préconfiguré."""
        viewer = self._active_viewer()

        # ── Fusion PDF ────────────────────────────────────────────────
        if target == "merge":
            return self.merge_panel

        # ── PDF → Word (via les onglets de conversion) ────────────────
        if target == "pdf2word":
            if viewer:
                self.pdf_to_word_panel.set_source(viewer.file_path)
            self.conversion_tabs.setCurrentWidget(self.pdf_to_word_panel)
            return self.conversion_tabs

        # ── Word → PDF (via les onglets de conversion) ────────────────
        if target == "word2pdf":
            self.conversion_tabs.setCurrentWidget(self.word_to_pdf_panel)
            return self.conversion_tabs

        # ── OCR ───────────────────────────────────────────────────────
        if target == "ocr":
            if viewer:
                self.ocr_panel.set_source(viewer.file_path)
            return self.ocr_panel

        # ── Comparaison ───────────────────────────────────────────────
        if target == "comparison":
            return self.comparison_panel

        # ── Gestion des pages ─────────────────────────────────────────
        if target == "pages":
            if viewer:
                self.page_panel.set_source(viewer.file_path, viewer.password)
            return self.page_panel

        # ── Nomenclature exacte tout-en-un ────────────────────────────
        if target == "nomenclature":
            return self.nomenclature_panel

        # ── Paramètres / À propos ─────────────────────────────────────
        if target == "preferences":
            return self.preferences_panel
        if target == "about":
            return self.about_widget

        # ── Premium ───────────────────────────────────────────────────
        if target == "premium":
            self.open_premium_dialog()
            return None

        # ── Hub d'outils ──────────────────────────────────────────────
        if target == "tools":
            return self._prepare_hub(viewer)
        if target.startswith("tools:"):
            tool_key = target.split(":", 1)[1]
            self._prepare_hub(viewer)
            self.tools_hub.select_tool(tool_key)
            return self.tools_hub

        return None

    def open_tool(self, key: str):
        """Ouvre directement un outil du hub."""
        viewer = self._active_viewer()
        self._prepare_hub(viewer)
        self.tools_hub.select_tool(key)
        self._show_operation("Outils PDF", "#2563eb", self.tools_hub)

    def apply_theme(self, name: str = "", *, persist: bool = True):
        """Applique un thème complet à toute l'interface."""
        key = normalize_theme(name or getattr(self, "current_theme", "clair"))
        self.current_theme = key
        palette = build_palette(key)
        self.setPalette(palette)
        self.setStyleSheet(build_stylesheet(key))
        font = QFont(theme_font(key)); font.setPointSize(10)
        self.setFont(font)
        qt_app = getattr(self.app_context, "qt_app", None)
        if qt_app is not None:
            qt_app.setPalette(palette)
            qt_app.setFont(font)
        if hasattr(self, "home"):
            self.home.set_theme(key)
        if self._preferences_panel is not None:
            self._preferences_panel.set_theme(key)
        if hasattr(self, "_ws_nav"):
            self._ws_nav.set_theme(key)
        if self._op_page is not None:
            self._op_page.set_theme(key)
        if persist and self.preferences:
            self.preferences.theme = key
            self.preferences.save()
        if hasattr(self, "log_panel"):
            self.log(f"Thème appliqué : {THEME_LABELS.get(key, key)}")

    # ==================================================================
    # Ouverture de documents (section 4.1) — originals préservés
    # ==================================================================
    def open_pdfs(self):
        start = self.preferences.last_open_dir if self.preferences else ""
        paths = dialogs.choose_open_pdfs(self, "Ouvrir des fichiers PDF", start)
        for path in paths:
            self.open_pdf(path)
        if paths and self.preferences:
            self.preferences.last_open_dir = str(Path(paths[0]).parent)
            self.preferences.save()

    def open_pdf(self, path: str, password: str | None = None):
        from services import pdf_service
        path = str(Path(path).resolve())
        dialogs.warn_large_file(self, path)
        PDFViewer = _viewer_class()
        # Déjà ouvert ?
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, PDFViewer) and w.file_path == path:
                self.tabs.setCurrentIndex(i); return

        # PDF protégé par mot de passe (section 4.1) : invite + retry une fois.
        try:
            document = pdf_service.open_pdf(path, password)
        except PDFProtectedError:
            pw, ok = QInputDialog.getText(
                self, "PDF protégé", f"« {Path(path).name} » est protégé.\nMot de passe :",
                QLineEdit.Password)
            if ok and pw:
                return self.open_pdf(path, password=pw)
            dialogs.error(self, "Ouverture PDF", "Mot de passe requis ou incorrect.")
            return
        except PDFWordProError as exc:
            dialogs.error(self, "Ouverture PDF", exc.user_message, str(exc)); self.log(f"Échec ouverture : {path} : {exc}"); return

        try:
            # Le document déjà ouvert est réutilisé : une seule ouverture disque.
            viewer = PDFViewer(path, password=password, document=document)
        except PDFWordProError as exc:
            try:
                document.close()
            except Exception:  # noqa: BLE001
                pass
            dialogs.error(self, "Ouverture PDF", exc.user_message, str(exc)); self.log(f"Échec ouverture : {path} : {exc}"); return
        viewer.info_message.connect(self.log)
        viewer.page_changed.connect(lambda _i, v=viewer: self._sync_thumbs(v))
        index = self.tabs.addTab(viewer, Path(path).name)
        self.tabs.setCurrentIndex(index)

        # Ouverture allégée : pas de scan complet de toutes les pages (fluidité).
        page_count = viewer.page_count()
        self._source_path, self._source_password = path, password
        self.documents.add(OpenDocument(path=Path(path), doc_type=DocumentType.PDF, page_count=page_count))
        self.sidebar.add_document(Path(path).name, path)
        self._populate_thumbnails(viewer)  # miniatures en arrière-plan
        try:
            size = Path(path).stat().st_size
        except OSError:
            size = 0
        self._update_info(
            f"Nom : {Path(path).name}\nEmplacement : {path}\n"
            f"Nombre de pages : {page_count}\nTaille : {size:,} octets\n"
            "(Propriétés complètes : Documents → Propriétés du document)")
        self._update_title()
        # Mettre à jour uniquement les panneaux déjà ouverts (aucune création).
        for panel in (self._page_panel, self._pdf_to_word_panel, self._ocr_panel):
            if panel is not None:
                try:
                    panel.set_source(path, password)
                except Exception:  # noqa: BLE001 - un panneau ne doit pas bloquer l'ouverture
                    pass
        if self._tools_hub is not None:
            self.tools_hub.set_source_pdf(path)
        self._show_workspace()
        self.log(f"PDF ouvert : {Path(path).name}")

    def _populate_thumbnails(self, viewer: PDFViewer):
        """Miniatures : cache + rendu en arrière-plan (fluidité, mémoire bornée)."""
        key = viewer.file_path
        if key in self._thumb_cache:
            pngs, labels = self._thumb_cache[key]
            self.sidebar.set_thumbnails(pngs, labels)
            return
        if key in self._thumb_pending:
            return  # un rendu est déjà en cours pour ce document
        self._thumb_pending.add(key)
        if not viewer.doc:
            self._thumb_pending.discard(key)
            self.sidebar.clear_thumbnails(); return
        total = viewer.page_count()
        if total == 0:
            self._thumb_pending.discard(key)
            self.sidebar.clear_thumbnails(); return
        # Bornage : rendre 1000 miniatures est long et consomme beaucoup de
        # mémoire pour un gain faible dans une barre latérale étroite.
        n = min(total, MAX_THUMBNAILS)
        if total > n:
            self.log(f"Miniatures limitées aux {n} premières pages (document de {total} pages).")
        path = viewer.file_path
        password = viewer.password

        def job(progress, check_cancelled, _n=n, _path=path, _pw=password):
            from services import pdf_service as _ps
            pngs: list[bytes] = []
            doc = _ps.open_pdf(_path, _pw)  # document dédié au thread
            try:
                for i in range(_n):
                    check_cancelled()
                    pngs.append(_ps.render_thumbnail_from_doc(doc, i))
                    progress(int(100 * (i + 1) / _n), "")
            finally:
                doc.close()
            return pngs

        labels = [f"Page {i + 1}" for i in range(n)]
        self.sidebar.set_thumbnails([], labels)  # placeholder immédiat
        task = BackgroundTask(job)
        task.signals.result.connect(lambda pngs, k=key, l=labels: self._thumbs_ready(k, pngs, l))
        # Toujours retirer le verrou, même en cas d'échec/annulation : sinon ce
        # document n'aurait plus jamais de miniatures.
        task.signals.finished.connect(lambda k=key: self._thumb_pending.discard(k))
        task.start()
        self._thumb_task = task

    def _thumbs_ready(self, key: str, pngs: list[bytes], labels: list[str]):
        self._thumb_pending.discard(key)
        self._thumb_cache.pop(key, None)  # réinsère en fin d'ordre (LRU simple)
        self._thumb_cache[key] = (pngs, labels)
        # Ne conserver que les derniers documents (mémoire bornée).
        while len(self._thumb_cache) > 3:
            oldest = next(iter(self._thumb_cache))
            if oldest == key:
                break
            self._thumb_cache.pop(oldest, None)
        if self.current_viewer() and self.current_viewer().file_path == key:
            self.sidebar.set_thumbnails(pngs, labels)

    def _sync_thumbs(self, viewer: PDFViewer):
        if self.current_viewer() is viewer:
            pass  # miniatures statiques ; la page courante est gérée dans le lecteur

    def open_word(self, path: str | None = None):
        if path is None:
            path = dialogs.choose_open_word(self, "Ouvrir un document Word")
        if not path:
            return
        p = Path(path).resolve()
        self.documents.add(OpenDocument(path=p, doc_type=DocumentType.WORD))
        self.sidebar.add_document(p.name, str(p))
        self._update_title()
        # Aucun rendu Word intégré : on propose la conversion / lecture.
        try:
            from services.word_service import read_word_text
            preview = read_word_text(p)[:1500]
        except Exception as exc:  # noqa: BLE001
            preview = f"(aperçu texte indisponible : {exc})"
        self._update_info(f"Nom : {p.name}\nEmplacement : {p}\nType : document Word\n\n{preview}")
        self.log(f"Document Word ouvert : {p.name}")
        # Orienter vers la conversion Word → PDF.
        self.word_to_pdf_panel.source_path = str(p); self.word_to_pdf_panel.source_label.setText(p.name)
        self.open_module("w2p")

    # ==================================================================
    # Onglets
    # ==================================================================
    def current_viewer(self) -> PDFViewer | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, _viewer_class()) else None

    def activate_document(self, path_or_name: str):
        # Double-clic dans la liste des documents ouverts.
        cls = _viewer_class()
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, cls) and (w.file_path == path_or_name or Path(w.file_path).name == path_or_name):
                self.tabs.setCurrentIndex(i); break

    def close_tab(self, index: int):
        widget = self.tabs.widget(index)
        if isinstance(widget, _viewer_class()):
            self.documents.remove(widget.file_path)
            self.sidebar.remove_document(Path(widget.file_path).name)
            self._thumb_cache.pop(widget.file_path, None)
            widget.close_document()
        self.tabs.removeTab(index)
        if widget:
            widget.deleteLater()
        self._update_title()

    def _on_tab_changed(self, _index: int):
        self._update_title()
        viewer = self.current_viewer()
        if viewer:
            self._populate_thumbnails(viewer)
            self._update_info(f"Nom : {Path(viewer.file_path).name}\nEmplacement : {viewer.file_path}\nPages : {viewer.page_count()}")

    def _update_title(self):
        viewer = self.current_viewer()
        doc_name = None
        if viewer:
            doc_name = Path(viewer.file_path).name
        else:
            active = self.documents.active()
            doc_name = active.title if active else None
        self.setWindowTitle(dialogs.app_title(doc_name))

    # ==================================================================
    # Informations
    # ==================================================================
    def _update_info(self, text: str):
        self.info_panel.setPlainText(text)

    def show_document_properties(self):
        viewer = self.current_viewer()
        if not viewer:
            dialogs.warn(self, "Aucun document", "Ouvrez un PDF pour voir ses propriétés."); return
        try:
            info = viewer.properties()
            self._update_info(info.summary()); self.log("Propriétés du document affichées.")
            dialogs.info(self, "Propriétés du document", info.summary())
        except PDFWordProError as exc:
            dialogs.error(self, "Propriétés", exc.user_message, str(exc))

    # ==================================================================
    # Recherche (section 4.8)
    # ==================================================================
    def focus_search(self):
        self.search.focus()

    def do_search(self, needle: str):
        """Recherche non bloquante : comptage en arrière-plan, surlignage à la demande."""
        needle = needle.strip()
        self._cancel_search()
        viewer = self.current_viewer()
        if not viewer:
            dialogs.warn(self, "Aucun document", "Ouvrez un PDF pour rechercher."); return
        self._search_needle = needle
        self._search_hits = []
        self._search_index = 0
        self._hit_rects_cache = {}
        if not needle:
            viewer.clear_highlights(); self.search.set_results(0, 0); return
        if not viewer.doc:
            return

        path, password = viewer.file_path, viewer.password

        def job(progress, check_cancelled):
            from services import pdf_service
            doc = pdf_service.open_pdf(path, password)
            found: list = []
            try:
                n = doc.page_count
                for i in range(n):
                    check_cancelled()
                    try:
                        rects = doc.load_page(i).search_for(needle)
                    except Exception:  # noqa: BLE001
                        rects = []
                    for r in rects:
                        found.append(pdf_service.SearchHit(
                            page_index=i, rect=(r.x0, r.y0, r.x1, r.y1)))
                        if len(found) >= MAX_SEARCH_HITS:
                            break
                    if i % 4 == 0 or i == n - 1:
                        progress(int(100 * (i + 1) / max(1, n)),
                                 f"Recherche… page {i + 1}/{n}")
                    if len(found) >= MAX_SEARCH_HITS:
                        break
            finally:
                doc.close()
            return found

        task = BackgroundTask(job)
        self._search_task = task
        task.signals.progress.connect(self._on_search_progress)
        task.signals.result.connect(lambda hits, t=task: self._on_search_result(hits, t))
        task.signals.error.connect(lambda u, d, t=task: self._on_search_error(u, d, t))
        task.signals.finished.connect(lambda t=task: self._on_search_finished(t))
        self.progress_bar.setValue(0)
        self.progress_label.setText("Recherche…")
        task.start()

    def _cancel_search(self):
        task = self._search_task
        self._search_task = None
        if task is not None and task.isRunning():
            try:
                task.request_cancel()
            except Exception:  # noqa: BLE001
                pass

    def _on_search_progress(self, percent: int, message: str):
        self.progress_bar.setValue(percent)
        self.progress_label.setText(message or "Recherche…")

    def _on_search_result(self, hits, task):
        if task is not self._search_task:
            return  # recherche remplacée par une plus récente
        self._search_hits = hits
        self._search_index = 0
        viewer = self.current_viewer()
        if viewer is None:
            return
        total = len(hits)
        if total == 0:
            viewer.clear_highlights(); self.search.set_results(0, 0)
            # Document scanné : un contrôle limité à la première page suffit.
            first_page_text = ""
            if viewer.doc and viewer.page_count():
                try:
                    first_page_text = viewer.doc.load_page(0).get_text()
                except Exception:  # noqa: BLE001
                    first_page_text = ""
            if viewer.doc and not first_page_text.strip():
                self.log("Aucun texte détecté : document scanné. OCR proposé.")
                self.search.ocr_suggested.emit()
                dialogs.info(self, "Recherche", "Aucun texte détecté dans ce document. Utilisez le module OCR pour rendre le texte cherchable.")
            else:
                self.log(f"Recherche « {self._search_needle} » : 0 résultat.")
            return
        self._show_hit(viewer)
        suffix = f" (limité aux {MAX_SEARCH_HITS} premiers)" if total >= MAX_SEARCH_HITS else ""
        self.log(f"Recherche « {self._search_needle} » : {total} résultat(s){suffix}.")

    def _on_search_error(self, user_message: str, detail: str, task):
        if task is not self._search_task:
            return
        self.log(f"Recherche impossible : {user_message}")
        dialogs.error(self, "Recherche", user_message or "La recherche a échoué.", detail or None)

    def _on_search_finished(self, task):
        if task is self._search_task:
            self._search_task = None

    def _show_hit(self, viewer: PDFViewer):
        hits = self._search_hits
        idx = self._search_index
        if not hits:
            return
        hit = hits[idx]
        # Les rectangles de la page sont déjà connus (calculés avec les hits) ;
        # on ne relance une recherche que si nécessaire (anciens résultats vides).
        page_rects = self._hit_rects_cache.get(hit.page_index)
        if page_rects is None:
            page_rects = [h.rect for h in hits if h.page_index == hit.page_index
                          and h.rect != (0.0, 0.0, 0.0, 0.0)]
            if not page_rects:
                from services import pdf_service
                page_rects = pdf_service.search_page_rects(
                    viewer.doc, hit.page_index, self._search_needle)
            self._hit_rects_cache[hit.page_index] = page_rects
        viewer.set_highlights(hit.page_index, page_rects)
        self.search.set_results(idx, len(hits))

    def search_next(self):
        hits = getattr(self, "_search_hits", [])
        if not hits: return
        self._search_index = (getattr(self, "_search_index", 0) + 1) % len(hits)
        viewer = self.current_viewer()
        if viewer: self._show_hit(viewer)

    def search_previous(self):
        hits = getattr(self, "_search_hits", [])
        if not hits: return
        self._search_index = (getattr(self, "_search_index", 0) - 1) % len(hits)
        viewer = self.current_viewer()
        if viewer: self._show_hit(viewer)

    # ==================================================================
    # Enregistrer une copie (original préservé)
    # ==================================================================
    def save_copy_as(self):
        viewer = self.current_viewer()
        if not viewer:
            dialogs.warn(self, "Aucun document", "Ouvrez un PDF d'abord."); return
        src = Path(viewer.file_path)
        output = dialogs.choose_save_pdf(self, "Enregistrer une copie sous…", src.stem + "_copie.pdf")
        if not output: return
        if not output.lower().endswith(".pdf"): output += ".pdf"
        if Path(output).resolve() == src.resolve():
            dialogs.warn(self, "Copie", "Le fichier de sortie ne peut pas être le fichier source."); return
        if not dialogs.confirm_overwrite(self, output): return
        try:
            shutil.copy2(src, output); self.log(f"Copie créée : {output}"); dialogs.info(self, "Copie", f"Copie créée :\n{output}")
        except OSError as exc:
            dialogs.error(self, "Copie", "Impossible de créer la copie.", str(exc))

    # ==================================================================
    # Fusion (section 4.2)
    # ==================================================================
    def open_merge(self):
        self.open_module("merge")

    def open_tools_hub(self):
        self.open_module("hub")

    def add_merge_files(self):
        paths = dialogs.choose_open_pdfs(self, "Ajouter des PDF à fusionner")
        for path in paths:
            self.merge_panel.add_file(str(Path(path).resolve()))
        if paths:
            self.log(f"{len(paths)} fichier(s) ajouté(s) à la liste de fusion.")

    def merge_pdfs(self):
        if self._merge_task is not None and self._merge_task.isRunning():
            dialogs.warn(self, "Fusion en cours", "Attendez la fin de la fusion en cours.")
            return
        paths = self.merge_panel.ordered_paths()
        if len(paths) < 2:
            dialogs.warn(self, "Fusion PDF", "Ajoutez au moins deux fichiers PDF."); return

        # Aperçu avant fusion si demandé.
        if self.merge_panel.show_preview_before_merge():
            preview_text = "\n".join(
                f"{i + 1}. {Path(p).name}" for i, p in enumerate(paths))
            if not dialogs.confirm(self, "Aperçu avant fusion",
                                   "Ordre de fusion :\n\n" + preview_text + "\n\nConfirmer la fusion ?"):
                return

        output = dialogs.choose_save_pdf(self, "Enregistrer le PDF fusionné", "documents_fusionnes.pdf")
        if not output: return
        if not output.lower().endswith(".pdf"): output += ".pdf"
        if not dialogs.confirm_overwrite(self, output): return

        self.log("Fusion en cours (tâche en arrière-plan)…")
        self.progress_bar.setValue(0); self.progress_label.setText("Fusion…")

        def job(progress, check_cancelled, _paths=list(paths), _out=output):
            from services import pdf_service
            check_cancelled()
            progress(20, "Fusion des PDF…")
            result = pdf_service.merge_pdfs(_paths, _out)
            check_cancelled()
            progress(100, "Fusion terminée")
            return result

        self._merge_task = BackgroundTask(job, name="Fusion PDF")
        self._merge_task.signals.progress.connect(self._on_task_progress)
        self._merge_task.signals.result.connect(self._on_merge_done)
        self._merge_task.signals.error.connect(self._on_merge_error)
        self._merge_task.signals.started.connect(
            lambda name: self._status_ctrl.task_started(name) if hasattr(self, "_status_ctrl") else None
        )
        self._merge_task.signals.ended.connect(
            lambda name, ok, _: self._status_ctrl.task_finished(name, ok) if hasattr(self, "_status_ctrl") else None
        )
        self._merge_task.start()

    def _on_merge_done(self, output):
        self.progress_bar.setValue(100); self.progress_label.setText("Fusion terminée")
        self.log(f"Fusion réussie : {output}")
        dialogs.info(self, "Fusion terminée", f"Fichier créé et vérifié :\n{output}")

    def _on_merge_error(self, user_message, detail):
        self.progress_label.setText("Échec de fusion"); self.log(f"Échec de fusion : {user_message}")
        dialogs.error(self, "Erreur de fusion", user_message, detail or None)

    # ==================================================================
    # Gestion des pages
    # ==================================================================
    def open_page_management(self):
        self.open_module("pages")

    # ==================================================================
    # Conversion / OCR / Comparaison
    # ==================================================================
    def open_conversion_panel(self):
        self.open_module("p2w")

    def open_pdf_to_word(self):
        self.open_module("p2w")

    def open_word_to_pdf(self):
        self.open_module("w2p")

    def open_ocr(self):
        self.open_module("ocr")

    def open_comparison(self):
        self.open_module("comparison")

    def open_preferences(self):
        self.open_module("preferences")

    def about(self):
        QMessageBox.about(self, f"À propos de {APP_NAME}", about_text())

    # ==================================================================
    # Licence Premium
    # ==================================================================
    def open_premium_dialog(self):
        """Ouvre le dialogue de gestion des licences Premium."""
        from interface.premium_dialog import PremiumDialog
        dlg = PremiumDialog(parent=self)
        dlg.license_changed.connect(self._on_license_changed)
        dlg.exec()

    def _on_license_changed(self):
        """Appelé après activation ou désactivation d'une licence."""
        from core.license import get_license_manager
        self._license_mgr = get_license_manager()
        self._update_title_with_license()
        self.log("Licence mise à jour.")
        # Recharger la page d'accueil pour mettre à jour les badges
        if hasattr(self, "home"):
            self.home.set_theme(self.current_theme)

    def _update_title_with_license(self):
        """Met à jour le titre de la fenêtre avec le niveau de licence."""
        from core.license import license_info
        info = license_info()
        tier = info.tier_label
        self.setWindowTitle(f"{APP_NAME}  [{tier}]")

    # ==================================================================
    # Fermeture propre : aucune tâche ne doit survivre à la fenêtre
    # ==================================================================
    def closeEvent(self, event):  # noqa: N802 - Qt API
        self._cancel_search()
        for task in (self._merge_task, self._thumb_task):
            if task is not None:
                try:
                    task.request_cancel()
                except Exception:  # noqa: BLE001
                    pass
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if hasattr(w, "close_document"):
                try:
                    w.close_document()
                except Exception:  # noqa: BLE001
                    pass
        self._thumb_cache.clear()
        # Arrête les outils du hub qui auraient une tâche en cours.
        hub = self._tools_hub
        if hub is not None:
            try:
                hub.shutdown(1500)
            except Exception:  # noqa: BLE001
                pass
        # Arrête le lot de nomenclature en cours, le cas échéant.
        nomenclature = self._nomenclature_panel
        if nomenclature is not None:
            try:
                nomenclature.shutdown(1500)
            except Exception:  # noqa: BLE001
                pass
        # Attend l'arrêt des threads : évite le crash aléatoire à la fermeture.
        shutdown_tasks(3000)
        super().closeEvent(event)
