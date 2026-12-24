"""Panneau Conversion PDF vers Word — Design M.M.

Fonctionnement :
  • Choisir un PDF source (ou recevoir le document actif de l'espace de travail)
  • Choisir le dossier de destination
  • Optionnel : convertir seulement une plage de pages
  • Optionnel : forcer l'OCR si le PDF est scanné
  • Conversion en arrière-plan avec barre de progression
  • Source jamais modifiée — sortie vérifiée avant confirmation

Moteur : pdf2docx (fidélité maximale) ou reconstruction basique (python-docx).
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QProgressBar, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from core.exceptions import PDFProtectedError, PDFWordProError
from core.task_manager import BackgroundTask
from interface import dialogs
from services import conversion_service, pdf_service

_FONT = "Times New Roman"


class PdfToWordPanel(QWidget):
    log_message      = Signal(str)
    progress_changed = Signal(int, str)
    conversion_done  = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.source_path: str | None = None
        self.password:    str | None = None
        self._task: BackgroundTask | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(16)

        # ── Titre ────────────────────────────────────────────────────────────
        title = QLabel("Conversion PDF → Word")
        title.setObjectName("panelTitle")
        root.addWidget(title)

        desc = QLabel(
            "Convertit un PDF en document Word (.docx) modifiable.\n"
            "Paragraphes, titres, tableaux et images sont reconstruits au mieux."
        )
        desc.setWordWrap(True)
        desc.setObjectName("muted")
        root.addWidget(desc)

        # ── 1 · Fichier source ───────────────────────────────────────────────
        src_grp = QGroupBox("1 · Fichier PDF source")
        src_lay = QVBoxLayout(src_grp)
        src_lay.setSpacing(8)

        src_row = QHBoxLayout()
        self._src_icon = QLabel("📄")
        self._src_icon.setFixedWidth(28)
        self.source_label = QLabel("Aucun fichier sélectionné")
        self.source_label.setObjectName("muted")
        self.source_label.setWordWrap(True)
        choose_btn = QPushButton("Parcourir…")
        choose_btn.setFixedWidth(110)
        choose_btn.clicked.connect(self.choose_source)
        src_row.addWidget(self._src_icon)
        src_row.addWidget(self.source_label, 1)
        src_row.addWidget(choose_btn)
        src_lay.addLayout(src_row)

        # Indicateur statut (scanné / numérique / protégé)
        self._status_lbl = QLabel("")
        self._status_lbl.setObjectName("muted")
        self._status_lbl.setWordWrap(True)
        src_lay.addWidget(self._status_lbl)
        root.addWidget(src_grp)

        # ── 2 · Dossier de destination ───────────────────────────────────────
        dst_grp = QGroupBox("2 · Dossier de destination")
        dst_lay = QHBoxLayout(dst_grp)
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Même dossier que le PDF source")
        dst_btn = QPushButton("Choisir…")
        dst_btn.setFixedWidth(110)
        dst_btn.clicked.connect(self.choose_output_dir)
        dst_lay.addWidget(self.output_edit, 1)
        dst_lay.addWidget(dst_btn)
        root.addWidget(dst_grp)

        # ── 3 · Options ──────────────────────────────────────────────────────
        opts_grp = QGroupBox("3 · Options")
        opts_lay = QVBoxLayout(opts_grp)
        opts_lay.setSpacing(10)

        # Plage de pages
        scope_row = QHBoxLayout()
        scope_row.addWidget(QLabel("Pages :"))
        self.scope_combo = QComboBox()
        self.scope_combo.addItem("Toutes les pages", "all")
        self.scope_combo.addItem("Plage personnalisée", "range")
        self.scope_combo.currentIndexChanged.connect(self._toggle_range)
        scope_row.addWidget(self.scope_combo)
        scope_row.addStretch(1)
        opts_lay.addLayout(scope_row)

        # Champs de plage (cachés par défaut)
        self._range_frame = QFrame()
        range_inner = QHBoxLayout(self._range_frame)
        range_inner.setContentsMargins(0, 0, 0, 0)
        range_inner.addWidget(QLabel("De la page"))
        self.range_start = QSpinBox()
        self.range_start.setMinimum(1); self.range_start.setValue(1)
        self.range_start.setFixedWidth(70)
        range_inner.addWidget(self.range_start)
        range_inner.addWidget(QLabel("à la page"))
        self.range_end = QSpinBox()
        self.range_end.setMinimum(1); self.range_end.setValue(1)
        self.range_end.setFixedWidth(70)
        range_inner.addWidget(self.range_end)
        range_inner.addStretch(1)
        self._range_frame.setVisible(False)
        opts_lay.addWidget(self._range_frame)

        # Séparateur
        sep = QFrame(); sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("background: #d5e0d7; border: none;")
        opts_lay.addWidget(sep)

        # Moteur de conversion
        engine_row = QHBoxLayout()
        engine_row.addWidget(QLabel("Moteur :"))
        engine_text = (
            "✅  pdf2docx (haute fidélité)"
            if _pdf2docx_available()
            else "⚠  Reconstruction basique (pdf2docx non installé)"
        )
        engine_lbl = QLabel(engine_text)
        engine_lbl.setObjectName("muted")
        engine_row.addWidget(engine_lbl)
        engine_row.addStretch(1)
        opts_lay.addLayout(engine_row)   # addLayout, pas addWidget
        root.addWidget(opts_grp)

        # ── Progression ───────────────────────────────────────────────────────
        self._progress_lbl = QLabel("")
        self._progress_lbl.setObjectName("muted")
        self.progress = QProgressBar()
        self.progress.setValue(0)
        root.addWidget(self._progress_lbl)
        root.addWidget(self.progress)

        # ── Boutons ───────────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        self.convert_btn = QPushButton("▶  Convertir en Word")
        self.convert_btn.setObjectName("primaryButton")
        self.convert_btn.setFixedHeight(44)
        self.convert_btn.clicked.connect(self.start_conversion)
        self.cancel_btn = QPushButton("■  Annuler")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel)
        btn_row.addWidget(self.convert_btn, 1)
        btn_row.addWidget(self.cancel_btn)
        root.addLayout(btn_row)

        # Note fidélité
        note = QLabel(
            "⚠  La mise en page complexe (colonnes, tableaux imbriqués, polices rares) "
            "peut ne pas être reproduite exactement."
        )
        note.setWordWrap(True)
        note.setObjectName("muted")
        root.addWidget(note)
        root.addStretch(1)

        self._toggle_range()

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _toggle_range(self):
        self._range_frame.setVisible(self.scope_combo.currentData() == "range")

    # ── Sélection fichiers ────────────────────────────────────────────────────

    def choose_source(self):
        path = dialogs.choose_open_pdf(self, "Choisir le PDF source")
        if path:
            self.set_source(path)

    def set_source(self, path: str, password: str | None = None):
        self.source_path = str(Path(path).resolve())
        self.password    = password
        name = Path(path).name
        self.source_label.setText(name)
        self._src_icon.setText("📄")

        # Détecter type de PDF et mettre à jour le statut
        try:
            n = pdf_service.page_count(path, password)
            self.range_end.setMaximum(n)
            self.range_end.setValue(n)
            self.range_start.setMaximum(n)

            if pdf_service.is_scanned_pdf(path, password):
                self._status_lbl.setText(
                    f"📸  PDF scanné ({n} pages) — L'OCR sera utilisé si disponible."
                )
            else:
                self._status_lbl.setText(
                    f"✅  PDF numérique ({n} pages) — Prêt pour la conversion."
                )
        except PDFProtectedError:
            self._status_lbl.setText("🔒  PDF protégé — le mot de passe sera demandé à la conversion.")
        except PDFWordProError as exc:
            self._status_lbl.setText(f"⚠  {exc.user_message}")

        if not self.output_edit.text():
            self.output_edit.setText(str(Path(path).parent))

    def choose_output_dir(self):
        d = dialogs.choose_output_dir(self, "Dossier de destination")
        if d:
            self.output_edit.setText(d)

    # ── Conversion ────────────────────────────────────────────────────────────

    def start_conversion(self):
        if not self.source_path:
            dialogs.warn(self, "Aucune source", "Choisissez d'abord un PDF source.")
            return
        out_dir = self.output_edit.text().strip() or str(Path(self.source_path).parent)
        output  = Path(out_dir) / (Path(self.source_path).stem + ".docx")
        if not dialogs.confirm_overwrite(self, output):
            return

        page_range = None
        if self.scope_combo.currentData() == "range":
            page_range = (self.range_start.value(), self.range_end.value())

        src      = self.source_path
        password = self.password

        def job(progress, check_cancelled):
            return conversion_service.pdf_to_word(
                src, output,
                page_range=page_range,
                password=password,
                progress=progress,
                check_cancelled=check_cancelled,
            )

        self.convert_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.progress.setValue(0)
        self._progress_lbl.setText("Conversion en cours…")

        task = BackgroundTask(job, name="PDF vers Word")
        self._task = task
        task.signals.progress.connect(self._on_progress)
        task.signals.result.connect(self._on_result)
        task.signals.error.connect(self._on_error)
        task.signals.finished.connect(self._on_finished)
        task.start()

    def cancel(self):
        if self._task:
            self._task.request_cancel()

    # ── Slots ─────────────────────────────────────────────────────────────────

    def _on_progress(self, percent: int, message: str):
        self.progress.setValue(percent)
        self._progress_lbl.setText(message)
        self.progress_changed.emit(percent, message)
        if message:
            self.log_message.emit(message)

    def _on_result(self, report):
        msg = (
            f"✅  Conversion terminée : {Path(report.output).name}\n"
            f"Moteur : {report.engine} · {report.pages_processed} page(s)"
        )
        self._progress_lbl.setText(f"✅  {Path(report.output).name}")
        self.log_message.emit(msg)
        for w in report.warnings:
            self.log_message.emit(f"⚠  {w}")
        self.conversion_done.emit(str(report.output))
        detail = "\n".join(report.warnings) if report.warnings else ""
        dialogs.info(
            self, "Conversion terminée",
            f"Fichier créé :\n{report.output}"
            + (f"\n\n{detail}" if detail else ""),
        )

    def _on_error(self, user_message: str, detail: str):
        self._progress_lbl.setText("❌  Erreur")
        self.log_message.emit(f"Échec PDF→Word : {user_message}")
        dialogs.error(self, "Conversion PDF vers Word", user_message, detail or None)

    def _on_finished(self):
        self.convert_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.progress.setValue(0)


# ── Utilitaire ────────────────────────────────────────────────────────────────

def _pdf2docx_available() -> bool:
    try:
        import importlib.util
        return importlib.util.find_spec("pdf2docx") is not None
    except Exception:
        return False
