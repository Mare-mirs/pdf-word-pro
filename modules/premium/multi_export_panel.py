"""Export multi-formats simultané — fonctionnalité Pro.

Exporte un PDF vers plusieurs formats en une seule opération :
  Word (.docx), Excel (.xlsx), PowerPoint (.pptx), Images (JPG/PNG),
  Markdown (.md), Résumé IA (.md), Texte brut (.txt)

Chaque format est coché individuellement. L'export tourne en arrière-plan
avec une barre de progression globale et un rapport final.
"""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QPlainTextEdit, QProgressBar, QPushButton,
    QSpinBox, QVBoxLayout, QWidget,
)

from core.task_manager import BackgroundTask
from interface import dialogs
from interface.premium_banner import PremiumGate

_FONT = "Times New Roman"


class MultiExportPanel(QWidget):
    """Export simultané vers plusieurs formats — Pro uniquement."""

    log_message      = Signal(str)
    progress_changed = Signal(int, str)
    open_pdf_requested = Signal(str)
    finished_path    = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        gate = PremiumGate(
            "Export multi-formats",
            "Exportez un PDF vers Word, Excel, PowerPoint, Images et Markdown<br>"
            "en une seule opération, avec un rapport de résultats.",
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

        title = QLabel("✦  Export multi-formats simultané")
        title.setObjectName("panelTitle")
        lay.addWidget(title)

        desc = QLabel(
            "Cochez les formats souhaités. Tous les fichiers seront générés "
            "dans le dossier de sortie en une seule opération."
        )
        desc.setWordWrap(True); desc.setObjectName("muted")
        lay.addWidget(desc)

        # Source
        src_row = QHBoxLayout()
        self._src_lbl = QLabel("Aucun fichier sélectionné")
        self._src_lbl.setObjectName("muted")
        choose_btn = QPushButton("Choisir un PDF…")
        choose_btn.clicked.connect(self._choose)
        src_row.addWidget(self._src_lbl, 1)
        src_row.addWidget(choose_btn)
        lay.addLayout(src_row)

        # Formats à exporter
        fmt_grp = QGroupBox("Formats à générer")
        fmt_lay = QVBoxLayout(fmt_grp)
        self._chk_word  = QCheckBox("📝  Word (.docx)  — fidélité maximale")
        self._chk_excel = QCheckBox("📊  Excel (.xlsx) — tableaux extraits")
        self._chk_pptx  = QCheckBox("📊  PowerPoint (.pptx) — pages en diapositives")
        self._chk_jpg   = QCheckBox("🖼  Images JPG (une par page)")
        self._chk_png   = QCheckBox("🖼  Images PNG (une par page)")
        self._chk_md    = QCheckBox("📄  Markdown (.md)")
        self._chk_txt   = QCheckBox("📄  Texte brut (.txt)")
        self._chk_summary = QCheckBox("🤖  Résumé IA (.md) — extractif local")
        for chk in (self._chk_word, self._chk_excel, self._chk_pptx,
                    self._chk_jpg, self._chk_png, self._chk_md,
                    self._chk_txt, self._chk_summary):
            fmt_lay.addWidget(chk)
        self._chk_word.setChecked(True)
        self._chk_jpg.setChecked(True)
        lay.addWidget(fmt_grp)

        # Options
        opts_grp = QGroupBox("Options")
        opts_lay = QFormLayout(opts_grp)
        self._dpi_spin = QSpinBox(); self._dpi_spin.setRange(72, 400); self._dpi_spin.setValue(150); self._dpi_spin.setSuffix(" dpi")
        self._summary_count = QSpinBox(); self._summary_count.setRange(3, 50); self._summary_count.setValue(10)
        opts_lay.addRow("Résolution images :", self._dpi_spin)
        opts_lay.addRow("Phrases résumé :", self._summary_count)
        lay.addWidget(opts_grp)

        # Dossier de sortie
        out_row = QHBoxLayout()
        self._out_lbl = QLabel("Même dossier que le PDF source")
        self._out_lbl.setObjectName("muted")
        out_btn = QPushButton("Choisir…")
        out_btn.clicked.connect(self._choose_out)
        out_row.addWidget(self._out_lbl, 1)
        out_row.addWidget(out_btn)
        lay.addLayout(out_row)

        # Progression
        self._progress_lbl = QLabel("")
        self._progress_lbl.setObjectName("muted")
        self._progress = QProgressBar(); self._progress.setValue(0)
        lay.addWidget(self._progress_lbl)
        lay.addWidget(self._progress)

        # Journal
        self._log = QPlainTextEdit()
        self._log.setReadOnly(True); self._log.setMaximumHeight(120)
        self._log.setPlaceholderText("Les fichiers générés apparaîtront ici…")
        lay.addWidget(self._log)

        # Bouton
        self._run_btn = QPushButton("▶  Exporter dans tous les formats sélectionnés")
        self._run_btn.setObjectName("primaryButton"); self._run_btn.setFixedHeight(44)
        self._run_btn.clicked.connect(self._run)
        lay.addWidget(self._run_btn)

        root.addWidget(inner)
        self._src_path: str | None = None
        self._out_dir:  str | None = None
        self._task: BackgroundTask | None = None

    def set_source(self, path: str):
        self._src_path = str(Path(path).resolve())
        self._src_lbl.setText(Path(path).name)

    def _choose(self):
        p = dialogs.choose_open_pdf(self, "Choisir un PDF")
        if p: self.set_source(p)

    def _choose_out(self):
        d = dialogs.choose_output_dir(self, "Dossier de sortie")
        if d:
            self._out_dir = d
            self._out_lbl.setText(d)

    def _run(self):
        if not self._src_path:
            dialogs.warn(self, "Aucune source", "Choisissez un PDF."); return
        formats = []
        if self._chk_word.isChecked():    formats.append("word")
        if self._chk_excel.isChecked():   formats.append("excel")
        if self._chk_pptx.isChecked():    formats.append("pptx")
        if self._chk_jpg.isChecked():     formats.append("jpg")
        if self._chk_png.isChecked():     formats.append("png")
        if self._chk_md.isChecked():      formats.append("md")
        if self._chk_txt.isChecked():     formats.append("txt")
        if self._chk_summary.isChecked(): formats.append("summary")
        if not formats:
            dialogs.warn(self, "Aucun format", "Cochez au moins un format de sortie."); return

        out_dir = self._out_dir or str(Path(self._src_path).parent)
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        src = self._src_path
        dpi = self._dpi_spin.value()
        sc  = self._summary_count.value()

        self._run_btn.setEnabled(False)
        self._log.clear()
        self._progress.setValue(0)

        task = BackgroundTask(
            self._export_job, src=src, formats=formats,
            out_dir=out_dir, dpi=dpi, summary_count=sc,
            name="Export multi-formats",
        )
        self._task = task
        task.signals.progress.connect(lambda p, m: (self._progress.setValue(p), self._progress_lbl.setText(m)))
        task.signals.result.connect(self._on_result)
        task.signals.error.connect(lambda u, d: dialogs.error(self, "Export", u, d))
        task.signals.finished.connect(lambda: self._run_btn.setEnabled(True))
        task.start()

    @staticmethod
    def _export_job(progress, check_cancelled, *, src, formats, out_dir, dpi, summary_count):
        from services import pdf_service, conversion_service, ai_service
        stem   = Path(src).stem
        total  = len(formats)
        done   = []
        failed = []
        t0     = time.monotonic()

        for i, fmt in enumerate(formats):
            check_cancelled()
            progress(int(100 * i / total), f"Export {fmt.upper()} ({i+1}/{total})…")
            try:
                if fmt == "word":
                    out = str(Path(out_dir) / f"{stem}.docx")
                    conversion_service.pdf_to_word(src, out)
                    done.append(f"✅  Word : {Path(out).name}")
                elif fmt == "excel":
                    out = str(Path(out_dir) / f"{stem}.xlsx")
                    conversion_service.pdf_to_excel(src, out)
                    done.append(f"✅  Excel : {Path(out).name}")
                elif fmt == "pptx":
                    out = str(Path(out_dir) / f"{stem}.pptx")
                    conversion_service.pdf_to_pptx(src, out, dpi=dpi)
                    done.append(f"✅  PowerPoint : {Path(out).name}")
                elif fmt in ("jpg", "png"):
                    sub = Path(out_dir) / f"{stem}_{fmt}"
                    files = pdf_service.pdf_to_images(src, sub, fmt=fmt, dpi=dpi)
                    done.append(f"✅  {fmt.upper()} : {len(files)} image(s) → {sub.name}/")
                elif fmt == "md":
                    out = str(Path(out_dir) / f"{stem}.md")
                    pdf_service.pdf_to_markdown(src, out)
                    done.append(f"✅  Markdown : {Path(out).name}")
                elif fmt == "txt":
                    out = str(Path(out_dir) / f"{stem}.txt")
                    text = pdf_service.extract_text(src)
                    Path(out).write_text(text, encoding="utf-8")
                    done.append(f"✅  Texte : {Path(out).name}")
                elif fmt == "summary":
                    out = str(Path(out_dir) / f"{stem}_resume.md")
                    ai_service.summarize_pdf(src, out, sentence_count=summary_count)
                    done.append(f"✅  Résumé IA : {Path(out).name}")
            except Exception as exc:   # noqa: BLE001
                failed.append(f"❌  {fmt.upper()} : {exc}")

        elapsed = time.monotonic() - t0
        report  = ["=== EXPORT MULTI-FORMATS ===", f"Source : {Path(src).name}", ""]
        report += done + ([""] + failed if failed else [])
        report += ["", f"Durée : {int(elapsed)} s", f"Dossier : {out_dir}"]
        progress(100, f"Terminé — {len(done)} format(s) générés")
        return "\n".join(report)

    def _on_result(self, report: str):
        self._progress.setValue(100)
        self._log.setPlainText(report)
        self.log_message.emit(f"Export multi-formats terminé → {self._out_dir or 'dossier source'}")
        dialogs.info(self, "Export terminé", report)


