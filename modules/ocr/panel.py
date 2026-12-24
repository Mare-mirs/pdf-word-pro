"""Panneau OCR (section 4.5 du rapport).

- PDF scannés et images ;
- détection PDF numérique vs scanné ;
- choix de la langue OCR (français par défaut) ;
- prétraitement : redressement, contraste, débruitage ;
- avertissement si résolution trop faible / pages inclinées ou floues ;
- trois modes : fidélité visuelle / document modifiable / hybride ;
- vérification du texte reconnu AVANT export Word ;
- tâche en arrière-plan avec progression et annulation ; source préservée ;
- aucune donnée envoyée sur Internet.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
    QProgressBar, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from config.paths import make_work_dir
from config.settings import (
    OCR_LANGUAGES, OCR_MODE_EDITABLE, OCR_MODE_HYBRID, OCR_MODE_VISUAL,
)
from core.task_manager import BackgroundTask
from interface import dialogs
from services import ocr_service, pdf_service
from services.ocr_service import OCRResult
from services.word_service import add_image, add_page_break, add_paragraph, new_document, verify_docx_output

MODE_LABELS = [
    (OCR_MODE_EDITABLE, "Document modifiable (texte reconstruit en paragraphes)"),
    (OCR_MODE_VISUAL, "Fidélité visuelle (chaque page insérée comme image)"),
    (OCR_MODE_HYBRID, "Hybride (texte reconnu + images conservées)"),
]


class OcrPanel(QWidget):
    log_message = Signal(str)
    progress_changed = Signal(int, str)
    ocr_done = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.source_path: str | None = None
        self.password: str | None = None
        self._task: BackgroundTask | None = None
        self._ocr_result: OCRResult | None = None
        self._work_dir = None

        root = QVBoxLayout(self); root.setContentsMargins(14, 14, 14, 14); root.setSpacing(10)
        title = QLabel("OCR — PDF scannés et images"); title.setObjectName("panelTitle"); root.addWidget(title)

        # Source
        src_row = QHBoxLayout()
        self.source_label = QLabel("Aucune source.")
        choose = QPushButton("Choisir un PDF scanné ou une image…"); choose.clicked.connect(self.choose_source)
        src_row.addWidget(self.source_label, 1); src_row.addWidget(choose); root.addLayout(src_row)

        # État détection
        self.detection_label = QLabel(""); self.detection_label.setObjectName("muted"); self.detection_label.setWordWrap(True)
        root.addWidget(self.detection_label)

        # Moteur
        engine = QLabel(
            "Moteur Tesseract OCR local." if ocr_service.tesseract_available()
            else "Tesseract OCR non détecté : installez-le localement (avec les données « fra »)."
        )
        engine.setObjectName("muted"); engine.setWordWrap(True); root.addWidget(engine)

        # Options
        opts = QGroupBox("Options OCR"); o = QVBoxLayout(opts)
        lang_row = QHBoxLayout(); lang_row.addWidget(QLabel("Langue OCR :"))
        self.lang_combo = QComboBox()
        for code, label in OCR_LANGUAGES:
            self.lang_combo.addItem(f"{label} ({code})", code)
        lang_row.addWidget(self.lang_combo); lang_row.addStretch(1); o.addLayout(lang_row)

        mode_row = QHBoxLayout(); mode_row.addWidget(QLabel("Mode de sortie :"))
        self.mode_combo = QComboBox()
        for value, label in MODE_LABELS:
            self.mode_combo.addItem(label, value)
        self.mode_combo.currentIndexChanged.connect(self._toggle_text_editor)
        mode_row.addWidget(self.mode_combo); o.addLayout(mode_row)

        dpi_row = QHBoxLayout(); dpi_row.addWidget(QLabel("Résolution (DPI) :"))
        self.dpi_spin = QSpinBox(); self.dpi_spin.setRange(72, 600); self.dpi_spin.setValue(300)
        dpi_row.addWidget(self.dpi_spin); dpi_row.addStretch(1); o.addLayout(dpi_row)

        self.preprocess_check = QCheckBox("Prétraitement : redressement, contraste, réduction du bruit"); self.preprocess_check.setChecked(True)
        o.addWidget(self.preprocess_check)
        root.addWidget(opts)

        # Progression + annulation
        self.progress = QProgressBar(); root.addWidget(self.progress)
        self.warnings_label = QLabel(""); self.warnings_label.setWordWrap(True); self.warnings_label.setObjectName("muted"); root.addWidget(self.warnings_label)

        recognize_row = QHBoxLayout()
        self.recognize_btn = QPushButton("Reconnaître le texte (OCR)"); self.recognize_btn.setObjectName("primaryButton")
        self.recognize_btn.clicked.connect(self.start_ocr)
        self.cancel_btn = QPushButton("Annuler"); self.cancel_btn.clicked.connect(self.cancel); self.cancel_btn.setEnabled(False)
        recognize_row.addWidget(self.recognize_btn); recognize_row.addWidget(self.cancel_btn); root.addLayout(recognize_row)

        # Vérification du texte reconnu avant export
        self.verify_box = QGroupBox("Vérifier le texte reconnu avant export Word"); v = QVBoxLayout(self.verify_box)
        self.text_edit = QPlainTextEdit(); self.text_edit.setPlaceholderText("Le texte reconnu apparaîtra ici pour vérification/correction.")
        v.addWidget(self.text_edit, 1)
        # Destination + export
        dst_row = QHBoxLayout()
        self.output_edit = QLineEdit(); self.output_edit.setPlaceholderText("Dossier de destination Word")
        dst_btn = QPushButton("Dossier…"); dst_btn.clicked.connect(self.choose_output_dir)
        dst_row.addWidget(self.output_edit, 1); dst_row.addWidget(dst_btn); v.addLayout(dst_row)
        self.export_btn = QPushButton("Exporter en Word (.docx)"); self.export_btn.setObjectName("primaryButton")
        self.export_btn.clicked.connect(self.export_word); self.export_btn.setEnabled(False)
        v.addWidget(self.export_btn)
        root.addWidget(self.verify_box, 1)

    # ------------------------------------------------------------------
    def _toggle_text_editor(self):
        editable = self.mode_combo.currentData() != OCR_MODE_VISUAL
        self.verify_box.setEnabled(True)
        self.text_edit.setEnabled(editable)

    def choose_source(self):
        path = dialogs.choose_open_document(self, "Choisir un PDF scanné ou une image")
        if path:
            self.source_path = str(Path(path).resolve())
            self.source_label.setText(Path(path).name)
            self._detect()
            if not self.output_edit.text():
                self.output_edit.setText(str(Path(path).parent))

    def _detect(self):
        if not self.source_path: return
        try:
            if self.source_path.lower().endswith(".pdf"):
                scanned = pdf_service.is_scanned_pdf(self.source_path, self.password)
                self.detection_label.setText("PDF scanné (principalement images)." if scanned else "PDF numérique : du texte est déjà sélectionnable ; OCR peut-être inutile.")
            else:
                self.detection_label.setText("Image : OCR applicable.")
        except Exception as exc:  # noqa: BLE001
            self.detection_label.setText(f"Détection impossible : {exc}")

    def set_source(self, path: str, password: str | None = None) -> None:
        """Pré-remplit la source depuis le document actif de l'espace de travail."""
        self.source_path = str(Path(path).resolve())
        self.password = password
        self.source_label.setText(Path(path).name)
        if not self.output_edit.text():
            self.output_edit.setText(str(Path(path).parent))
        self._detect()

    def choose_output_dir(self):
        d = dialogs.choose_output_dir(self, "Dossier de destination Word")
        if d: self.output_edit.setText(d)

    # ------------------------------------------------------------------
    def start_ocr(self):
        if not self.source_path:
            dialogs.warn(self, "Aucune source", "Choisissez d'abord un PDF scanné ou une image."); return
        if not ocr_service.tesseract_available():
            dialogs.error(self, "Tesseract", "Le moteur Tesseract OCR n'est pas installé localement.",
                          "Installez Tesseract OCR avec les données françaises « fra »."); return

        language = self.lang_combo.currentData()
        mode = self.mode_combo.currentData()
        dpi = self.dpi_spin.value()
        preprocess = self.preprocess_check.isChecked()
        src = self.source_path

        self._work_dir = make_work_dir("ocr_")

        def job(progress, check_cancelled):
            return ocr_service.ocr_pdf(
                src, language=language, mode=mode, dpi=dpi, preprocess=preprocess,
                password=self.password,
                work_dir=str(self._work_dir), progress=progress, check_cancelled=check_cancelled)

        self.recognize_btn.setEnabled(False); self.cancel_btn.setEnabled(True); self.progress.setValue(0)
        self.export_btn.setEnabled(False)
        self._task = BackgroundTask(job)
        self._task.signals.progress.connect(self._on_progress)
        self._task.signals.result.connect(self._on_ocr_result)
        self._task.signals.error.connect(self._on_error)
        self._task.signals.finished.connect(self._on_finished)
        self._task.start()

    def cancel(self):
        if self._task: self._task.request_cancel()

    def _on_progress(self, percent, message):
        self.progress.setValue(percent); self.progress_changed.emit(percent, message)

    def _on_ocr_result(self, result: OCRResult):
        self._ocr_result = result
        if result.mode != OCR_MODE_VISUAL:
            self.text_edit.setPlainText(result.full_text)
        else:
            self.text_edit.setPlainText("(Mode fidélité visuelle : pages insérées comme images, sans texte.)")
        warnings = list(result.warnings)
        warnings += [w for p in result.pages for w in p.warnings]
        self.warnings_label.setText("Avertissements :\n- " + "\n- ".join(warnings) if warnings else "Aucun avertissement.")
        self.log_message.emit("OCR terminé : vérifiez le texte reconnu avant export.")
        self.export_btn.setEnabled(True)

    def _on_error(self, user_message, detail):
        self.log_message.emit(f"Échec OCR : {user_message}")
        dialogs.error(self, "OCR", user_message, detail or None)

    def _on_finished(self):
        self.recognize_btn.setEnabled(True); self.cancel_btn.setEnabled(False); self.progress.setValue(0)

    # ------------------------------------------------------------------
    def export_word(self):
        if not self._ocr_result:
            dialogs.warn(self, "Rien à exporter", "Lancez d'abord la reconnaissance OCR."); return
        result = self._ocr_result
        out_dir = self.output_edit.text().strip() or (str(Path(self.source_path).parent) if self.source_path else ".")
        stem = Path(self.source_path).stem if self.source_path else "ocr"
        output = Path(out_dir) / (stem + "_ocr.docx")
        if not dialogs.confirm_overwrite(self, output): return

        mode = result.mode
        verified_text = self.text_edit.toPlainText().strip()

        document = new_document(title=stem)
        if mode == OCR_MODE_VISUAL:
            for i, page in enumerate(result.pages):
                if page.image_path:
                    add_image(document, page.image_path, width_inches=6.0)
                if i < len(result.pages) - 1:
                    add_page_break(document)
        else:
            # Texte vérifié/corrigé par l'utilisateur, reconstruit en paragraphes.
            for block in _split_paragraphs(verified_text):
                add_paragraph(document, block)
            if mode == OCR_MODE_HYBRID:
                add_page_break(document)
                add_paragraph(document, "Images des pages originales :", bold=True)
                for page in result.pages:
                    if page.image_path:
                        add_image(document, page.image_path, width_inches=6.0)

        output.parent.mkdir(parents=True, exist_ok=True)
        from core.file_manager import check_free_space
        check_free_space(output.parent, 5 * 1024 * 1024)  # espace disque (section 7)
        document.save(str(output))
        verify_docx_output(output)
        self.log_message.emit(f"Export Word OCR : {output}")
        self.ocr_done.emit(str(output))
        dialogs.info(self, "Export Word", f"Fichier créé :\n{output}")
        # Nettoyage du dossier temporaire OCR (section 7).
        from config.paths import cleanup_work_dir
        cleanup_work_dir(self._work_dir)
        self._work_dir = None


def _split_paragraphs(text: str) -> list[str]:
    blocks, current = [], []
    for line in text.splitlines():
        if line.strip():
            current.append(line.strip())
        else:
            if current:
                blocks.append(" ".join(current)); current = []
    if current:
        blocks.append(" ".join(current))
    return blocks
