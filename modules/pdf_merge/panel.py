"""Panneau de fusion (section 4.2 du rapport).

- ajout de plusieurs PDF par sélection de fichiers OU glisser-déposer ;
- affichage nom + nombre de pages + ordre ;
- monter / descendre / retirer / aperçu ;
- fusion dans l'ordre défini, enregistrement sous un nouveau nom ;
- vérification que le fichier final existe et peut être rouvert (service).
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QVBoxLayout,
)

from interface.ui_base import SidePanel, muted
from services import pdf_service


class MergePanel(SidePanel):
    request_add_files = Signal()
    request_merge = Signal()
    request_preview = Signal(str)   # chemin à prévisualiser

    def __init__(self, parent_window=None):
        super().__init__("Fusion des PDF", parent_window)
        self.parent_window = parent_window

        self.layout.addWidget(muted("Ajoutez les documents (sélection ou glisser-déposer), puis organisez leur ordre avant la fusion."))

        self.files_list = QListWidget()
        self.files_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.files_list.setMinimumHeight(200)
        self.files_list.setAcceptDrops(True)
        self.files_list.itemDoubleClicked.connect(lambda item: self.request_preview.emit(item.data(Qt.UserRole)))
        self.layout.addWidget(self.files_list, 1)

        add_btn = QPushButton("＋ Ajouter des PDF")
        add_btn.clicked.connect(self.request_add_files.emit)
        self.layout.addWidget(add_btn)

        row = QHBoxLayout()
        up_btn = QPushButton("Monter"); down_btn = QPushButton("Descendre"); remove_btn = QPushButton("Retirer")
        up_btn.clicked.connect(lambda: self.move_selected(-1))
        down_btn.clicked.connect(lambda: self.move_selected(1))
        remove_btn.clicked.connect(self.remove_selected)
        row.addWidget(up_btn); row.addWidget(down_btn); row.addWidget(remove_btn)
        self.layout.addLayout(row)

        preview_btn = QPushButton("Aperçu du document sélectionné")
        preview_btn.clicked.connect(self.preview_selected)
        self.layout.addWidget(preview_btn)

        self.preview_check = QCheckBox("Afficher un aperçu avant fusion")
        self.preview_check.setChecked(True)
        self.layout.addWidget(self.preview_check)

        self.merge_btn = QPushButton("Fusionner les documents")
        self.merge_btn.setObjectName("primaryButton")
        self.merge_btn.clicked.connect(self.request_merge.emit)
        self.layout.addWidget(self.merge_btn)

        # Glisser-déposer.
        self.setAcceptDrops(True)

    # ------------------------------------------------------------------
    def add_file(self, path: str, password: str | None = None) -> None:
        path = str(Path(path).resolve())
        existing = [self.files_list.item(i).data(Qt.UserRole) for i in range(self.files_list.count())]
        if path in existing:
            return
        name = Path(path).name
        try:
            pages = pdf_service.page_count(path, password)
            label = f"{name}   —   {pages} page(s)"
        except Exception:  # noqa: BLE001
            pages = 0
            label = f"{name}   —   ⚠ illisible"
        item = QListWidgetItem(label)
        item.setToolTip(path)
        item.setData(Qt.UserRole, path)
        item.setData(Qt.UserRole + 1, pages)
        item.setData(Qt.UserRole + 2, label)   # libellé de base sans numéro d'ordre
        self.files_list.addItem(item)
        self._renumber()

    def _renumber(self) -> None:
        for i in range(self.files_list.count()):
            item = self.files_list.item(i)
            base = item.data(Qt.UserRole + 2) or item.text()
            item.setText(f"{i + 1}. {base}")

    def move_selected(self, direction: int) -> None:
        row = self.files_list.currentRow()
        target = row + direction
        if row < 0 or target < 0 or target >= self.files_list.count():
            return
        item = self.files_list.takeItem(row)
        self.files_list.insertItem(target, item)
        self.files_list.setCurrentRow(target)
        self._renumber()

    def remove_selected(self) -> None:
        for item in self.files_list.selectedItems():
            self.files_list.takeItem(self.files_list.row(item))
        self._renumber()

    def preview_selected(self) -> None:
        item = self.files_list.currentItem()
        if item:
            self.request_preview.emit(item.data(Qt.UserRole))

    def ordered_paths(self) -> list[str]:
        return [self.files_list.item(i).data(Qt.UserRole) for i in range(self.files_list.count())]

    def show_preview_before_merge(self) -> bool:
        return self.preview_check.isChecked()

    # ------------------------------------------------------------------
    def dragEnterEvent(self, event):  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):  # noqa: N802
        for url in event.mimeData().urls():
            p = url.toLocalFile()
            if p.lower().endswith(".pdf"):
                self.add_file(p)
        event.acceptProposedAction()
