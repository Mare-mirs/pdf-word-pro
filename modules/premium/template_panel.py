"""Générateur de documents par modèles — fonctionnalité Pro ✦

Fonctionnalités :
  • 6 modèles prêts à l'emploi : Contrat, Facture, Lettre, Rapport, Attestation, Convention
  • Champs variables avec saisie simple (Nom, Date, Montant, Société…)
  • Génération en masse depuis un CSV (un document PDF par ligne)
  • Aperçu du modèle rempli avant génération
  • Export PDF direct ou DOCX éditable
  • Sauvegarde / chargement de modèles personnalisés
"""
from __future__ import annotations

import csv
import json
import re
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QProgressBar,
    QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from core.task_manager import BackgroundTask
from interface import dialogs
from interface.premium_banner import PremiumGate

_FONT = "Times New Roman"


# ── Modèles prêts à l'emploi ──────────────────────────────────────────────────

TEMPLATES: dict[str, dict[str, Any]] = {
    "contrat": {
        "label": "📜  Contrat",
        "description": "Contrat de prestation / travail avec clauses standards",
        "fields": ["Société", "Client", "Objet", "Date_début", "Date_fin",
                   "Montant_HT", "Devise", "Lieu_signature"],
        "body": """\
CONTRAT DE PRESTATION DE SERVICES

Entre la société {{Société}}, ci-après dénommée « le Prestataire »,
et {{Client}}, ci-après dénommé « le Client »,

Il est convenu ce qui suit :

Article 1 – Objet
Le Prestataire s'engage à réaliser la mission suivante : {{Objet}}.

Article 2 – Durée
La prestation débutera le {{Date_début}} et se terminera le {{Date_fin}}.

Article 3 – Rémunération
Le montant total de la prestation est fixé à {{Montant_HT}} {{Devise}} hors taxes.

Article 4 – Résiliation
Chacune des parties peut résilier le présent contrat avec un préavis de 30 jours.

Fait à {{Lieu_signature}}, le {date_today}.

Le Prestataire                    Le Client
_________________________         _________________________
""",
    },
    "facture": {
        "label": "🧾  Facture",
        "description": "Facture commerciale numérotée avec TVA",
        "fields": ["N°_Facture", "Émetteur", "Client_nom", "Client_adresse",
                   "Description", "Quantité", "Prix_unitaire_HT", "TVA_pct", "Devise"],
        "body": """\
FACTURE  N° {{N°_Facture}}

Émetteur : {{Émetteur}}
Client   : {{Client_nom}}
Adresse  : {{Client_adresse}}
Date     : {date_today}

────────────────────────────────────────────
Désignation         Qté    PU HT      Montant HT
────────────────────────────────────────────
{{Description}}    {{Quantité}}   {{Prix_unitaire_HT}} {{Devise}}
────────────────────────────────────────────
Montant HT   : {montant_ht} {{Devise}}
TVA {{TVA_pct}} % : {tva} {{Devise}}
TOTAL TTC    : {ttc} {{Devise}}
────────────────────────────────────────────

Règlement : virement bancaire sous 30 jours.
""",
    },
    "lettre": {
        "label": "✉  Lettre officielle",
        "description": "Lettre formelle avec en-tête et formule de politesse",
        "fields": ["Expéditeur", "Destinataire", "Objet", "Corps", "Lieu"],
        "body": """\
{{Expéditeur}}
{{Lieu}}, le {date_today}

À l'attention de {{Destinataire}}

Objet : {{Objet}}

Madame, Monsieur,

{{Corps}}

Veuillez agréer, Madame, Monsieur, l'expression de mes salutations distinguées.

{{Expéditeur}}
""",
    },
    "rapport": {
        "label": "📊  Rapport",
        "description": "Rapport d'activité ou d'audit avec structure standard",
        "fields": ["Titre", "Auteur", "Société", "Période", "Résumé",
                   "Conclusions", "Recommandations"],
        "body": """\
{{Titre}}
Période : {{Période}}
Rédigé par : {{Auteur}} — {{Société}}
Date : {date_today}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

RÉSUMÉ EXÉCUTIF
{{Résumé}}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

CONCLUSIONS
{{Conclusions}}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

RECOMMANDATIONS
{{Recommandations}}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
""",
    },
    "attestation": {
        "label": "🏅  Attestation",
        "description": "Attestation de travail, de formation ou de présence",
        "fields": ["Signataire_nom", "Signataire_titre", "Société",
                   "Bénéficiaire", "Objet_attestation", "Lieu"],
        "body": """\
ATTESTATION

Je soussigné(e), {{Signataire_nom}}, {{Signataire_titre}} de {{Société}},
atteste que {{Bénéficiaire}} {{Objet_attestation}}.

La présente attestation est délivrée pour servir et valoir ce que de droit.

Fait à {{Lieu}}, le {date_today}.

{{Signataire_nom}}
{{Signataire_titre}}
""",
    },
    "convention": {
        "label": "🤝  Convention",
        "description": "Convention de partenariat ou de collaboration",
        "fields": ["Partie_A", "Partie_B", "Objet", "Durée",
                   "Conditions", "Lieu_signature"],
        "body": """\
CONVENTION DE PARTENARIAT

Entre {{Partie_A}}, ci-après dénommée « Partie A »,
et {{Partie_B}}, ci-après dénommée « Partie B ».

Article 1 – Objet
{{Objet}}

Article 2 – Durée
{{Durée}}

Article 3 – Conditions
{{Conditions}}

Article 4 – Résolution des litiges
Tout litige sera soumis à la juridiction compétente du ressort.

Fait à {{Lieu_signature}}, le {date_today}.

Partie A                        Partie B
________________________        ________________________
""",
    },
}


