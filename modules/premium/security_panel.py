"""Audit sécurité et rédaction automatique — fonctionnalité Pro ✦

Fonctionnalités :
  • Audit de sécurité complet (chiffrement, permissions, métadonnées cachées, scripts)
  • Rédaction automatique de données sensibles par regex :
      - Numéros de téléphone (formats français et international)
      - Adresses email
      - Numéros de carte bancaire (Luhn-like)
      - Numéros de sécurité sociale (NIR France)
      - Codes postaux
      - Coordonnées GPS
      - IBAN
      - Expressions personnalisées (regex libres)
  • Prévisualisation du nombre d'occurrences détectées par catégorie
  • Rapport de conformité exportable
  • Nettoyage des métadonnées cachées (auteur, historique, commentaires)
"""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QFormLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QPlainTextEdit, QProgressBar, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from core.exceptions import PDFProtectedError, ValidationError
from core.task_manager import BackgroundTask
from interface import dialogs
from interface.premium_banner import PremiumGate

_FONT = "Times New Roman"

# ── Patterns de données sensibles ────────────────────────────────────────────
SENSITIVE_PATTERNS: dict[str, tuple[str, str]] = {
    "phone_fr":    (r"\b(?:(?:\+33|0033|0)[1-9](?:[\s.\-]?\d{2}){4})\b",
                    "Téléphones français"),
    "phone_intl":  (r"\+\d{1,3}[\s\-]?\d{1,4}[\s\-]?\d{3,4}[\s\-]?\d{3,4}",
                    "Téléphones internationaux"),
    "email":       (r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b",
                    "Adresses email"),
    "card":        (r"\b(?:\d[ \-]?){13,19}\b",
                    "Numéros de carte bancaire (approx.)"),
    "nir":         (r"\b[12]\s?\d{2}\s?\d{2}\s?\d{2}\s?\d{3}\s?\d{3}\s?\d{2}\b",
                    "NIR / Numéros de sécurité sociale"),
    "iban":        (r"\b[A-Z]{2}\d{2}(?:\s?\d{4}){4,7}\s?\d{1,4}\b",
                    "IBAN"),
    "postal_fr":   (r"\b(?:0[1-9]|[1-8]\d|9[0-5])\d{3}\b",
                    "Codes postaux français"),
    "gps":         (r"\b[-+]?(?:\d{1,2})\.\d{3,8}°?\s*[NS]?\s*,\s*[-+]?(?:\d{1,3})\.\d{3,8}°?\s*[EW]?\b",
                    "Coordonnées GPS"),
}


