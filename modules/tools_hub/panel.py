"""Centre d'outils PDF/Office (v2) : accès unifié aux fonctionnalités.

Les outils lourds s'exécutent en arrière-plan. Les fichiers sources ne sont jamais modifiés.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSpinBox,
    QDoubleSpinBox, QTabWidget, QTextEdit, QVBoxLayout, QWidget, QCheckBox,
)

from core.task_manager import BackgroundTask
from interface import dialogs

from .base import _BaseTool, _PickRow, _out
from .lazy import LazyModule

pdf_service = LazyModule("services.pdf_service")
conversion_service = LazyModule("services.conversion_service")
html_service = LazyModule("services.html_service")
word_service = LazyModule("services.word_service")
from .advanced import EditTool, FormsTool, ScanTool, SummaryTool, TranslateTool, WorkflowTool


class CompressTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("Compresser un PDF"); title.setObjectName("panelTitle"); v.addWidget(title)
        v.addWidget(QLabel("Réduit la taille du fichier en recompressant les images et en nettoyant le PDF."))
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("PDF de sortie :", "pdf", save=True); v.addWidget(self.out)
        form = QFormLayout()
        self.quality = QSpinBox(); self.quality.setRange(10, 95); self.quality.setValue(60); self.quality.setSuffix(" %")
        self.dpi = QSpinBox(); self.dpi.setRange(72, 300); self.dpi.setValue(150); self.dpi.setSuffix(" dpi")
        form.addRow("Qualité images", self.quality)
        form.addRow("Résolution max", self.dpi)
        v.addLayout(form)
        btn = QPushButton("Compresser"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run); v.addWidget(btn)
        self._attach_progress(v)
        v.addStretch(1)

    def set_source(self, path: str):
        self.src.set_path(path); self.out.set_path(_out(path, "_compresse.pdf", "compresse.pdf"))

    def run(self):
        src, out = self.src.path(), self.out.path() or _out(self.src.path(), "_compresse.pdf", "compresse.pdf")
        if not src: return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        if not dialogs.confirm_overwrite(self, out): return
        q, d = self.quality.value(), self.dpi.value()
        self._run("Compression", lambda p, c: pdf_service.compress_pdf(src, out, image_quality=q, dpi=d, progress=p, check_cancelled=c))


class SplitTool(_BaseTool):
    """Fractionne un PDF en exactement 2 parties égales."""

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)

        title = QLabel("Fractionner un PDF")
        title.setObjectName("panelTitle")
        v.addWidget(title)

        intro = QLabel(
            "Divisez votre document PDF en 2 fractions. "
            "Le fichier original n'est jamais modifié."
        )
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        v.addWidget(intro)

        box = QGroupBox("Document à fractionner")
        form = QVBoxLayout(box)
        form.setSpacing(10)

        self.src = _PickRow("PDF source :", "pdf")
        form.addWidget(self.src)

        self.info_label = QLabel("Aucun fichier sélectionné.")
        self.info_label.setWordWrap(True)
        self.info_label.setStyleSheet("color: #475569; padding: 4px 2px;")
        form.addWidget(self.info_label)

        self.outdir = _PickRow("Dossier de sortie :", "dir")
        form.addWidget(self.outdir)

        hint = QLabel(
            "Résultat obtenu :\n"
            "• Fraction 1 - <nom du fichier>.pdf\n"
            "• Fraction 2 - <nom du fichier>.pdf"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #334155; padding: 6px 2px;")
        form.addWidget(hint)
        v.addWidget(box)

        self.btn = QPushButton("Diviser le PDF en 2 fractions")
        self.btn.setObjectName("primaryButton")
        self.btn.setMinimumHeight(42)
        self.btn.clicked.connect(self.run)
        v.addWidget(self.btn, 0, Qt.AlignLeft)

        self.result_label = QLabel("")
        self.result_label.setWordWrap(True)
        self.result_label.setStyleSheet("color: #0f4d2e; font-weight: 600; padding-top: 6px;")
        v.addWidget(self.result_label)

        v.addStretch(1)
        self.src.edit.textChanged.connect(self._refresh_info)

    def _refresh_info(self):
        path = self.src.path()
        if not path:
            self.info_label.setText("Aucun fichier sélectionné.")
            return
        p = Path(path)
        if not p.exists():
            self.info_label.setText("Fichier introuvable.")
            return
        try:
            total = pdf_service.page_count(str(p))
        except Exception:
            self.info_label.setText(f"Fichier sélectionné : {p.name}")
            return
        if total < 2:
            self.info_label.setText(
                f"{p.name} — {total} page. Ce document ne peut pas être divisé en 2."
            )
            return
        cut = (total + 1) // 2
        part1 = cut
        part2 = total - cut
        self.info_label.setText(
            f"{p.name} — {total} pages au total.\n"
            f"Fraction 1 : pages 1 à {cut} ({part1} page{'s' if part1 > 1 else ''}).\n"
            f"Fraction 2 : pages {cut + 1} à {total} ({part2} page{'s' if part2 > 1 else ''})."
        )

    def set_source(self, path: str):
        self.src.set_path(path)
        self.outdir.set_path(str(Path(path).parent))
        self._refresh_info()

    def run(self):
        src = self.src.path()
        if not src:
            return dialogs.warn(self, "Source manquante", "Choisissez un fichier PDF à fractionner.")
        p = Path(src)
        if not p.exists():
            return dialogs.warn(self, "Fichier introuvable", f"Le fichier est introuvable :\n{src}")
        try:
            total = pdf_service.page_count(src)
        except Exception as exc:
            return dialogs.warn(self, "PDF illisible", f"Impossible de lire ce PDF :\n{exc}")
        if total < 2:
            return dialogs.warn(
                self,
                "Fractionnement impossible",
                "Le document doit contenir au moins 2 pages pour être divisé en deux fractions.",
            )

        outdir = self.outdir.path() or str(p.parent)
        out_dir = Path(outdir)
        f1 = out_dir / f"Fraction 1 - {p.stem}.pdf"
        f2 = out_dir / f"Fraction 2 - {p.stem}.pdf"
        cut = (total + 1) // 2

        msg = (
            f"Diviser « {p.name} » ({total} pages) en 2 fractions ?\n\n"
            f"• Fraction 1 - {p.stem}.pdf  (pages 1 à {cut})\n"
            f"• Fraction 2 - {p.stem}.pdf  (pages {cut + 1} à {total})\n\n"
            f"Dossier de sortie : {out_dir}\n\n"
            "Le fichier original ne sera pas modifié."
        )
        if not dialogs.confirm(self, "Confirmer le fractionnement", msg):
            return
        if not dialogs.confirm_overwrite(self, f1):
            return
        if not dialogs.confirm_overwrite(self, f2):
            return

        self.result_label.setText("Fractionnement en cours...")
        self._run("Fractionnement", lambda prog, cancel: pdf_service.split_pdf_in_two(src, outdir))

    def _on_done(self, name: str, result):
        super()._on_done(name, result)
        if isinstance(result, list) and len(result) == 2:
            names = [Path(str(x)).name for x in result]
            self.result_label.setText(
                "Fractionnement terminé.\n"
                f"• {names[0]}\n"
                f"• {names[1]}"
            )


class PdfToImagesTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("PDF vers JPG/PNG"); title.setObjectName("panelTitle"); v.addWidget(title)
        v.addWidget(QLabel("Convertit chaque page en image, ou extrait les images intégrées."))
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.outdir = _PickRow("Dossier de sortie :", "dir"); v.addWidget(self.outdir)
        form = QFormLayout()
        self.fmt = QComboBox(); self.fmt.addItems(["png", "jpg"])
        self.dpi = QSpinBox(); self.dpi.setRange(72, 400); self.dpi.setValue(150); self.dpi.setSuffix(" dpi")
        self.extract = QCheckBox("Extraire les images intégrées (au lieu de rendre les pages)")
        form.addRow("Format", self.fmt); form.addRow("Résolution", self.dpi); form.addRow("", self.extract)
        v.addLayout(form)
        btn = QPushButton("Exporter"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run); v.addWidget(btn)
        self._attach_progress(v)
        v.addStretch(1)

    def set_source(self, path: str):
        self.src.set_path(path); self.outdir.set_path(str(Path(path).parent / (Path(path).stem + "_images")))

    def run(self):
        src, outdir = self.src.path(), self.outdir.path()
        if not src: return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        fmt, dpi, ext = self.fmt.currentText(), self.dpi.value(), self.extract.isChecked()
        if ext:
            self._run("Extraction images", lambda p, c: pdf_service.extract_images_from_pdf(src, outdir))
        else:
            self._run("PDF vers images", lambda p, c: pdf_service.pdf_to_images(src, outdir, fmt=fmt, dpi=dpi, progress=p, check_cancelled=c))


class ImagesToPdfTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("JPG/Images vers PDF"); title.setObjectName("panelTitle"); v.addWidget(title)
        self.src = _PickRow("Images (séparées par ;) :", "images"); v.addWidget(self.src)
        self.out = _PickRow("PDF de sortie :", "pdf", save=True); v.addWidget(self.out)
        self.size = QComboBox(); self.size.addItems(["A4", "A3", "LETTER"])
        v.addWidget(QLabel("Taille de page :")); v.addWidget(self.size)
        btn = QPushButton("Créer le PDF"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run); v.addWidget(btn)
        self._attach_progress(v)
        v.addStretch(1)

    def run(self):
        raw = self.src.path()
        images = [s for s in raw.split(';') if s.strip()]
        if not images: return dialogs.warn(self, "Images manquantes", "Choisissez des images.")
        out = self.out.path() or str(Path(images[0]).with_suffix('.pdf'))
        if not dialogs.confirm_overwrite(self, out): return
        size = self.size.currentText()
        self._run("Images vers PDF", lambda p, c: pdf_service.images_to_pdf(images, out, page_size=size))


class WatermarkTool(_BaseTool):
    """Filigrane enrichi : texte, couleur, opacité slider, 4 positions, aperçu couleur."""

    # Palette de couleurs prédéfinies (nom → tuple RGB 0-1)
    _COLORS: dict[str, tuple[float, float, float]] = {
        "Rouge foncé":  (0.65, 0.05, 0.05),
        "Gris":         (0.45, 0.45, 0.45),
        "Bleu marine":  (0.05, 0.15, 0.55),
        "Vert":         (0.05, 0.50, 0.15),
        "Noir":         (0.00, 0.00, 0.00),
        "Orange":       (0.85, 0.40, 0.00),
        "Violet":       (0.45, 0.05, 0.60),
    }

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setSpacing(10)

        title = QLabel("Filigrane (texte sur toutes les pages)")
        title.setObjectName("panelTitle"); v.addWidget(title)

        desc = QLabel("Appose un texte semi-transparent sur chaque page. Source jamais modifiée.")
        desc.setWordWrap(True); desc.setObjectName("muted"); v.addWidget(desc)

        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("PDF de sortie :", "pdf", save=True); v.addWidget(self.out)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)

        # Texte du filigrane
        self.text = QLineEdit("CONFIDENTIEL")
        self.text.setPlaceholderText("Ex. : BROUILLON, À NE PAS DIFFUSER…")
        form.addRow("Texte :", self.text)

        # Couleur + aperçu
        color_row = QHBoxLayout()
        self.color_combo = QComboBox()
        for name in self._COLORS:
            self.color_combo.addItem(name)
        self._color_preview = QLabel("   ")
        self._color_preview.setFixedSize(28, 20)
        self._color_preview.setStyleSheet("border: 1px solid #aaa; border-radius: 3px;")
        self.color_combo.currentIndexChanged.connect(self._update_preview)
        color_row.addWidget(self.color_combo); color_row.addWidget(self._color_preview); color_row.addStretch(1)
        color_widget = QWidget(); color_widget.setLayout(color_row)
        form.addRow("Couleur :", color_widget)

        # Opacité avec slider + valeur numérique liés
        opacity_row = QHBoxLayout()
        from PySide6.QtWidgets import QSlider
        self._opacity_slider = QSlider(Qt.Horizontal)
        self._opacity_slider.setRange(5, 100); self._opacity_slider.setValue(20)
        self._opacity_slider.setFixedWidth(160)
        self._opacity_lbl = QLabel("20 %")
        self._opacity_lbl.setMinimumWidth(42)
        self._opacity_slider.valueChanged.connect(lambda v: self._opacity_lbl.setText(f"{v} %"))
        opacity_row.addWidget(self._opacity_slider); opacity_row.addWidget(self._opacity_lbl); opacity_row.addStretch(1)
        opacity_widget = QWidget(); opacity_widget.setLayout(opacity_row)
        form.addRow("Opacité :", opacity_widget)

        # Taille de police
        self.font_size = QSpinBox(); self.font_size.setRange(8, 200); self.font_size.setValue(48)
        self.font_size.setSuffix(" pt")
        form.addRow("Taille :", self.font_size)

        # Position étendue
        self.pos = QComboBox()
        self.pos.addItems(["diagonale", "centre", "haut-gauche", "haut-droite",
                           "bas-gauche", "bas-droite", "haut-centre", "bas-centre"])
        form.addRow("Position :", self.pos)

        v.addLayout(form)

        # Bouton principal
        btn = QPushButton("✦  Appliquer le filigrane")
        btn.setObjectName("primaryButton"); btn.setFixedHeight(40)
        btn.clicked.connect(self.run); v.addWidget(btn)
        self._attach_progress(v)
        v.addStretch(1)

        # Aperçu couleur initial
        self._update_preview()

    def _update_preview(self) -> None:
        name = self.color_combo.currentText()
        rgb = self._COLORS.get(name, (0.5, 0.5, 0.5))
        r, g, b = int(rgb[0]*255), int(rgb[1]*255), int(rgb[2]*255)
        self._color_preview.setStyleSheet(
            f"background: rgb({r},{g},{b}); border: 1px solid #aaa; border-radius: 3px;")

    def set_source(self, path: str):
        self.src.set_path(path); self.out.set_path(_out(path, "_filigrane.pdf", "filigrane.pdf"))

    def run(self):
        src = self.src.path()
        out = self.out.path() or _out(src, "_filigrane.pdf", "filigrane.pdf")
        if not src:
            return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        txt = self.text.text().strip()
        if not txt:
            return dialogs.warn(self, "Texte vide", "Saisissez le texte du filigrane.")
        if not dialogs.confirm_overwrite(self, out):
            return
        opacity  = self._opacity_slider.value() / 100.0
        fs       = self.font_size.value()
        pos      = self.pos.currentText()
        color    = self._COLORS.get(self.color_combo.currentText(), (0.65, 0.05, 0.05))
        self._run("Filigrane",
                  lambda p, c: pdf_service.watermark_pdf(
                      src, out, txt, opacity=opacity, font_size=fs,
                      position=pos, color=color))


class PageNumbersTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("Numéros de page"); title.setObjectName("panelTitle"); v.addWidget(title)
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("PDF de sortie :", "pdf", save=True); v.addWidget(self.out)
        form = QFormLayout()
        self.start = QSpinBox(); self.start.setRange(1, 99999); self.start.setValue(1)
        self.pos = QComboBox(); self.pos.addItems(["bas-centre", "bas-gauche", "bas-droite", "haut-centre"])
        self.fmt = QLineEdit("Page {n} / {total}")
        form.addRow("Commencer à", self.start); form.addRow("Position", self.pos); form.addRow("Format", self.fmt)
        v.addLayout(form)
        btn = QPushButton("Ajouter les numéros"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run); v.addWidget(btn)
        self._attach_progress(v)
        v.addStretch(1)

    def set_source(self, path: str):
        self.src.set_path(path); self.out.set_path(_out(path, "_numerote.pdf", "numerote.pdf"))

    def run(self):
        src, out = self.src.path(), self.out.path() or _out(self.src.path(), "_numerote.pdf", "numerote.pdf")
        if not src: return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        if not dialogs.confirm_overwrite(self, out): return
        start, pos, fmt = self.start.value(), self.pos.currentText(), self.fmt.text().strip() or "Page {n} / {total}"
        self._run("Numéros de page", lambda p, c: pdf_service.add_page_numbers(src, out, start_at=start, position=pos, fmt=fmt))


class ProtectTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("Protéger / Déverrouiller un PDF"); title.setObjectName("panelTitle"); v.addWidget(title)
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("PDF de sortie :", "pdf", save=True); v.addWidget(self.out)
        form = QFormLayout()
        self.pw = QLineEdit(); self.pw.setEchoMode(QLineEdit.Password); self.pw.setPlaceholderText("Mot de passe")
        self.mode = QComboBox(); self.mode.addItems(["Protéger (chiffrer)", "Déverrouiller (mot de passe connu)"])
        form.addRow("Action", self.mode); form.addRow("Mot de passe", self.pw)
        v.addLayout(form)
        btn = QPushButton("Appliquer"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run); v.addWidget(btn)
        note = QLabel("Le déverrouillage nécessite le mot de passe actuel du PDF. Les fichiers originaux ne sont pas modifiés.")
        note.setWordWrap(True); note.setObjectName("muted"); v.addWidget(note)
        v.addStretch(1)

    def set_source(self, path: str):
        self.src.set_path(path); self.out.set_path(_out(path, "_protege.pdf", "protege.pdf"))

    def run(self):
        src, out = self.src.path(), self.out.path()
        pw = self.pw.text()
        if not src: return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        if not pw: return dialogs.warn(self, "Mot de passe", "Indiquez un mot de passe.")
        if not out: out = _out(src, "_protege.pdf" if self.mode.currentIndex()==0 else "_deverrouille.pdf", "sortie.pdf")
        if not dialogs.confirm_overwrite(self, out): return
        if self.mode.currentIndex() == 0:
            self._run("Protection PDF", lambda p, c: pdf_service.protect_pdf(src, out, pw))
        else:
            self._run("Déverrouillage PDF", lambda p, c: pdf_service.unlock_pdf(src, out, pw))


class RotateTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("Pivoter un PDF"); title.setObjectName("panelTitle"); v.addWidget(title)
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("PDF de sortie :", "pdf", save=True); v.addWidget(self.out)
        form = QFormLayout()
        self.angle = QComboBox(); self.angle.addItems(["90", "180", "270"])
        self.pages = QLineEdit(); self.pages.setPlaceholderText("vide = toutes les pages, ou ex. 1-3,5")
        form.addRow("Rotation (degrés)", self.angle); form.addRow("Pages", self.pages)
        v.addLayout(form)
        btn = QPushButton("Pivoter"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run); v.addWidget(btn)
        self._attach_progress(v)
        v.addStretch(1)

    def set_source(self, path: str):
        self.src.set_path(path); self.out.set_path(_out(path, "_pivote.pdf", "pivote.pdf"))

    def run(self):
        src, out = self.src.path(), self.out.path() or _out(self.src.path(), "_pivote.pdf", "pivote.pdf")
        if not src: return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        if not dialogs.confirm_overwrite(self, out): return
        angle = int(self.angle.currentText())
        spec = self.pages.text().strip()
        n = pdf_service.page_count(src)
        pages = pdf_service.parse_page_ranges(spec, n) if spec else list(range(n))
        self._run("Rotation", lambda p, c: pdf_service.rotate_pages(src, pages, angle, out))


class CropTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("Recadrer un PDF"); title.setObjectName("panelTitle"); v.addWidget(title)
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("PDF de sortie :", "pdf", save=True); v.addWidget(self.out)
        form = QFormLayout()
        self.left = QSpinBox(); self.left.setRange(0, 500); self.left.setValue(36)
        self.top = QSpinBox(); self.top.setRange(0, 500); self.top.setValue(36)
        self.right = QSpinBox(); self.right.setRange(0, 500); self.right.setValue(36)
        self.bottom = QSpinBox(); self.bottom.setRange(0, 500); self.bottom.setValue(36)
        for w in (self.left, self.top, self.right, self.bottom): w.setSuffix(" pt")
        form.addRow("Marge gauche", self.left); form.addRow("Marge haut", self.top)
        form.addRow("Marge droite", self.right); form.addRow("Marge bas", self.bottom)
        v.addLayout(form)
        btn = QPushButton("Recadrer"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run); v.addWidget(btn)
        self._attach_progress(v)
        v.addStretch(1)

    def set_source(self, path: str):
        self.src.set_path(path); self.out.set_path(_out(path, "_recadre.pdf", "recadre.pdf"))

    def run(self):
        src, out = self.src.path(), self.out.path() or _out(self.src.path(), "_recadre.pdf", "recadre.pdf")
        if not src: return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        if not dialogs.confirm_overwrite(self, out): return
        margins = (self.left.value(), self.top.value(), self.right.value(), self.bottom.value())
        self._run("Recadrage", lambda p, c: pdf_service.crop_pdf(src, out, margins=margins))


class RepairTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("Réparer / PDF-A / Extraire images"); title.setObjectName("panelTitle"); v.addWidget(title)
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("PDF de sortie :", "pdf", save=True); v.addWidget(self.out)
        self.mode = QComboBox(); self.mode.addItems(["Réparer le PDF", "Convertir en PDF/A (au mieux)", "Extraire les images intégrées"])
        v.addWidget(self.mode)
        btn = QPushButton("Lancer"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run); v.addWidget(btn)
        note = QLabel("La conversion PDF/A est faite « au mieux » (nettoyage/normalisation) selon les capacités locales.")
        note.setWordWrap(True); note.setObjectName("muted"); v.addWidget(note)
        v.addStretch(1)

    def set_source(self, path: str):
        self.src.set_path(path); self.out.set_path(_out(path, "_repare.pdf", "repare.pdf"))

    def run(self):
        src = self.src.path()
        if not src: return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        mode = self.mode.currentIndex()
        if mode == 2:
            outdir = str(Path(src).parent / (Path(src).stem + "_images_extraites"))
            self._run("Extraction images", lambda p, c: pdf_service.extract_images_from_pdf(src, outdir))
            return
        out = self.out.path() or _out(src, "_repare.pdf", "repare.pdf")
        if not dialogs.confirm_overwrite(self, out): return
        if mode == 0:
            self._run("Réparation PDF", lambda p, c: pdf_service.repair_pdf(src, out))
        else:
            self._run("PDF/A", lambda p, c: pdf_service.convert_to_pdfa(src, out))


class RedactTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("Caviarder (supprimer définitivement)"); title.setObjectName("panelTitle"); v.addWidget(title)
        v.addWidget(QLabel("Masque et supprime définitivement les occurrences d'un texte sensible."))
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("PDF de sortie :", "pdf", save=True); v.addWidget(self.out)
        self.terms = QLineEdit(); self.terms.setPlaceholderText("Texte(s) à caviarder, séparés par ;")
        v.addWidget(QLabel("Texte à caviarder :")); v.addWidget(self.terms)
        self.zones = QLineEdit()
        self.zones.setPlaceholderText("Zones : page;x0;y0;x1;y1  (plusieurs séparées par | )")
        v.addWidget(QLabel("Zones rectangulaires (points PDF, optionnel) :")); v.addWidget(self.zones)
        btn = QPushButton("Caviarder"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run); v.addWidget(btn)
        note = QLabel("Le caviardage supprime réellement le contenu (texte et image sous la zone).")
        note.setWordWrap(True); note.setObjectName("muted"); v.addWidget(note)
        v.addStretch(1)

    def set_source(self, path: str):
        self.src.set_path(path); self.out.set_path(_out(path, "_caviarde.pdf", "caviarde.pdf"))

    def run(self):
        src, out = self.src.path(), self.out.path() or _out(self.src.path(), "_caviarde.pdf", "caviarde.pdf")
        if not src: return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        terms = [t.strip() for t in self.terms.text().split(';') if t.strip()]
        zones: list[dict] = []
        for chunk in self.zones.text().split('|'):
            chunk = chunk.strip()
            if not chunk:
                continue
            parts = [v.strip() for v in chunk.split(';')]
            if len(parts) != 5:
                return dialogs.warn(self, "Zone invalide", f"Format attendu page;x0;y0;x1;y1 : {chunk}")
            try:
                zones.append({"page": int(parts[0]), "rect": [float(v) for v in parts[1:]]})
            except ValueError:
                return dialogs.warn(self, "Zone invalide", f"Valeurs numériques attendues : {chunk}")
        if not terms and not zones:
            return dialogs.warn(self, "Rien à caviarder", "Indiquez un texte ou une zone.")
        if not dialogs.confirm_overwrite(self, out): return
        if zones and terms:
            # deux passes successives, chacune produisant un nouveau fichier temporaire
            def job(p, c):
                import tempfile
                with tempfile.TemporaryDirectory(prefix="pdfwordpro_redact_") as tmp:
                    intermediate = Path(tmp) / "etape1.pdf"
                    pdf_service.redact_areas(src, intermediate, search_texts=terms)
                    return pdf_service.redact_zones(intermediate, out, zones)
            self._run("Caviardage", job)
        elif zones:
            self._run("Caviardage", lambda p, c: pdf_service.redact_zones(src, out, zones))
        else:
            self._run("Caviardage", lambda p, c: pdf_service.redact_areas(src, out, search_texts=terms))


class SignTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("Signer un PDF (signature locale)"); title.setObjectName("panelTitle"); v.addWidget(title)
        v.addWidget(QLabel("Appose une image de signature sur une page (signature visuelle locale)."))
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.img = _PickRow("Image signature (PNG/JPG) :", "any"); v.addWidget(self.img)
        self.out = _PickRow("PDF de sortie :", "pdf", save=True); v.addWidget(self.out)
        form = QFormLayout()
        self.page = QSpinBox(); self.page.setRange(1, 9999); self.page.setValue(1)
        self.x = QSpinBox(); self.x.setRange(0, 2000); self.x.setValue(350)
        self.y = QSpinBox(); self.y.setRange(0, 3000); self.y.setValue(650)
        self.w = QSpinBox(); self.w.setRange(30, 800); self.w.setValue(180)
        form.addRow("Page", self.page); form.addRow("Position X", self.x); form.addRow("Position Y", self.y); form.addRow("Largeur", self.w)
        v.addLayout(form)
        btn = QPushButton("Signer"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run); v.addWidget(btn)
        note = QLabel("Pour demander une signature électronique à d'autres personnes, un service en ligne est nécessaire (non inclus en mode hors ligne).")
        note.setWordWrap(True); note.setObjectName("muted"); v.addWidget(note)
        v.addStretch(1)

    def set_source(self, path: str):
        self.src.set_path(path); self.out.set_path(_out(path, "_signe.pdf", "signe.pdf"))

    def run(self):
        src, img, out = self.src.path(), self.img.path(), self.out.path() or _out(self.src.path(), "_signe.pdf", "signe.pdf")
        if not src or not img: return dialogs.warn(self, "Source manquante", "Choisissez le PDF et l'image de signature.")
        if not dialogs.confirm_overwrite(self, out): return
        page = max(0, self.page.value() - 1)
        x,y,w = float(self.x.value()), float(self.y.value()), float(self.w.value())
        self._run("Signature", lambda p, c: pdf_service.stamp_signature_image(src, out, img, page_index=page, x=x, y=y, width=w))


class PdfToMarkdownTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("PDF vers Markdown"); title.setObjectName("panelTitle"); v.addWidget(title)
        v.addWidget(QLabel("Exporte le contenu du PDF en Markdown (titres, listes, texte). Résultat au mieux."))
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("Fichier .md :", "any", save=True); v.addWidget(self.out)
        btn = QPushButton("Exporter en Markdown"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run); v.addWidget(btn)
        self._attach_progress(v)
        v.addStretch(1)

    def set_source(self, path: str):
        self.src.set_path(path); self.out.set_path(str(Path(path).with_suffix('.md')))

    def run(self):
        src, out = self.src.path(), self.out.path() or str(Path(self.src.path()).with_suffix('.md'))
        if not src: return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        self._run("PDF vers Markdown", lambda p, c: pdf_service.pdf_to_markdown(src, out))


class OfficeToPdfTool(_BaseTool):
    _OFFICE_EXT = {'.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.odt', '.ods', '.odp'}

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("Word / Excel / PowerPoint vers PDF"); title.setObjectName("panelTitle"); v.addWidget(title)
        v.addWidget(QLabel("Convertit des documents Office en PDF via LibreOffice local."))
        self.src = _PickRow("Document source :", "any"); v.addWidget(self.src)

    def set_source(self, path: str):
        """N'accepte que les fichiers Office — ignore les PDF passés automatiquement."""
        if Path(path).suffix.lower() in self._OFFICE_EXT:
            self.src.set_path(path)
            if hasattr(self, 'outdir'):
                self.outdir.set_path(str(Path(path).parent))
        self.outdir = _PickRow("Dossier de sortie :", "dir"); v.addWidget(self.outdir)
        btn = QPushButton("Convertir en PDF"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run); v.addWidget(btn)
        note = QLabel("Formats pris en charge : .doc .docx .xls .xlsx .ppt .pptx .odt .ods .odp (LibreOffice requis).")
        note.setWordWrap(True); note.setObjectName("muted"); v.addWidget(note)
        v.addStretch(1)

    def run(self):
        src = self.src.path()
        if not src: return dialogs.warn(self, "Source manquante", "Choisissez un document Office (.docx, .xlsx, .pptx…).")
        # Vérifier l'extension — refuser les PDF passés automatiquement
        _OFFICE_EXT = {'.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.odt', '.ods', '.odp'}
        if Path(src).suffix.lower() not in _OFFICE_EXT:
            return dialogs.warn(
                self, "Format non pris en charge",
                f"Ce fichier est un « {Path(src).suffix} ».\n"
                "Choisissez un document Office : .docx, .xlsx, .pptx, .odt…\n"
                "(Pour convertir un PDF, utilisez PDF → Word ou PDF → PowerPoint.)"
            )
        outdir = self.outdir.path() or str(Path(src).parent)
        out = str(Path(outdir) / (Path(src).stem + '.pdf'))
        if not dialogs.confirm_overwrite(self, out): return
        self._run("Conversion Office vers PDF", lambda p, c: conversion_service.office_to_pdf(src, out, progress=p, check_cancelled=c))


class PdfToExcelTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("PDF vers Excel (tableaux)"); title.setObjectName("panelTitle"); v.addWidget(title)
        v.addWidget(QLabel("Extrait les tableaux détectés dans le PDF vers un classeur Excel. Résultat au mieux."))
        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("Fichier .xlsx :", "any", save=True); v.addWidget(self.out)
        btn = QPushButton("Extraire vers Excel"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run); v.addWidget(btn)
        self._attach_progress(v)
        v.addStretch(1)

    def set_source(self, path: str):
        self.src.set_path(path); self.out.set_path(str(Path(path).with_suffix('.xlsx')))

    def run(self):
        src, out = self.src.path(), self.out.path() or str(Path(self.src.path()).with_suffix('.xlsx'))
        if not src: return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        if not dialogs.confirm_overwrite(self, out): return
        self._run("PDF vers Excel", lambda p, c: conversion_service.pdf_to_excel(src, out, progress=p, check_cancelled=c))


class PdfToPptTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("PDF vers PowerPoint"); title.setObjectName("panelTitle"); v.addWidget(title)

        desc = QLabel(
            "Convertit chaque page PDF en diapositive PowerPoint.\n"
            "Le mode Hybride donne un texte éditable avec une mise en page fidèle."
        )
        desc.setWordWrap(True); desc.setObjectName("muted"); v.addWidget(desc)

        self.src = _PickRow("PDF source :", "pdf"); v.addWidget(self.src)
        self.out = _PickRow("Fichier .pptx :", "any", save=True); v.addWidget(self.out)

        form = QFormLayout()

        # Mode de conversion
        self.mode = QComboBox()
        self.mode.addItem("🏆  Hybride — image fidèle + texte éditable  (recommandé)", "hybrid")
        self.mode.addItem("✏  Texte seul — entièrement éditable, mise en page approx.", "text")
        self.mode.addItem("🖼  Image seule — fidèle mais non éditable", "image")
        form.addRow("Mode :", self.mode)

        # Résolution
        self.dpi = QSpinBox(); self.dpi.setRange(72, 300); self.dpi.setValue(150)
        self.dpi.setSuffix(" dpi")
        self.dpi.setToolTip("Résolution de l'image de fond (modes Hybride et Image uniquement)")
        form.addRow("Résolution image :", self.dpi)
        v.addLayout(form)

        # Note explicative dynamique
        self._mode_note = QLabel("")
        self._mode_note.setWordWrap(True); self._mode_note.setObjectName("muted")
        v.addWidget(self._mode_note)
        self.mode.currentIndexChanged.connect(self._update_note)
        self._update_note()

        btn = QPushButton("▶  Convertir en PowerPoint")
        btn.setObjectName("primaryButton"); btn.setFixedHeight(42)
        btn.clicked.connect(self.run); v.addWidget(btn)
        self._attach_progress(v)
        v.addStretch(1)

    def _update_note(self):
        notes = {
            "hybrid": "✅  Image de fond (fidèle) + zones de texte transparentes superposées.\n"
                      "Chaque bloc de texte est un objet PowerPoint indépendant, modifiable.",
            "text":   "✅  Contenu entièrement éditable. Mise en page approximative.\n"
                      "Idéal pour les PDF avec beaucoup de texte à retravailler.",
            "image":  "⚠  Chaque page devient une image. Non éditable.\n"
                      "Utile pour les PDF scannés ou quand la fidélité visuelle prime.",
        }
        self._mode_note.setText(notes.get(self.mode.currentData(), ""))

    def set_source(self, path: str):
        self.src.set_path(path); self.out.set_path(str(Path(path).with_suffix('.pptx')))

    def run(self):
        src = self.src.path()
        out = self.out.path() or str(Path(src).with_suffix('.pptx'))
        if not src: return dialogs.warn(self, "Source manquante", "Choisissez un PDF.")
        if not dialogs.confirm_overwrite(self, out): return
        mode = self.mode.currentData()
        dpi  = self.dpi.value()
        self._run("PDF vers PowerPoint",
                  lambda p, c: conversion_service.pdf_to_pptx(
                      src, out, progress=p, check_cancelled=c, dpi=dpi, mode=mode))


