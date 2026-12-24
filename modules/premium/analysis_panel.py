"""Analyse avancée de documents — fonctionnalité Pro ✦

Fournit pour chaque PDF :
  • Statistiques complètes (pages, mots, caractères, images, tableaux, polices)
  • Détection automatique de la langue principale (heuristique sur mots vides)
  • Score de lisibilité (indice Flesch-Kincaid approximatif)
  • Top 20 mots-clés les plus fréquents (hors mots vides)
  • Structure des titres détectée (H1/H2 par taille de police)
  • Carte thermique de densité de texte par page
  • Extraction des métadonnées enrichies
  • Comparaison de deux documents (différences de stats)
  • Export du rapport en TXT
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout, QGroupBox, QHBoxLayout, QLabel,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
    QSizePolicy, QTabWidget, QVBoxLayout, QWidget,
)

from core.task_manager import BackgroundTask
from interface import dialogs
from interface.premium_banner import PremiumGate

_FONT = "Times New Roman"


class AnalysisPanel(QWidget):
    """Panneau d'analyse avancée de documents PDF — Pro uniquement."""

    log_message      = Signal(str)
    progress_changed = Signal(int, str)
    open_pdf_requested = Signal(str)
    finished_path    = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        gate = PremiumGate(
            "Analyse avancée",
            "Obtenez des statistiques détaillées, la carte de densité textuelle,<br>"
            "le score de lisibilité et les métadonnées enrichies de vos PDF.",
        )
        if gate.is_locked():
            root.addWidget(gate)
            gate.unlock_requested.connect(self._rebuild)
            self._gate = gate
            return
        self._gate = None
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

        title = QLabel("✦  Analyse avancée de document")
        title.setObjectName("panelTitle")
        lay.addWidget(title)

        # ── Source 1 ──────────────────────────────────────────────────────────
        src_grp = QGroupBox("Documents à analyser")
        src_lay = QVBoxLayout(src_grp)

        src1_row = QHBoxLayout()
        self._src_lbl = QLabel("Document 1 : aucun sélectionné")
        self._src_lbl.setObjectName("muted")
        choose_btn = QPushButton("Choisir PDF 1…")
        choose_btn.clicked.connect(self._choose)
        src1_row.addWidget(self._src_lbl, 1); src1_row.addWidget(choose_btn)
        src_lay.addLayout(src1_row)

        # Source 2 (comparaison)
        src2_row = QHBoxLayout()
        self._src2_lbl = QLabel("Document 2 (comparaison, optionnel) : —")
        self._src2_lbl.setObjectName("muted")
        choose2_btn = QPushButton("Choisir PDF 2…")
        choose2_btn.clicked.connect(self._choose2)
        src2_row.addWidget(self._src2_lbl, 1); src2_row.addWidget(choose2_btn)
        src_lay.addLayout(src2_row)
        lay.addWidget(src_grp)

        # ── Progression ───────────────────────────────────────────────────────
        self._progress = QProgressBar(); self._progress.setValue(0)
        self._progress_lbl = QLabel(""); self._progress_lbl.setObjectName("muted")
        lay.addWidget(self._progress_lbl)
        lay.addWidget(self._progress)

        # ── Boutons ───────────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        self._run_btn = QPushButton("🔍  Analyser")
        self._run_btn.setObjectName("primaryButton"); self._run_btn.setFixedHeight(42)
        self._run_btn.clicked.connect(self._run)
        self._cmp_btn = QPushButton("⚖  Comparer les deux docs")
        self._cmp_btn.setFixedHeight(42)
        self._cmp_btn.clicked.connect(self._run_compare)
        self._export_btn = QPushButton("💾  Exporter")
        self._export_btn.setEnabled(False); self._export_btn.clicked.connect(self._export)
        btn_row.addWidget(self._run_btn, 1)
        btn_row.addWidget(self._cmp_btn, 1)
        btn_row.addWidget(self._export_btn)
        lay.addLayout(btn_row)

        # ── Résultats en onglets ──────────────────────────────────────────────
        self._result_tabs = QTabWidget()

        # Onglet Statistiques
        self._results_widget = QWidget()
        self._results_lay = QVBoxLayout(self._results_widget)
        self._results_lay.setSpacing(10)
        self._results_lay.addStretch(1)
        scroll1 = QScrollArea(); scroll1.setWidgetResizable(True); scroll1.setFrameShape(QScrollArea.NoFrame)
        scroll1.setWidget(self._results_widget)
        self._result_tabs.addTab(scroll1, "📊  Statistiques")

        # Onglet Mots-clés
        self._kw_widget = QPlainTextEdit(); self._kw_widget.setReadOnly(True)
        self._kw_widget.setPlaceholderText("Les mots-clés apparaîtront ici après l'analyse…")
        self._result_tabs.addTab(self._kw_widget, "🔑  Mots-clés")

        # Onglet Structure
        self._struct_widget = QPlainTextEdit(); self._struct_widget.setReadOnly(True)
        self._struct_widget.setPlaceholderText("La structure des titres apparaîtra ici…")
        self._result_tabs.addTab(self._struct_widget, "📑  Structure")

        # Onglet Comparaison
        self._cmp_widget = QPlainTextEdit(); self._cmp_widget.setReadOnly(True)
        self._cmp_widget.setPlaceholderText("Analysez deux documents pour comparer…")
        self._result_tabs.addTab(self._cmp_widget, "⚖  Comparaison")

        lay.addWidget(self._result_tabs, 1)

        root.addWidget(inner)

        self._src_path:  str | None = None
        self._src2_path: str | None = None
        self._report:    str = ""
        self._task: BackgroundTask | None = None

    def set_source(self, path: str):
        self._src_path = str(Path(path).resolve())
        self._src_lbl.setText(f"Document 1 : {Path(path).name}")

    def _choose(self):
        path = dialogs.choose_open_pdf(self, "Choisir un PDF")
        if path:
            self.set_source(path)

    def _choose2(self):
        path = dialogs.choose_open_pdf(self, "Choisir le second PDF (comparaison)")
        if path:
            self._src2_path = str(Path(path).resolve())
            self._src2_lbl.setText(f"Document 2 : {Path(path).name}")

    def _run(self):
        if not self._src_path:
            dialogs.warn(self, "Aucun document", "Choisissez un PDF à analyser."); return
        src = self._src_path
        self._run_btn.setEnabled(False)
        self._progress.setValue(0)
        self._clear_results()
        task = BackgroundTask(self._analyse_job, src=src, name="Analyse avancée")
        self._task = task
        task.signals.progress.connect(lambda p, m: (self._progress.setValue(p), self._progress_lbl.setText(m)))
        task.signals.result.connect(self._on_result)
        task.signals.error.connect(lambda u, d: (dialogs.error(self, "Analyse", u, d), self._run_btn.setEnabled(True)))
        task.signals.finished.connect(lambda: self._run_btn.setEnabled(True))
        task.start()

    @staticmethod
    def _analyse_job(progress, check_cancelled, *, src):
        """Analyse complète : stats, langue, mots-clés, structure des titres, Flesch."""
        from services import pdf_service
        import pymupdf as fitz

        # ── Mots vides multilingues ───────────────────────────────────────────
        STOPWORDS_FR = {"le","la","les","un","une","des","du","de","d","l","et","ou","à",
                        "au","aux","en","dans","par","pour","sur","avec","est","sont","ce",
                        "se","sa","son","ses","il","elle","ils","elles","nous","vous","je",
                        "tu","que","qui","quoi","dont","où","mais","car","si","ni","ne","pas",
                        "plus","très","bien","tout","tous","aussi","comme","même","être","avoir"}
        STOPWORDS_EN = {"the","a","an","of","to","in","is","are","was","were","and","or",
                        "for","on","with","as","at","by","from","that","this","it","its",
                        "be","been","being","have","has","had","do","does","did","not","but",
                        "if","then","than","so","such","can","will","would","should","they",
                        "we","you","he","she","his","her","our","your","their","which","who"}
        ALL_STOPS = STOPWORDS_FR | STOPWORDS_EN

        progress(5, "Ouverture du document…")
        doc = pdf_service.open_pdf(src)
        stats = {
            "pages": doc.page_count,
            "words": 0, "chars": 0, "images": 0, "tables": 0,
            "fonts": set(), "page_densities": [],
        }
        all_words: list[str] = []
        headings:  list[tuple[int, str]] = []  # (level, text)
        lang_votes: Counter = Counter()

        total = doc.page_count
        try:
            for i in range(total):
                check_cancelled()
                progress(5 + int(70 * i / max(1, total)), f"Analyse page {i+1}/{total}…")
                page = doc.load_page(i)
                text = page.get_text("text")

                words_on_page = re.findall(r"\b[a-zA-ZÀ-ÖØ-öø-ÿ]{3,}\b", text)
                stats["words"]  += len(words_on_page)
                stats["chars"]  += len(text)
                stats["page_densities"].append(len(words_on_page))
                stats["images"] += len(page.get_images())
                all_words.extend(w.lower() for w in words_on_page if w.lower() not in ALL_STOPS and len(w) > 3)

                # Détection de langue (vote par mots vides)
                text_low = text.lower()
                fr_hits = sum(1 for w in STOPWORDS_FR if f" {w} " in text_low)
                en_hits = sum(1 for w in STOPWORDS_EN if f" {w} " in text_low)
                if fr_hits > en_hits: lang_votes["Français"] += 1
                elif en_hits > fr_hits: lang_votes["Anglais"] += 1
                else: lang_votes["Indéterminé"] += 1

                # Structure des titres (taille de police > seuils)
                for block in page.get_text("dict").get("blocks", []):
                    for line in block.get("lines", []):
                        for span in line.get("spans", []):
                            fn = span.get("font", "")
                            if fn: stats["fonts"].add(fn.split("+")[-1])
                            sz   = span.get("size", 11)
                            txt  = span.get("text", "").strip()
                            bold = "Bold" in fn or (span.get("flags", 0) & 16)
                            if sz >= 18 and txt:
                                headings.append((1, txt[:80]))
                            elif sz >= 14 and bold and txt:
                                headings.append((2, txt[:80]))

                # Tableaux
                try:
                    tbl = page.find_tables()
                    stats["tables"] += len(list(getattr(tbl, "tables", [])))
                except Exception:
                    pass

            meta = doc.metadata or {}
            progress(80, "Calcul des métriques…")

            # Flesch-Kincaid
            full_text = " ".join(doc.load_page(i).get_text() for i in range(min(doc.page_count, 10)))
            sentences = len(re.findall(r"[.!?…]+", full_text)) or 1
            syllables = max(1, int(stats["chars"] * 0.33))
            flesch = max(0.0, min(100.0,
                206.835 - 1.015 * (stats["words"] / sentences)
                        - 84.6  * (syllables / max(1, stats["words"]))))

            # Top mots-clés
            top_keywords = Counter(all_words).most_common(25)

            # Langue principale
            detected_lang = lang_votes.most_common(1)[0][0] if lang_votes else "Indéterminé"

            progress(95, "Finalisation…")
        finally:
            doc.close()

        return {
            "stats":        stats,
            "meta":         meta,
            "flesch":       round(flesch, 1),
            "sentences":    sentences,
            "keywords":     top_keywords,
            "headings":     headings[:60],   # max 60 titres
            "lang":         detected_lang,
        }

    def _on_result(self, data: dict):
        self._progress.setValue(100)
        self._clear_results()
        stats   = data["stats"]
        meta    = data["meta"]
        flesch  = data["flesch"]
        lang    = data.get("lang", "Indéterminé")
        kws     = data.get("keywords", [])
        heads   = data.get("headings", [])

        # ── Onglet Statistiques ───────────────────────────────────────────────
        gen_grp = QGroupBox("Statistiques générales")
        gen_lay = QFormLayout(gen_grp)
        gen_lay.addRow("Langue détectée :", QLabel(f"🌐  {lang}"))
        gen_lay.addRow("Pages :",    QLabel(str(stats["pages"])))
        gen_lay.addRow("Mots :",     QLabel(f"{stats['words']:,}".replace(",", " ")))
        gen_lay.addRow("Caractères :", QLabel(f"{stats['chars']:,}".replace(",", " ")))
        gen_lay.addRow("Images :",   QLabel(str(stats["images"])))
        gen_lay.addRow("Tableaux :", QLabel(str(stats["tables"])))
        gen_lay.addRow("Polices :",  QLabel(", ".join(sorted(stats["fonts"])[:6]) or "—"))
        self._add_result(gen_grp)

        lis_grp = QGroupBox("Score de lisibilité (Flesch-Kincaid)")
        lis_lay = QVBoxLayout(lis_grp)
        level = (
            "Très facile (grand public)"        if flesch >= 70 else
            "Facile"                            if flesch >= 60 else
            "Standard"                          if flesch >= 50 else
            "Assez difficile"                   if flesch >= 30 else
            "Difficile (académique/technique)"
        )
        from PySide6.QtWidgets import QProgressBar as _PB
        bar = _PB(); bar.setRange(0, 100); bar.setValue(int(flesch))
        lis_lay.addWidget(QLabel(f"Score : {flesch} / 100  —  {level}"))
        lis_lay.addWidget(bar)
        lis_lay.addWidget(QLabel(f"Phrases détectées : {data['sentences']}"))
        self._add_result(lis_grp)

        dens_grp = QGroupBox("Densité de texte par page (mots/page)")
        dens_lay = QVBoxLayout(dens_grp)
        densities = stats["page_densities"]
        max_d = max(densities) if densities else 1
        for i, d in enumerate(densities[:20]):
            row = QHBoxLayout()
            pg_lbl = QLabel(f"P{i+1:02d}"); pg_lbl.setFixedWidth(30)
            row.addWidget(pg_lbl)
            bar2 = _PB(); bar2.setRange(0, max(1, max_d)); bar2.setValue(d)
            bar2.setFixedHeight(14); bar2.setTextVisible(False)
            row.addWidget(bar2); row.addWidget(QLabel(str(d)))
            dens_lay.addLayout(row)
        if len(densities) > 20:
            dens_lay.addWidget(QLabel(f"… et {len(densities)-20} pages supplémentaires"))
        self._add_result(dens_grp)

        if any(v for v in meta.values()):
            meta_grp = QGroupBox("Métadonnées")
            meta_lay = QFormLayout(meta_grp)
            for k, v in meta.items():
                if v: meta_lay.addRow(f"{k} :", QLabel(str(v)[:80]))
            self._add_result(meta_grp)

        # ── Onglet Mots-clés ──────────────────────────────────────────────────
        kw_lines = ["Top mots-clés (hors mots vides) :", ""]
        for rank, (word, count) in enumerate(kws, 1):
            bar_len = int(30 * count / max(1, kws[0][1]))
            kw_lines.append(f"  {rank:2d}.  {word:<20s}  {count:4d}  {'█' * bar_len}")
        self._kw_widget.setPlainText("\n".join(kw_lines))

        # ── Onglet Structure ──────────────────────────────────────────────────
        struct_lines = ["Structure des titres détectée :", ""]
        if heads:
            for level, text in heads:
                indent = "    " if level == 2 else ""
                prefix = "●" if level == 1 else "◦"
                struct_lines.append(f"{indent}{prefix}  {text}")
        else:
            struct_lines.append("Aucun titre détecté (document probablement sans mise en forme typographique).")
        self._struct_widget.setPlainText("\n".join(struct_lines))

        # Rapport texte complet
        self._report = self._build_report(stats, meta, flesch, data["sentences"], lang, kws, heads)
        self._export_btn.setEnabled(True)
        self._result_tabs.setCurrentIndex(0)
        self.log_message.emit(
            f"Analyse terminée : {stats['pages']} pages · {stats['words']:,} mots · "
            f"Langue : {lang} · Flesch {flesch}".replace(",", " ")
        )

    def _run_compare(self):
        """Compare deux documents si les deux sont sélectionnés."""
        if not self._src_path:
            dialogs.warn(self, "Document 1 manquant", "Choisissez le document 1."); return
        if not self._src2_path:
            dialogs.warn(self, "Document 2 manquant", "Choisissez le document 2 pour la comparaison."); return
        src1, src2 = self._src_path, self._src2_path

        self._run_btn.setEnabled(False); self._cmp_btn.setEnabled(False)
        self._progress.setValue(0)

        def cmp_job(progress, check_cancelled):
            progress(10, "Analyse document 1…")
            d1 = AnalysisPanel._analyse_job(progress, check_cancelled, src=src1)
            check_cancelled()
            progress(55, "Analyse document 2…")
            d2 = AnalysisPanel._analyse_job(progress, check_cancelled, src=src2)
            return d1, d2

        task = BackgroundTask(cmp_job, name="Comparaison de documents")
        task.signals.progress.connect(lambda p, m: (self._progress.setValue(p),
                                                     self._progress_lbl.setText(m)))
        task.signals.result.connect(self._on_compare_result)
        task.signals.error.connect(lambda u, d: dialogs.error(self, "Comparaison", u, d))
        task.signals.finished.connect(lambda: (self._run_btn.setEnabled(True),
                                                self._cmp_btn.setEnabled(True)))
        task.start()

    def _on_compare_result(self, pair):
        d1, d2 = pair
        s1, s2 = d1["stats"], d2["stats"]
        p1 = Path(self._src_path).name
        p2 = Path(self._src2_path).name

        def diff(label, v1, v2, fmt=str):
            delta = v2 - v1 if isinstance(v1, (int, float)) else "—"
            sign  = ("+" if delta > 0 else "") if isinstance(delta, (int, float)) else ""
            return f"  {label:<22s}  {fmt(v1):<14s}  {fmt(v2):<14s}  {sign}{delta}"

        lines = [
            "=== COMPARAISON DE DOCUMENTS ===",
            f"  Doc 1 : {p1}",
            f"  Doc 2 : {p2}",
            "",
            f"  {'Métrique':<22s}  {'Doc 1':<14s}  {'Doc 2':<14s}  Différence",
            "  " + "─" * 65,
            diff("Pages",        s1["pages"],  s2["pages"]),
            diff("Mots",         s1["words"],  s2["words"]),
            diff("Caractères",   s1["chars"],  s2["chars"]),
            diff("Images",       s1["images"], s2["images"]),
            diff("Tableaux",     s1["tables"], s2["tables"]),
            diff("Score Flesch", d1["flesch"], d2["flesch"]),
            "",
            f"  Langue doc 1 : {d1.get('lang','?')}",
            f"  Langue doc 2 : {d2.get('lang','?')}",
            "",
            "  Polices doc 1 : " + (", ".join(sorted(s1["fonts"])[:5]) or "—"),
            "  Polices doc 2 : " + (", ".join(sorted(s2["fonts"])[:5]) or "—"),
            "",
            "  Mots-clés communs (top 10) :",
        ]
        kw1 = {w for w, _ in d1.get("keywords", [])}
        kw2 = {w for w, _ in d2.get("keywords", [])}
        common = kw1 & kw2
        for w in sorted(common)[:10]:
            lines.append(f"    • {w}")
        if not common:
            lines.append("    (Aucun mot-clé commun dans le top 25)")

        self._cmp_widget.setPlainText("\n".join(lines))
        self._result_tabs.setCurrentIndex(3)
        self._progress.setValue(100)
        self.log_message.emit(f"Comparaison terminée : {p1}  ↔  {p2}")

    def _build_report(self, stats, meta, flesch, sentences,
                      lang="?", keywords=None, headings=None) -> str:
        lines = [
            "=== RAPPORT D'ANALYSE AVANCÉE ===",
            f"Fichier : {self._src_path}",
            "",
            "── Statistiques ──",
            f"Langue détectée : {lang}",
            f"Pages      : {stats['pages']}",
            f"Mots       : {stats['words']:,}".replace(",", " "),
            f"Caractères : {stats['chars']:,}".replace(",", " "),
            f"Images     : {stats['images']}",
            f"Tableaux   : {stats['tables']}",
            f"Polices    : {', '.join(sorted(stats['fonts'])) or 'N/A'}",
            "",
            "── Lisibilité ──",
            f"Score Flesch : {flesch} / 100",
            f"Phrases      : {sentences}",
            "",
            "── Top mots-clés ──",
        ]
        for rank, (word, count) in enumerate((keywords or [])[:20], 1):
            lines.append(f"  {rank:2d}.  {word}  ({count})")
        lines += ["", "── Structure des titres ──"]
        for level, text in (headings or [])[:30]:
            indent = "  " if level == 2 else ""
            lines.append(f"{indent}{'H'+str(level)}  {text}")
        lines += ["", "── Métadonnées ──"]
        for k, v in (meta or {}).items():
            if v:
                lines.append(f"{k:12s} : {v}")
        return "\n".join(lines)

    def _clear_results(self):
        while self._results_lay.count() > 1:
            item = self._results_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _add_result(self, widget: QWidget):
        self._results_lay.insertWidget(self._results_lay.count() - 1, widget)

    def _export(self):
        if not self._report:
            return
        path = dialogs.choose_save_path(self, "Enregistrer le rapport", "rapport_analyse.txt", "Texte (*.txt)")
        if path:
            Path(path).write_text(self._report, encoding="utf-8")
            dialogs.info(self, "Export", f"Rapport enregistré :\n{path}")
