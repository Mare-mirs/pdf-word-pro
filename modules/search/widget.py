"""Recherche dans le document actif (section 4.8).

- rechercher un mot ou une expression ;
- nombre de résultats ;
- passer d'une occurrence à l'autre ;
- (recherche multi-documents : évolution ultérieure) ;
- document scanné sans texte : proposer l'OCR.
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget


class SearchWidget(QWidget):
    search_requested = Signal(str)   # texte recherché
    next_requested = Signal()
    previous_requested = Signal()
    ocr_suggested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self); layout.setContentsMargins(0, 0, 0, 0)
        self.input = QLineEdit(); self.input.setPlaceholderText("Rechercher dans le document…")
        self.input.returnPressed.connect(self._emit_search)
        self.count_label = QLabel("0 résultat"); self.count_label.setObjectName("muted"); self.count_label.setMinimumWidth(90)
        self.prev_btn = QPushButton("◀"); self.prev_btn.setMaximumWidth(36); self.prev_btn.clicked.connect(self.previous_requested.emit)
        self.next_btn = QPushButton("▶"); self.next_btn.setMaximumWidth(36); self.next_btn.clicked.connect(self.next_requested.emit)
        search_btn = QPushButton("Rechercher"); search_btn.clicked.connect(self._emit_search)
        layout.addWidget(self.input, 1); layout.addWidget(search_btn)
        layout.addWidget(self.count_label); layout.addWidget(self.prev_btn); layout.addWidget(self.next_btn)

    def _emit_search(self):
        self.search_requested.emit(self.input.text())

    def set_results(self, current: int, total: int):
        """Afficher le nombre de résultats et la position courante."""
        if total == 0:
            self.count_label.setText("0 résultat")
        else:
            self.count_label.setText(f"{current + 1}/{total}")

    def focus(self):
        self.input.setFocus(); self.input.selectAll()