class HtmlToPdfTool(_BaseTool):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        title = QLabel("HTML vers PDF"); title.setObjectName("panelTitle"); v.addWidget(title)
        v.addWidget(QLabel("Convertit une page HTML locale ou une URL en PDF (rendu local, sans navigateur externe)."))
        self.url = QLineEdit(); self.url.setPlaceholderText("C:\\chemin\\page.html ou https://exemple.com")
        self.out = _PickRow("PDF de sortie :", "pdf", save=True)
        v.addWidget(QLabel("Fichier HTML ou URL :")); v.addWidget(self.url); v.addWidget(self.out)
        form = QFormLayout()
        self.size = QComboBox(); self.size.addItems(["a4", "a3", "letter"])
        self.margin = QSpinBox(); self.margin.setRange(0, 120); self.margin.setValue(36); self.margin.setSuffix(" pt")
        form.addRow("Taille de page", self.size); form.addRow("Marges", self.margin)
        v.addLayout(form)
        btn = QPushButton("Convertir en PDF"); btn.setObjectName("primaryButton"); btn.clicked.connect(self.run); v.addWidget(btn)
        note = QLabel("Hors ligne : les fichiers HTML locaux et leurs images/CSS relatives sont pris en charge. "
                      "Pour une URL, une connexion est nécessaire et certaines ressources distantes peuvent manquer.")
        note.setWordWrap(True); note.setObjectName("muted"); v.addWidget(note)
        v.addStretch(1)

    def run(self):
        url = self.url.text().strip()
        out = self.out.path() or str(Path.home() / "Desktop" / "page_web.pdf")
        if not url:
            return dialogs.warn(self, "Source manquante", "Indiquez un fichier HTML ou une URL.")
        if not dialogs.confirm_overwrite(self, out):
            return
        size, margin = self.size.currentText(), self.margin.value()
        self._run("HTML vers PDF", lambda p, c: html_service.html_to_pdf(
            url, out, page_size=size, margin=margin, progress=p))


