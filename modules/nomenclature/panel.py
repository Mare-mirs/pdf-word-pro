"""Panneau « Nomenclature exacte — Tout-en-un ».

Disposition demandée :
    ┌──────────────────────────┬──────────────────────────────────────┐
    │ DOCUMENTS À NORMER       │ MENU DE NORMALISATION                │
    │ (à gauche)               │ (à droite)                           │
    │ • Ajouter plusieurs      │ • Dossier de sortie                  │
    │ • Ajouter un dossier     │ • OCR / langue                       │
    │ • Glisser-déposer        │ • Modules PDF (compression, …)       │
    │ • Liste + statut         │ • Exports & IA                       │
    │ • Retirer / Vider        │ • ▶ Normer tous les documents        │
    └──────────────────────────┴──────────────────────────────────────┘

Les fichiers sources ne sont jamais modifiés. Le lot est traité en arrière-plan.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QProgressBar,
    QPushButton, QScrollArea, QTextEdit, QVBoxLayout, QWidget,
)

from core.file_manager import human_size
from core.task_manager import BackgroundTask
from interface import dialogs
from services import nomenclature_service as ns

_FONT = "Times New Roman"


class _DocItem(QListWidgetItem):
    """Élément de la liste de gauche : chemin complet + statut du traitement."""

    def __init__(self, path: Path):
        self.path = path
        self.status = "En attente"
        super().__init__(self._label())
        self.setToolTip(str(path))
        self.setFlags(self.flags() | Qt.ItemIsSelectable | Qt.ItemIsEnabled)

    def _label(self) -> str:
        return f"{self.path.name}\n{self.status}  ·  {human_size(self.path.stat().st_size if self.path.exists() else 0)}"

    def refresh(self, status: str | None = None):
        if status is not None:
            self.status = status
        self.setText(self._label())


class _DocList(QListWidget):
    """Liste de dépôt : accepte le glisser-déposer de plusieurs fichiers."""

    files_dropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setSelectionMode(QListWidget.ExtendedSelection)
        self.setMinimumHeight(260)

    def dragEnterEvent(self, event):  # noqa: N802 - Qt API
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent):  # noqa: N802 - Qt API
        urls = event.mimeData().urls()
        paths = [Path(u.toLocalFile()) for u in urls if u.isLocalFile()]
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)


class NomenclaturePanel(QWidget):
    """Écran de normalisation multiple avec documents à gauche et menu à droite."""

    log_message = Signal(str)
    progress_changed = Signal(int, str)
    finished_path = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._task: BackgroundTask | None = None
        self.setObjectName("nomenclaturePanel")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        # ── En-tête : nomenclature des modules en 17 mots (≤ 20) ──────────────
        title = QLabel(ns.NOMENCLATURE_TITLE)
        title.setObjectName("panelTitle")
        title.setStyleSheet(f"font-family: '{_FONT}'; font-size: 18pt; font-weight: bold; color: #1b6b3f;")
        root.addWidget(title)

        sub = QLabel(f"Tous les modules : {ns.NOMENCLATURE_MODULES}")
        sub.setWordWrap(True)
        sub.setObjectName("muted")
        sub.setStyleSheet(f"font-family: '{_FONT}'; font-size: 10pt; color: #475569;")
        root.addWidget(sub)

        # ── Deux colonnes : gauche = documents, droite = menu ──────────────────
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(self._build_left(), 4)
        body.addWidget(self._build_right(), 6)
        root.addLayout(body, 1)

        self._refresh_count()

    # ── Colonne GAUCHE : documents à normer ───────────────────────────────────
    def _build_left(self) -> QWidget:
        card = QFrame()
        card.setObjectName("nomenclatureCard")
        card.setStyleSheet(
            "QFrame#nomenclatureCard { background: rgba(255,255,255,0.75);"
            " border: 1px solid rgba(27,107,63,0.25); border-radius: 10px; }"
        )
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 14, 14, 14)
        v.setSpacing(10)

        h = QLabel("Documents à normer")
        h.setStyleSheet(f"font-family: '{_FONT}'; font-size: 13pt; font-weight: bold; color: #1b6b3f;")
        v.addWidget(h)

        self.count_lbl = QLabel("0 document")
        self.count_lbl.setObjectName("muted")
        v.addWidget(self.count_lbl)

        add_row = QHBoxLayout()
        add_row.setSpacing(6)
        self.add_btn = QPushButton("+ Ajouter des documents")
        self.add_btn.setObjectName("primaryButton")
        self.add_btn.clicked.connect(self.add_files)
        add_row.addWidget(self.add_btn, 1)

        folder_btn = QPushButton("+ Dossier")
        folder_btn.clicked.connect(self.add_folder)
        add_row.addWidget(folder_btn)
        v.addLayout(add_row)

        self.doc_list = _DocList()
        self.doc_list.files_dropped.connect(self.add_paths)
        v.addWidget(self.doc_list, 1)

        hint = QLabel("Glissez-déposez plusieurs fichiers ici\n(PDF, Word, images, Excel, PowerPoint, HTML)")
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        hint.setAlignment(Qt.AlignCenter)
        v.addWidget(hint)

        act_row = QHBoxLayout()
        rem = QPushButton("Retirer la sélection")
        rem.clicked.connect(self.remove_selected)
        clear = QPushButton("Tout vider")
        clear.clicked.connect(self.clear_documents)
        act_row.addWidget(rem, 1)
        act_row.addWidget(clear)
        v.addLayout(act_row)

        out_btn = QPushButton("Ouvrir le dossier de sortie")
        out_btn.clicked.connect(self.open_output_dir)
        v.addWidget(out_btn)
        return card

    # ── Colonne DROITE : menu de normalisation ─────────────────────────────────
    def _build_right(self) -> QWidget:
        card = QFrame()
        card.setObjectName("nomenclatureCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 14, 14, 14)
        v.setSpacing(10)

        h = QLabel("Menu de normalisation")
        h.setStyleSheet(f"font-family: '{_FONT}'; font-size: 13pt; font-weight: bold; color: #1b6b3f;")
        v.addWidget(h)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        form = QWidget()
        f = QVBoxLayout(form)
        f.setContentsMargins(0, 0, 6, 0)
        f.setSpacing(10)
        scroll.setWidget(form)
        v.addWidget(scroll, 1)

        # Dossier de sortie
        out_box = QGroupBox("Dossier de sortie (un sous-dossier par document)")
        oh = QHBoxLayout(out_box)
        self.out_edit = QLineEdit()
        self.out_edit.setPlaceholderText("Dossier où déposer les documents normalisés…")
        browse = QPushButton("Parcourir…")
        browse.clicked.connect(self.pick_output_dir)
        oh.addWidget(self.out_edit, 1)
        oh.addWidget(browse)
        f.addWidget(out_box)

        # OCR
        ocr_box = QGroupBox("Lecture du document")
        ov = QVBoxLayout(ocr_box)
        self.cb_ocr = QCheckBox("OCR automatique si le document est scanné")
        self.cb_ocr.setChecked(bool(ns.DEFAULT_OPTIONS["ocr_auto"]))
        ov.addWidget(self.cb_ocr)
        lang_row = QHBoxLayout()
        lang_row.addWidget(QLabel("Langue OCR :"))
        self.cb_lang = QComboBox()
        self.cb_lang.addItems(["fra", "eng", "fra+eng", "deu", "spa", "ita"])
        lang_row.addWidget(self.cb_lang, 1)
        ov.addLayout(lang_row)
        f.addWidget(ocr_box)

        # Modules PDF
        pdf_box = QGroupBox("Modules de normalisation PDF")
        pv = QVBoxLayout(pdf_box)
        self.checks: dict[str, QCheckBox] = {}
        for key, label in [
            ("compress", "Compression (qualité maximale)"),
            ("numbers", "Numéros de page"),
            ("watermark", "Filigrane"),
            ("pdfa", "PDF/A (archivage ISO)"),
            ("crop", "Recadrage des marges"),
            ("redact", "Caviardage automatique"),
            ("protect", "Protection par mot de passe"),
            ("cover_page", "Page de garde de la nomenclature exacte"),
        ]:
            cb = QCheckBox(label)
            cb.setChecked(bool(ns.DEFAULT_OPTIONS[key]))
            self.checks[key] = cb
            pv.addWidget(cb)
        self.wm_text = QLineEdit(str(ns.DEFAULT_OPTIONS["watermark_text"]))
        self.wm_text.setPlaceholderText("Texte du filigrane")
        pv.addWidget(self.wm_text)
        self.redact_terms = QLineEdit(str(ns.DEFAULT_OPTIONS["redact_terms"]))
        self.redact_terms.setPlaceholderText("Textes à caviarder (séparés par ; ou virgule)")
        pv.addWidget(self.redact_terms)
        self.protect_pwd = QLineEdit()
        self.protect_pwd.setPlaceholderText("Mot de passe d'ouverture du PDF normalisé")
        self.protect_pwd.setEchoMode(QLineEdit.Password)
        pv.addWidget(self.protect_pwd)
        self.checks["watermark"].toggled.connect(self.wm_text.setEnabled)
        self.checks["redact"].toggled.connect(self.redact_terms.setEnabled)
        self.checks["protect"].toggled.connect(self.protect_pwd.setEnabled)
        self.wm_text.setEnabled(self.checks["watermark"].isChecked())
        self.redact_terms.setEnabled(self.checks["redact"].isChecked())
        self.protect_pwd.setEnabled(self.checks["protect"].isChecked())
        rot_row = QHBoxLayout()
        rot_row.addWidget(QLabel("Pivoter :"))
        self.rot_combo = QComboBox()
        self.rot_combo.addItems(["0°", "90°", "180°", "270°"])
        rot_row.addWidget(self.rot_combo, 1)
        pv.addLayout(rot_row)
        f.addWidget(pdf_box)

        # Exports & IA
        exp_box = QGroupBox("Exports & Intelligence artificielle")
        ev = QVBoxLayout(exp_box)
        for key, label in [
            ("export_markdown", "Export Markdown"),
            ("export_word", "Export Word (.docx)"),
            ("export_excel", "Export Excel (.xlsx)"),
            ("export_pptx", "Export PowerPoint (.pptx)"),
            ("export_images", "Export images (.jpg)"),
            ("summary", "Résumé automatique"),
            ("translate", "Traduction FR → EN (si disponible)"),
        ]:
            cb = QCheckBox(label)
            cb.setChecked(bool(ns.DEFAULT_OPTIONS[key]))
            self.checks[key] = cb
            ev.addWidget(cb)
        f.addWidget(exp_box)

        # Bouton principal + progression
        self.run_btn = QPushButton("Normer tous les documents")
        self.run_btn.setObjectName("primaryButton")
        self.run_btn.setMinimumHeight(44)
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(self.run)
        v.addWidget(self.run_btn)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        v.addWidget(self.progress_bar)

        self.status_lbl = QLabel("Prêt.")
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setObjectName("muted")
        v.addWidget(self.status_lbl)

        self.result_box = QTextEdit()
        self.result_box.setReadOnly(True)
        self.result_box.setMaximumHeight(150)
        self.result_box.setPlaceholderText("Les nomenclatures exactes (≤ 20 mots) apparaîtront ici…")
        v.addWidget(self.result_box)
        return card

    # ── Gestion de la liste de gauche ──────────────────────────────────────────
    def add_files(self):
        start = str(Path(self.out_edit.text()).parent) if self.out_edit.text() else ""
        filter_str = (
            "Documents et images (*.pdf *.docx *.doc *.xlsx *.xls *.pptx *.ppt "
            "*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.gif *.webp *.html *.htm);;"
            "Tous les fichiers (*.*)"
        )
        paths, _ = QFileDialog.getOpenFileNames(self, "Ajouter des documents à normer", start, filter_str)
        if paths:
            self.add_paths([Path(p) for p in paths])

    def add_folder(self):
        start = self.out_edit.text() or ""
        folder = QFileDialog.getExistingDirectory(self, "Ajouter tous les documents d'un dossier", start)
        if not folder:
            return
        root = Path(folder)
        files = sorted(
            (p for p in root.iterdir() if p.is_file() and p.suffix.lower() in ns.SUPPORTED_EXTENSIONS),
            key=lambda p: p.name.casefold(),
        )
        self.add_paths(files)

    def add_paths(self, paths: list[Path]):
        existing = {self.doc_list.item(i).path.resolve() for i in range(self.doc_list.count())}
        added = 0
        bad: list[str] = []
        for p in paths:
            p = Path(p)
            if p.suffix.lower() not in ns.SUPPORTED_EXTENSIONS:
                bad.append(p.name)
                continue
            rp = p.resolve()
            if rp in existing:
                continue
            self.doc_list.addItem(_DocItem(p))
            existing.add(rp)
            added += 1
        self._refresh_count()
        if added:
            first = self.doc_list.item(self.doc_list.count() - added)
            if not self.out_edit.text().strip():
                self.out_edit.setText(str(first.path.parent))
        if bad:
            dialogs.warn(self, "Formats ignorés", "Extensions non prises en charge :\n" + ", ".join(bad[:8]))

    def remove_selected(self):
        for item in sorted(self.doc_list.selectedItems(), key=lambda i: self.doc_list.row(i), reverse=True):
            self.doc_list.takeItem(self.doc_list.row(item))
        self._refresh_count()

    def clear_documents(self):
        self.doc_list.clear()
        self._refresh_count()
        self.result_box.clear()
        self.progress_bar.setValue(0)
        self.status_lbl.setText("Prêt.")

    def _refresh_count(self):
        n = self.doc_list.count()
        self.count_lbl.setText(f"{n} document{'s' if n > 1 else ''} dans le lot")
        self.run_btn.setText(f"Normer {n} document{'s' if n > 1 else ''}" if n else "Normer tous les documents")
        self.run_btn.setEnabled(n > 0 and not (self._task and self._task.isRunning()))

    def pick_output_dir(self):
        folder = dialogs.choose_output_dir(self, "Choisir le dossier de sortie", self.out_edit.text())
        if folder:
            self.out_edit.setText(folder)

    def open_output_dir(self):
        folder = self.out_edit.text().strip()
        if not folder:
            return dialogs.warn(self, "Dossier de sortie", "Choisissez d'abord un dossier de sortie.")
        p = Path(folder)
        p.mkdir(parents=True, exist_ok=True)
        import os
        try:
            os.startfile(str(p))
        except OSError as exc:
            dialogs.error(self, "Ouvrir le dossier", "Impossible d'ouvrir le dossier.", str(exc))

    def set_source(self, path: str):
        """Pré-remplit la liste (appelé lorsqu'un PDF est ouvert)."""
        if path:
            self.add_paths([Path(path)])

    def _options(self) -> dict:
        opts = dict(ns.DEFAULT_OPTIONS)
        opts.update({
            "ocr_auto": self.cb_ocr.isChecked(),
            "ocr_language": self.cb_lang.currentText(),
            "watermark_text": self.wm_text.text(),
            "redact_terms": self.redact_terms.text(),
            "protect_password": self.protect_pwd.text(),
            "rotate": int(self.rot_combo.currentText().replace("°", "") or 0),
        })
        for key, cb in self.checks.items():
            opts[key] = cb.isChecked()
        return opts

    # ── Exécution du lot ───────────────────────────────────────────────────────
    def run(self):
        count = self.doc_list.count()
        if not count:
            return dialogs.warn(self, "Aucun document", "Ajoutez au moins un document à normer.")
        outdir = self.out_edit.text().strip()
        if not outdir:
            return dialogs.warn(self, "Dossier de sortie manquant", "Choisissez le dossier de sortie à droite.")
        if self._task is not None and self._task.isRunning():
            return dialogs.warn(self, "Traitement en cours", "Attendez la fin du lot en cours.")

        paths = [self.doc_list.item(i).path for i in range(count)]
        for item in (self.doc_list.item(i) for i in range(count)):
            item.refresh("En attente")
        opts = self._options()
        if opts.get("protect") and not str(opts.get("protect_password") or "").strip():
            return dialogs.warn(self, "Mot de passe manquant",
                                "Cochez « Protection » et saisissez un mot de passe, ou décochez cette option.")
        if opts.get("redact") and not ns.parse_redact_terms(opts.get("redact_terms")):
            return dialogs.warn(self, "Textes à caviarder manquants",
                                "Cochez « Caviardage automatique » et saisissez au moins un texte "
                                "(séparés par ; ou virgule), ou décochez cette option.")

        self.result_box.clear()
        self.progress_bar.setValue(0)
        self.status_lbl.setText(f"Normalisation de {count} document(s)…")
        self.log_message.emit(f"▶ Nomenclature exacte : {count} document(s)")

        def job(progress, check_cancelled):
            return ns.normalize_batch(
                paths, outdir, opts,
                progress=progress, check_cancelled=check_cancelled,
                log=self.log_message.emit,
            )

        task = BackgroundTask(job, name="Nomenclature exacte")
        self._task = task
        task.signals.progress.connect(self._on_progress)
        task.signals.result.connect(self._on_done)
        task.signals.error.connect(self._on_error)
        task.start()
        self._refresh_count()

    def _on_progress(self, percent: int, message: str):
        self.progress_bar.setValue(max(0, min(100, percent)))
        self.status_lbl.setText(message)
        self.progress_changed.emit(percent, message)

    def _on_error(self, user_msg: str, detail: str):
        self.status_lbl.setText(f"Échec : {user_msg}")
        self.log_message.emit(f"Échec nomenclature : {user_msg}")
        dialogs.error(self, "Nomenclature exacte", user_msg, detail or None)
        self._refresh_count()

    def _on_done(self, results):
        lines: list[str] = []
        first_pdf: str | None = None
        for idx, res in enumerate(results):
            item = self.doc_list.item(idx)
            if res.error:
                if item:
                    item.refresh("❌ Échec")
                lines.append(f"❌ {Path(res.source).name} — {res.error}")
            else:
                if item:
                    item.refresh(f"✅ {res.nomenclature}")
                lines.append(f"✅ {Path(res.source).name}\n   {res.nomenclature}")
                lines.append(f"   → {len(res.outputs)} fichier(s) dans {res.standard_name}/")
                pdf = next((p for p in res.outputs if p.lower().endswith(".pdf")), None)
                if pdf and not first_pdf:
                    first_pdf = pdf
        self.result_box.setPlainText("\n".join(lines))
        ok = sum(1 for r in results if not r.error)
        self.status_lbl.setText(f"Terminé : {ok}/{len(results)} document(s) normalisé(s).")
        self.log_message.emit(f"✅ Nomenclature exacte terminée : {ok}/{len(results)} document(s)")
        if first_pdf:
            self.finished_path.emit(first_pdf)
        dialogs.info(self, "Nomenclature exacte",
                     f"{ok}/{len(results)} document(s) normalisé(s).\n\n"
                     "Les nomenclatures exactes (≤ 20 mots) et les fichiers produits "
                     "figurent dans le dossier de sortie et l'index INDEX_NOMENCLATURE.md.")
        self._refresh_count()

    def shutdown(self, timeout_ms: int = 2000) -> None:
        task = self._task
        if task is not None and task.isRunning():
            try:
                task.request_cancel()
                if not task.wait(timeout_ms):
                    task.terminate()
                    task.wait(500)
            except Exception:  # noqa: BLE001
                pass
        self._task = None
