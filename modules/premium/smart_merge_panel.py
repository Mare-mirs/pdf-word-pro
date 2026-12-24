"""Fusion intelligente de PDF — fonctionnalité Pro ✦

Fonctionnalités avancées vs la fusion basique :
  • Tri automatique par nom / date / taille / numéro détecté
  • Détection et signalement des doublons (hash SHA-256)
  • Prévisualisation de l'ordre avant fusion
  • Aperçu du nombre de pages total estimé
  • Options : sauter les pages vierges, ajouter un séparateur entre fichiers,
    numéroter les pages en continu, insérer une page de garde
  • Rapport détaillé après fusion
"""
from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPlainTextEdit, QProgressBar, QPushButton,
    QVBoxLayout, QWidget,
)

from core.task_manager import BackgroundTask
from interface import dialogs
from interface.premium_banner import PremiumGate

_FONT = "Times New Roman"


class SmartMergePanel(QWidget):
    """Fusion intelligente de PDF avec tri, déduplication et options avancées."""

    log_message      = Signal(str)
    progress_changed = Signal(int, str)
    finished_path    = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        gate = PremiumGate(
            "Fusion intelligente",
            "Fusionnez des PDF avec tri automatique, détection de doublons,<br>"
            "numérotation continue et insertion d'une page de garde personnalisée.",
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

        title = QLabel("✦  Fusion intelligente de PDF")
        title.setObjectName("panelTitle")
        lay.addWidget(title)

        desc = QLabel(
            "Ajoutez vos fichiers, triez-les automatiquement, "
            "détectez les doublons et configurez les options avancées avant de fusionner."
        )
        desc.setWordWrap(True); desc.setObjectName("muted")
        lay.addWidget(desc)

        # ── Liste des fichiers ────────────────────────────────────────────────
        files_grp = QGroupBox("1 · Fichiers à fusionner")
        f_lay = QVBoxLayout(files_grp)

        btn_row = QHBoxLayout()
        add_btn   = QPushButton("＋  Ajouter des PDF")
        dir_btn   = QPushButton("📁  Ajouter un dossier")
        up_btn    = QPushButton("↑")
        down_btn  = QPushButton("↓")
        del_btn   = QPushButton("✕  Retirer")
        clear_btn = QPushButton("Vider")
        for b in (add_btn, dir_btn, up_btn, down_btn, del_btn, clear_btn):
            btn_row.addWidget(b)
        btn_row.addStretch(1)
        f_lay.addLayout(btn_row)

        self._file_list = QListWidget()
        self._file_list.setSelectionMode(QListWidget.ExtendedSelection)
        self._file_list.setMinimumHeight(140)
        self._file_list.setAcceptDrops(True)
        f_lay.addWidget(self._file_list)

        # Statistiques
        self._stats_lbl = QLabel("0 fichier(s) · 0 page(s) estimée(s)")
        self._stats_lbl.setObjectName("muted")
        f_lay.addWidget(self._stats_lbl)

        lay.addWidget(files_grp)

        add_btn.clicked.connect(self._add_files)
        dir_btn.clicked.connect(self._add_dir)
        up_btn.clicked.connect(lambda: self._move(-1))
        down_btn.clicked.connect(lambda: self._move(1))
        del_btn.clicked.connect(self._remove_selected)
        clear_btn.clicked.connect(self._clear)

        # ── Tri automatique ───────────────────────────────────────────────────
        sort_grp = QGroupBox("2 · Tri automatique")
        s_lay = QHBoxLayout(sort_grp)
        self._sort_combo = QComboBox()
        self._sort_combo.addItems([
            "Ordre actuel (manuel)",
            "Tri alphabétique (A → Z)",
            "Tri alphabétique inversé (Z → A)",
            "Tri par date de modification (récent en dernier)",
            "Tri par date de modification (récent en premier)",
            "Tri par taille (petits en premier)",
            "Tri par taille (grands en premier)",
            "Tri par numéro détecté dans le nom",
        ])
        apply_sort_btn = QPushButton("Appliquer le tri")
        apply_sort_btn.clicked.connect(self._apply_sort)
        s_lay.addWidget(QLabel("Tri :"))
        s_lay.addWidget(self._sort_combo, 1)
        s_lay.addWidget(apply_sort_btn)
        lay.addWidget(sort_grp)

        # ── Doublons ──────────────────────────────────────────────────────────
        dup_grp = QGroupBox("3 · Détection des doublons")
        d_lay = QHBoxLayout(dup_grp)
        self._dup_lbl = QLabel("Non vérifiés")
        self._dup_lbl.setObjectName("muted")
        check_dup_btn = QPushButton("🔍  Détecter les doublons")
        check_dup_btn.clicked.connect(self._detect_duplicates)
        rm_dup_btn = QPushButton("✕  Supprimer les doublons")
        rm_dup_btn.clicked.connect(self._remove_duplicates)
        d_lay.addWidget(self._dup_lbl, 1)
        d_lay.addWidget(check_dup_btn)
        d_lay.addWidget(rm_dup_btn)
        lay.addWidget(dup_grp)

        # ── Options avancées ──────────────────────────────────────────────────
        opts_grp = QGroupBox("4 · Options avancées")
        o_lay = QVBoxLayout(opts_grp)
        self._chk_num_pages   = QCheckBox("Numéroter les pages en continu après fusion")
        self._chk_cover       = QCheckBox("Insérer une page de garde personnalisée")
        self._chk_separators  = QCheckBox("Insérer une page blanche entre chaque fichier")
        self._chk_skip_blank  = QCheckBox("Sauter les pages vierges détectées")
        self._chk_bookmarks   = QCheckBox("Créer des signets (bookmarks) par fichier fusionné")
        for chk in (self._chk_num_pages, self._chk_cover, self._chk_separators,
                    self._chk_skip_blank, self._chk_bookmarks):
            o_lay.addWidget(chk)
        self._chk_num_pages.setChecked(True)
        self._chk_bookmarks.setChecked(True)

        # Champs page de garde (conditionnels)
        self._cover_widget = QWidget()
        c_form = QFormLayout(self._cover_widget)
        self._cover_title  = QLineEdit(); self._cover_title.setPlaceholderText("Titre principal")
        self._cover_sub    = QLineEdit(); self._cover_sub.setPlaceholderText("Sous-titre ou auteur")
        self._cover_date   = QCheckBox("Inclure la date du jour")
        self._cover_date.setChecked(True)
        c_form.addRow("Titre :",      self._cover_title)
        c_form.addRow("Sous-titre :", self._cover_sub)
        c_form.addRow("",             self._cover_date)
        self._cover_widget.setVisible(False)
        self._chk_cover.toggled.connect(self._cover_widget.setVisible)
        o_lay.addWidget(self._cover_widget)
        lay.addWidget(opts_grp)

        # ── Sortie ────────────────────────────────────────────────────────────
        out_row = QHBoxLayout()
        self._out_lbl = QLabel("Choisissez le fichier de sortie")
        self._out_lbl.setObjectName("muted")
        out_btn = QPushButton("Enregistrer sous…")
        out_btn.clicked.connect(self._choose_out)
        out_row.addWidget(self._out_lbl, 1)
        out_row.addWidget(out_btn)
        lay.addLayout(out_row)

        # ── Progression + log ─────────────────────────────────────────────────
        self._progress = QProgressBar(); self._progress.setValue(0)
        self._progress_lbl = QLabel(""); self._progress_lbl.setObjectName("muted")
        lay.addWidget(self._progress_lbl)
        lay.addWidget(self._progress)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True); self._log.setMaximumHeight(100)
        lay.addWidget(self._log)

        # ── Bouton principal ──────────────────────────────────────────────────
        btn_row2 = QHBoxLayout()
        self._run_btn = QPushButton("🔗  Fusionner les documents")
        self._run_btn.setObjectName("primaryButton"); self._run_btn.setFixedHeight(44)
        self._run_btn.clicked.connect(self._run)
        self._cancel_btn = QPushButton("■  Annuler")
        self._cancel_btn.setEnabled(False)
        self._cancel_btn.clicked.connect(self._cancel)
        btn_row2.addWidget(self._run_btn, 1)
        btn_row2.addWidget(self._cancel_btn)
        lay.addLayout(btn_row2)

        root.addWidget(inner)

        self._out_path: str | None = None
        self._task: BackgroundTask | None = None
        self._hashes: dict[str, list[str]] = {}  # hash → [paths]

    # ── Gestion des fichiers ──────────────────────────────────────────────────

    def _add_files(self):
        paths = dialogs.choose_open_pdfs(self, "Ajouter des PDF")
        for p in paths:
            self._add_item(p)
        self._refresh_stats()

    def _add_dir(self):
        d = dialogs.choose_output_dir(self, "Dossier de PDF à fusionner")
        if d:
            for p in sorted(Path(d).glob("*.pdf")):
                self._add_item(str(p))
        self._refresh_stats()

    def _add_item(self, path: str):
        existing = [self._file_list.item(i).data(Qt.UserRole)
                    for i in range(self._file_list.count())]
        if path in existing:
            return
        try:
            from services import pdf_service
            n = pdf_service.page_count(path)
            label = f"{Path(path).name}  ({n} p.)"
        except Exception:
            n = 0
            label = f"{Path(path).name}  (? p.)"
        item = QListWidgetItem(label)
        item.setData(Qt.UserRole, path)
        item.setData(Qt.UserRole + 1, n)
        item.setToolTip(path)
        self._file_list.addItem(item)

    def _move(self, direction: int):
        rows = sorted(
            [self._file_list.row(i) for i in self._file_list.selectedItems()],
            reverse=(direction > 0)
        )
        for row in rows:
            target = row + direction
            if target < 0 or target >= self._file_list.count():
                continue
            item = self._file_list.takeItem(row)
            self._file_list.insertItem(target, item)
            item.setSelected(True)

    def _remove_selected(self):
        for item in self._file_list.selectedItems():
            self._file_list.takeItem(self._file_list.row(item))
        self._refresh_stats()

    def _clear(self):
        self._file_list.clear()
        self._refresh_stats()

    def _refresh_stats(self):
        n = self._file_list.count()
        total_pages = sum(
            self._file_list.item(i).data(Qt.UserRole + 1) or 0
            for i in range(n)
        )
        self._stats_lbl.setText(f"{n} fichier(s) · {total_pages} page(s) estimée(s)")

    def _paths(self) -> list[str]:
        return [self._file_list.item(i).data(Qt.UserRole)
                for i in range(self._file_list.count())]

    # ── Tri ───────────────────────────────────────────────────────────────────

    def _apply_sort(self):
        idx = self._sort_combo.currentIndex()
        paths = self._paths()
        if idx == 0:
            return  # ordre manuel
        elif idx == 1:
            paths.sort(key=lambda p: Path(p).name.lower())
        elif idx == 2:
            paths.sort(key=lambda p: Path(p).name.lower(), reverse=True)
        elif idx == 3:
            paths.sort(key=lambda p: Path(p).stat().st_mtime)
        elif idx == 4:
            paths.sort(key=lambda p: Path(p).stat().st_mtime, reverse=True)
        elif idx == 5:
            paths.sort(key=lambda p: Path(p).stat().st_size)
        elif idx == 6:
            paths.sort(key=lambda p: Path(p).stat().st_size, reverse=True)
        elif idx == 7:
            def num_key(p):
                nums = re.findall(r"\d+", Path(p).stem)
                return int(nums[-1]) if nums else 0
            paths.sort(key=num_key)

        self._file_list.clear()
        for p in paths:
            self._add_item(p)
        self._refresh_stats()

    # ── Doublons ──────────────────────────────────────────────────────────────

    def _detect_duplicates(self):
        paths = self._paths()
        if not paths:
            return
        self._hashes = {}
        for p in paths:
            try:
                h = hashlib.sha256(Path(p).read_bytes()).hexdigest()
            except Exception:
                h = p
            self._hashes.setdefault(h, []).append(p)

        dups = {h: v for h, v in self._hashes.items() if len(v) > 1}
        if not dups:
            self._dup_lbl.setText("✅  Aucun doublon détecté")
            self._dup_lbl.setStyleSheet("color: #1b6b3f;")
        else:
            total = sum(len(v) - 1 for v in dups.values())
            self._dup_lbl.setText(f"⚠  {total} doublon(s) détecté(s)")
            self._dup_lbl.setStyleSheet("color: #c0392b; font-weight: bold;")
            # Surligner en rouge
            for i in range(self._file_list.count()):
                item = self._file_list.item(i)
                p = item.data(Qt.UserRole)
                h = hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).exists() else p
                if h in dups:
                    item.setForeground(Qt.red)

    def _remove_duplicates(self):
        if not self._hashes:
            self._detect_duplicates()
        seen: set[str] = set()
        to_remove = []
        for i in range(self._file_list.count()):
            p = self._file_list.item(i).data(Qt.UserRole)
            try:
                h = hashlib.sha256(Path(p).read_bytes()).hexdigest()
            except Exception:
                h = p
            if h in seen:
                to_remove.append(i)
            else:
                seen.add(h)
        for i in sorted(to_remove, reverse=True):
            self._file_list.takeItem(i)
        self._dup_lbl.setText(f"✅  {len(to_remove)} doublon(s) supprimé(s)")
        self._dup_lbl.setStyleSheet("color: #1b6b3f;")
        self._refresh_stats()

    # ── Sortie ────────────────────────────────────────────────────────────────

    def _choose_out(self):
        path = dialogs.choose_save_pdf(self, "Fichier de sortie fusionné", "fusion_intelligente.pdf")
        if path:
            self._out_path = path
            self._out_lbl.setText(Path(path).name)

    # ── Exécution ─────────────────────────────────────────────────────────────

    def _run(self):
        paths = self._paths()
        if len(paths) < 2:
            dialogs.warn(self, "Fichiers insuffisants", "Ajoutez au moins 2 fichiers PDF."); return
        if not self._out_path:
            dialogs.warn(self, "Sortie manquante", "Choisissez le fichier de sortie."); return
        if not dialogs.confirm_overwrite(self, self._out_path): return

        opts = {
            "num_pages":   self._chk_num_pages.isChecked(),
            "separator":   self._chk_separators.isChecked(),
            "skip_blank":  self._chk_skip_blank.isChecked(),
            "bookmarks":   self._chk_bookmarks.isChecked(),
            "cover":       self._chk_cover.isChecked(),
            "cover_title": self._cover_title.text().strip(),
            "cover_sub":   self._cover_sub.text().strip(),
            "cover_date":  self._cover_date.isChecked(),
        }

        self._run_btn.setEnabled(False); self._cancel_btn.setEnabled(True)
        self._log.clear(); self._progress.setValue(0)
        out = self._out_path

        task = BackgroundTask(self._merge_job, paths=paths, out=out, opts=opts,
                              name="Fusion intelligente")
        self._task = task
        task.signals.progress.connect(lambda p, m: (self._progress.setValue(p),
                                                     self._progress_lbl.setText(m)))
        task.signals.result.connect(self._on_result)
        task.signals.error.connect(lambda u, d: (dialogs.error(self, "Fusion", u, d),
                                                  self._run_btn.setEnabled(True),
                                                  self._cancel_btn.setEnabled(False)))
        task.signals.finished.connect(lambda: (self._run_btn.setEnabled(True),
                                                self._cancel_btn.setEnabled(False)))
        task.start()

    @staticmethod
    def _merge_job(progress, check_cancelled, *, paths, out, opts):
        from services import pdf_service
        t0 = time.monotonic()
        total = len(paths)
        report = ["=== FUSION INTELLIGENTE ===", f"Fichiers : {total}", ""]

        progress(5, "Préparation…")
        import pymupdf as fitz
        merged = fitz.open()
        blank_pages_skipped = 0

        # Page de garde
        if opts["cover"] and (opts["cover_title"] or opts["cover_sub"]):
            check_cancelled()
            progress(8, "Création de la page de garde…")
            cover_doc = fitz.open()
            page = cover_doc.new_page(width=595, height=842)
            y = 300
            if opts["cover_title"]:
                page.insert_text((50, y), opts["cover_title"],
                                 fontsize=28, fontname="helv", color=(0.06, 0.30, 0.18))
                y += 50
            if opts["cover_sub"]:
                page.insert_text((50, y), opts["cover_sub"],
                                 fontsize=16, fontname="helv", color=(0.3, 0.3, 0.3))
                y += 36
            if opts["cover_date"]:
                from datetime import date
                page.insert_text((50, y), date.today().strftime("%d/%m/%Y"),
                                 fontsize=12, fontname="helv", color=(0.5, 0.5, 0.5))
            merged.insert_pdf(cover_doc)
            cover_doc.close()
            report.append("✅  Page de garde insérée")

        for i, src_path in enumerate(paths):
            check_cancelled()
            pct = 10 + int(80 * i / total)
            name = Path(src_path).name
            progress(pct, f"[{i+1}/{total}]  {name}")

            try:
                src_doc = fitz.open(src_path)
                pages_added = 0
                for pg_idx in range(src_doc.page_count):
                    page = src_doc.load_page(pg_idx)
                    if opts["skip_blank"] and not page.get_text().strip() and not page.get_images():
                        blank_pages_skipped += 1
                        continue
                    merged.insert_pdf(src_doc, from_page=pg_idx, to_page=pg_idx)
                    pages_added += 1
                # Signet au début du fichier
                if opts["bookmarks"] and pages_added > 0:
                    page_num = merged.page_count - pages_added
                    merged.set_toc(merged.get_toc() + [[1, name, page_num + 1]])
                report.append(f"  ✅  {name}  ({pages_added} page(s))")
                src_doc.close()
                # Séparateur
                if opts["separator"] and i < total - 1:
                    merged.new_page(width=595, height=842)
            except Exception as exc:   # noqa: BLE001
                report.append(f"  ❌  {name} — {exc}")

        # Numérotation continue
        if opts["num_pages"]:
            check_cancelled()
            progress(93, "Numérotation continue…")
            for i, page in enumerate(merged):
                txt = str(i + 1)
                r = page.rect
                page.insert_text(
                    (r.width / 2 - 10, r.height - 20), txt,
                    fontsize=9, fontname="helv", color=(0.4, 0.4, 0.4)
                )

        progress(97, "Enregistrement…")
        merged.save(out, garbage=4, deflate=True)
        merged.close()

        elapsed = time.monotonic() - t0
        report += [
            "",
            f"Pages vierges sautées : {blank_pages_skipped}",
            f"Durée : {int(elapsed)} s",
            f"Fichier : {out}",
        ]
        progress(100, "Fusion terminée !")
        return "\n".join(report)

    def _on_result(self, report: str):
        self._progress.setValue(100)
        self._log.setPlainText(report)
        self.log_message.emit(f"✅  Fusion intelligente terminée : {self._out_path}")
        if self._out_path:
            self.finished_path.emit(self._out_path)
        dialogs.info(self, "Fusion terminée", f"Fichier créé :\n{self._out_path}")

    def _cancel(self):
        if self._task: self._task.request_cancel()
