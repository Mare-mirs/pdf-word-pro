"""Menus principaux (section 3.1 du rapport).

Fichier, Documents, Conversion, Outils, Comparaison, Paramètres, Aide.
"""
from __future__ import annotations

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenuBar

from config.settings import APP_NAME, APP_VERSION, MENUS


def build_menus(window) -> QMenuBar:
    menu_bar = window.menuBar()

    # --- Fichier ---------------------------------------------------------
    file_menu = menu_bar.addMenu("Fichier")
    _add(file_menu, "Ouvrir un PDF", window.open_pdfs, "Ctrl+O")
    _add(file_menu, "Ouvrir un document Word", window.open_word, "Ctrl+Shift+O")
    file_menu.addSeparator()
    _add(file_menu, "Enregistrer une copie sous…", window.save_copy_as, "Ctrl+Shift+S")
    file_menu.addSeparator()
    _add(file_menu, "Quitter", window.close, "Ctrl+Q")

    # --- Documents -------------------------------------------------------
    documents_menu = menu_bar.addMenu("Documents")
    _add(documents_menu, "Fusionner des PDF", window.open_merge)
    _add(documents_menu, "Gérer les pages", window.open_page_management)
    _add(documents_menu, "Propriétés du document", window.show_document_properties)

    # --- Conversion ------------------------------------------------------
    conversion_menu = menu_bar.addMenu("Conversion")
    _add(conversion_menu, "PDF vers Word", window.open_pdf_to_word)
    _add(conversion_menu, "Word vers PDF", window.open_word_to_pdf)
    conversion_menu.addSeparator()
    _add(conversion_menu, "OCR (scan)", window.open_ocr)
    _add(conversion_menu, "Conversion PDF ↔ Word", window.open_conversion_panel)

    # --- Outils ----------------------------------------------------------
    tools_menu = menu_bar.addMenu("Outils")
    _add(tools_menu, "Outils PDF (tous les outils)", window.open_tools_hub, "Ctrl+T")
    tools_menu.addSeparator()
    _add(tools_menu, "Gérer les pages", window.open_page_management)
    _add(tools_menu, "Rechercher dans le PDF", window.focus_search, "Ctrl+F")
    _add(tools_menu, "OCR (scan)", window.open_ocr)

    # --- Comparaison -----------------------------------------------------
    comparison_menu = menu_bar.addMenu("Comparaison")
    _add(comparison_menu, "Comparer deux PDF", window.open_comparison)

    # --- Paramètres ------------------------------------------------------
    settings_menu = menu_bar.addMenu("Paramètres")
    _add(settings_menu, "Préférences", window.open_preferences)

    # --- Aide ------------------------------------------------------------
    help_menu = menu_bar.addMenu("Aide")
    _add(help_menu, "À propos", window.about)

    return menu_bar


def _add(menu, label: str, callback, shortcut: str | None = None) -> QAction:
    action = QAction(label, menu)
    if shortcut:
        action.setShortcut(shortcut)
    action.triggered.connect(lambda checked=False: callback())
    menu.addAction(action)
    return action


def menu_titles() -> list[str]:
    return list(MENUS)


def about_text() -> str:
    return (
        f"<b>{APP_NAME}</b><br>Version {APP_VERSION}<br>"
        "Application locale en Python / PySide6.<br>"
        "Interface en français · fonctionnement hors ligne · fichiers originaux préservés."
    )
