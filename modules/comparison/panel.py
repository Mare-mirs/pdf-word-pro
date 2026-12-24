"""Panneau Comparaison de deux PDF (section 4.7).

- choix de deux documents ;
- comparaison du texte extrait page par page ;
- signalement des pages ajoutées / supprimées / modifiées ;
- comparaison visuelle optionnelle des pages rendues ;
- rapport lisible ; aucune prétention de détecter parfaitement toutes les différences ;
- tâche en arrière-plan avec progression et annulation.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QGroupBox, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar,
    QPushButton, QVBoxLayout, QWidget,
)

from core.task_manager import BackgroundTask
from interface import dialogs
from modules.comparison.comparison_service import ComparisonReport, compare_pdfs, save_report


class ComparisonPanel(QWidget):
    log_message = Signal(str)
    progress_changed = Signal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.file_a: str | None = None
        self.file_b: str | None = None
        self._task: BackgroundTask | None = None
        self._report: ComparisonReport | None = None

        root = QVBoxLayout(self); root.setContentsMargins(14, 14, 14, 14); root.setSpacing(10)
        title = QLabel("Comparaison de deux PDF"); title.setObjectName("panelTitle"); root.addWidget(title)

        root.addWidget(self._file_row("Document A :", "choose_a", "_label_a"))
        root.addWidget(self._file_row("Document B :", "choose_b", "_label_b"))

        self.visual_check = QCheckBox("Comparaison visuelle des pages rendues (images de différences)")
        root.addWidget(self.visual_check)

        self.progress = QProgressBar(); root.addWidget(self.progress)
        btn_row = QHBoxLayout()
        self.compare_btn = QPushButton("Comparer"); self.compare_btn.setObjectName("primaryButton"); self.compare_btn.clicked.connect(self.start_comparison)
        self.cancel_btn = QPushButton("Annuler"); self.cancel_btn.clicked.connect(self.cancel); self.cancel_btn.setEnabled(False)
        self.save_btn = QPushButton("Enregistrer le rapport…"); self.save_btn.clicked.connect(self.save_report); self.save_btn.setEnabled(False)
        btn_row.addWidget(self.compare_btn); btn_row.addWidget(self.cancel_btn); btn_row.addWidget(self.save_btn); root.addLayout(btn_row)

        self.summary_label = QLabel(""); self.summary_label.setObjectName("muted"); root.addWidget(self.summary_label)

        box = QGroupBox("Rapport"); b = QVBoxLayout(box)
        self.report_edit = QPlainTextEdit(); self.report_edit.setReadOnly(True)
        b.addWidget(self.report_edit, 1); root.addWidget(box, 1)

    def _file_row(self, label, slot_name, attr):
        row = QHBoxLayout()
        row.addWidget(QLabel(label))
        value = QLabel("—"); value.setObjectName("muted"); setattr(self, attr, value); row.addWidget(value, 1)
        btn = QPushButton("Choisir…"); btn.clicked.connect(getattr(self, slot_name)); row.addWidget(btn)
        w = QWidget(); w.setLayout(row); return w

    def choose_a(self):
        p = dialogs.choose_open_pdf(self, "Choisir le document A")
        if p: self.file_a = str(Path(p).resolve()); self._label_a.setText(Path(p).name)

    def choose_b(self):
        p = dialogs.choose_open_pdf(self, "Choisir le document B")
        if p: self.file_b = str(Path(p).resolve()); self._label_b.setText(Path(p).name)

    # ------------------------------------------------------------------
    def start_comparison(self):
        if not self.file_a or not self.file_b:
            dialogs.warn(self, "Documents manquants", "Choisissez deux documents PDF."); return
        if self.file_a == self.file_b:
            dialogs.warn(self, "Même fichier", "Choisissez deux documents PDF différents."); return

        a, b = self.file_a, self.file_b
        visual = self.visual_check.isChecked()
        out_dir = str(Path(a).parent)

        def job(progress, check_cancelled):
            return compare_pdfs(a, b, visual=visual, output_dir=out_dir, progress=progress, check_cancelled=check_cancelled)

        self.compare_btn.setEnabled(False); self.cancel_btn.setEnabled(True); self.progress.setValue(0); self.save_btn.setEnabled(False)
        self._task = BackgroundTask(job)
        self._task.signals.progress.connect(self._on_progress)
        self._task.signals.result.connect(self._on_result)
        self._task.signals.error.connect(self._on_error)
        self._task.signals.finished.connect(self._on_finished)
        self._task.start()

    def cancel(self):
        if self._task: self._task.request_cancel()

    def _on_progress(self, percent, message):
        self.progress.setValue(percent); self.progress_changed.emit(percent, message)

    def _on_result(self, report: ComparisonReport):
        self._report = report
        self.report_edit.setPlainText(report.to_text())
        self.summary_label.setText(
            f"Identiques : {len(report.identical)} · Modifiées : {len(report.modified)} · "
            f"Ajoutées : {len(report.added)} · Supprimées : {len(report.removed)}")
        self.save_btn.setEnabled(True)
        self.log_message.emit("Comparaison terminée.")

    def _on_error(self, user_message, detail):
        self.log_message.emit(f"Échec comparaison : {user_message}")
        dialogs.error(self, "Comparaison", user_message, detail or None)

    def _on_finished(self):
        self.compare_btn.setEnabled(True); self.cancel_btn.setEnabled(False); self.progress.setValue(0)

    def save_report(self):
        if not self._report: return
        path = dialogs.choose_save_text(self, "Enregistrer le rapport", "rapport_comparaison.txt")
        if not path: return
        save_report(self._report, path)
        dialogs.info(self, "Rapport enregistré", f"Rapport créé :\n{path}")
