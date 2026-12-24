"""Panneau gauche : navigation, documents ouverts, miniatures (section 3.1)."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QListWidget, QListWidgetItem, QVBoxLayout

from config.settings import NAV_ITEMS


class Sidebar(QFrame):
    navigation_selected = Signal(str)
    document_activated = Signal(str)   # chemin du document

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidePanel")
        self.setMinimumWidth(190)
        self.setMaximumWidth(300)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        nav_title = QLabel("NAVIGATION"); nav_title.setObjectName("mutedTitle")
        layout.addWidget(nav_title)
        self.nav_list = QListWidget()
        for name in NAV_ITEMS:
            self.nav_list.addItem(name)
        self.nav_list.currentTextChanged.connect(self.navigation_selected.emit)
        self.nav_list.setCurrentRow(0)
        layout.addWidget(self.nav_list)

        docs_title = QLabel("DOCUMENTS OUVERTS"); docs_title.setObjectName("mutedTitle")
        layout.addWidget(docs_title)
        self.open_docs_list = QListWidget()
        self.open_docs_list.itemDoubleClicked.connect(self._doc_double_clicked)
        layout.addWidget(self.open_docs_list, 1)

        thumbs_title = QLabel("MINIATURES DES PAGES"); thumbs_title.setObjectName("mutedTitle")
        layout.addWidget(thumbs_title)
        self.thumbnails = QListWidget()
        self.thumbnails.setIconSize(QSize(110, 150))
        self.thumbnails.setMinimumHeight(160)
        layout.addWidget(self.thumbnails, 1)

    def _doc_double_clicked(self, item: QListWidgetItem) -> None:
        self.document_activated.emit(item.data(Qt.UserRole) or item.text())

    # -- documents ouverts ----------------------------------------------
    def add_document(self, name: str, path: str) -> None:
        item = QListWidgetItem(name)
        item.setData(Qt.UserRole, path)
        item.setToolTip(path)
        self.open_docs_list.addItem(item)

    def remove_document(self, name: str) -> None:
        for i in range(self.open_docs_list.count() - 1, -1, -1):
            if self.open_docs_list.item(i).text() == name:
                self.open_docs_list.takeItem(i)
                break

    # -- miniatures ------------------------------------------------------
    def set_thumbnails(self, png_pages: list[bytes], labels: list[str] | None = None) -> None:
        self.thumbnails.clear()
        for i, png in enumerate(png_pages):
            image = QImage.fromData(png)
            item = QListWidgetItem(QPixmap.fromImage(image), (labels[i] if labels and i < len(labels) else f"Page {i + 1}"))
            item.setData(Qt.UserRole, i)
            self.thumbnails.addItem(item)

    def clear_thumbnails(self) -> None:
        self.thumbnails.clear()
