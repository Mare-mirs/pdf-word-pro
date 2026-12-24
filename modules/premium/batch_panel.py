"""Traitement par lots (Batch) — fonctionnalité Pro.

Permet d'appliquer une même opération PDF sur un dossier entier de fichiers
avec barre de progression globale, rapport de résultats et journal détaillé.

Opérations disponibles en batch :
  - Compression (qualité / DPI paramétrables)
  - Conversion PDF → Word
  - Conversion PDF → JPG/PNG
  - Ajout de filigrane
  - Ajout de numéros de page
  - Rotation
  - Protection par mot de passe
  - Conversion Office → PDF
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPlainTextEdit, QProgressBar, QPushButton, QSpinBox,
    QStackedWidget, QVBoxLayout, QWidget,
)

from core.task_manager import BackgroundTask
from interface import dialogs
from interface.premium_banner import PremiumGate

_FONT = "Times New Roman"


def _safe_merge_filename(name: str) -> str:
    """Normalise le nom de fusion en slug strict (empêche toute traversée de chemin)."""
    # Ne conserver que le composant filename, puis filtrer les caractères sûrs.
    base = Path(str(name or "")).name
    stem = base[:-4] if base.lower().endswith(".pdf") else base
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_-")
    slug = re.sub(r"_+", "_", slug)[:80] or "fusion_batch"
    return slug + ".pdf"


# ── Opérations disponibles en batch ──────────────────────────────────────────

BATCH_OPS = [
    # ── Opérations d'origine ──────────────────────────────────────────────────
    ("compress",      "Compresser les PDF"),
    ("pdf_to_word",   "PDF → Word (.docx)"),
    ("pdf_to_jpg",    "PDF → Images (JPG/PNG)"),
    ("watermark",     "Ajouter un filigrane"),
    ("page_numbers",  "Ajouter des numéros de page"),
    ("rotate",        "Pivoter toutes les pages"),
    ("protect",       "Protéger par mot de passe"),
    ("office_to_pdf", "Office → PDF (Word/Excel/PPT)"),
    # ── Nouvelles opérations Pro ──────────────────────────────────────────────
    ("split_half",    "✦ Fractionner en 2 parties égales"),
    ("merge_all",     "✦ Fusionner tous en un seul PDF"),
    ("ocr",           "✦ OCR (rendre le texte cherchable)"),
    ("extract_images","✦ Extraire toutes les images intégrées"),
    ("auto_pagenums", "✦ Numérotation continue automatique"),
    ("pdf_to_pptx",   "✦ PDF → PowerPoint (.pptx)"),
]


class BatchPanel(QWidget):
    """Panneau de traitement par lots — Pro uniquement."""

    log_message      = Signal(str)
    progress_changed = Signal(int, str)
    open_pdf_requested = Signal(str)
    finished_path    = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Verrou Premium
        gate = PremiumGate(
            "Traitement par lots",
            "Traitez des dossiers entiers de documents en une seule opération.<br>"
            "Compression, conversion, filigrane, numérotation… sur tous vos fichiers à la fois.",
        )
        if gate.is_locked():
            root.addWidget(gate)
            gate.unlock_requested.connect(self._on_unlock)
            self._gate = gate
            return
        self._gate = None
        self._build_ui(root)

    def _on_unlock(self):
        """Recharge le panneau après activation d'une licence."""
        # Reconstruire : vider le layout et recréer
        while self.layout().count():
            item = self.layout().takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        from core.license import license_info
        if license_info().can_use_premium():
            self._build_ui(self.layout())

    def _build_ui(self, root):
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(20, 16, 20, 20)
        lay.setSpacing(14)

        title = QLabel("✦  Traitement par lots")
        title.setObjectName("panelTitle")
        lay.addWidget(title)

        desc = QLabel(
            "Appliquez une opération sur tous les fichiers d'un dossier en une seule fois.\n"
            "Un rapport détaillé est généré à la fin."
        )
        desc.setWordWrap(True)
        desc.setObjectName("muted")
        lay.addWidget(desc)

        # ── Dossier source ────────────────────────────────────────────────────
        src_grp = QGroupBox("1 · Dossier / fichiers sources")
        src_lay = QVBoxLayout(src_grp)

        dir_row = QHBoxLayout()
        self._src_dir_lbl = QLabel("Aucun dossier sélectionné")
        self._src_dir_lbl.setObjectName("muted")
        dir_btn = QPushButton("Choisir un dossier…")
        dir_btn.clicked.connect(self._choose_src_dir)
        dir_row.addWidget(self._src_dir_lbl, 1)
        dir_row.addWidget(dir_btn)
        src_lay.addLayout(dir_row)

        self._src_list = QListWidget()
        self._src_list.setMaximumHeight(120)
        src_lay.addWidget(self._src_list)

        file_row = QHBoxLayout()
        add_files_btn = QPushButton("+ Ajouter des fichiers")
        add_files_btn.clicked.connect(self._add_files)
        clear_btn = QPushButton("Vider la liste")
        clear_btn.clicked.connect(self._src_list.clear)
        file_row.addWidget(add_files_btn)
        file_row.addWidget(clear_btn)
        file_row.addStretch(1)
        src_lay.addLayout(file_row)

        self._recursive_chk = QCheckBox("Inclure les sous-dossiers")
        src_lay.addWidget(self._recursive_chk)
        lay.addWidget(src_grp)

        # ── Opération ─────────────────────────────────────────────────────────
        op_grp = QGroupBox("2 · Opération à appliquer")
        op_lay = QVBoxLayout(op_grp)

        self._op_combo = QComboBox()
        for key, label in BATCH_OPS:
            self._op_combo.addItem(label, key)
        self._op_combo.currentIndexChanged.connect(self._on_op_changed)
        op_lay.addWidget(self._op_combo)

        # Paramètres spécifiques par opération (stack)
        self._params_stack = QStackedWidget()
        self._params_stack.addWidget(self._build_compress_params())   # 0  compress
        self._params_stack.addWidget(QWidget())                       # 1  pdf_to_word
        self._params_stack.addWidget(self._build_image_params())      # 2  pdf_to_jpg
        self._params_stack.addWidget(self._build_watermark_params())  # 3  watermark
        self._params_stack.addWidget(self._build_pagenums_params())   # 4  page_numbers
        self._params_stack.addWidget(self._build_rotate_params())     # 5  rotate
        self._params_stack.addWidget(self._build_protect_params())    # 6  protect
        self._params_stack.addWidget(QWidget())                       # 7  office_to_pdf
        self._params_stack.addWidget(QWidget())                       # 8  split_half
        self._params_stack.addWidget(self._build_merge_params())      # 9  merge_all
        self._params_stack.addWidget(self._build_ocr_params())        # 10 ocr
        self._params_stack.addWidget(QWidget())                       # 11 extract_images
        self._params_stack.addWidget(self._build_autonum_params())    # 12 auto_pagenums
        self._params_stack.addWidget(self._build_pptx_params())       # 13 pdf_to_pptx
        op_lay.addWidget(self._params_stack)
        lay.addWidget(op_grp)

        # ── Dossier de sortie ─────────────────────────────────────────────────
        out_grp = QGroupBox("3 · Dossier de sortie")
        out_lay = QHBoxLayout(out_grp)
        self._out_dir_lbl = QLabel("Même dossier que les sources (_batch)")
        self._out_dir_lbl.setObjectName("muted")
        out_btn = QPushButton("Choisir…")
        out_btn.clicked.connect(self._choose_out_dir)
        out_lay.addWidget(self._out_dir_lbl, 1)
        out_lay.addWidget(out_btn)
        lay.addWidget(out_grp)

        # ── Progression ───────────────────────────────────────────────────────
        self._progress_lbl = QLabel("")
        self._progress_lbl.setObjectName("muted")
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        lay.addWidget(self._progress_lbl)
        lay.addWidget(self._progress_bar)

        # ── Journal des résultats ─────────────────────────────────────────────
        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumHeight(130)
        self._log.setPlaceholderText("Les résultats du traitement apparaîtront ici…")
        lay.addWidget(self._log)

        # ── Bouton lancer ─────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        self._run_btn = QPushButton("▶  Lancer le traitement par lots")
        self._run_btn.setObjectName("primaryButton")
        self._run_btn.setFixedHeight(44)
        self._run_btn.clicked.connect(self._run_batch)
        self._cancel_btn = QPushButton("■  Annuler")
        self._cancel_btn.setEnabled(False)
        self._cancel_btn.clicked.connect(self._cancel)
        btn_row.addWidget(self._run_btn, 1)
        btn_row.addWidget(self._cancel_btn)
        lay.addLayout(btn_row)

        root.addWidget(inner)

        # État
        self._src_dir: str | None = None
        self._out_dir: str | None = None
        self._task: BackgroundTask | None = None

    # ── Params par opération ──────────────────────────────────────────────────

    def _build_compress_params(self) -> QWidget:
        w = QWidget(); f = QFormLayout(w)
        self._c_quality = QSpinBox(); self._c_quality.setRange(10, 95); self._c_quality.setValue(60); self._c_quality.setSuffix(" %")
        self._c_dpi = QSpinBox(); self._c_dpi.setRange(72, 300); self._c_dpi.setValue(150); self._c_dpi.setSuffix(" dpi")
        f.addRow("Qualité images :", self._c_quality)
        f.addRow("Résolution max :", self._c_dpi)
        return w

    def _build_image_params(self) -> QWidget:
        w = QWidget(); f = QFormLayout(w)
        self._i_fmt = QComboBox(); self._i_fmt.addItems(["jpg", "png"])
        self._i_dpi = QSpinBox(); self._i_dpi.setRange(72, 400); self._i_dpi.setValue(150); self._i_dpi.setSuffix(" dpi")
        f.addRow("Format :", self._i_fmt)
        f.addRow("Résolution :", self._i_dpi)
        return w

    def _build_watermark_params(self) -> QWidget:
        w = QWidget(); f = QFormLayout(w)
        self._wm_text = QLineEdit("CONFIDENTIEL")
        self._wm_opacity = QDoubleSpinBox(); self._wm_opacity.setRange(0.05, 1.0); self._wm_opacity.setValue(0.2)
        self._wm_size = QSpinBox(); self._wm_size.setRange(8, 200); self._wm_size.setValue(48)
        f.addRow("Texte :", self._wm_text)
        f.addRow("Opacité :", self._wm_opacity)
        f.addRow("Taille police :", self._wm_size)
        return w

    def _build_pagenums_params(self) -> QWidget:
        w = QWidget(); f = QFormLayout(w)
        self._pn_start = QSpinBox(); self._pn_start.setRange(1, 9999); self._pn_start.setValue(1)
        self._pn_pos = QComboBox(); self._pn_pos.addItems(["bas-centre", "bas-droite", "bas-gauche", "haut-centre"])
        self._pn_fmt = QLineEdit("Page {n} / {total}")
        f.addRow("Commencer à :", self._pn_start)
        f.addRow("Position :", self._pn_pos)
        f.addRow("Format :", self._pn_fmt)
        return w

    def _build_rotate_params(self) -> QWidget:
        w = QWidget(); f = QFormLayout(w)
        self._rot_angle = QComboBox(); self._rot_angle.addItems(["90", "180", "270"])
        f.addRow("Rotation :", self._rot_angle)
        return w

    def _build_protect_params(self) -> QWidget:
        w = QWidget(); f = QFormLayout(w)
        self._prot_pw = QLineEdit(); self._prot_pw.setEchoMode(QLineEdit.Password)
        self._prot_pw.setPlaceholderText("Mot de passe à appliquer")
        f.addRow("Mot de passe :", self._prot_pw)
        return w

    def _build_merge_params(self) -> QWidget:
        """Paramètre pour l'opération merge_all : nom du fichier de sortie."""
        w = QWidget(); f = QFormLayout(w)
        self._merge_name = QLineEdit("fusion_batch.pdf")
        self._merge_name.setPlaceholderText("Nom du PDF fusionné")
        f.addRow("Nom du fichier de sortie :", self._merge_name)
        return w

    def _build_ocr_params(self) -> QWidget:
        w = QWidget(); f = QFormLayout(w)
        self._ocr_lang = QComboBox()
        self._ocr_lang.addItems(["fra", "eng", "fra+eng", "deu", "spa", "ita"])
        self._ocr_dpi = QSpinBox(); self._ocr_dpi.setRange(150, 600); self._ocr_dpi.setValue(300)
        self._ocr_dpi.setSuffix(" dpi")
        f.addRow("Langue OCR :", self._ocr_lang)
        f.addRow("Résolution :", self._ocr_dpi)
        return w

    def _build_autonum_params(self) -> QWidget:
        w = QWidget(); f = QFormLayout(w)
        self._an_start  = QSpinBox(); self._an_start.setRange(1, 9999); self._an_start.setValue(1)
        self._an_pos    = QComboBox()
        self._an_pos.addItems(["bas-centre", "bas-droite", "bas-gauche", "haut-centre"])
        self._an_fmt    = QLineEdit("Page {n} / {total}")
        f.addRow("Premier numéro :", self._an_start)
        f.addRow("Position :",       self._an_pos)
        f.addRow("Format :",         self._an_fmt)
        return w

    def _build_pptx_params(self) -> QWidget:
        w = QWidget(); f = QFormLayout(w)
        self._pptx_dpi = QSpinBox(); self._pptx_dpi.setRange(72, 300); self._pptx_dpi.setValue(150)
        self._pptx_dpi.setSuffix(" dpi")
        f.addRow("Résolution slides :", self._pptx_dpi)
        return w

    def _on_op_changed(self, idx: int):
        self._params_stack.setCurrentIndex(idx)

    # ── Sélection des fichiers / dossiers ─────────────────────────────────────

    def _choose_src_dir(self):
        path = dialogs.choose_output_dir(self, "Dossier source")
        if path:
            self._src_dir = path
            self._src_dir_lbl.setText(path)
            self._load_dir_files(path)

    def _load_dir_files(self, path: str):
        self._src_list.clear()
        p = Path(path)
        exts = {".pdf"} if self._op_combo.currentData() not in ("office_to_pdf",) else {".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx"}
        pattern = "**/*" if self._recursive_chk.isChecked() else "*"
        files = [f for f in p.glob(pattern) if f.suffix.lower() in exts and f.is_file()]
        for f in sorted(files):
            item = QListWidgetItem(f.name)
            item.setData(Qt.UserRole, str(f))
            item.setToolTip(str(f))
            self._src_list.addItem(item)
        self._progress_lbl.setText(f"{len(files)} fichier(s) trouvé(s)")

    def _add_files(self):
        paths = dialogs.choose_open_pdfs(self, "Ajouter des fichiers")
        for path in paths:
            existing = [self._src_list.item(i).data(Qt.UserRole) for i in range(self._src_list.count())]
            if path not in existing:
                item = QListWidgetItem(Path(path).name)
                item.setData(Qt.UserRole, path)
                item.setToolTip(path)
                self._src_list.addItem(item)

    def _choose_out_dir(self):
        path = dialogs.choose_output_dir(self, "Dossier de sortie")
        if path:
            self._out_dir = path
            self._out_dir_lbl.setText(path)

    # ── Exécution ─────────────────────────────────────────────────────────────

    def _files(self) -> list[str]:
        return [self._src_list.item(i).data(Qt.UserRole) for i in range(self._src_list.count())]

    def _run_batch(self):
        files = self._files()
        if not files:
            dialogs.warn(self, "Aucun fichier", "Ajoutez des fichiers ou choisissez un dossier source.")
            return
        op = self._op_combo.currentData()
        out_dir = self._out_dir or (
            str(Path(files[0]).parent / (self._op_combo.currentText().replace(" ", "_").replace("/", "_") + "_batch"))
        )
        try:
            params = self._collect_params(op)
        except ValueError as exc:
            dialogs.error(self, "Paramètres invalides", str(exc))
            return

        Path(out_dir).mkdir(parents=True, exist_ok=True)

        self._run_btn.setEnabled(False)
        self._cancel_btn.setEnabled(True)
        self._log.clear()
        self._progress_bar.setValue(0)

        task = BackgroundTask(self._batch_job, files=files, op=op, out_dir=out_dir, params=params, name="Traitement par lots")
        self._task = task
        task.signals.progress.connect(self._on_progress)
        task.signals.result.connect(self._on_result)
        task.signals.error.connect(self._on_error)
        task.signals.finished.connect(self._on_finished)
        task.start()

    @staticmethod
    def _batch_job(progress, check_cancelled, *, files, op, out_dir, params):
        from services import pdf_service, conversion_service
        total = len(files)
        ok_count = 0
        fail_count = 0
        merge_sources: list[str] = []   # pour l'opération merge_all
        report_lines = [f"=== Traitement par lots : {op} ===", f"Fichiers : {total}", ""]
        t0 = time.monotonic()

        for i, src_path in enumerate(files):
            check_cancelled()
            pct = int(100 * i / total)
            name = Path(src_path).name
            progress(pct, f"[{i+1}/{total}]  {name}")
            out_path = str(Path(out_dir) / Path(src_path).stem) + f"_{op}_out"
            try:
                if op == "compress":
                    out_path += ".pdf"
                    pdf_service.compress_pdf(src_path, out_path,
                        image_quality=params["quality"], dpi=params["dpi"])
                elif op == "pdf_to_word":
                    out_path += ".docx"
                    conversion_service.pdf_to_word(src_path, out_path)
                elif op == "pdf_to_jpg":
                    out_subdir = Path(out_dir) / Path(src_path).stem
                    pdf_service.pdf_to_images(src_path, out_subdir,
                        fmt=params["fmt"], dpi=params["dpi"])
                    out_path = str(out_subdir)
                elif op == "watermark":
                    out_path += ".pdf"
                    pdf_service.watermark_pdf(src_path, out_path,
                        params["text"], opacity=params["opacity"], font_size=params["size"])
                elif op == "page_numbers":
                    out_path += ".pdf"
                    pdf_service.add_page_numbers(src_path, out_path,
                        start_at=params["start"], position=params["pos"], fmt=params["fmt"])
                elif op == "rotate":
                    out_path += ".pdf"
                    n = pdf_service.page_count(src_path)
                    pdf_service.rotate_pages(src_path, list(range(n)), params["angle"], out_path)
                elif op == "protect":
                    out_path += ".pdf"
                    pdf_service.protect_pdf(src_path, out_path, params["password"])
                elif op == "office_to_pdf":
                    out_path += ".pdf"
                    conversion_service.office_to_pdf(src_path, out_path)
                # ── Nouvelles opérations ──────────────────────────────────────
                elif op == "split_half":
                    # Fractionner en 2 parties dans un sous-dossier
                    out_subdir = Path(out_dir) / Path(src_path).stem
                    out_subdir.mkdir(parents=True, exist_ok=True)
                    parts = pdf_service.split_pdf_by_ranges_string(
                        src_path,
                        [f"1-{max(1, pdf_service.page_count(src_path)//2)}",
                         f"{max(2, pdf_service.page_count(src_path)//2 + 1)}-{pdf_service.page_count(src_path)}"],
                        str(out_subdir),
                        name_prefix=Path(src_path).stem,
                    )
                    out_path = str(out_subdir)
                elif op == "merge_all":
                    # Fusion gérée après la boucle — on accumule ici
                    merge_sources.append(src_path)
                    report_lines.append(f"  ➕  {name}  (ajouté à la fusion)")
                    ok_count += 1
                    continue
                elif op == "ocr":
                    out_path += "_ocr.docx"
                    from services import ocr_service
                    ocr_service.ocr_to_docx(
                        src_path, out_path,
                        language=params.get("lang", "fra"),
                        dpi=params.get("dpi", 300),
                    )
                elif op == "extract_images":
                    out_subdir = Path(out_dir) / (Path(src_path).stem + "_images")
                    imgs = pdf_service.extract_images_from_pdf(src_path, str(out_subdir))
                    out_path = str(out_subdir)
                elif op == "auto_pagenums":
                    out_path += "_num.pdf"
                    pdf_service.add_page_numbers(
                        src_path, out_path,
                        start_at=params.get("start", 1),
                        position=params.get("pos", "bas-centre"),
                        fmt=params.get("fmt", "Page {n} / {total}"),
                    )
                elif op == "pdf_to_pptx":
                    out_path += ".pptx"
                    conversion_service.pdf_to_pptx(src_path, out_path,
                                                   dpi=params.get("dpi", 150))
                report_lines.append(f"  ✅  {name}")
                ok_count += 1
            except Exception as exc:   # noqa: BLE001
                report_lines.append(f"  ❌  {name} — {exc}")
                fail_count += 1

        # ── Finalisation merge_all ────────────────────────────────────────────
        if op == "merge_all" and merge_sources:
            check_cancelled()
            progress(95, f"Fusion de {len(merge_sources)} fichier(s)…")
            merge_name = _safe_merge_filename(params.get("merge_name", "fusion_batch.pdf"))
            out_root = Path(out_dir).resolve()
            merged_path = (out_root / merge_name).resolve()
            merged_out = str(merged_path)
            try:
                if not merged_path.is_relative_to(out_root):
                    raise ValueError("Nom de fichier de fusion non autorisé.")
                pdf_service.merge_pdfs(merge_sources, merged_out)
                report_lines.append(f"  ✅  Fusion → {merge_name}  ({len(merge_sources)} fichier(s))")
                ok_count += 1
            except Exception as exc:   # noqa: BLE001
                report_lines.append(f"  ❌  Fusion échouée — {exc}")
                fail_count += 1

        elapsed = time.monotonic() - t0
        report_lines += [
            "",
            f"Résultat : {ok_count} réussi(s), {fail_count} échoué(s)",
            f"Durée totale : {int(elapsed)} s",
            f"Dossier de sortie : {out_dir}",
        ]
        progress(100, f"Terminé — {ok_count}/{total} réussi(s)")
        return "\n".join(report_lines)

    def _collect_params(self, op: str) -> dict:
        p: dict = {}
        if op == "compress":
            p["quality"] = self._c_quality.value()
            p["dpi"]     = self._c_dpi.value()
        elif op == "pdf_to_jpg":
            p["fmt"] = self._i_fmt.currentText()
            p["dpi"] = self._i_dpi.value()
        elif op == "watermark":
            p["text"]    = self._wm_text.text() or "CONFIDENTIEL"
            p["opacity"] = self._wm_opacity.value()
            p["size"]    = self._wm_size.value()
        elif op == "page_numbers":
            p["start"] = self._pn_start.value()
            p["pos"]   = self._pn_pos.currentText()
            p["fmt"]   = self._pn_fmt.text() or "Page {n} / {total}"
        elif op == "rotate":
            p["angle"] = int(self._rot_angle.currentText())
        elif op == "protect":
            pw = self._prot_pw.text().strip()
            if not pw:
                dialogs.warn(self, "Mot de passe", "Indiquez un mot de passe pour la protection.")
                raise ValueError("Mot de passe manquant")
            p["password"] = pw
        elif op == "merge_all":
            p["merge_name"] = _safe_merge_filename(self._merge_name.text())
        elif op == "ocr":
            p["lang"] = self._ocr_lang.currentText()
            p["dpi"]  = self._ocr_dpi.value()
        elif op == "auto_pagenums":
            p["start"] = self._an_start.value()
            p["pos"]   = self._an_pos.currentText()
            p["fmt"]   = self._an_fmt.text() or "Page {n} / {total}"
        elif op == "pdf_to_pptx":
            p["dpi"] = self._pptx_dpi.value()
        return p

    def _on_progress(self, pct: int, msg: str):
        self._progress_bar.setValue(pct)
        self._progress_lbl.setText(msg)
        self.progress_changed.emit(pct, msg)

    def _on_result(self, report: str):
        self._log.setPlainText(report)
        self.log_message.emit(report.splitlines()[-3] if report else "Batch terminé.")

    def _on_error(self, msg: str, detail: str):
        self._log.appendPlainText(f"ERREUR : {msg}")
        self.log_message.emit(f"Batch échoué : {msg}")
        dialogs.error(self, "Traitement par lots", msg, detail or None)

    def _on_finished(self):
        self._run_btn.setEnabled(True)
        self._cancel_btn.setEnabled(False)
        self._task = None

    def _cancel(self):
        if self._task:
            self._task.request_cancel()
