"""Éditeur PDF avancé — fonctionnalité Pro ✦

Fonctionnalités :
  • Éditeur de métadonnées (Titre, Auteur, Sujet, Mots-clés, Créateur, Producteur)
  • En-têtes et pieds de page personnalisables (texte, numéro, date, logo)
  • Tampon / cachet (texte configurable : APPROUVÉ, CONFIDENTIEL, BROUILLON…)
  • Renumérotation avancée des pages (préfixe, suffixe, style romain/arabe, offset)
  • Ajout de liens hypertextes sur une plage de pages
  • Application à toutes les pages ou à une plage précise
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox,
    QStackedWidget, QTabWidget, QVBoxLayout, QWidget,
)

from core.task_manager import BackgroundTask
from interface import dialogs
from interface.premium_banner import PremiumGate

_FONT = "Times New Roman"


class PdfEditorPanel(QWidget):
    """Éditeur PDF avancé (métadonnées, en-têtes, tampons) — Pro uniquement."""

    log_message      = Signal(str)
    progress_changed = Signal(int, str)
    finished_path    = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        gate = PremiumGate(
            "Éditeur PDF avancé",
            "Modifiez les métadonnées, ajoutez des en-têtes/pieds de page,<br>"
            "apposez des tampons et renumérotez les pages selon vos besoins.",
        )
        if gate.is_locked():
            root.addWidget(gate)
            gate.unlock_requested.connect(self._rebuild)
            return
        self._build_ui(root)

    def _rebuild(self):
        from core.license import license_info
        while self.layout().count():
            item = self.layout().takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if license_info().can_use_premium():
            self._build_ui(self.layout())

    def _build_ui(self, root):
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(20, 16, 20, 20)
        lay.setSpacing(14)

        title = QLabel("✦  Éditeur PDF avancé")
        title.setObjectName("panelTitle")
        lay.addWidget(title)

        # Sélection source + sortie
        io_grp = QGroupBox("Fichiers")
        io_lay = QFormLayout(io_grp)
        self._src_lbl = QLabel("Aucun fichier sélectionné")
        self._src_lbl.setObjectName("muted")
        choose_btn = QPushButton("Choisir un PDF…")
        choose_btn.clicked.connect(self._choose_src)
        self._out_lbl = QLabel("Même dossier que la source (_edite.pdf)")
        self._out_lbl.setObjectName("muted")
        out_btn = QPushButton("Enregistrer sous…")
        out_btn.clicked.connect(self._choose_out)
        src_row = QHBoxLayout(); src_row.addWidget(self._src_lbl, 1); src_row.addWidget(choose_btn)
        out_row = QHBoxLayout(); out_row.addWidget(self._out_lbl, 1); out_row.addWidget(out_btn)
        src_w = QWidget(); src_w.setLayout(src_row)
        out_w = QWidget(); out_w.setLayout(out_row)
        io_lay.addRow("Source :", src_w)
        io_lay.addRow("Sortie :",  out_w)
        lay.addWidget(io_grp)

        # Onglets d'édition
        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_meta_tab(),    "📋  Métadonnées")
        self._tabs.addTab(self._build_header_tab(),  "📄  En-têtes / Pieds")
        self._tabs.addTab(self._build_stamp_tab(),   "🔖  Tampon")
        self._tabs.addTab(self._build_pagenums_tab(),"🔢  Numérotation")
        lay.addWidget(self._tabs, 1)

        # Bouton appliquer
        btn_row = QHBoxLayout()
        self._run_btn = QPushButton("✍  Appliquer les modifications")
        self._run_btn.setObjectName("primaryButton"); self._run_btn.setFixedHeight(44)
        self._run_btn.clicked.connect(self._run)
        btn_row.addWidget(self._run_btn)
        lay.addLayout(btn_row)

        root.addWidget(inner)
        self._src_path: str | None = None
        self._out_path: str | None = None
        self._task: BackgroundTask | None = None

    # ── Onglet Métadonnées ────────────────────────────────────────────────────

    def _build_meta_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w); lay.setContentsMargins(12, 12, 12, 12)
        grp = QGroupBox("Métadonnées du document PDF")
        form = QFormLayout(grp)
        self._meta_title    = QLineEdit(); self._meta_title.setPlaceholderText("Titre du document")
        self._meta_author   = QLineEdit(); self._meta_author.setPlaceholderText("Auteur")
        self._meta_subject  = QLineEdit(); self._meta_subject.setPlaceholderText("Sujet / Objet")
        self._meta_keywords = QLineEdit(); self._meta_keywords.setPlaceholderText("Mots-clés séparés par des virgules")
        self._meta_creator  = QLineEdit(); self._meta_creator.setPlaceholderText("Application créatrice")
        self._meta_producer = QLineEdit(); self._meta_producer.setPlaceholderText("Producteur PDF")
        form.addRow("Titre :",      self._meta_title)
        form.addRow("Auteur :",     self._meta_author)
        form.addRow("Sujet :",      self._meta_subject)
        form.addRow("Mots-clés :",  self._meta_keywords)
        form.addRow("Créateur :",   self._meta_creator)
        form.addRow("Producteur :", self._meta_producer)

        load_btn = QPushButton("📥  Charger les métadonnées existantes")
        load_btn.clicked.connect(self._load_meta)
        lay.addWidget(load_btn)
        lay.addWidget(grp)
        lay.addStretch(1)
        return w

    def _load_meta(self):
        if not self._src_path:
            dialogs.warn(self, "Source manquante", "Choisissez un PDF d'abord."); return
        try:
            from services import pdf_service
            doc = pdf_service.open_pdf(self._src_path)
            meta = doc.metadata or {}
            doc.close()
            self._meta_title.setText(meta.get("title", ""))
            self._meta_author.setText(meta.get("author", ""))
            self._meta_subject.setText(meta.get("subject", ""))
            self._meta_keywords.setText(meta.get("keywords", ""))
            self._meta_creator.setText(meta.get("creator", ""))
            self._meta_producer.setText(meta.get("producer", ""))
        except Exception as exc:
            dialogs.error(self, "Chargement", str(exc))

    # ── Onglet En-têtes / Pieds de page ──────────────────────────────────────

    def _build_header_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w); lay.setContentsMargins(12, 12, 12, 12); lay.setSpacing(10)
        help_lbl = QLabel(
            "Variables disponibles : {page} = numéro de page, {total} = total pages, "
            "{date} = date du jour, {title} = titre du document."
        )
        help_lbl.setWordWrap(True); help_lbl.setObjectName("muted")
        lay.addWidget(help_lbl)

        hdr_grp = QGroupBox("En-tête")
        h_form = QFormLayout(hdr_grp)
        self._hdr_left   = QLineEdit(); self._hdr_left.setPlaceholderText("{title}")
        self._hdr_center = QLineEdit(); self._hdr_center.setPlaceholderText("")
        self._hdr_right  = QLineEdit(); self._hdr_right.setPlaceholderText("{date}")
        self._hdr_size   = QSpinBox(); self._hdr_size.setRange(6, 20); self._hdr_size.setValue(9)
        self._hdr_enabled = QCheckBox("Activer l'en-tête"); self._hdr_enabled.setChecked(True)
        h_form.addRow("",         self._hdr_enabled)
        h_form.addRow("Gauche :", self._hdr_left)
        h_form.addRow("Centre :", self._hdr_center)
        h_form.addRow("Droite :", self._hdr_right)
        h_form.addRow("Taille :", self._hdr_size)
        lay.addWidget(hdr_grp)

        ftr_grp = QGroupBox("Pied de page")
        f_form = QFormLayout(ftr_grp)
        self._ftr_left   = QLineEdit(); self._ftr_left.setPlaceholderText("")
        self._ftr_center = QLineEdit("{page} / {total}"); self._ftr_center.setText("{page} / {total}")
        self._ftr_right  = QLineEdit(); self._ftr_right.setPlaceholderText("{date}")
        self._ftr_size   = QSpinBox(); self._ftr_size.setRange(6, 20); self._ftr_size.setValue(9)
        self._ftr_enabled = QCheckBox("Activer le pied de page"); self._ftr_enabled.setChecked(True)
        f_form.addRow("",         self._ftr_enabled)
        f_form.addRow("Gauche :", self._ftr_left)
        f_form.addRow("Centre :", self._ftr_center)
        f_form.addRow("Droite :", self._ftr_right)
        f_form.addRow("Taille :", self._ftr_size)
        lay.addWidget(ftr_grp)
        lay.addStretch(1)
        return w

    # ── Onglet Tampon ─────────────────────────────────────────────────────────

    def _build_stamp_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w); lay.setContentsMargins(12, 12, 12, 12); lay.setSpacing(10)
        grp = QGroupBox("Tampon / Cachet")
        form = QFormLayout(grp)
        self._stamp_text = QComboBox(); self._stamp_text.setEditable(True)
        self._stamp_text.addItems([
            "APPROUVÉ", "CONFIDENTIEL", "BROUILLON", "COPIE",
            "ANNULÉ", "ARCHIVÉ", "À VALIDER", "NE PAS DIFFUSER",
        ])
        self._stamp_color = QComboBox()
        self._stamp_color.addItems(["Rouge", "Bleu marine", "Vert", "Orange", "Gris", "Noir"])
        self._stamp_opacity = QDoubleSpinBox(); self._stamp_opacity.setRange(0.05, 1.0)
        self._stamp_opacity.setValue(0.25); self._stamp_opacity.setSingleStep(0.05)
        self._stamp_size = QSpinBox(); self._stamp_size.setRange(12, 150); self._stamp_size.setValue(60)
        self._stamp_pos = QComboBox()
        self._stamp_pos.addItems(["diagonale", "centre", "haut-gauche", "haut-droite",
                                   "bas-gauche", "bas-droite"])
        self._stamp_pages = QLineEdit(); self._stamp_pages.setPlaceholderText("vide = toutes, ex. 1-3,5")
        self._stamp_enabled = QCheckBox("Activer le tampon"); self._stamp_enabled.setChecked(True)
        form.addRow("",           self._stamp_enabled)
        form.addRow("Texte :",    self._stamp_text)
        form.addRow("Couleur :",  self._stamp_color)
        form.addRow("Opacité :",  self._stamp_opacity)
        form.addRow("Taille :",   self._stamp_size)
        form.addRow("Position :", self._stamp_pos)
        form.addRow("Pages :",    self._stamp_pages)
        lay.addWidget(grp)
        lay.addStretch(1)
        return w

    # ── Onglet Numérotation avancée ───────────────────────────────────────────

    def _build_pagenums_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w); lay.setContentsMargins(12, 12, 12, 12); lay.setSpacing(10)
        grp = QGroupBox("Numérotation avancée des pages")
        form = QFormLayout(grp)
        self._pn_start  = QSpinBox(); self._pn_start.setRange(0, 9999); self._pn_start.setValue(1)
        self._pn_style  = QComboBox(); self._pn_style.addItems(["Chiffres arabes (1, 2, 3…)", "Chiffres romains (i, ii, iii…)", "Lettres (a, b, c…)"])
        self._pn_prefix = QLineEdit(); self._pn_prefix.setPlaceholderText("Ex. : § ou p.")
        self._pn_suffix = QLineEdit(); self._pn_suffix.setPlaceholderText("Ex. : /total")
        self._pn_pos    = QComboBox(); self._pn_pos.addItems(["bas-centre", "bas-droite", "bas-gauche", "haut-centre"])
        self._pn_size   = QSpinBox(); self._pn_size.setRange(6, 20); self._pn_size.setValue(9)
        self._pn_skip_first = QCheckBox("Ne pas numéroter la première page (page de garde)")
        self._pn_enabled = QCheckBox("Activer la numérotation avancée"); self._pn_enabled.setChecked(True)
        form.addRow("",              self._pn_enabled)
        form.addRow("Premier n° :",  self._pn_start)
        form.addRow("Style :",       self._pn_style)
        form.addRow("Préfixe :",     self._pn_prefix)
        form.addRow("Suffixe :",     self._pn_suffix)
        form.addRow("Position :",    self._pn_pos)
        form.addRow("Taille :",      self._pn_size)
        form.addRow("",              self._pn_skip_first)
        lay.addWidget(grp)
        lay.addStretch(1)
        return w

    # ── Sélection fichiers ────────────────────────────────────────────────────

    def set_source(self, path: str):
        self._src_path = str(Path(path).resolve())
        self._src_lbl.setText(Path(path).name)
        self._out_path = None
        stem = Path(path).stem
        self._out_lbl.setText(f"{stem}_edite.pdf  (même dossier)")

    def _choose_src(self):
        p = dialogs.choose_open_pdf(self, "Choisir un PDF")
        if p: self.set_source(p)

    def _choose_out(self):
        p = dialogs.choose_save_pdf(self, "Enregistrer sous…", "document_edite.pdf")
        if p:
            self._out_path = p
            self._out_lbl.setText(Path(p).name)

    # ── Exécution ─────────────────────────────────────────────────────────────

    def _run(self):
        if not self._src_path:
            dialogs.warn(self, "Source manquante", "Choisissez un PDF."); return
        out = self._out_path or str(Path(self._src_path).with_name(
            Path(self._src_path).stem + "_edite.pdf"))
        if not dialogs.confirm_overwrite(self, out): return

        # Collecter tous les paramètres
        params = {
            "meta": {
                "title":    self._meta_title.text().strip(),
                "author":   self._meta_author.text().strip(),
                "subject":  self._meta_subject.text().strip(),
                "keywords": self._meta_keywords.text().strip(),
                "creator":  self._meta_creator.text().strip(),
                "producer": self._meta_producer.text().strip(),
            },
            "header": {
                "enabled": self._hdr_enabled.isChecked(),
                "left": self._hdr_left.text(), "center": self._hdr_center.text(),
                "right": self._hdr_right.text(), "size": self._hdr_size.value(),
            },
            "footer": {
                "enabled": self._ftr_enabled.isChecked(),
                "left": self._ftr_left.text(), "center": self._ftr_center.text(),
                "right": self._ftr_right.text(), "size": self._ftr_size.value(),
            },
            "stamp": {
                "enabled":  self._stamp_enabled.isChecked(),
                "text":     self._stamp_text.currentText(),
                "color":    self._stamp_color.currentText(),
                "opacity":  self._stamp_opacity.value(),
                "size":     self._stamp_size.value(),
                "position": self._stamp_pos.currentText(),
                "pages":    self._stamp_pages.text().strip(),
            },
            "pagenum": {
                "enabled":    self._pn_enabled.isChecked(),
                "start":      self._pn_start.value(),
                "style":      self._pn_style.currentIndex(),
                "prefix":     self._pn_prefix.text(),
                "suffix":     self._pn_suffix.text(),
                "position":   self._pn_pos.currentText(),
                "size":       self._pn_size.value(),
                "skip_first": self._pn_skip_first.isChecked(),
            },
        }
        self._run_btn.setEnabled(False)
        task = BackgroundTask(self._edit_job, src=self._src_path, out=out, params=params,
                              name="Édition PDF avancée")
        self._task = task
        task.signals.result.connect(self._on_result)
        task.signals.error.connect(lambda u, d: (dialogs.error(self, "Édition", u, d),
                                                  self._run_btn.setEnabled(True)))
        task.signals.finished.connect(lambda: self._run_btn.setEnabled(True))
        task.start()

    @staticmethod
    def _edit_job(progress, check_cancelled, *, src, out, params):
        import pymupdf as fitz
        from datetime import date as _date
        progress(5, "Ouverture…")
        doc = fitz.open(src)
        total = doc.page_count

        # ── Métadonnées ────────────────────────────────────────────────────
        meta = {k: v for k, v in params["meta"].items() if v}
        if meta:
            doc.set_metadata(meta)

        # ── Couleurs des tampons ────────────────────────────────────────────
        stamp_colors = {
            "Rouge":       (0.80, 0.08, 0.08),
            "Bleu marine": (0.08, 0.15, 0.55),
            "Vert":        (0.05, 0.50, 0.15),
            "Orange":      (0.85, 0.40, 0.00),
            "Gris":        (0.45, 0.45, 0.45),
            "Noir":        (0.00, 0.00, 0.00),
        }

        def roman(n):
            vals = [(1000,"M"),(900,"CM"),(500,"D"),(400,"CD"),(100,"C"),(90,"XC"),
                    (50,"L"),(40,"XL"),(10,"X"),(9,"IX"),(5,"V"),(4,"IV"),(1,"I")]
            r = ""
            for v, s in vals:
                while n >= v:
                    r += s; n -= v
            return r.lower()

        def letter(n):
            letters = "abcdefghijklmnopqrstuvwxyz"
            if n <= 26: return letters[n-1]
            return letters[(n-1)//26-1] + letters[(n-1)%26]

        today_str = _date.today().strftime("%d/%m/%Y")

        # Plages de pages pour le tampon
        stamp_pages: set[int] | None = None
        if params["stamp"]["pages"]:
            try:
                from services import pdf_service
                stamp_pages = set(pdf_service.parse_page_ranges(params["stamp"]["pages"], total))
            except Exception:
                stamp_pages = None

        for i, page in enumerate(doc):
            check_cancelled()
            progress(10 + int(80 * i / max(1, total)), f"Page {i+1}/{total}…")
            rect = page.rect
            page_num = params["pagenum"]["start"] + i
            title_val = params["meta"].get("title", "")

            def expand(tmpl, page_n, total_n):
                return (tmpl.replace("{page}", str(page_n))
                            .replace("{total}", str(total_n))
                            .replace("{date}", today_str)
                            .replace("{title}", title_val))

            # ── En-tête ─────────────────────────────────────────────────────
            h = params["header"]
            if h["enabled"] and any([h["left"], h["center"], h["right"]]):
                y = 15
                sz = h["size"]
                if h["left"]:
                    page.insert_text((15, y + sz), expand(h["left"], page_num, total),
                                     fontsize=sz, fontname="helv", color=(0.3,0.3,0.3))
                if h["center"]:
                    txt = expand(h["center"], page_num, total)
                    tw = fitz.get_text_length(txt, fontname="helv", fontsize=sz)
                    page.insert_text(((rect.width - tw)/2, y + sz), txt,
                                     fontsize=sz, fontname="helv", color=(0.3,0.3,0.3))
                if h["right"]:
                    txt = expand(h["right"], page_num, total)
                    tw = fitz.get_text_length(txt, fontname="helv", fontsize=sz)
                    page.insert_text((rect.width - tw - 15, y + sz), txt,
                                     fontsize=sz, fontname="helv", color=(0.3,0.3,0.3))

            # ── Pied de page ─────────────────────────────────────────────────
            f = params["footer"]
            if f["enabled"] and any([f["left"], f["center"], f["right"]]):
                y = rect.height - 10
                sz = f["size"]
                if f["left"]:
                    page.insert_text((15, y), expand(f["left"], page_num, total),
                                     fontsize=sz, fontname="helv", color=(0.3,0.3,0.3))
                if f["center"]:
                    txt = expand(f["center"], page_num, total)
                    tw = fitz.get_text_length(txt, fontname="helv", fontsize=sz)
                    page.insert_text(((rect.width - tw)/2, y), txt,
                                     fontsize=sz, fontname="helv", color=(0.3,0.3,0.3))
                if f["right"]:
                    txt = expand(f["right"], page_num, total)
                    tw = fitz.get_text_length(txt, fontname="helv", fontsize=sz)
                    page.insert_text((rect.width - tw - 15, y), txt,
                                     fontsize=sz, fontname="helv", color=(0.3,0.3,0.3))

            # ── Tampon ───────────────────────────────────────────────────────
            s = params["stamp"]
            if s["enabled"] and (stamp_pages is None or i in stamp_pages):
                color = stamp_colors.get(s["color"], (0.8, 0.08, 0.08))
                pos = s["position"]
                txt = s["text"]; sz = s["size"]; op = s["opacity"]
                tw = fitz.get_text_length(txt, fontname="helv", fontsize=sz)
                if pos == "diagonale":
                    pt = fitz.Point(rect.width*0.15, rect.height*0.6)
                    mat = fitz.Matrix(45)
                    shp = page.new_shape()
                    shp.insert_text(pt, txt, fontsize=sz, fontname="helv",
                                    color=color, morph=(pt, mat))
                    shp.finish(fill_opacity=op, stroke_opacity=op)
                    shp.commit(overlay=True)
                else:
                    pos_map = {
                        "centre":     (max(0,(rect.width-tw)/2), rect.height/2),
                        "haut-gauche":(20, sz+10),
                        "haut-droite":(rect.width-tw-20, sz+10),
                        "bas-gauche": (20, rect.height-10),
                        "bas-droite": (rect.width-tw-20, rect.height-10),
                    }
                    pt = pos_map.get(pos, ((rect.width-tw)/2, rect.height/2))
                    page.insert_text(fitz.Point(*pt), txt, fontsize=sz,
                                     fontname="helv", color=color,
                                     fill_opacity=op, stroke_opacity=op, overlay=True)

            # ── Numérotation avancée ─────────────────────────────────────────
            pn = params["pagenum"]
            if pn["enabled"] and not (pn["skip_first"] and i == 0):
                n = pn["start"] + i
                style = pn["style"]
                n_str = roman(n) if style == 1 else (letter(n) if style == 2 else str(n))
                txt = pn["prefix"] + n_str + pn["suffix"]
                sz = pn["size"]
                tw = fitz.get_text_length(txt, fontname="helv", fontsize=sz)
                pos = pn["position"]
                y_map = {"bas-centre": rect.height-10, "bas-droite": rect.height-10,
                         "bas-gauche": rect.height-10, "haut-centre": sz+5}
                x_map = {"bas-centre": (rect.width-tw)/2, "bas-droite": rect.width-tw-15,
                         "bas-gauche": 15, "haut-centre": (rect.width-tw)/2}
                pt = fitz.Point(x_map.get(pos, (rect.width-tw)/2), y_map.get(pos, rect.height-10))
                page.insert_text(pt, txt, fontsize=sz, fontname="helv",
                                 color=(0.4,0.4,0.4), overlay=True)

        progress(95, "Enregistrement…")
        doc.save(out, garbage=4, deflate=True)
        doc.close()
        progress(100, "Édition terminée !")
        return out

    def _on_result(self, out: str):
        self.log_message.emit(f"✅  Édition PDF terminée : {out}")
        self.finished_path.emit(out)
        dialogs.info(self, "Édition terminée", f"Fichier créé :\n{out}")