class TemplatePanel(QWidget):
    """Générateur de documents par modèles — Pro uniquement."""

    log_message      = Signal(str)
    progress_changed = Signal(int, str)
    open_pdf_requested = Signal(str)
    finished_path    = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        gate = PremiumGate(
            "Générateur de documents",
            "Créez des contrats, factures, lettres et attestations à partir de modèles.<br>"
            "Remplissez les champs et générez des centaines de documents en masse depuis un CSV.",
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

        title = QLabel("✦  Générateur de documents par modèles")
        title.setObjectName("panelTitle")
        lay.addWidget(title)

        # ── Sélection du modèle ───────────────────────────────────────────────
        tpl_grp = QGroupBox("1 · Modèle")
        t_lay = QHBoxLayout(tpl_grp)
        self._tpl_combo = QComboBox()
        for key, meta in TEMPLATES.items():
            self._tpl_combo.addItem(meta["label"], key)
        self._tpl_desc = QLabel("")
        self._tpl_desc.setObjectName("muted"); self._tpl_desc.setWordWrap(True)
        self._tpl_combo.currentIndexChanged.connect(self._on_template_changed)
        t_lay.addWidget(self._tpl_combo, 1)
        t_lay.addWidget(self._tpl_desc, 2)
        lay.addWidget(tpl_grp)

        # ── Champs de remplissage ─────────────────────────────────────────────
        fields_scroll = QScrollArea(); fields_scroll.setWidgetResizable(True)
        fields_scroll.setFrameShape(QScrollArea.NoFrame); fields_scroll.setMaximumHeight(280)
        self._fields_widget = QWidget()
        self._fields_lay = QFormLayout(self._fields_widget)
        self._field_edits: dict[str, QLineEdit] = {}
        fields_scroll.setWidget(self._fields_widget)

        fields_grp = QGroupBox("2 · Champs à remplir")
        fg_lay = QVBoxLayout(fields_grp)
        fg_lay.addWidget(fields_scroll)
        lay.addWidget(fields_grp)

        # ── Corps du modèle (éditable) ────────────────────────────────────────
        body_grp = QGroupBox("3 · Corps du modèle (éditable)")
        b_lay = QVBoxLayout(body_grp)
        self._body_edit = QPlainTextEdit()
        self._body_edit.setMaximumHeight(160)
        b_lay.addWidget(self._body_edit)
        lay.addWidget(body_grp)

        # ── Options de sortie ─────────────────────────────────────────────────
        out_grp = QGroupBox("4 · Sortie")
        o_lay = QFormLayout(out_grp)
        self._out_format = QComboBox()
        self._out_format.addItems(["PDF (.pdf)", "Word (.docx)"])
        self._out_dir_lbl = QLabel("Même dossier que le modèle")
        self._out_dir_lbl.setObjectName("muted")
        out_btn = QPushButton("Choisir un dossier…"); out_btn.clicked.connect(self._choose_out)
        out_row = QHBoxLayout(); out_row.addWidget(self._out_dir_lbl, 1); out_row.addWidget(out_btn)
        out_w = QWidget(); out_w.setLayout(out_row)
        o_lay.addRow("Format :",  self._out_format)
        o_lay.addRow("Dossier :", out_w)
        lay.addWidget(out_grp)

        # ── Génération en masse (CSV) ─────────────────────────────────────────
        mass_grp = QGroupBox("5 · Génération en masse depuis un CSV (optionnel)")
        m_lay = QVBoxLayout(mass_grp)
        m_lbl = QLabel(
            "Le CSV doit avoir les noms de colonnes correspondant aux champs du modèle.\n"
            "Un document sera généré pour chaque ligne."
        )
        m_lbl.setWordWrap(True); m_lbl.setObjectName("muted")
        m_lay.addWidget(m_lbl)
        csv_row = QHBoxLayout()
        self._csv_lbl = QLabel("Aucun fichier CSV"); self._csv_lbl.setObjectName("muted")
        csv_btn = QPushButton("Choisir un CSV…"); csv_btn.clicked.connect(self._choose_csv)
        csv_row.addWidget(self._csv_lbl, 1); csv_row.addWidget(csv_btn)
        m_lay.addLayout(csv_row)
        self._csv_path: str | None = None
        lay.addWidget(mass_grp)

        # Progression
        self._progress = QProgressBar(); self._progress.setValue(0)
        self._progress_lbl = QLabel(""); self._progress_lbl.setObjectName("muted")
        lay.addWidget(self._progress_lbl)
        lay.addWidget(self._progress)

        # Boutons
        btn_row = QHBoxLayout()
        preview_btn = QPushButton("👁  Aperçu")
        preview_btn.clicked.connect(self._preview)
        self._run_btn = QPushButton("▶  Générer le(s) document(s)")
        self._run_btn.setObjectName("primaryButton"); self._run_btn.setFixedHeight(44)
        self._run_btn.clicked.connect(self._run)
        btn_row.addWidget(preview_btn)
        btn_row.addWidget(self._run_btn, 1)
        lay.addLayout(btn_row)

        root.addWidget(inner)
        self._out_dir: str | None = None
        self._task: BackgroundTask | None = None

        # Charger le premier modèle
        self._on_template_changed(0)

    # ── Chargement du modèle ──────────────────────────────────────────────────

    def _on_template_changed(self, idx: int):
        key = self._tpl_combo.currentData()
        if not key or key not in TEMPLATES:
            return
        meta = TEMPLATES[key]
        self._tpl_desc.setText(meta["description"])
        self._body_edit.setPlainText(meta["body"])
        # Reconstruire le formulaire
        while self._fields_lay.rowCount():
            self._fields_lay.removeRow(0)
        self._field_edits.clear()
        for field in meta["fields"]:
            edit = QLineEdit()
            edit.setPlaceholderText(f"Valeur pour {field.replace('_', ' ')}")
            self._fields_lay.addRow(f"{field.replace('_', ' ')} :", edit)
            self._field_edits[field] = edit

    def _get_values(self) -> dict[str, str]:
        from datetime import date
        vals = {k: edit.text() for k, edit in self._field_edits.items()}
        vals["date_today"] = date.today().strftime("%d/%m/%Y")
        # Calculs automatiques facture
        try:
            qty  = float(vals.get("Quantité", 0) or 0)
            pu   = float(vals.get("Prix_unitaire_HT", 0) or 0)
            tva  = float(vals.get("TVA_pct", 20) or 20)
            mht  = qty * pu
            vals["montant_ht"] = f"{mht:.2f}"
            vals["tva"]        = f"{mht * tva / 100:.2f}"
            vals["ttc"]        = f"{mht * (1 + tva/100):.2f}"
        except Exception:
            pass
        return vals

    def _fill_template(self, body: str, values: dict[str, str]) -> str:
        result = body
        for key, val in values.items():
            result = result.replace(f"{{{{{key}}}}}", val)
            result = result.replace(f"{{{key}}}", val)
        return result

    # ── Aperçu ────────────────────────────────────────────────────────────────

    def _preview(self):
        body   = self._body_edit.toPlainText()
        values = self._get_values()
        filled = self._fill_template(body, values)
        from PySide6.QtWidgets import QDialog, QDialogButtonBox
        dlg = QDialog(self)
        dlg.setWindowTitle("Aperçu du document")
        dlg.resize(600, 500)
        dlg_lay = QVBoxLayout(dlg)
        txt = QPlainTextEdit(filled); txt.setReadOnly(True)
        dlg_lay.addWidget(txt)
        btns = QDialogButtonBox(QDialogButtonBox.Close)
        btns.rejected.connect(dlg.reject)
        dlg_lay.addWidget(btns)
        dlg.exec()

    # ── Sélection CSV / sortie ────────────────────────────────────────────────

    def _choose_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choisir un CSV", "", "CSV (*.csv)")
        if path:
            self._csv_path = path
            self._csv_lbl.setText(Path(path).name)

    def _choose_out(self):
        d = dialogs.choose_output_dir(self, "Dossier de sortie")
        if d:
            self._out_dir = d
            self._out_dir_lbl.setText(d)

    # ── Génération ────────────────────────────────────────────────────────────

    def _run(self):
        body   = self._body_edit.toPlainText()
        fmt    = "pdf" if self._out_format.currentIndex() == 0 else "docx"
        outdir = self._out_dir or str(Path.home() / "Desktop")
        tpl_key = self._tpl_combo.currentData()

        # Mode masse ou mode simple ?
        if self._csv_path:
            rows = self._read_csv(self._csv_path)
            if not rows:
                dialogs.warn(self, "CSV vide", "Le fichier CSV est vide ou invalide."); return
        else:
            rows = [self._get_values()]

        self._run_btn.setEnabled(False)
        self._progress.setValue(0)

        task = BackgroundTask(
            self._generate_job,
            rows=rows, body=body, fmt=fmt, outdir=outdir, tpl_key=tpl_key,
            name="Génération de documents",
        )
        self._task = task
        task.signals.progress.connect(lambda p, m: (self._progress.setValue(p),
                                                     self._progress_lbl.setText(m)))
        task.signals.result.connect(self._on_result)
        task.signals.error.connect(lambda u, d: (dialogs.error(self, "Génération", u, d),
                                                  self._run_btn.setEnabled(True)))
        task.signals.finished.connect(lambda: self._run_btn.setEnabled(True))
        task.start()

    def _read_csv(self, path: str) -> list[dict[str, str]]:
        rows = []
        try:
            with open(path, encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f, delimiter=";")
                for row in reader:
                    rows.append(dict(row))
        except Exception:
            try:
                with open(path, encoding="utf-8-sig", newline="") as f:
                    reader = csv.DictReader(f, delimiter=",")
                    rows = [dict(row) for row in reader]
            except Exception:
                pass
        return rows

    @staticmethod
    def _generate_job(progress, check_cancelled, *, rows, body, fmt, outdir, tpl_key):
        from datetime import date
        import pymupdf as fitz

        Path(outdir).mkdir(parents=True, exist_ok=True)
        total = len(rows)
        produced = []
        failed = []
        t0 = time.monotonic()

        for i, raw_vals in enumerate(rows):
            check_cancelled()
            progress(int(100 * i / max(1, total)), f"Génération {i+1}/{total}…")

            vals = dict(raw_vals)
            vals["date_today"] = date.today().strftime("%d/%m/%Y")
            # Calculs facture
            try:
                qty  = float(vals.get("Quantité", 0) or 0)
                pu   = float(vals.get("Prix_unitaire_HT", 0) or 0)
                tva  = float(vals.get("TVA_pct", 20) or 20)
                mht  = qty * pu
                vals["montant_ht"] = f"{mht:.2f}"
                vals["tva"]        = f"{mht * tva / 100:.2f}"
                vals["ttc"]        = f"{mht * (1 + tva/100):.2f}"
            except Exception:
                pass

            # Remplir le modèle
            filled = body
            for key, val in vals.items():
                filled = filled.replace(f"{{{{{key}}}}}", str(val))
                filled = filled.replace(f"{{{key}}}", str(val))

            # Nom du fichier
            suffix = raw_vals.get("Client", raw_vals.get("Client_nom",
                     raw_vals.get("N°_Facture", f"{i+1:04d}")))
            suffix = re.sub(r"[^\w\-]", "_", suffix)[:40]
            fname  = f"{tpl_key}_{suffix}.{fmt}"
            out    = str(Path(outdir) / fname)

            try:
                if fmt == "pdf":
                    doc = fitz.open()
                    page = doc.new_page(width=595, height=842)
                    y = 50
                    for line in filled.splitlines():
                        if y > 800:
                            page = doc.new_page(width=595, height=842)
                            y = 50
                        page.insert_text((40, y), line, fontsize=10,
                                         fontname="helv", color=(0.1,0.1,0.1))
                        y += 15
                    doc.save(out); doc.close()
                else:  # docx
                    from services.word_service import new_document, add_paragraph, verify_docx_output
                    document = new_document()
                    for line in filled.splitlines():
                        add_paragraph(document, line)
                    document.save(out)
                    verify_docx_output(Path(out))
                produced.append(f"  ✅  {fname}")
            except Exception as exc:
                failed.append(f"  ❌  {fname} — {exc}")

        elapsed = time.monotonic() - t0
        report = [f"=== GÉNÉRATION DE DOCUMENTS ({tpl_key}) ===",
                  f"Documents générés : {len(produced)}", ""]
        report += produced
        if failed:
            report += [""] + failed
        report += ["", f"Durée : {int(elapsed)} s", f"Dossier : {outdir}"]
        progress(100, f"✅  {len(produced)} document(s) généré(s)")
        return "\n".join(report)

    def _on_result(self, report: str):
        self._progress.setValue(100)
        self.log_message.emit(report.splitlines()[1])
        dialogs.info(self, "Génération terminée", report)