class ToolsHubPanel(QWidget):
    # Panneau a onglets regroupant les outils v2.
    # Les outils sont construits UNIQUEMENT à l'ouverture de leur onglet :
    # le hub apparaît instantanément au lieu de créer 23 interfaces d'un coup.
    log_message = Signal(str)
    progress_changed = Signal(int, str)
    open_pdf_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self); root.setContentsMargins(8,8,8,8)
        title = QLabel("Outils PDF & Documents"); title.setObjectName("panelTitle"); root.addWidget(title)
        intro = QLabel("Tous les outils locaux (hors ligne). Les fichiers originaux ne sont jamais modifiés.")
        intro.setWordWrap(True); intro.setObjectName("muted"); root.addWidget(intro)

        self.tabs = QTabWidget(); root.addWidget(self.tabs, 1)
        self._tools: list[QWidget | None] = []
        self._factories: list[type[QWidget]] = []
        self._source_path: str | None = None

        def add(name, factory):
            scroll = QScrollArea(); scroll.setWidgetResizable(True)
            placeholder = QLabel("Chargement de l'outil…")
            placeholder.setAlignment(Qt.AlignCenter)
            placeholder.setObjectName("muted")
            scroll.setWidget(placeholder)
            self.tabs.addTab(scroll, name)
            self._tools.append(None)
            self._factories.append(factory)

        add("Compresser", CompressTool)
        add("Fractionner", SplitTool)
        add("PDF -> JPG", PdfToImagesTool)
        add("JPG -> PDF", ImagesToPdfTool)
        add("Filigrane", WatermarkTool)
        add("Numéros", PageNumbersTool)
        add("Pivoter", RotateTool)
        add("Recadrer", CropTool)
        add("Protéger", ProtectTool)
        add("Signer", SignTool)
        add("Caviarder", RedactTool)
        add("Réparer/PDF-A", RepairTool)
        add("PDF -> MD", PdfToMarkdownTool)
        add("Office -> PDF", OfficeToPdfTool)
        add("PDF -> Excel", PdfToExcelTool)
        add("PDF -> PPT", PdfToPptTool)
        add("HTML -> PDF", HtmlToPdfTool)
        add("Éditer", EditTool)
        add("Formulaires", FormsTool)
        add("Numériser", ScanTool)
        add("Résumé IA", SummaryTool)
        add("Traduire", TranslateTool)
        add("Workflows", WorkflowTool)

        # ── Onglets Premium (lazy, verrou intégré dans chaque panneau) ────────
        from modules.premium.batch_panel        import BatchPanel
        from modules.premium.analysis_panel     import AnalysisPanel
        from modules.premium.multi_export_panel import MultiExportPanel
        from modules.premium.smart_merge_panel  import SmartMergePanel
        from modules.premium.pdf_editor_panel   import PdfEditorPanel
        from modules.premium.security_panel     import SecurityPanel
        from modules.premium.template_panel     import TemplatePanel
        add("✦ Batch",           BatchPanel)
        add("✦ Analyse",         AnalysisPanel)
        add("✦ Multi-export",    MultiExportPanel)
        add("✦ Fusion Pro",      SmartMergePanel)
        add("✦ Éditeur PDF",     PdfEditorPanel)
        add("✦ Sécurité",        SecurityPanel)
        add("✦ Modèles",         TemplatePanel)

        # Construire seulement l'onglet visible, puis à chaque changement.
        self.tabs.currentChanged.connect(self._ensure_tab)
        self._ensure_tab(self.tabs.currentIndex())

    def _ensure_tab(self, index: int) -> QWidget | None:
        """Construit l'outil de l'onglet ``index`` s'il ne l'est pas encore."""
        if not 0 <= index < len(self._tools):
            return None
        tool = self._tools[index]
        if tool is not None:
            return tool
        factory = self._factories[index]
        tool = factory()
        scroll = self.tabs.widget(index)
        scroll.setWidget(tool)  # remplace le libellé d'attente
        self._tools[index] = tool
        tool.log_message.connect(self.log_message.emit)
        tool.progress_changed.connect(self.progress_changed.emit)
        # Certains outils (panneaux Premium) n'ont pas ces signaux — connexion conditionnelle
        if hasattr(tool, "open_pdf_requested"):
            tool.open_pdf_requested.connect(self.open_pdf_requested.emit)
        if hasattr(tool, "finished_path"):
            tool.finished_path.connect(
                lambda p: self.open_pdf_requested.emit(p) if str(p).lower().endswith('.pdf') else None
            )
        if self._source_path and hasattr(tool, "set_source"):
            try:
                tool.set_source(self._source_path)
            except Exception:  # noqa: BLE001 - un outil ne doit pas bloquer le hub
                pass
        return tool

    def shutdown(self, timeout_ms: int = 2000) -> None:
        """Arrête les tâches des outils construits (fermeture propre)."""
        for tool in list(self._tools):
            if tool is not None and hasattr(tool, "shutdown"):
                try:
                    tool.shutdown(timeout_ms)
                except Exception:  # noqa: BLE001 - fermeture jamais bloquée
                    pass

    def set_source_pdf(self, path: str):
        self._source_path = path
        for t in self._tools:
            if t is not None and hasattr(t, 'set_source'):
                try: t.set_source(path)
                except Exception: pass

    # Ordre d'affichage des outils (utilisé par l'accueil en cartes).
    TOOL_ORDER = [
        "compress", "split", "p2i", "i2p", "watermark", "numbers", "rotate",
        "crop", "protect", "sign", "redact", "repair", "p2md", "office", "p2x",
        "p2ppt", "html", "edit", "forms", "scan", "summary", "translate", "workflow",
        # ── Premium ──────────────────────────────────────────────────────────
        "batch", "analysis", "multi_export",
        "smart_merge", "pdf_editor", "security", "template",
    ]

    def select_tool(self, key: str) -> bool:
        """Sélectionne un onglet par sa clé (ex. ``compress``). Renvoie True si trouvé."""
        # Alias : clés de l'accueil → clés du TOOL_ORDER
        ALIASES = {
            # Accueil standard
            "html2pdf":    "html",
            "xls2pdf":     "office",
            "ppt2pdf":     "office",
            "i2p":         "i2p",
            "p2i":         "p2i",
            "p2ppt":       "p2ppt",
            "p2x":         "p2x",
            "p2md":        "p2md",
            # Variantes d'outil
            "pdfa":        "repair",    # PDF/A via l'outil Réparer
            "unlock":      "protect",   # Déverrouiller via l'outil Protéger
            "caviarder":   "redact",
            # Premium
            "batch":       "batch",
            "analysis":    "analysis",
            "multi_export":"multi_export",
            "smart_merge": "smart_merge",
            "pdf_editor":  "pdf_editor",
            "security":    "security",
            "template":    "template",
        }
        tab_key = ALIASES.get(key, key)
        try:
            index = self.TOOL_ORDER.index(tab_key)
        except ValueError:
            return False
        self.tabs.setCurrentIndex(index)
        tool = self._ensure_tab(index)
        if tool is None:
            return False
        # Présélectionner un mode spécifique si applicable
        if key in ("pdfa",) and hasattr(tool, "mode"):
            tool.mode.setCurrentIndex(1)   # mode PDF/A dans RepairTool
        if key in ("unlock",) and hasattr(tool, "mode"):
            tool.mode.setCurrentIndex(1)   # mode Déverrouiller dans ProtectTool
        return True

