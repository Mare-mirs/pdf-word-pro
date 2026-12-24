"""Lecteur PDF : onglet par document, pages, zoom, ajustements, navigation,
miniatures, recherche, propriétés (section 4.1 du rapport).

Le rendu utilise PyMuPDF. Le texte de la page peut être copié (sélection de
texte complète via « Copier le texte de la page »).
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from core.exceptions import PDFError
from services import pdf_service

ZOOM_MIN = 0.25
ZOOM_MAX = 4.0
RENDER_BASE = 1.35  # facteur de base comme dans la version de départ

FIT_WIDTH = "largeur"
FIT_PAGE = "page"
FIT_FREE = "libre"


class PDFViewer(QWidget):
    """Onglet d'un document PDF."""

    page_changed = Signal(int)            # index 0-based
    search_requested = Signal(str)
    info_message = Signal(str)

    # Rendu continu « virtuel » : seules les pages proches de la zone visible
    # sont rendues. Sans cela, ouvrir un PDF de 300 pages rendait les 300 pages
    # en mémoire (lenteur et plantages par saturation mémoire).
    MAX_RENDERED_PAGES = 12
    SCROLL_DEBOUNCE_MS = 90
    # Budget mémoire approximatif pour les pages rendues (pixels RGBA).
    # À fort zoom, une seule page peut peser des dizaines de Mo : on réduit
    # alors le nombre de pages gardées en cache pour éviter la saturation.
    MAX_CACHED_PIXELS = 32_000_000

    def __init__(self, file_path: str, password: str | None = None, parent=None,
                 document=None):
        super().__init__(parent)
        self.file_path = str(file_path)
        self.password = password
        self.doc = document
        self.page_index = 0
        self.zoom = 1.0
        self.fit_mode = FIT_FREE
        self._page_pixmap_base: QPixmap | None = None
        self._highlight_rects: list[tuple[float, float, float, float]] = []
        self._pdf_to_view_scale = RENDER_BASE

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # --- barre de navigation ----------------------------------------
        nav = QHBoxLayout()
        self.first_btn = QPushButton("⏮ Première")
        self.prev_btn = QPushButton("◀ Précédente")
        self.page_spin = QSpinBox(); self.page_spin.setMinimum(1); self.page_spin.setMaximum(1)
        self.page_total_label = QLabel("/ 1")
        self.next_btn = QPushButton("Suivante ▶")
        self.last_btn = QPushButton("Dernière ⏭")
        nav.addWidget(self.first_btn); nav.addWidget(self.prev_btn)
        nav.addWidget(QLabel("Page")); nav.addWidget(self.page_spin); nav.addWidget(self.page_total_label)
        nav.addWidget(self.next_btn); nav.addWidget(self.last_btn)
        nav.addStretch(1)

        self.zoom_out_btn = QPushButton("−")
        self.zoom_label = QLabel("100 %"); self.zoom_label.setMinimumWidth(55); self.zoom_label.setAlignment(Qt.AlignCenter)
        self.zoom_in_btn = QPushButton("+")
        self.fit_width_btn = QPushButton("Ajuster largeur")
        self.fit_page_btn = QPushButton("Ajuster page")
        self.copy_text_btn = QPushButton("Copier le texte de la page")
        self.continuous_btn = QPushButton("Défilement continu"); self.continuous_btn.setCheckable(True)
        for w in (self.zoom_out_btn, self.zoom_label, self.zoom_in_btn, self.fit_width_btn, self.fit_page_btn, self.continuous_btn, self.copy_text_btn):
            nav.addWidget(w)
        root.addLayout(nav)

        # --- zone de rendu ----------------------------------------------
        self.scroll = QScrollArea()
        # widgetResizable(False) : la page garde sa taille réelle et le défilement fonctionne.
        self.scroll.setWidgetResizable(False)
        self.scroll.setAlignment(Qt.AlignCenter)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setMinimumSize(320, 400)  # zone document toujours visible, jamais réduite à rien
        self.page_view = QLabel("Aperçu du document")
        self.page_view.setAlignment(Qt.AlignCenter)
        self.page_view.setMinimumSize(1, 1)
        self.page_view.setScaledContents(False)
        self.page_view.setStyleSheet("background:#e8edf2; color:#52616b;")
        self.scroll.setWidget(self.page_view)
        root.addWidget(self.scroll, 1)

        # --- signaux ----------------------------------------------------
        self.first_btn.clicked.connect(self.first_page)
        self.prev_btn.clicked.connect(self.previous_page)
        self.next_btn.clicked.connect(self.next_page)
        self.last_btn.clicked.connect(self.last_page)
        self.page_spin.valueChanged.connect(self.goto_page)
        self.zoom_in_btn.clicked.connect(lambda: self.change_zoom(1.15))
        self.zoom_out_btn.clicked.connect(lambda: self.change_zoom(1 / 1.15))
        self.fit_width_btn.clicked.connect(self.fit_to_width)
        self.fit_page_btn.clicked.connect(self.fit_to_page)
        self.copy_text_btn.clicked.connect(self.copy_page_text)
        self.continuous_btn.toggled.connect(self.toggle_continuous)

        # Anti-rebond redimensionnement.
        self._resize_timer = QTimer(self); self._resize_timer.setSingleShot(True)
        self._resize_timer.timeout.connect(self._on_resize_timeout)
        # Défilement continu : rendu progressif à la demande.
        self.continuous = True  # défilement continu par défaut (comme un vrai lecteur PDF)
        self._single_widget = self.page_view
        self._cont_widget = None
        self._cont_layout = None
        self._cont_labels: list[QLabel] = []
        self._page_points: list[tuple[float, float]] = []
        self._rendered_order: list[int] = []
        self._page_pixmap_cache: dict[int, QPixmap] = {}
        self._max_cached_pages = self.MAX_RENDERED_PAGES
        self._cont_scroll_timer = QTimer(self); self._cont_scroll_timer.setSingleShot(True)
        self._cont_scroll_timer.timeout.connect(self._refresh_visible_cont)
        self.scroll.verticalScrollBar().valueChanged.connect(self._on_scroll)

        self.load_document()

    # ------------------------------------------------------------------
    def load_document(self):
        if self.doc is None:
            try:
                self.doc = pdf_service.open_pdf(self.file_path, self.password)
            except PDFError as exc:
                self.page_view.setText(f"Impossible d'afficher ce PDF.\n\n{exc.user_message}\n{exc}")
                return
            except Exception as exc:  # noqa: BLE001
                self.page_view.setText(f"Impossible d'afficher ce PDF.\n\n{exc}")
                return
        self._finish_loading()

    def _finish_loading(self):
        """Prépare le lecteur une fois le document disponible (une seule fois)."""
        if not self.doc:
            return
        n = self.doc.page_count
        self.page_spin.setMaximum(max(1, n))
        self.page_total_label.setText(f"/ {n}")
        # Tailles des pages : load_page().rect est très bon marché (quelques
        # dizaines de ms pour 300 pages) et évite de rendre toutes les pages.
        self._page_points = []
        for i in range(n):
            try:
                page = self.doc.load_page(i)
                rect = page.rect
                w, h = float(rect.width), float(rect.height)
                if page.rotation in (90, 270):
                    w, h = h, w
                self._page_points.append((w, h))
            except Exception:  # noqa: BLE001
                self._page_points.append((595.0, 842.0))
        self.continuous_btn.blockSignals(True); self.continuous_btn.setChecked(self.continuous); self.continuous_btn.blockSignals(False)
        if self.continuous:
            self.render_continuous()
        else:
            self.render_page()

    # ------------------------------------------------------------------
    def render_page(self):
        if not self.doc or self.doc.page_count == 0:
            return
        self.page_index = max(0, min(self.page_index, self.doc.page_count - 1))
        zoom = RENDER_BASE * self.zoom
        png = pdf_service.render_page_from_doc(self.doc, self.page_index, zoom=zoom)
        image = QImage.fromData(png)
        base = QPixmap.fromImage(image)
        self._page_pixmap_base = base
        self._pdf_to_view_scale = zoom
        pixmap = self._apply_highlights(base)
        self.page_view.setPixmap(pixmap)
        self.page_view.adjustSize()
        self.page_spin.blockSignals(True); self.page_spin.setValue(self.page_index + 1); self.page_spin.blockSignals(False)
        self.zoom_label.setText(f"{int(self.zoom * 100)} %")
        self.page_changed.emit(self.page_index)

    def _apply_highlights(self, base: QPixmap, scale: float | None = None) -> QPixmap:
        if not self._highlight_rects:
            return base
        pixmap = base.copy()
        painter = QPainter(pixmap)
        pen = QPen(Qt.GlobalColor.red); pen.setWidth(2)
        painter.setPen(pen); painter.setBrush(Qt.NoBrush)
        scale = self._pdf_to_view_scale if scale is None else scale
        for (x0, y0, x1, y1) in self._highlight_rects:
            painter.drawRect(int(x0 * scale), int(y0 * scale), int((x1 - x0) * scale), int((y1 - y0) * scale))
        painter.end()
        return pixmap

    # ------------------------------------------------------------------
    # Navigation (section 4.1) : première / précédente / suivante / page indiquée / dernière
    def first_page(self): self.page_index = 0; self._navigate()
    def last_page(self):
        if self.doc: self.page_index = self.doc.page_count - 1; self._navigate()
    def previous_page(self): self.page_index -= 1; self._navigate()
    def next_page(self): self.page_index += 1; self._navigate()
    def goto_page(self, number: int):
        self.page_index = max(0, number - 1); self._navigate()

    def _navigate(self):
        """Navigation : défile jusqu'à la page (mode continu) ou re-rend la page."""
        if self.doc:
            self.page_index = max(0, min(self.page_index, self.doc.page_count - 1))
        self.page_spin.blockSignals(True); self.page_spin.setValue(self.page_index + 1); self.page_spin.blockSignals(False)
        self.page_changed.emit(self.page_index)
        if self.continuous:
            self._scroll_to_page(self.page_index)
        else:
            self.render_page()

    def _scroll_to_page(self, index: int):
        if not self._cont_widget or not self._cont_labels:
            return
        if 0 <= index < len(self._cont_labels):
            self.scroll.ensureWidgetVisible(self._cont_labels[index])
            self._refresh_visible_cont()

    # ------------------------------------------------------------------
    # Zoom : avant/arrière, ajustement page / largeur
    def change_zoom(self, factor: float):
        self.fit_mode = FIT_FREE
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, self.zoom * factor))
        self._rerender()

    def set_zoom(self, zoom: float):
        self.fit_mode = FIT_FREE
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, zoom))
        self._rerender()

    def _rerender(self):
        if self.continuous:
            self.render_continuous(rescale=True)
        else:
            self.render_page()

    def fit_to_width(self):
        if not self.doc: return
        self.fit_mode = FIT_WIDTH
        page = self.doc.load_page(self.page_index)
        available = max(50, self.scroll.viewport().width() - 30)
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, available / (page.rect.width * RENDER_BASE)))
        self._rerender()

    def fit_to_page(self):
        if not self.doc: return
        self.fit_mode = FIT_PAGE
        page = self.doc.load_page(self.page_index)
        avail_w = max(50, self.scroll.viewport().width() - 30)
        avail_h = max(50, self.scroll.viewport().height() - 30)
        zoom_w = avail_w / (page.rect.width * RENDER_BASE)
        zoom_h = avail_h / (page.rect.height * RENDER_BASE)
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, min(zoom_w, zoom_h)))
        self._rerender()

    # ------------------------------------------------------------------
    # Recherche (section 4.8)
    def _invalidate_page(self, index: int):
        """Force le nouveau rendu d'une page (surbrillance modifiée)."""
        self._page_pixmap_cache.pop(index, None)
        if index in self._rendered_order:
            self._rendered_order.remove(index)
        if 0 <= index < len(self._cont_labels):
            self._cont_labels[index].clear()

    def set_highlights(self, page_index: int, rects: list[tuple[float, float, float, float]]):
        self.page_index = max(0, page_index)
        self._highlight_rects = rects
        if self.continuous:
            self._invalidate_page(self.page_index)
            self._scroll_to_page(self.page_index)
            self._refresh_visible_cont()
        else:
            self.render_page()

    def clear_highlights(self):
        self._highlight_rects = []
        if self.continuous:
            self._invalidate_page(self.page_index)
            self._refresh_visible_cont()
        else:
            self.render_page()

    def search(self, needle: str) -> list[pdf_service.SearchHit]:
        if not self.doc: return []
        return pdf_service.search_in_doc(self.doc, needle)

    # ------------------------------------------------------------------
    def page_text(self) -> str:
        if not self.doc: return ""
        return self.doc.load_page(self.page_index).get_text()

    def copy_page_text(self):
        QGuiApplication.clipboard().setText(self.page_text())
        self.info_message.emit("Texte de la page copié dans le presse-papiers.")

    def properties(self) -> pdf_service.DocumentInfo:
        return pdf_service.document_info(self.file_path, self.password)

    def page_count(self) -> int:
        return self.doc.page_count if self.doc else 0

    def close_document(self):
        self._cont_scroll_timer.stop()
        self._resize_timer.stop()
        self._page_pixmap_cache.clear()
        self._rendered_order = []
        self._highlight_rects = []
        for label in self._cont_labels:
            try:
                label.clear()
            except Exception:  # noqa: BLE001
                pass
        self._cont_labels = []
        self._cont_widget = None
        self._cont_layout = None
        if self.doc is not None:
            try: self.doc.close()
            except Exception: pass  # noqa: BLE001
            self.doc = None

    def resizeEvent(self, event):  # noqa: N802 - Qt API
        super().resizeEvent(event)
        # Anti-rebond : ne pas re-rendre à chaque pixel pendant le redimensionnement.
        if self.fit_mode in (FIT_WIDTH, FIT_PAGE):
            self._resize_timer.start(150)

    def _on_resize_timeout(self):
        if self.fit_mode == FIT_WIDTH:
            self.fit_to_width()
        elif self.fit_mode == FIT_PAGE:
            self.fit_to_page()

    # ------------------------------------------------------------------
    # Défilement continu : pages empilées, rendu à la demande (mémoire bornée)
    def _detach_scroll_widget(self, keep):
        """Retire le widget courant de la zone de défilement sans le détruire
        s'il s'agit de ``keep`` ; sinon il sera détruit proprement."""
        old = self.scroll.takeWidget()
        if old is not None and old is not keep:
            old.deleteLater()

    def toggle_continuous(self, checked: bool):
        self.continuous = checked
        self._cont_scroll_timer.stop()
        if checked:
            self.render_continuous()
        else:
            self._detach_scroll_widget(keep=self._single_widget)
            self.scroll.setWidget(self._single_widget)
            self._cont_widget = None
            self._cont_layout = None
            self._cont_labels = []
            self._rendered_order = []
            self.render_page()

    def render_continuous(self, rescale: bool = False):
        if not self.doc or self.doc.page_count == 0:
            return
        self._cont_scroll_timer.stop()
        self._detach_scroll_widget(keep=None)
        cont = QWidget()
        cont.setStyleSheet("QLabel { background:#e8edf2; }")
        layout = QVBoxLayout(cont)
        layout.setSpacing(12)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self._cont_widget = cont
        self._cont_layout = layout
        self._page_pixmap_cache: dict[int, QPixmap] = {}
        self._rendered_order = []
        zoom = RENDER_BASE * self.zoom
        self._pdf_to_view_scale = zoom
        n = self.doc.page_count
        # Nombre de pages gardées en mémoire selon le zoom (budget pixels).
        try:
            w0, h0 = self._page_points[0] if self._page_points else (595.0, 842.0)
            page_pixels = max(1, int(w0 * zoom) * int(h0 * zoom))
            self._max_cached_pages = max(
                2, min(self.MAX_RENDERED_PAGES, self.MAX_CACHED_PIXELS // page_pixels)
            )
        except Exception:  # noqa: BLE001
            self._max_cached_pages = self.MAX_RENDERED_PAGES
        labels: list[QLabel] = []
        for i in range(n):
            w, h = self._page_points[i] if i < len(self._page_points) else (595.0, 842.0)
            lab = QLabel()
            lab.setAlignment(Qt.AlignCenter)
            lab.setFixedSize(max(1, int(w * zoom)), max(1, int(h * zoom)))
            layout.addWidget(lab, 0, Qt.AlignHCenter)
            labels.append(lab)
        layout.addStretch(1)
        self._cont_labels = labels
        self.scroll.setWidget(cont)
        layout.activate()
        cont.adjustSize()
        self._refresh_visible_cont()
        if 0 <= self.page_index < n:
            self._scroll_to_page(self.page_index)

    # -- défilement : rafraîchissement différé des pages visibles --------
    def _on_scroll(self, _value: int):
        if self.continuous and self._cont_labels:
            self._update_page_from_scroll()
            self._cont_scroll_timer.start(self.SCROLL_DEBOUNCE_MS)

    def _update_page_from_scroll(self):
        if not self._cont_labels:
            return
        viewport = self.scroll.viewport()
        center_y = viewport.rect().center().y()
        point = self._cont_widget.mapFrom(viewport, QPoint(0, center_y))
        # Recherche dichotomique : les libellés sont empilés verticalement dans
        # l'ordre des pages. Évite de parcourir des milliers de pages à chaque
        # mouvement de molette.
        labels = self._cont_labels
        lo, hi = 0, len(labels) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            geo = labels[mid].geometry()
            if point.y() > geo.center().y():
                lo = mid + 1
            else:
                hi = mid
        best = lo
        if best != self.page_index:
            self.page_index = best
            self.page_spin.blockSignals(True)
            self.page_spin.setValue(best + 1)
            self.page_spin.blockSignals(False)
            self.page_changed.emit(best)

    def _visible_range(self, zone: QRect) -> tuple[int, int]:
        """Indices des pages intersectant ``zone`` (recherche dichotomique)."""
        labels = self._cont_labels
        if not labels:
            return 0, 0
        lo, hi = 0, len(labels) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if labels[mid].geometry().bottom() < zone.top():
                lo = mid + 1
            else:
                hi = mid
        first = lo
        lo, hi = first, len(labels) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if labels[mid].geometry().top() > zone.bottom():
                hi = mid - 1
            else:
                lo = mid
        return first, lo

    def _refresh_visible_cont(self):
        """Rend uniquement les pages proches de la zone visible."""
        if not self.continuous or not self._cont_labels or not self.doc:
            return
        viewport = self.scroll.viewport()
        vp = viewport.rect()
        top_left = self._cont_widget.mapFrom(viewport, QPoint(0, 0))
        visible = QRect(top_left, vp.size())
        margin = max(120, vp.height())
        zone = visible.adjusted(0, -margin, 0, margin)
        first, last = self._visible_range(zone)
        targets = [i for i in range(first, last + 1)
                   if self._cont_labels[i].geometry().intersects(zone)]
        if len(targets) > self._max_cached_pages:
            center = visible.center().y()
            targets.sort(key=lambda i: abs(self._cont_labels[i].geometry().center().y() - center))
            targets = targets[:self._max_cached_pages]
            targets.sort()
        target_set = set(targets)
        # Évincer les pages rendues devenues inutiles (mémoire bornée).
        for index in list(self._rendered_order):
            if index in target_set:
                continue
            if len(self._rendered_order) <= self._max_cached_pages:
                break
            pix = self._page_pixmap_cache.pop(index, None)
            self._rendered_order.remove(index)
            if pix is not None and index < len(self._cont_labels):
                self._cont_labels[index].clear()  # libère le pixmap affiché
        for index in targets:
            if index in self._page_pixmap_cache:
                if index < len(self._cont_labels) and self._cont_labels[index].pixmap().isNull():
                    self._cont_labels[index].setPixmap(self._page_pixmap_cache[index])
                continue
            try:
                png = pdf_service.render_page_from_doc(self.doc, index, zoom=self._pdf_to_view_scale)
                pixmap = QPixmap.fromImage(QImage.fromData(png))
                if index == self.page_index and self._highlight_rects:
                    pixmap = self._apply_highlights(pixmap, scale=self._pdf_to_view_scale)
            except Exception:  # noqa: BLE001 - une page illisible ne bloque pas le reste
                continue
            self._page_pixmap_cache[index] = pixmap
            self._rendered_order.append(index)
            self._cont_labels[index].setPixmap(pixmap)
        self.scroll.verticalScrollBar().setEnabled(True)

