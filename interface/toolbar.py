"""Barre d'outils principale enrichie.

Chaque bouton a :
  - une icône emoji visible
  - un tooltip descriptif
  - une action directe sur la fenêtre principale

Des séparateurs visuels regroupent les boutons par famille :
  Fichiers | Outils PDF | Conversion | Consultation | Paramètres
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QPushButton, QSizePolicy, QToolBar, QWidget


# (libellé_bouton, tooltip, callback_name, séparateur_avant)
_BUTTONS: list[tuple[str, str, str, bool]] = [
    # ── Fichiers ─────────────────────────────────────────────────────────────
    ("📂  Ouvrir PDF",
     "Ouvrir un ou plusieurs fichiers PDF (Ctrl+O)",
     "open_pdfs", False),
    ("📝  Ouvrir Word",
     "Ouvrir un document Word .docx / .doc",
     "open_word", False),

    # ── Outils PDF ───────────────────────────────────────────────────────────
    ("🛠  Outils PDF",
     "Accéder à tous les outils : compresser, filigrane, signer, recadrer… (Ctrl+T)",
     "open_tools_hub", True),
    ("🔗  Fusionner",
     "Fusionner plusieurs PDF en un seul fichier",
     "open_merge", False),
    ("✂  Fractionner",
     "Diviser un PDF en deux fractions",
     "open_split", False),

    # ── Conversion ───────────────────────────────────────────────────────────
    ("🔄  Convertir",
     "Convertir PDF → Word ou Word → PDF",
     "open_conversion_panel", True),
    ("🔍  OCR",
     "Reconnaître le texte d'un PDF scanné (Tesseract local)",
     "open_ocr", False),

    # ── Consultation ─────────────────────────────────────────────────────────
    ("📄  Gérer pages",
     "Extraire, réorganiser, supprimer ou pivoter des pages",
     "open_page_management", True),
    ("🔎  Rechercher",
     "Rechercher un texte dans le document ouvert (Ctrl+F)",
     "focus_search", False),
    ("⚖  Comparer",
     "Comparer deux versions d'un document PDF",
     "open_comparison", False),

    # ── Paramètres ───────────────────────────────────────────────────────────
    ("⚙  Paramètres",
     "Préférences, langue OCR, dossier de sortie, thème…",
     "open_preferences", True),
]


def build_toolbar(window) -> QToolBar:
    """Construit la barre d'outils et l'attache à la fenêtre."""
    toolbar = QToolBar("Actions principales")
    toolbar.setMovable(False)
    toolbar.setIconSize(QSize(20, 20))
    toolbar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)

    # S'assurer que open_split existe (raccourci vers open_module("split"))
    if not hasattr(window, "open_split"):
        window.open_split = lambda: window.open_module("split")

    for label, tip, cb_name, sep_before in _BUTTONS:
        if sep_before:
            toolbar.addSeparator()

        btn = QPushButton(label)
        btn.setToolTip(tip)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setObjectName("toolbarBtn")

        cb = getattr(window, cb_name, None)
        if cb is not None:
            btn.clicked.connect(lambda _checked=False, _cb=cb: _cb())
        else:
            btn.setEnabled(False)
            btn.setToolTip(f"{tip}\n(Non disponible)")

        toolbar.addWidget(btn)

    # Ressort pour pousser le reste à droite
    spacer = QWidget()
    spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    toolbar.addWidget(spacer)

    return toolbar