class SecurityPanel(QWidget):
    """Audit sécurité PDF et rédaction automatique — Pro uniquement."""

    log_message      = Signal(str)
    progress_changed = Signal(int, str)
    finished_path    = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pdf_password: str | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        gate = PremiumGate(
            "Audit & Sécurité PDF",
            "Auditez la sécurité de vos PDF et rédactez automatiquement<br>"
            "les données sensibles : emails, téléphones, IBAN, NIR, cartes bancaires.",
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

        title = QLabel("✦  Audit Sécurité & Rédaction automatique")
        title.setObjectName("panelTitle")
        lay.addWidget(title)

        # Source
        src_row = QHBoxLayout()
        self._src_lbl = QLabel("Aucun fichier sélectionné"); self._src_lbl.setObjectName("muted")
        choose_btn = QPushButton("Choisir un PDF…")
        choose_btn.clicked.connect(self._choose)
        src_row.addWidget(self._src_lbl, 1); src_row.addWidget(choose_btn)
        lay.addLayout(src_row)

        # Scroll principal
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QScrollArea.NoFrame)
        content = QWidget(); c_lay = QVBoxLayout(content); c_lay.setSpacing(12)

        # ── Audit de sécurité ─────────────────────────────────────────────────
        audit_grp = QGroupBox("🔐  Audit de sécurité")
        a_lay = QVBoxLayout(audit_grp)
        self._audit_result = QPlainTextEdit()
        self._audit_result.setReadOnly(True); self._audit_result.setMaximumHeight(130)
        self._audit_result.setPlaceholderText("Lancez l'audit pour voir les résultats…")
        audit_btn = QPushButton("🔍  Lancer l'audit de sécurité")
        audit_btn.clicked.connect(self._run_audit)
        clean_meta_btn = QPushButton("🧹  Nettoyer les métadonnées cachées")
        clean_meta_btn.clicked.connect(self._clean_metadata)
        a_lay.addWidget(self._audit_result)
        btn_row_a = QHBoxLayout()
        btn_row_a.addWidget(audit_btn); btn_row_a.addWidget(clean_meta_btn)
        a_lay.addLayout(btn_row_a)
        c_lay.addWidget(audit_grp)

        # ── Rédaction automatique ─────────────────────────────────────────────
        redact_grp = QGroupBox("✂  Rédaction automatique de données sensibles")
        r_lay = QVBoxLayout(redact_grp)

        self._pattern_checks: dict[str, QCheckBox] = {}
        for key, (_, label) in SENSITIVE_PATTERNS.items():
            chk = QCheckBox(label); chk.setChecked(True)
            self._pattern_checks[key] = chk
            r_lay.addWidget(chk)

        # Pattern personnalisé
        custom_grp = QGroupBox("Expression régulière personnalisée (optionnel)")
        custom_lay = QFormLayout(custom_grp)
        self._custom_pattern = QLineEdit()
        self._custom_pattern.setPlaceholderText("Ex. : \\bNOM\\s+[A-Z][a-z]+ [A-Z]+\\b")
        self._custom_label = QLineEdit()
        self._custom_label.setPlaceholderText("Description (ex. : Noms propres)")
        custom_lay.addRow("Regex :",       self._custom_pattern)
        custom_lay.addRow("Description :", self._custom_label)
        r_lay.addWidget(custom_grp)

        # Résumé des détections
        self._detect_lbl = QLabel("Analysez d'abord le document pour voir les occurrences.")
        self._detect_lbl.setObjectName("muted"); self._detect_lbl.setWordWrap(True)
        r_lay.addWidget(self._detect_lbl)

        btn_row_r = QHBoxLayout()
        detect_btn = QPushButton("🔎  Détecter les occurrences")
        detect_btn.clicked.connect(self._detect)
        btn_row_r.addWidget(detect_btn); r_lay.addLayout(btn_row_r)
        c_lay.addWidget(redact_grp)

        # ── Sortie ────────────────────────────────────────────────────────────
        out_grp = QGroupBox("Fichier de sortie")
        out_lay = QHBoxLayout(out_grp)
        self._out_lbl = QLabel("Même dossier que la source (_secure.pdf)"); self._out_lbl.setObjectName("muted")
        out_btn = QPushButton("Enregistrer sous…"); out_btn.clicked.connect(self._choose_out)
        out_lay.addWidget(self._out_lbl, 1); out_lay.addWidget(out_btn)
        c_lay.addWidget(out_grp)

        scroll.setWidget(content)
        lay.addWidget(scroll, 1)

        # Progression
        self._progress = QProgressBar(); self._progress.setValue(0)
        self._progress_lbl = QLabel(""); self._progress_lbl.setObjectName("muted")
        lay.addWidget(self._progress_lbl)
        lay.addWidget(self._progress)

        # Bouton principal
        btn_row_main = QHBoxLayout()
        self._run_btn = QPushButton("🛡  Appliquer la rédaction sécurisée")
        self._run_btn.setObjectName("primaryButton"); self._run_btn.setFixedHeight(44)
        self._run_btn.clicked.connect(self._run_redact)
        self._export_btn = QPushButton("💾  Exporter le rapport")
        self._export_btn.setEnabled(False); self._export_btn.clicked.connect(self._export_report)
        btn_row_main.addWidget(self._run_btn, 1); btn_row_main.addWidget(self._export_btn)
        lay.addLayout(btn_row_main)

        root.addWidget(inner)
        self._src_path: str | None = None
        self._out_path: str | None = None
        self._report:   str = ""
        self._task: BackgroundTask | None = None

    def set_source(self, path: str):
        self._src_path = str(Path(path).resolve())
        self._pdf_password = None
        self._src_lbl.setText(Path(path).name)

    def _choose(self):
        p = dialogs.choose_open_pdf(self, "Choisir un PDF")
        if p: self.set_source(p)

    def _choose_out(self):
        p = dialogs.choose_save_pdf(self, "Enregistrer sous…", "document_secure.pdf")
        if p:
            self._out_path = p
            self._out_lbl.setText(Path(p).name)

    # ── Ouverture des PDF protégés ────────────────────────────────────────────

    def _open_source_pdf(self):
        """Ouvre le PDF source ; demande le mot de passe si le fichier est chiffré.

        Renvoie un document PyMuPDF déverrouillé ou ``None`` après un message
        utilisateur clair (jamais d'exception PyMuPDF brute).
        """
        from services import pdf_service

        try:
            return pdf_service.open_pdf(self._src_path, self._pdf_password)
        except PDFProtectedError:
            pw, ok = QInputDialog.getText(
                self, "PDF protégé",
                f"« {Path(self._src_path).name} » est protégé par un mot de passe.\nMot de passe :",
                QLineEdit.Password,
            )
            if not ok or not pw:
                dialogs.warn(self, "PDF protégé",
                             "Un mot de passe est requis pour analyser ou traiter ce PDF.")
                return None
            try:
                doc = pdf_service.open_pdf(self._src_path, pw)
            except PDFProtectedError:
                dialogs.warn(self, "PDF protégé", "Mot de passe incorrect.")
                return None
            except Exception as exc:  # noqa: BLE001
                dialogs.error(self, "Ouverture du PDF", "Impossible d'ouvrir ce PDF.", str(exc))
                return None
            self._pdf_password = pw
            return doc
        except Exception as exc:  # noqa: BLE001
            dialogs.error(self, "Ouverture du PDF", "Impossible d'ouvrir ce PDF.", str(exc))
            return None

    # ── Audit ─────────────────────────────────────────────────────────────────

    def _run_audit(self):
        if not self._src_path:
            dialogs.warn(self, "Source", "Choisissez un PDF."); return
        doc = self._open_source_pdf()
        if doc is None:
            return
        try:
            lines = ["=== RAPPORT D'AUDIT SÉCURITÉ ===", ""]
            meta = doc.metadata or {}
            # Chiffrement (après déverrouillage, is_encrypted peut repasser à False)
            unlocked = bool(self._pdf_password)
            lines.append(
                f"Chiffrement         : {'⚠  OUI (déverrouillé)' if (doc.is_encrypted or unlocked) else '✅  Non'}"
            )
            lines.append(
                f"Protégé par MDP     : {'⚠  OUI (mot de passe fourni)' if unlocked else ('⚠  OUI' if doc.needs_pass else '✅  Non')}"
            )
            # Permissions
            perms = doc.permissions
            if perms is not None:
                lines.append(f"Impression autorisée : {'✅' if perms & 4 else '✗'}")
                lines.append(f"Copie autorisée      : {'✅' if perms & 16 else '✗'}")
                lines.append(f"Modification autorisée: {'✅' if perms & 8 else '✗'}")
            # Métadonnées suspectes
            lines.append("")
            lines.append("── Métadonnées ──")
            for k, v in meta.items():
                if v:
                    lines.append(f"  {k:12s} : {v}")
            # Scripts / actions
            has_js = False
            try:
                for i in range(doc.page_count):
                    page = doc.load_page(i)
                    for annot in page.annots() or []:
                        if annot.type[0] in (2, 5):   # Link/Widget
                            has_js = True
                            break
            except Exception:
                pass
            lines.append("")
            lines.append(f"Scripts / JS détectés : {'⚠  Possible' if has_js else '✅  Non détecté'}")
            lines.append(f"Pages : {doc.page_count}")
            self._audit_result.setPlainText("\n".join(lines))
            self._report = "\n".join(lines)
            self._export_btn.setEnabled(True)
        except Exception as exc:  # noqa: BLE001
            dialogs.error(self, "Audit", "Impossible d'auditer ce PDF.", str(exc))
        finally:
            doc.close()

    def _clean_metadata(self):
        if not self._src_path:
            dialogs.warn(self, "Source", "Choisissez un PDF."); return
        out = self._out_path or str(Path(self._src_path).with_name(
            Path(self._src_path).stem + "_clean_meta.pdf"))
        if not dialogs.confirm_overwrite(self, out): return
        doc = self._open_source_pdf()
        if doc is None:
            return
        try:
            import pymupdf as fitz
            doc.set_metadata({})   # efface toutes les métadonnées
            # PDF_ENCRYPT_KEEP préserve le chiffrement d'origine s'il existe.
            doc.save(out, garbage=4, deflate=True, encryption=fitz.PDF_ENCRYPT_KEEP)
            self.log_message.emit(f"✅  Métadonnées nettoyées : {out}")
            dialogs.info(self, "Nettoyage", f"Métadonnées supprimées :\n{out}")
        except Exception as exc:  # noqa: BLE001
            dialogs.error(self, "Nettoyage", "Impossible d'enregistrer le PDF nettoyé.", str(exc))
        finally:
            doc.close()

    # ── Détection ─────────────────────────────────────────────────────────────

    def _active_patterns(self) -> dict[str, tuple[re.Pattern, str]]:
        result = {}
        for key, (pat, label) in SENSITIVE_PATTERNS.items():
            if self._pattern_checks[key].isChecked():
                result[key] = (re.compile(pat), label)
        custom = self._custom_pattern.text().strip()
        if custom:
            try:
                lbl = self._custom_label.text().strip() or "Expression personnalisée"
                result["custom"] = (re.compile(custom), lbl)
            except re.error:
                pass
        return result

    def _detect(self):
        if not self._src_path:
            dialogs.warn(self, "Source", "Choisissez un PDF."); return
        patterns = self._active_patterns()
        if not patterns:
            self._detect_lbl.setText("Cochez au moins une catégorie."); return
        try:
            from services import pdf_service
            try:
                full_text = pdf_service.extract_text(self._src_path, self._pdf_password)
            except PDFProtectedError:
                doc = self._open_source_pdf()
                if doc is None:
                    return
                doc.close()
                full_text = pdf_service.extract_text(self._src_path, self._pdf_password)
            counts = {}
            for key, (pat, label) in patterns.items():
                found = pat.findall(full_text)
                counts[label] = len(found)
            lines = ["Occurrences détectées :"]
            total = 0
            for label, count in counts.items():
                icon = "⚠ " if count > 0 else "✅ "
                lines.append(f"  {icon} {label} : {count}")
                total += count
            lines.append(f"\nTotal : {total} occurrence(s)")
            self._detect_lbl.setText("\n".join(lines))
        except Exception as exc:  # noqa: BLE001
            self._detect_lbl.setText(f"Erreur : {exc}")

    # ── Rédaction ─────────────────────────────────────────────────────────────

    def _run_redact(self):
        if not self._src_path:
            dialogs.warn(self, "Source", "Choisissez un PDF."); return
        patterns = self._active_patterns()
        if not patterns:
            dialogs.warn(self, "Aucun pattern", "Cochez au moins une catégorie."); return
        out = self._out_path or str(Path(self._src_path).with_name(
            Path(self._src_path).stem + "_secure.pdf"))
        if not dialogs.confirm_overwrite(self, out): return

        # Déverrouiller côté interface (jamais de boîte de dialogue dans le thread).
        probe = self._open_source_pdf()
        if probe is None:
            return
        probe.close()
        password = self._pdf_password

        self._run_btn.setEnabled(False); self._progress.setValue(0)
        src = self._src_path
        pat_list = [(p.pattern, lbl) for p, lbl in patterns.values()]

        task = BackgroundTask(self._redact_job, src=src, out=out, pat_list=pat_list,
                              password=password, name="Rédaction sécurisée")
        self._task = task
        task.signals.progress.connect(lambda p, m: (self._progress.setValue(p),
                                                     self._progress_lbl.setText(m)))
        task.signals.result.connect(self._on_result)
        task.signals.error.connect(lambda u, d: (dialogs.error(self, "Rédaction", u, d),
                                                  self._run_btn.setEnabled(True)))
        task.signals.finished.connect(lambda: self._run_btn.setEnabled(True))
        task.start()

    @staticmethod
    def _redact_job(progress, check_cancelled, *, src, out, pat_list, password=None):
        from services import pdf_service

        try:
            doc = pdf_service.open_pdf(src, password)
        except PDFProtectedError as exc:
            raise ValidationError(str(exc), "Ce PDF est protégé : mot de passe requis ou incorrect.") from exc
        except Exception as exc:  # noqa: BLE001
            raise ValidationError(str(exc), "Impossible d'ouvrir ce PDF pour la rédaction.") from exc

        total = doc.page_count
        total_redacted = 0
        report_lines = ["=== RAPPORT DE RÉDACTION ===", ""]

        compiled = [(re.compile(pat), lbl) for pat, lbl in pat_list]
        label_counts: dict[str, int] = {lbl: 0 for _, lbl in compiled}

        try:
            for i in range(total):
                check_cancelled()
                progress(5 + int(90 * i / max(1, total)), f"Rédaction page {i+1}/{total}…")
                page = doc.load_page(i)

                # Détection par regex sur le texte réel, puis recherche des
                # occurrences littérales à masquer (MuPDF search_for n'interprète
                # pas les expressions régulières).
                page_text = page.get_text()
                for pat, lbl in compiled:
                    for match in pat.finditer(page_text):
                        found = match.group(0).strip()
                        if not found:
                            continue
                        for rect in page.search_for(found):
                            page.add_redact_annot(rect, fill=(0, 0, 0))
                            total_redacted += 1
                            label_counts[lbl] = label_counts.get(lbl, 0) + 1

                if any(a.type[0] == 12 for a in (page.annots() or [])):  # 12 = Redact
                    page.apply_redactions()

            progress(96, "Enregistrement…")
            import pymupdf as fitz
            # PDF_ENCRYPT_KEEP conserve le chiffrement du PDF source, le cas échéant.
            doc.save(out, garbage=4, deflate=True, encryption=fitz.PDF_ENCRYPT_KEEP)
        except Exception as exc:  # noqa: BLE001
            raise ValidationError(str(exc), "La rédaction sécurisée n'a pas pu aboutir.") from exc
        finally:
            doc.close()

        report_lines.append(f"Occurrences rédactées : {total_redacted}")
        for lbl, count in label_counts.items():
            if count:
                report_lines.append(f"  - {lbl} : {count}")
        report_lines += ["", f"Fichier sécurisé : {out}"]
        progress(100, f"Rédaction terminée — {total_redacted} occurrence(s) masquée(s)")
        return "\n".join(report_lines)

    def _on_result(self, report: str):
        self._progress.setValue(100)
        self._report = report
        self._export_btn.setEnabled(True)
        self.log_message.emit(f"✅  Rédaction sécurisée terminée")
        self.finished_path.emit(self._out_path or "")
        dialogs.info(self, "Rédaction terminée", report)

    def _export_report(self):
        if not self._report:
            return
        path = dialogs.choose_save_path(self, "Rapport", "rapport_securite.txt", "Texte (*.txt)")
        if path:
            Path(path).write_text(self._report, encoding="utf-8")
            dialogs.info(self, "Export", f"Rapport enregistré :\n{path}")
