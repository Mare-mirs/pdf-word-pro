"""Service Word (python-docx) : création et vérification de DOCX.

Utilisé par PDF→Word, OCR→Word, et lecture de base des documents Word.
"""
from __future__ import annotations

import logging
from pathlib import Path

try:
    import docx
    from docx import Document
    from docx.enum.section import WD_SECTION
    from docx.shared import Inches, Pt
except ImportError:  # pragma: no cover
    docx = None  # type: ignore
    Document = None  # type: ignore

from core.exceptions import DependencyMissingError, UnsupportedFormatError, ValidationError

logger = logging.getLogger(__name__)


def _require_docx():
    if Document is None:
        raise DependencyMissingError("python-docx manquant", "Le module python-docx n'est pas installé.")


TNR = "Times New Roman"  # une seule police partout (app + documents Word générés)


def new_document(title: str | None = None):
    _require_docx()
    document = Document()
    if title:
        document.core_properties.title = title
    apply_word_styles(document, title=title)
    return document


def apply_word_styles(document, title: str | None = None) -> None:
    """Documents Word générés : Times New Roman + tailles exactes.

    Titre principal 16 gras · sous-titre 12-13 · date 10 ital · titres section 13 gras ·
    libellés cellules 11 gras · valeurs 11 · en-têtes colonnes 10 gras · pied 9 ital · N° reçu 14.
    """
    styles = document.styles

    def _style(name, size_pt=None, bold=None, italic=None):
        try:
            st = styles[name]
        except KeyError:
            return
        st.font.name = TNR
        if size_pt is not None:
            st.font.size = Pt(size_pt)
        if bold is not None:
            st.font.bold = bold
        if italic is not None:
            st.font.italic = italic

    _style("Normal", 11, False, False)            # valeurs/texte 11
    _style("Title", 16, True, False)              # titre principal document 16 gras
    _style("Heading 1", 13, True, False)          # titres de section 13 gras
    _style("Heading 2", 12, True, False)          # sous-titre 12
    _style("Heading 3", 12, True, False)
    _style("Subtitle", 12, False, False)          # sous-titre / période 12-13
    _style("Caption", 9, False, True)             # pied 9 italique
    # Tout le document en Times New Roman.
    try:
        document.styles["Normal"].font.name = TNR
    except KeyError:
        pass


def add_heading(document, text: str, level: int = 1) -> None:
    document.add_heading(text, level=level)


def add_paragraph(document, text: str, bold: bool = False) -> None:
    para = document.add_paragraph()
    run = para.add_run(text)
    run.bold = bold


def add_page_break(document) -> None:
    document.add_page_break()


def add_image(document, image_path: Path | str, width_inches: float = 5.5) -> None:
    try:
        document.add_picture(str(image_path), width=Inches(width_inches))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Image non insérée %s : %s", image_path, exc)


def add_table(document, rows: list[list[str]]) -> None:
    if not rows:
        return
    n_cols = max(len(r) for r in rows)
    table = document.add_table(rows=len(rows), cols=n_cols)
    table.style = "Table Grid"
    for i, row in enumerate(rows):
        for j in range(n_cols):
            table.cell(i, j).text = row[j] if j < len(row) else ""


def read_word_text(path: Path | str) -> str:
    """Extraction de texte basique d'un DOCX (sections, tableaux).

    Le format ``.doc`` ancien est converti en ``.docx`` via LibreOffice local si disponible.
    """
    _require_docx()
    p = Path(path)
    if p.suffix.lower() not in {".doc", ".docx"}:
        raise UnsupportedFormatError(p.suffix, "Seuls les fichiers .doc/.docx sont pris en charge.")
    document = Document(str(_as_docx(p)))
    parts = [para.text for para in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append("\t".join(cell.text for cell in row.cells))
    return "\n".join(parts)


def _as_docx(p: Path) -> Path:
    """Retourne un .docx ; convertit un .doc ancien via LibreOffice local si possible."""
    if p.suffix.lower() == ".docx":
        return p
    if p.suffix.lower() != ".doc":
        return p
    # import local pour éviter un cycle word_service <-> conversion_service
    from .conversion_service import find_libreoffice
    import subprocess, tempfile
    soffice = find_libreoffice()
    if soffice is None:
        raise UnsupportedFormatError(".doc", "Le format .doc ancien nécessite LibreOffice local pour être converti en .docx.")
    tmp_dir = Path(tempfile.mkdtemp(prefix="doc2docx_"))
    try:
        subprocess.run([soffice, "--headless", "--norestore", "--convert-to", "docx", "--outdir", str(tmp_dir), str(p)],
                       capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired as exc:
        raise UnsupportedFormatError(".doc", "Conversion .doc→.docx expirée (LibreOffice).") from exc
    produced = tmp_dir / (p.stem + ".docx")
    if not produced.exists():
        raise UnsupportedFormatError(".doc", "Conversion .doc→.docx échouée (LibreOffice).")
    return produced


def verify_docx_output(output: Path | str) -> Path:
    """Vérifie qu'un DOCX existe, n'est pas vide et peut être rouvert."""
    out = Path(output)
    if not out.exists():
        raise ValidationError("Sortie absente", "Le fichier Word de sortie n'a pas été créé.")
    if out.stat().st_size == 0:
        raise ValidationError("Sortie vide", "Le fichier Word de sortie est vide.")
    try:
        Document(str(out))
    except Exception as exc:  # noqa: BLE001
        raise ValidationError(f"DOCX illisible : {exc}", "Le fichier Word produit ne peut pas être rouvert.") from exc
    return out
