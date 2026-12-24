"""Panneau Conversion Word vers PDF — Design M.M.

Fonctionnement :
  • Choisir un document Word source (.docx / .doc)
  • Choisir le dossier de destination
  • Conversion via LibreOffice local (moteur headless)
  • Source jamais modifiée — sortie vérifiée avant confirmation
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from core.task_manager import BackgroundTask
from interface import dialogs
from services import conversion_service

_FONT = "Times New Roman"


class WordToPdfPanel(QWidget):
    log_message      = Signal(str)
    progress_changed = Signal(int, str)
    conversion_done  = Signal(str)

    # Chemin prérempli depuis l'extérieur (open_word)
    source_path: str | None = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self._task: BackgroundTask | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(16)

        # ── Titre ────────────────────────────────────────────────────────────
        title = QLabel("Conversion Word → PDF")
        title.setObjectName("panelTitle")
        root.addWidget(title)

        desc = QLabel(
            "Convertit un document Word (.docx, .doc) en PDF via LibreOffice local.\n"
            "Le fichier source n'est jamais modifié."
        )
        desc.setWordWrap(True)
        desc.setObjectName("muted")
        root.addWidget(desc)

        # ── 1 · Fichier source ───────────────────────────────────────────────
        src_grp = QGroupBox("1 · Document Word source")
        src_lay = QVBoxLayout(src_grp)
        src_lay.setSpacing(8)

        src_row = QHBoxLayout()
        self._src_icon = QLabel("📝")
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
        root.addWidget(src_grp)

        # ── 2 · Dossier de destination ───────────────────────────────────────
        dst_grp = QGroupBox("2 · Dossier de destination")
        dst_lay = QHBoxLayout(dst_grp)
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Même dossier que le document Word")
        dst_btn = QPushButton("Choisir…")
        dst_btn.setFixedWidth(110)
        dst_btn.clicked.connect(self.choose_output_dir)
        dst_lay.addWidget(self.output_edit, 1)
        dst_lay.addWidget(dst_btn)
        root.addWidget(dst_grp)

        # ── Statut moteur ─────────────────────────────────────────────────────
        engine_grp = QGroupBox("Moteur de conversion")
        engine_lay = QVBoxLayout(engine_grp)

        if conversion_service.libreoffice_available():
            icon, color, text = "✅", "#1b6b3f", "LibreOffice détecté — conversion locale prête."
        else:
            icon, color, text = "⚠", "#c0392b", (
                "LibreOffice non trouvé.\n"
                "Installez LibreOffice pour activer cette conversion."
            )
        engine_lbl = QLabel(f"{icon}  {text}")
        engine_lbl.setWordWrap(True)
        engine_lbl.setStyleSheet(f"color: {color}; font-family: '{_FONT}'; font-size: 10pt;")
        engine_lay.addWidget(engine_lbl)
        root.addWidget(engine_grp)

        # Note polices
        note = QLabel(
            "⚠  Les polices absentes du système peuvent modifier légèrement "
            "la mise en page du PDF produit."
        )
        note.setWordWrap(True)
        note.setObjectName("muted")
        root.addWidget(note)

        # ── Progression ───────────────────────────────────────────────────────
        self._progress_lbl = QLabel("")
        self._progress_lbl.setObjectName("muted")
        self.progress = QProgressBar()
        self.progress.setValue(0)
        root.addWidget(self._progress_lbl)
        root.addWidget(self.progress)

        # ── Boutons ───────────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        self.convert_btn = QPushButton("▶  Convertir en PDF")
        self.convert_btn.setObjectName("primaryButton")
        self.convert_btn.setFixedHeight(44)
        self.convert_btn.clicked.connect(self.start_conversion)
        self.cancel_btn = QPushButton("■  Annuler")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel)
        btn_row.addWidget(self.convert_btn, 1)
        btn_row.addWidget(self.cancel_btn)
        root.addLayout(btn_row)
        root.addStretch(1)

    # ── Sélection fichiers ────────────────────────────────────────────────────

    def choose_source(self):
        path = dialogs.choose_open_word(self, "Choisir le document Word")
        if path:
            self._set_source_internal(path)

    def _set_source_internal(self, path: str):
        self.source_path = str(Path(path).resolve())
        self.source_label.setText(Path(path).name)
        self._src_icon.setText("📝")
        if not self.output_edit.text():
            self.output_edit.setText(str(Path(path).parent))

    def choose_output_dir(self):
        d = dialogs.choose_output_dir(self, "Dossier de destination")
        if d:
            self.output_edit.setText(d)

    # ── Conversion ────────────────────────────────────────────────────────────

    def start_conversion(self):
        if not self.source_path:
            dialogs.warn(self, "Aucune source", "Choisissez d'abord un document Word.")
            return
        if not conversion_service.libreoffice_available():
            dialogs.error(
                self, "LibreOffice requis",
                "LibreOffice n'est pas installé ou introuvable.\n"
                "Installez LibreOffice pour convertir Word → PDF localement.",
            )
            return
        out_dir = self.output_edit.text().strip() or str(Path(self.source_path).parent)
        output  = Path(out_dir) / (Path(self.source_path).stem + ".pdf")
        if not dialogs.confirm_overwrite(self, output):
            return

        src = self.source_path

        def job(progress, check_cancelled):
            return conversion_service.word_to_pdf(
                src, output,
                progress=progress,
                check_cancelled=check_cancelled,
            )

        self.convert_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.progress.setValue(0)
        self._progress_lbl.setText("Conversion en cours…")

        task = BackgroundTask(job, name="Word vers PDF")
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
        self.conversion_done.emit(str(report.output))
        detail = "\n".join(report.warnings) if report.warnings else ""
        dialogs.info(
            self, "Conversion terminée",
            f"Fichier créé :\n{report.output}"
            + (f"\n\n{detail}" if detail else ""),
        )

    def _on_error(self, user_message: str, detail: str):
        self._progress_lbl.setText("❌  Erreur")
        self.log_message.emit(f"Échec Word→PDF : {user_message}")
        dialogs.error(self, "Conversion Word vers PDF", user_message, detail or None)

    def _on_finished(self):
        self.convert_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.progress.setValue(0)
