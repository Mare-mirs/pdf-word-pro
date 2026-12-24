"""Outils avancés v2 : édition, formulaires, scan, résumé/traduction, workflows."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from interface import dialogs

from .base import _BaseTool, _PickRow, _out
from .lazy import LazyModule

ai_service = LazyModule("services.ai_service")
pdf_service = LazyModule("services.pdf_service")
scan_service = LazyModule("services.scan_service")
workflow_service = LazyModule("services.workflow_service")

COLORS = {
    "Noir": (0, 0, 0),
    "Rouge": (0.85, 0.1, 0.1),
    "Bleu": (0.1, 0.25, 0.8),
    "Vert": (0.1, 0.55, 0.2),
    "Jaune": (1.0, 0.85, 0.1),
}


class EditTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("Modifier le PDF (texte, annotations, formes, images)")
        title.setObjectName("panelTitle"); v.addWidget(title)
        v.addWidget(QLabel("Ajoute du contenu sur une page. Le PDF source n'est jamais modifié."))
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("PDF de sortie :", "pdf", save=True); v.addWidget(self.out)
        form = QFormLayout()
        self.action = QComboBox(); self.action.addItems(
            ["Ajouter du texte", "Annotation (note)", "Forme", "Image", "Surligner"]
        )
        self.page = QSpinBox(); self.page.setRange(1, 99999)
        self.x = QSpinBox(); self.x.setRange(0, 5000); self.x.setValue(72)
        self.y = QSpinBox(); self.y.setRange(0, 5000); self.y.setValue(72)
        self.w = QSpinBox(); self.w.setRange(10, 5000); self.w.setValue(300)
        self.h = QSpinBox(); self.h.setRange(10, 5000); self.h.setValue(100)
        self.font = QSpinBox(); self.font.setRange(6, 96); self.font.setValue(12)
        self.color = QComboBox(); self.color.addItems(list(COLORS))
        self.shape = QComboBox(); self.shape.addItems(["rectangle", "ellipse", "ligne"])
        self.image = _PickRow("Image :", "any")
        form.addRow("Action", self.action)
        form.addRow("Page", self.page)
        form.addRow("Position X / Y", self._pair(self.x, self.y))
        form.addRow("Largeur / Hauteur", self._pair(self.w, self.h))
        form.addRow("Taille de police", self.font)
        form.addRow("Couleur", self.color)
        form.addRow("Forme", self.shape)
        v.addLayout(form)
        v.addWidget(self.image)
        v.addWidget(QLabel("Texte / termes à surligner (séparés par ;) :"))
        self.text = QPlainTextEdit(); self.text.setFixedHeight(70); v.addWidget(self.text)
        btn = QPushButton("Appliquer la modification"); btn.setObjectName("primaryButton")
        btn.clicked.connect(self.run); v.addWidget(btn)
        self._attach_progress(v)
        v.addStretch(1)

    @staticmethod
    def _pair(a: QWidget, b: QWidget) -> QWidget:
        w = QWidget(); h = QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(a); h.addWidget(b); return w

    def set_source(self, path: str):
        self.src.set_path(path)
        self.out.set_path(_out(path, "_edite.pdf", "edite.pdf"))

    def run(self):
        src = self.src.path()
        out = self.out.path() or _out(src, "_edite.pdf", "edite.pdf")
        if not src:
            return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        if not dialogs.confirm_overwrite(self, out):
            return
        action = self.action.currentIndex()
        page = max(0, self.page.value() - 1)
        x, y, w, h = self.x.value(), self.y.value(), self.w.value(), self.h.value()
        color = COLORS[self.color.currentText()]
        text = self.text.toPlainText().strip()
        try:
            if action == 0:
                if not text:
                    return dialogs.warn(self, "Texte manquant", "Saisissez le texte à insérer.")
                fn = lambda p, c: pdf_service.add_text_box(
                    src, out, text, page_index=page, x=x, y=y, width=w, height=h,
                    font_size=self.font.value(), color=color)
            elif action == 1:
                if not text:
                    return dialogs.warn(self, "Texte manquant", "Saisissez le texte de l'annotation.")
                fn = lambda p, c: pdf_service.add_freetext_annotation(
                    src, out, text, page_index=page, x=x, y=y, width=w, height=h,
                    font_size=self.font.value(), text_color=color)
            elif action == 2:
                fn = lambda p, c: pdf_service.add_shape(
                    src, out, page_index=page, shape=self.shape.currentText(), x=x, y=y,
                    width=w, height=h, color=color)
            elif action == 3:
                img = self.image.path()
                if not img:
                    return dialogs.warn(self, "Image manquante", "Choisissez une image.")
                fn = lambda p, c: pdf_service.insert_image_on_page(
                    src, out, img, page_index=page, x=x, y=y, width=w)
            else:
                terms = [t.strip() for t in text.split(";") if t.strip()]
                if not terms:
                    return dialogs.warn(self, "Texte manquant", "Indiquez le texte à surligner.")
                fn = lambda p, c: pdf_service.highlight_text(
                    src, out, terms, page_index=page, color=color)
            self._run("Modification PDF", fn)
        except Exception as exc:  # noqa: BLE001
            dialogs.error(self, "Modification PDF", f"Impossible d'appliquer la modification : {exc}")
class FormsTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("Formulaires PDF (détecter, remplir, créer)")
        title.setObjectName("panelTitle"); v.addWidget(title)
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("PDF de sortie :", "pdf", save=True); v.addWidget(self.out)
        self.mode = QComboBox(); self.mode.addItems(
            ["Lister les champs", "Remplir les champs", "Créer un champ de texte"]
        )
        v.addWidget(self.mode)
        help_label = QLabel(
            "Remplir : une ligne par champ « nom = valeur ».\n"
            "Créer : « nom ; page ; x0 ; y0 ; x1 ; y1 ; valeur » (points PDF)."
        )
        help_label.setObjectName("muted"); help_label.setWordWrap(True); v.addWidget(help_label)
        self.fields = QPlainTextEdit(); self.fields.setFixedHeight(140); v.addWidget(self.fields)
        btn = QPushButton("Exécuter"); btn.setObjectName("primaryButton")
        btn.clicked.connect(self.run); v.addWidget(btn)
        self._attach_progress(v)
        v.addStretch(1)

    def set_source(self, path: str):
        self.src.set_path(path)
        self.out.set_path(_out(path, "_formulaire.pdf", "formulaire.pdf"))

    def run(self):
        src = self.src.path()
        if not src:
            return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        mode = self.mode.currentIndex()
        if mode == 0:
            try:
                fields = pdf_service.list_form_fields(src)
            except Exception as exc:  # noqa: BLE001
                return dialogs.error(self, "Formulaires", f"Lecture impossible : {exc}")
            if not fields:
                self.fields.setPlainText("Aucun champ de formulaire détecté dans ce PDF.")
            else:
                lines = [
                    f"{f['name']} = {f['value']}  (page {f['page']}, {f['type']})" for f in fields
                ]
                self.fields.setPlainText("\n".join(lines))
                dialogs.info(self, "Formulaires", f"{len(fields)} champ(s) détecté(s).")
            return
        out = self.out.path() or _out(src, "_formulaire.pdf", "formulaire.pdf")
        if not dialogs.confirm_overwrite(self, out):
            return
        if mode == 1:
            values: dict[str, str] = {}
            for line in self.fields.toPlainText().splitlines():
                if "=" in line:
                    key, _, value = line.partition("=")
                    if key.strip():
                        values[key.strip()] = value.strip()
            if not values:
                return dialogs.warn(self, "Aucune valeur", "Saisissez au moins « nom = valeur ».")
            self._run("Remplissage du formulaire",
                      lambda p, c: pdf_service.fill_form_fields(src, out, values))
        else:
            fields_spec = []
            for line in self.fields.toPlainText().splitlines():
                if not line.strip():
                    continue
                parts = [p.strip() for p in line.split(";")]
                if len(parts) < 7:
                    return dialogs.warn(self, "Format invalide",
                                        "Format attendu : nom ; page ; x0 ; y0 ; x1 ; y1 ; valeur")
                try:
                    fields_spec.append({
                        "name": parts[0], "page": int(parts[1]),
                        "rect": [float(parts[2]), float(parts[3]), float(parts[4]), float(parts[5])],
                        "value": parts[6],
                    })
                except ValueError:
                    return dialogs.warn(self, "Valeurs invalides", f"Ligne incorrecte : {line}")
            self._run("Création de champ",
                      lambda p, c: pdf_service.create_form_fields(src, out, fields_spec))


class ScanTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("Numériser en PDF"); title.setObjectName("panelTitle"); v.addWidget(title)
        v.addWidget(QLabel("Ouvre le dialogue de numérisation Windows (WIA) puis assemble les pages en PDF."))
        form = QFormLayout()
        self.pages = QSpinBox(); self.pages.setRange(1, 100); self.pages.setValue(1)
        self.dpi = QSpinBox(); self.dpi.setRange(75, 600); self.dpi.setValue(300); self.dpi.setSuffix(" dpi")
        form.addRow("Nombre de pages", self.pages); form.addRow("Résolution", self.dpi)
        v.addLayout(form)
        self.out = _PickRow("PDF de sortie :", "pdf", save=True); v.addWidget(self.out)
        btn = QPushButton("Numériser"); btn.setObjectName("primaryButton")
        btn.clicked.connect(self.run); v.addWidget(btn)
        note = QLabel("Le scanner doit être installé et connecté. Le dialogue du pilote permet de choisir la source et les réglages.")
        note.setWordWrap(True); note.setObjectName("muted"); v.addWidget(note)
        v.addStretch(1)

    def run(self):
        out = self.out.path() or str(Path.home() / "Desktop" / "scan.pdf")
        if not dialogs.confirm_overwrite(self, out):
            return
        pages, dpi = self.pages.value(), self.dpi.value()
        self._run("Numérisation", lambda p, c: scan_service.scan_to_pdf(out, pages=pages, dpi=dpi,
                                                                         progress=p, check_cancelled=c))


class SummaryTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("Résumé automatique (local)"); title.setObjectName("panelTitle"); v.addWidget(title)
        v.addWidget(QLabel(
            "Sélectionne les phrases les plus représentatives du document. "
            "Traitement 100 % local : aucune donnée n'est envoyée."
        ))
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("Résumé (.md) :", "any", save=True); v.addWidget(self.out)
        form = QFormLayout()
        self.count = QSpinBox(); self.count.setRange(3, 80); self.count.setValue(10)
        form.addRow("Nombre de phrases", self.count); v.addLayout(form)
        btn = QPushButton("Générer le résumé"); btn.setObjectName("primaryButton")
        btn.clicked.connect(self.run); v.addWidget(btn)
        self._attach_progress(v)
        v.addStretch(1)

    def set_source(self, path: str):
        self.src.set_path(path)
        self.out.set_path(str(Path(path).with_name(Path(path).stem + "_resume.md")))

    def run(self):
        src = self.src.path()
        if not src:
            return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        out = self.out.path() or str(Path(src).with_name(Path(src).stem + "_resume.md"))
        count = self.count.value()
        self._run("Résumé", lambda p, c: ai_service.summarize_pdf(
            src, out, sentence_count=count, progress=p, check_cancelled=c))


class TranslateTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("Traduire un PDF (hors ligne)")
        title.setObjectName("panelTitle"); v.addWidget(title)
        v.addWidget(QLabel(
            "Traduit le texte en conservant images et mise en page approximative. "
            "Un moteur local est requis (Argos Translate ou Ollama)."
        ))
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("PDF traduit :", "pdf", save=True); v.addWidget(self.out)
        form = QFormLayout()
        self.src_lang = QComboBox(); self.src_lang.addItems(["fr", "en", "es", "de", "it", "pt"])
        self.tgt_lang = QComboBox(); self.tgt_lang.addItems(["en", "fr", "es", "de", "it", "pt"]); self.tgt_lang.setCurrentText("en")
        self.engine = QComboBox(); self.engine.addItems(["auto", "argos", "ollama"])
        form.addRow("Langue source", self.src_lang); form.addRow("Langue cible", self.tgt_lang)
        form.addRow("Moteur", self.engine); v.addLayout(form)
        self.status = QLabel(); self.status.setWordWrap(True); self.status.setObjectName("muted")
        v.addWidget(self.status)
        row = QHBoxLayout()
        refresh = QPushButton("Vérifier les moteurs"); refresh.clicked.connect(self.refresh)
        btn = QPushButton("Traduire"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run)
        row.addWidget(refresh); row.addWidget(btn); v.addLayout(row)
        v.addStretch(1)
        self.refresh()

    def refresh(self):
        ok, message = ai_service.translation_available()
        self.status.setText(("Disponible : " if ok else "Indisponible : ") + message)

    def set_source(self, path: str):
        self.src.set_path(path)
        self.out.set_path(_out(path, "_traduit.pdf", "traduit.pdf"))

    def run(self):
        src = self.src.path()
        if not src:
            return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        if self.src_lang.currentText() == self.tgt_lang.currentText():
            return dialogs.warn(self, "Langues identiques", "Choisissez deux langues différentes.")
        out = self.out.path() or _out(src, "_traduit.pdf", "traduit.pdf")
        if not dialogs.confirm_overwrite(self, out):
            return
        src_lang, tgt_lang = self.src_lang.currentText(), self.tgt_lang.currentText()
        engine = self.engine.currentText()
        self._run("Traduction", lambda p, c: ai_service.translate_pdf(
            src, out, target_lang=tgt_lang, source_lang=src_lang, engine=engine,
            progress=p, check_cancelled=c))


class WorkflowTool(_BaseTool):
    def __init__(self):
        super().__init__()
        self._steps: list[dict] = []
        v = QVBoxLayout(self)
        title = QLabel("Flux de travail personnalisé"); title.setObjectName("panelTitle"); v.addWidget(title)
        v.addWidget(QLabel(
            "Enchaînez plusieurs opérations sur un PDF (compression, filigrane, numéros, conversion…). "
            "Les fichiers sources ne sont jamais modifiés."
        ))
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.outdir = _PickRow("Dossier de sortie :", "dir"); v.addWidget(self.outdir)
        form = QFormLayout()
        self.password = QLineEdit(); self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText("Mot de passe du PDF source (si protégé)")
        form.addRow("Mot de passe source", self.password); v.addLayout(form)

        preset_row = QHBoxLayout()
        self.presets = QComboBox(); self.presets.addItems(["Choisir un modèle…"] + list(workflow_service.WORKFLOW_PRESETS))
        load_preset = QPushButton("Charger le modèle"); load_preset.clicked.connect(self.load_preset)
        preset_row.addWidget(self.presets, 1); preset_row.addWidget(load_preset); v.addLayout(preset_row)

        self.steps_view = QListWidget(); self.steps_view.setFixedHeight(120); v.addWidget(self.steps_view)

        add_row = QHBoxLayout()
        self.action = QComboBox()
        for key, meta in workflow_service.WORKFLOW_ACTIONS.items():
            self.action.addItem(meta["label"], key)
        self.params = QLineEdit(); self.params.setPlaceholderText('Paramètres JSON (ex. {"image_quality": 60})')
        add_btn = QPushButton("Ajouter"); add_btn.clicked.connect(self.add_step)
        add_row.addWidget(self.action, 1); add_row.addWidget(self.params, 1); add_row.addWidget(add_btn)
        v.addLayout(add_row)

        tools_row = QHBoxLayout()
        for label, slot in (("Monter", self.move_up), ("Descendre", self.move_down),
                            ("Supprimer", self.remove_step), ("Vider", self.clear_steps)):
            b = QPushButton(label); b.clicked.connect(slot); tools_row.addWidget(b)
        v.addLayout(tools_row)

        io_row = QHBoxLayout()
        save_btn = QPushButton("Enregistrer le flux…"); save_btn.clicked.connect(self.save_flow)
        load_btn = QPushButton("Charger un flux…"); load_btn.clicked.connect(self.load_flow)
        io_row.addWidget(save_btn); io_row.addWidget(load_btn); v.addLayout(io_row)

        run_btn = QPushButton("Exécuter le flux"); run_btn.setObjectName("primaryButton")
        run_btn.clicked.connect(self.run); v.addWidget(run_btn)
        v.addStretch(1)

    def set_source(self, path: str):
        self.src.set_path(path)
        self.outdir.set_path(str(Path(path).parent / (Path(path).stem + "_flux")))

    # -- gestion des étapes ------------------------------------------------
    def _refresh(self):
        self.steps_view.clear()
        for i, step in enumerate(self._steps, start=1):
            label = workflow_service.WORKFLOW_ACTIONS[step["kind"]]["label"]
            params = step.get("params") or {}
            detail = ", ".join(f"{k}={v}" for k, v in params.items() if v not in ("", [], None))
            self.steps_view.addItem(f"{i}. {label}" + (f" ({detail})" if detail else ""))

    def add_step(self):
        kind = self.action.currentData()
        params = dict(workflow_service.WORKFLOW_ACTIONS[kind]["defaults"])
        raw = self.params.text().strip()
        if raw:
            try:
                custom = json.loads(raw)
                if not isinstance(custom, dict):
                    raise ValueError("objet JSON attendu")
                params.update(custom)
            except Exception as exc:  # noqa: BLE001
                return dialogs.warn(self, "Paramètres invalides", f"JSON incorrect : {exc}")
        self._steps.append({"kind": kind, "params": params})
        self._refresh()

    def move_up(self):
        row = self.steps_view.currentRow()
        if row > 0:
            self._steps[row - 1], self._steps[row] = self._steps[row], self._steps[row - 1]
            self._refresh(); self.steps_view.setCurrentRow(row - 1)

    def move_down(self):
        row = self.steps_view.currentRow()
        if 0 <= row < len(self._steps) - 1:
            self._steps[row + 1], self._steps[row] = self._steps[row], self._steps[row + 1]
            self._refresh(); self.steps_view.setCurrentRow(row + 1)

    def remove_step(self):
        row = self.steps_view.currentRow()
        if 0 <= row < len(self._steps):
            del self._steps[row]
            self._refresh()

    def clear_steps(self):
        self._steps.clear()
        self._refresh()

    def load_preset(self):
        name = self.presets.currentText()
        if name in workflow_service.WORKFLOW_PRESETS:
            self._steps = [
                {"kind": step["kind"], "params": dict(step.get("params") or {})}
                for step in workflow_service.WORKFLOW_PRESETS[name]
            ]
            self._refresh()

    def save_flow(self):
        if not self._steps:
            return dialogs.warn(self, "Flux vide", "Ajoutez au moins une étape.")
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(self, "Enregistrer le flux", "mon_flux.json",
                                              "Flux JSON (*.json)")
        if not path:
            return
        workflow_service.Workflow(name=Path(path).stem, steps=[
            workflow_service.WorkflowStep.from_dict(s) for s in self._steps
        ]).save(path)
        dialogs.info(self, "Flux enregistré", path)

    def load_flow(self):
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(self, "Charger un flux", "", "Flux JSON (*.json)")
        if not path:
            return
        try:
            flow = workflow_service.Workflow.load(path)
        except Exception as exc:  # noqa: BLE001
            return dialogs.error(self, "Flux invalide", f"Impossible de charger le flux : {exc}")
        self._steps = [s.to_dict() for s in flow.steps]
        self._refresh()

    def run(self):
        src = self.src.path()
        if not src:
            return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        if not self._steps:
            return dialogs.warn(self, "Flux vide", "Ajoutez au moins une étape.")
        outdir = self.outdir.path() or str(Path(src).parent / (Path(src).stem + "_flux"))
        steps = list(self._steps)
        password = self.password.text() or None
        self._run("Flux de travail", lambda p, c: workflow_service.run_workflow(
            src, outdir, steps, password=password, progress=p, check_cancelled=c))
