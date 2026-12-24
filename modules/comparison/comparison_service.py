"""Comparaison de deux PDF (section 4.7).

- comparaison du texte extrait page par page ;
- signalement des pages ajoutées, supprimées, modifiées ;
- comparaison visuelle optionnelle des pages rendues en images ;
- rapport lisible ; aucune prétention de détecter parfaitement toutes les différences.
"""
from __future__ import annotations

import difflib
import io
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from core.exceptions import ValidationError
from core.file_manager import validate_input_file
from services import pdf_service

PDF_EXTENSIONS = {".pdf"}

DISCLAIMER = (
    "Ce rapport présente les différences détectables ; il ne prétend pas détecter "
    "parfaitement toutes les différences (mise en page, rendu visuel, polices, images)."
)


@dataclass
class PageDiff:
    status: str                 # "identique" | "modifiee" | "ajoutee" | "supprimee"
    page_a: int | None          # numéro 1-based dans A ou None
    page_b: int | None          # numéro 1-based dans B ou None
    similarity: float = 1.0
    text_diff: str = ""
    visual_difference: float | None = None   # 0..1 si comparaison visuelle
    diff_image: str | None = None


@dataclass
class ComparisonReport:
    file_a: str
    file_b: str
    pages: list[PageDiff] = field(default_factory=list)
    visual: bool = False
    warnings: list[str] = field(default_factory=list)

    @property
    def added(self) -> list[PageDiff]:
        return [p for p in self.pages if p.status == "ajoutee"]

    @property
    def removed(self) -> list[PageDiff]:
        return [p for p in self.pages if p.status == "supprimee"]

    @property
    def modified(self) -> list[PageDiff]:
        return [p for p in self.pages if p.status == "modifiee"]

    @property
    def identical(self) -> list[PageDiff]:
        return [p for p in self.pages if p.status == "identique"]

    def to_text(self) -> str:
        """Rapport lisible en français."""
        lines = [
            "RAPPORT DE COMPARAISON PDF",
            "=" * 60,
            f"Document A : {self.file_a}",
            f"Document B : {self.file_b}",
            "",
            f"Pages identiques : {len(self.identical)}",
            f"Pages modifiées  : {len(self.modified)}",
            f"Pages ajoutées   : {len(self.added)}",
            f"Pages supprimées : {len(self.removed)}",
            f"Comparaison visuelle : {'oui' if self.visual else 'non'}",
            "",
        ]
        if self.warnings:
            lines.append("Avertissements :")
            lines.extend(f"  - {w}" for w in self.warnings)
            lines.append("")
        lines.append("Détail par page :")
        for p in self.pages:
            pa = f"A p.{p.page_a}" if p.page_a else "A —"
            pb = f"B p.{p.page_b}" if p.page_b else "B —"
            sim = f" (similarité {p.similarity * 100:.0f} %)" if p.status == "modifiee" else ""
            vis = f" [visuel {p.visual_difference * 100:.1f} %]" if p.visual_difference is not None else ""
            lines.append(f"- {pa} / {pb} : {p.status}{sim}{vis}")
            if p.text_diff:
                lines.extend("    " + d for d in p.text_diff.splitlines())
            if p.diff_image:
                lines.append(f"    image de différences : {p.diff_image}")
        lines.extend(["", DISCLAIMER])
        return "\n".join(lines)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip().lower()


