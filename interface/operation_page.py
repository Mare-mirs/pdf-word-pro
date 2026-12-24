"""Page d'opération pleine largeur — Design M.M.

Structure :
    ┌─────────────────────────────────────────────────────────┐
    │  🏠 Accueil  │ ★ Nouvelles fonctionnalités │ Thème      │  ← TopNavBar
    │  [barre tricolore Bénin 5 px]                           │
    ├─────────────────────────────────────────────────────────┤
    │  [bandeau coloré 56 px]  : Titre de l'outil             │
    │  [barre tricolore Bénin 4 px]                           │
    ├─────────────────────────────────────────────────────────┤
    │                                                         │
    │            Widget du module — centré max 1200 px        │
    │                                                         │
    └─────────────────────────────────────────────────────────┘

Police : Times New Roman (M.M).
Contenu centré horizontalement avec largeur maximale de 1200 px.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

_FONT = "Times New Roman"


class OperationPage(QWidget):
    """Page d'opération pleine largeur avec TopNavBar et contenu centré."""

    back_requested   = Signal()
    module_requested = Signal(str)
    theme_requested  = Signal(str)

    def __init__(self, title: str = "", color: str = "#2563eb",
                 content_widget: QWidget | None = None, parent=None):
        super().__init__(parent)
        self._color = color

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── TopNavBar globale ─────────────────────────────────────────────────
        # Import ici pour éviter la circularité avec main_window
        from interface.top_nav import TopNavBar
        self._nav = TopNavBar()
        self._nav.home_requested.connect(self.back_requested.emit)
        self._nav.module_requested.connect(self.module_requested.emit)
        self._nav.theme_requested.connect(self.theme_requested.emit)
        root.addWidget(self._nav)

        # ── Bandeau coloré de l'outil ─────────────────────────────────────────
        banner = QFrame()
        banner.setObjectName("opBanner")
        self._banner = banner
        banner.setFixedHeight(56)

        banner_lay = QHBoxLayout(banner)
        banner_lay.setContentsMargins(28, 0, 28, 0)
        banner_lay.setSpacing(0)

        # Titre de l'outil (centré dans le bandeau)
        title_lbl = QLabel(title)
        self._title_lbl = title_lbl
        title_lbl.setObjectName("opTitle")
        title_lbl.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        banner_lay.addWidget(title_lbl)
        banner_lay.addStretch(1)

        root.addWidget(banner)

        # ── Barre tricolore fine sous le bandeau ──────────────────────────────
        root.addWidget(self._tricolor(4))

        # ── Zone de contenu scrollable centré ─────────────────────────────────
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self._scroll = scroll

        # Wrapper externe : fond de page
        outer_wrapper = QWidget()
        outer_wrapper.setObjectName("opOuterWrapper")
        outer_lay = QVBoxLayout(outer_wrapper)
        outer_lay.setContentsMargins(0, 0, 0, 0)
        outer_lay.setSpacing(0)

        # Conteneur centré avec largeur max 1200 px
        center_row = QHBoxLayout()
        center_row.setContentsMargins(0, 0, 0, 0)
        center_row.setSpacing(0)

        wrapper = QWidget()
        wrapper.setObjectName("opWrapper")
        wrapper.setMaximumWidth(1200)
        wrapper.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        wrap_lay = QVBoxLayout(wrapper)
        wrap_lay.setContentsMargins(32, 24, 32, 32)
        wrap_lay.setSpacing(0)
        self._wrapper = wrapper
        self._wrap_lay = wrap_lay

        center_row.addStretch(1)
        center_row.addWidget(wrapper, 10)
        center_row.addStretch(1)

        outer_lay.addLayout(center_row)
        outer_lay.addStretch(1)

        self._content: QWidget | None = None
        if content_widget is not None:
            self.set_content(content_widget)

        scroll.setWidget(outer_wrapper)
        root.addWidget(scroll, 1)

        # Appliquer la couleur initiale
        self.set_color(color)

    # ── API publique ──────────────────────────────────────────────────────────

    def set_title(self, title: str) -> None:
        self._title_lbl.setText(title)

    def set_color(self, color: str) -> None:
        self._color = color
        self._banner.setStyleSheet(
            f"QFrame#opBanner {{"
            f"  background: {color};"
            f"  border: none;"
            f"}}"
        )

    def set_content(self, content_widget: QWidget) -> None:
        """Remplace le widget affiché sans détruire le précédent (conservé vivant)."""
        if content_widget is self._content:
            return
        old = self._content
        if old is not None:
            self._wrap_lay.removeWidget(old)
            old.hide()
        content_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._wrap_lay.addWidget(content_widget)
        content_widget.show()
        self._content = content_widget

    def set_theme(self, theme: str) -> None:
        """Propage le thème à la TopNavBar."""
        self._nav.set_theme(theme)

    # ── Helpers ───────────────────────────────────────────────────────────────
    @staticmethod
    def _tricolor(height: int = 4) -> QFrame:
        """Barre tricolore Bénin vert/jaune/rouge."""
        bar = QFrame()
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

    @staticmethod
    def _darken(hex_color: str) -> str:
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        f = 0.80
        return f"#{int(r*f):02x}{int(g*f):02x}{int(b*f):02x}"
