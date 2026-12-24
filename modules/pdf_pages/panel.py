"""Panneau de gestion des pages (section 4.3 du rapport).

- sélection d'une ou plusieurs pages (miniatures ou plages ex. « 2-5, 8, 10-12 ») ;
- réorganisation par déplacement ;
- extraction vers un nouveau PDF ;
- suppression après confirmation explicite ;
- rotation 90° / 180° / 270° ;
- scission par plages ou selon une règle.

Le fichier source n'est JAMAIS modifié ; toute opération produit un nouveau
fichier ; confirmation avant suppression / écrasement.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QSpinBox, QVBoxLayout, QWidget, QGroupBox, QFileDialog,
)

from core.exceptions import PDFWordProError
from interface import dialogs
from services import pdf_service

ROTATIONS = [("90°", 90), ("180°", 180), ("270°", 270)]


class PageManagementPanel(QWidget):
    log_message = Signal(str)
    progress_changed = Signal(int, str)
    operation_done = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.source_path: str | None = None
        self.password: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        title = QLabel("Gestion des pages"); title.setObjectName("panelTitle")
        root.addWidget(title)

        # Source
        src_row = QHBoxLayout()
        self.source_label = QLabel("Aucun document source.")
        choose_btn = QPushButton("Choisir un PDF…")
        choose_btn.clicked.connect(self.choose_source)
        src_row.addWidget(self.source_label, 1); src_row.addWidget(choose_btn)
        root.addLayout(src_row)

        # Plage de pages
        range_box = QGroupBox("Plage de pages")
        range_layout = QVBoxLayout(range_box)
        self.range_input = QLineEdit(); self.range_input.setPlaceholderText("ex. 2-5, 8, 10-12")
        range_layout.addWidget(self.range_input)
        hint = QLabel("Sélection par plages, en plus des miniatures. Pages numérotées à partir de 1.")
        hint.setObjectName("muted"); hint.setWordWrap(True)
        range_layout.addWidget(hint)
        root.addWidget(range_box)

        # Miniatures / sélection
        self.thumbnails = QListWidget()
        self.thumbnails.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.thumbnails.setMinimumHeight(180)
        root.addWidget(self.thumbnails, 1)

        # Réorganisation
        order_row = QHBoxLayout()
        up_btn = QPushButton("Monter"); down_btn = QPushButton("Descendre")
        up_btn.clicked.connect(lambda: self.move_selected(-1))
        down_btn.clicked.connect(lambda: self.move_selected(1))
        order_row.addWidget(up_btn); order_row.addWidget(down_btn)
        order_row.addStretch(1)
        root.addLayout(order_row)

        # Actions
        actions = QGroupBox("Actions")
        a_layout = QVBoxLayout(actions)

        extract_btn = QPushButton("Extraire la sélection vers un nouveau PDF")
        extract_btn.clicked.connect(self.extract_selected)
        a_layout.addWidget(extract_btn)

        reorder_btn = QPushButton("Enregistrer le nouvel ordre des pages")
        reorder_btn.clicked.connect(self.save_reorder)
        a_layout.addWidget(reorder_btn)

        rot_row = QHBoxLayout()
        rot_row.addWidget(QLabel("Faire pivoter la sélection :"))
        self.rotation_combo = QComboBox()
        for label, value in ROTATIONS:
            self.rotation_combo.addItem(label, value)
        rot_row.addWidget(self.rotation_combo)
        rotate_btn = QPushButton("Pivoter")
        rotate_btn.clicked.connect(self.rotate_selected)
        rot_row.addWidget(rotate_btn)
        a_layout.addLayout(rot_row)

        del_btn = QPushButton("Supprimer la sélection (avec confirmation)…")
        del_btn.clicked.connect(self.delete_selected)
        a_layout.addWidget(del_btn)

        root.addWidget(actions)

        # Scission
        split_box = QGroupBox("Scinder le document")
        s_layout = QVBoxLayout(split_box)
        self.split_ranges = QLineEdit(); self.split_ranges.setPlaceholderText("une plage par sortie, séparées par ; ex. 1-3; 4-6; 7-9")
        s_layout.addWidget(self.split_ranges)
        split_ranges_btn = QPushButton("Scinder par plages")
        split_ranges_btn.clicked.connect(self.split_by_ranges)
        s_layout.addWidget(split_ranges_btn)
        rule_row = QHBoxLayout()
        rule_row.addWidget(QLabel("ou N pages par fichier :"))
        self.split_every = QSpinBox(); self.split_every.setMinimum(1); self.split_every.setValue(1)
        rule_row.addWidget(self.split_every)
        split_rule_btn = QPushButton("Scinder selon la règle")
        split_rule_btn.clicked.connect(self.split_every_n)
        rule_row.addWidget(split_rule_btn)
        s_layout.addLayout(rule_row)
        root.addWidget(split_box)

    # ------------------------------------------------------------------
    def set_source(self, path: str, password: str | None = None) -> None:
        self.source_path = str(Path(path).resolve())
        self.password = password
        self.source_label.setText(Path(path).name)
        self._load_thumbnails()

    def choose_source(self) -> None:
        path = dialogs.choose_open_pdf(self, "Choisir un PDF source")
        if path:
            self.set_source(path)

    def _load_thumbnails(self) -> None:
        self.thumbnails.clear()
        if not self.source_path:
            return
        try:
            n = pdf_service.page_count(self.source_path, self.password)
        except PDFWordProError as exc:
            dialogs.error(self, "Erreur", exc.user_message, str(exc)); return
        for i in range(n):
            self.thumbnails.addItem(QListWidgetItem(f"Page {i + 1}"))
            self.thumbnails.item(i).setData(Qt.UserRole, i)

    # ------------------------------------------------------------------
    def _selected_pages(self) -> list[int]:
        """Sélection = miniatures cochées + plage texte. Lève ValidationError."""
        pages: set[int] = set()
        for item in self.thumbnails.selectedItems():
            pages.add(int(item.data(Qt.UserRole)))
        spec = self.range_input.text().strip()
        if spec:
            if not self.source_path:
                raise PDFWordProError("Aucune source")
            n = pdf_service.page_count(self.source_path, self.password)
            pages.update(pdf_service.parse_page_ranges(spec, n))
        return sorted(pages)

    def _ordered_pages(self) -> list[int]:
        return [int(self.thumbnails.item(i).data(Qt.UserRole)) for i in range(self.thumbnails.count())]

    def move_selected(self, direction: int) -> None:
        """Réorganiser par déplacement."""
        rows = sorted([self.thumbnails.row(it) for it in self.thumbnails.selectedItems()], reverse=(direction > 0))
        for row in rows:
            target = row + direction
            if target < 0 or target >= self.thumbnails.count():
                continue
            item = self.thumbnails.takeItem(row)
            self.thumbnails.insertItem(target, item)
            item.setSelected(True)

    def _require_source(self) -> str:
        if not self.source_path:
            dialogs.warn(self, "Aucune source", "Choisissez d'abord un document PDF source.")
            raise PDFWordProError("Aucune source")
        return self.source_path

    def _choose_output(self, suggested: str) -> str | None:
        path = dialogs.choose_save_pdf(self, "Enregistrer sous…", suggested)
        if not path:
            return None
        if not dialogs.confirm_overwrite(self, path):
            return None
        return path

    # ------------------------------------------------------------------
    def extract_selected(self) -> None:
        try:
            src = self._require_source()
            pages = self._selected_pages()
            if not pages:
                dialogs.warn(self, "Sélection vide", "Sélectionnez des pages ou indiquez une plage."); return
            out = self._choose_output(Path(src).stem + "_extrait.pdf")
            if not out: return
            result = pdf_service.extract_pages(src, pages, out, self.password)
            self._emit_done(f"Extraction réussie : {result}")
        except PDFWordProError as exc:
            dialogs.error(self, "Extraction", exc.user_message, str(exc))

    def save_reorder(self) -> None:
        try:
            src = self._require_source()
            order = self._ordered_pages()
            out = self._choose_output(Path(src).stem + "_reordonne.pdf")
            if not out: return
            result = pdf_service.reorder_pages(src, order, out, self.password)
            self._emit_done(f"Réorganisation enregistrée : {result}")
        except PDFWordProError as exc:
            dialogs.error(self, "Réorganisation", exc.user_message, str(exc))

    def rotate_selected(self) -> None:
        try:
            src = self._require_source()
            pages = self._selected_pages()
            if not pages:
                dialogs.warn(self, "Sélection vide", "Sélectionnez des pages à faire pivoter."); return
            degrees = self.rotation_combo.currentData()
            out = self._choose_output(Path(src).stem + "_pivote.pdf")
            if not out: return
            result = pdf_service.rotate_pages(src, pages, degrees, out, self.password)
            self._emit_done(f"Rotation {degrees}° appliquée : {result}")
        except PDFWordProError as exc:
            dialogs.error(self, "Rotation", exc.user_message, str(exc))

    def delete_selected(self) -> None:
        try:
            src = self._require_source()
            pages = self._selected_pages()
            if not pages:
                dialogs.warn(self, "Sélection vide", "Sélectionnez des pages à supprimer."); return
            n = pdf_service.page_count(src, self.password)
            if len(pages) >= n:
                dialogs.warn(self, "Suppression impossible", "Impossible de supprimer toutes les pages."); return
            # Confirmation explicite avant suppression (section 7).
            pretty = ", ".join(str(p + 1) for p in pages)
            if not dialogs.confirm_destructive(
                self,
                f"Supprimer définitivement les pages {pretty} ?\n\n"
                "Le fichier source n'est pas modifié : une nouvelle copie sera créée.",
                title="Confirmer la suppression de pages",
            ):
                return
            out = self._choose_output(Path(src).stem + "_sans_pages.pdf")
            if not out: return
            result = pdf_service.delete_pages(src, pages, out, self.password)
            self._emit_done(f"Pages supprimées dans une copie : {result}")
        except PDFWordProError as exc:
            dialogs.error(self, "Suppression", exc.user_message, str(exc))

    def split_by_ranges(self) -> None:
        try:
            src = self._require_source()
            # Une plage de sortie par élément, séparées par ';' (ex. « 1-3; 4-6; 7-9 »).
            specs = [s.strip() for s in self.split_ranges.text().replace(",", ";").split(";") if s.strip()]
            if not specs:
                dialogs.warn(self, "Plages vides", "Indiquez les plages, ex. 1-3; 4-6; 7-9."); return
            out_dir = dialogs.choose_output_dir(self, "Dossier de destination pour les parties")
            if not out_dir: return
            outputs = pdf_service.split_pdf_by_ranges_string(src, specs, out_dir, name_prefix=Path(src).stem, password=self.password)
            self._emit_done(f"Scission : {len(outputs)} fichier(s) créé(s) dans {out_dir}")
        except PDFWordProError as exc:
            dialogs.error(self, "Scission", exc.user_message, str(exc))

    def split_every_n(self) -> None:
        try:
            src = self._require_source()
            out_dir = dialogs.choose_output_dir(self, "Dossier de destination pour les parties")
            if not out_dir: return
            outputs = pdf_service.split_pdf_every(src, self.split_every.value(), out_dir, name_prefix=Path(src).stem, password=self.password)
            self._emit_done(f"Scission : {len(outputs)} fichier(s) créé(s) dans {out_dir}")
        except PDFWordProError as exc:
            dialogs.error(self, "Scission", exc.user_message, str(exc))

    def _emit_done(self, message: str) -> None:
        self.log_message.emit(message)
        self.operation_done.emit(message)
        dialogs.info(self, "Opération réussie", message)