def compare_pdfs(
    file_a: Path | str,
    file_b: Path | str,
    visual: bool = False,
    dpi: int = 100,
    output_dir: Path | str | None = None,
    password_a: str | None = None,
    password_b: str | None = None,
    progress=None,
    check_cancelled=None,
) -> ComparisonReport:
    """Compare deux PDF. Lève ValidationError si un fichier est identique/invalide."""
    a = validate_input_file(file_a, PDF_EXTENSIONS)
    b = validate_input_file(file_b, PDF_EXTENSIONS)
    if a.resolve() == b.resolve():
        raise ValidationError("Même fichier", "Choisissez deux documents PDF différents.")

    if progress:
        progress(5, "Extraction du texte…")
    pages_a = pdf_service.extract_page_texts(a, password_a)
    pages_b = pdf_service.extract_page_texts(b, password_b)

    norm_a = [_normalize(t) for t in pages_a]
    norm_b = [_normalize(t) for t in pages_b]

    report = ComparisonReport(file_a=str(a), file_b=str(b), visual=visual)

    # Alignement des pages via SequenceMatcher pour détecter ajouts/suppressions.
    matcher = difflib.SequenceMatcher(a=norm_a, b=norm_b, autojunk=False)
    diffs: list[PageDiff] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if check_cancelled:
            check_cancelled()
        if tag == "equal":
            for k in range(i2 - i1):
                diffs.append(PageDiff(status="identique", page_a=i1 + k + 1, page_b=j1 + k + 1, similarity=1.0))
        elif tag == "replace":
            # Pages alignées deux à deux -> modifiées ; reliquat -> ajout/suppression.
            common = min(i2 - i1, j2 - j1)
            for k in range(common):
                diffs.append(_modified_diff(i1 + k, j1 + k, pages_a[i1 + k], pages_b[j1 + k], norm_a[i1 + k], norm_b[j1 + k]))
            for k in range(common, i2 - i1):
                diffs.append(PageDiff(status="supprimee", page_a=i1 + k + 1, page_b=None, similarity=0.0))
            for k in range(common, j2 - j1):
                diffs.append(PageDiff(status="ajoutee", page_a=None, page_b=j1 + k + 1, similarity=0.0))
        elif tag == "delete":
            for k in range(i1, i2):
                diffs.append(PageDiff(status="supprimee", page_a=k + 1, page_b=None, similarity=0.0))
        elif tag == "insert":
            for k in range(j1, j2):
                diffs.append(PageDiff(status="ajoutee", page_a=None, page_b=k + 1, similarity=0.0))

    diffs.sort(key=lambda d: (d.page_a or d.page_b or 0, d.page_b or d.page_a or 0))
    report.pages = diffs

    # Comparaison visuelle optionnelle.
    if visual:
        if progress:
            progress(60, "Comparaison visuelle…")
        out_dir = Path(output_dir) if output_dir else Path(a).parent
        out_dir.mkdir(parents=True, exist_ok=True)
        _apply_visual_comparison(a, b, password_a, password_b, diffs, dpi, out_dir, check_cancelled)

    if progress:
        progress(100, "Comparaison terminée")
    return report


def _modified_diff(i: int, j: int, text_a: str, text_b: str, norm_a: str, norm_b: str) -> PageDiff:
    similarity = difflib.SequenceMatcher(a=norm_a, b=norm_b, autojunk=False).ratio()
    diff_lines = list(difflib.unified_diff(
        text_a.splitlines(), text_b.splitlines(),
        fromfile=f"A p.{i + 1}", tofile=f"B p.{j + 1}", lineterm="", n=1,
    ))
    status = "identique" if similarity >= 0.999 and norm_a == norm_b else "modifiee"
    return PageDiff(
        status=status, page_a=i + 1, page_b=j + 1, similarity=similarity,
        text_diff="\n".join(diff_lines[:60]),
    )


def _apply_visual_comparison(a, b, password_a, password_b, diffs, dpi, out_dir, check_cancelled) -> None:
    from PIL import Image, ImageChops
    doc_a = pdf_service.open_pdf(a, password_a)
    doc_b = pdf_service.open_pdf(b, password_b)
    try:
        for d in diffs:
            if check_cancelled:
                check_cancelled()
            if d.page_a is None or d.page_b is None:
                continue
            img_a = pdf_service.render_page_image(doc_a, d.page_a - 1, dpi=dpi)
            img_b = pdf_service.render_page_image(doc_b, d.page_b - 1, dpi=dpi)
            size = (max(img_a.width, img_b.width), max(img_a.height, img_b.height))
            canvas_a = Image.new("RGB", size, "white"); canvas_a.paste(img_a, (0, 0))
            canvas_b = Image.new("RGB", size, "white"); canvas_b.paste(img_b, (0, 0))
            diff = ImageChops.difference(canvas_a, canvas_b)
            d.visual_difference = _diff_ratio(diff)
            if d.visual_difference > 0.001:
                diff_path = out_dir / f"diff_p{d.page_a}_p{d.page_b}.png"
                # Amplifier les différences pour la lisibilité.
                diff.point(lambda x: min(255, x * 4)).save(diff_path)
                d.diff_image = str(diff_path)
                if d.status == "identique":
                    d.status = "modifiee"
    finally:
        doc_a.close(); doc_b.close()


def _diff_ratio(diff_img) -> float:
    import numpy as np
    arr = np.asarray(diff_img, dtype="float64")
    if arr.size == 0:
        return 0.0
    return float(arr.mean() / 255.0)


def save_report(report: ComparisonReport, output: Path | str) -> Path:
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report.to_text(), encoding="utf-8")
    return out
