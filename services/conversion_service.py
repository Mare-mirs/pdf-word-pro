"""Service de conversion (section 4.4 & 4.6).

PDF numérique → DOCX : base pdf2docx si disponible, repli python-docx + PyMuPDF.
Word → PDF : LibreOffice local en mode headless si Microsoft Word absent.

Aucune promesse de fidélité parfaite (section 12 du rapport).
Fichier source préservé ; sortie vérifiée (existence, taille, réouverture).
"""
from __future__ import annotations

import logging
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from core.exceptions import ConversionError, DependencyMissingError, ValidationError
from core.file_manager import check_free_space, prepare_output_path, validate_input_file

from . import pdf_service
from .word_service import add_image, add_page_break, add_paragraph, new_document, verify_docx_output

logger = logging.getLogger(__name__)

# pdf2docx est très lourd à importer (numpy, OpenCV, PyMuPDF...). Il n'est
# chargé qu'au premier usage réel pour ne pas ralentir le démarrage.
_Pdf2DocxConverter = None
_pdf2docx_loaded = False


def _pdf2docx_converter():
    global _Pdf2DocxConverter, _pdf2docx_loaded
    if not _pdf2docx_loaded:
        _pdf2docx_loaded = True
        try:
            from pdf2docx import Converter
            _Pdf2DocxConverter = Converter
        except ImportError:  # pragma: no cover
            _Pdf2DocxConverter = None
    return _Pdf2DocxConverter


@dataclass
class ConversionReport:
    output: Path
    engine: str
    warnings: list[str] = field(default_factory=list)
    pages_processed: int = 0
    source_preserved: bool = True


COMPLEX_LAYOUT_WARNING = (
    "Avertissement : la mise en page complexe (colonnes, tableaux imbriqués, polices rares, "
    "images) peut ne pas être reproduite exactement. Ce n'est pas une conversion parfaitement fidèle."
)

WORD_TO_PDF_FONT_WARNING = (
    "Avertissement : des polices absentes ou des éléments du document peuvent modifier la mise en page du PDF."
)


# ---------------------------------------------------------------------------
# PDF → Word (section 4.4)
# ---------------------------------------------------------------------------
def pdf_to_word(
    source: Path | str,
    output: Path | str,
    page_range: tuple[int, int] | None = None,   # (début, fin) 1-based inclus ; None = toutes
    password: str | None = None,
    progress=None,
    check_cancelled=None,
    auto_ocr: bool = True,   # PDF scanné -> OCR automatique si Tesseract disponible
) -> ConversionReport:
    """Convertit un PDF en DOCX. Source préservée ; sortie vérifiée.

    PDF numérique : pdf2docx si installé (fidélité maximale) + repli python-docx.
    PDF scanné    : OCR (Tesseract) automatique en mode hybride si disponible.
    Aucune promesse de fidélité parfaite (section 12 du rapport).
    """
    src = validate_input_file(source, {".pdf"})
    out = prepare_output_path(output, source=src, extension=".docx")
    check_free_space(out.parent, src.stat().st_size)  # espace disque (section 7)

    total = pdf_service.page_count(src, password)
    start, end = _resolve_page_range(page_range, total)  # 1-based inclus
    pages_processed = end - start + 1

    def _report(p, m):
        if progress:
            progress(p, m)

    scanned = pdf_service.is_scanned_pdf(src, password)
    warnings = [COMPLEX_LAYOUT_WARNING]

    # --- PDF scanné : OCR automatique (texte reconstruit + images conservées) ---
    if scanned:
        warnings.append("Ce PDF semble scanné (peu ou pas de texte sélectionnable).")
        if auto_ocr:
            from services.ocr_service import ocr_to_docx, ocr_language_available  # import local anti-cycle
            from config.settings import OCR_MODE_HYBRID
            if ocr_language_available("fra"):
                _report(10, "PDF scanné : OCR (Tesseract) → Word…")
                out_path, ocr_result = ocr_to_docx(
                    src, out, mode=OCR_MODE_HYBRID, password=password,
                    pages=list(range(start - 1, end)),  # indices 0-based ; ocr_to_docx honore la plage
                    progress=progress, check_cancelled=check_cancelled,
                )
                warnings.append("OCR appliqué (mode hybride : texte reconnu + images). Mise en page possiblement différente.")
                warnings.extend(ocr_result.warnings)
                verify_docx_output(out_path)
                _report(100, "Conversion OCR terminée")
                return ConversionReport(output=out_path, engine="OCR Tesseract + python-docx (hybride)",
                                        warnings=warnings, pages_processed=pages_processed)
            warnings.append(
                "Tesseract OCR non installé : impossible de reconnaître le texte du scan. "
                "Installez Tesseract (avec « fra ») pour un Word modifiable ; sinon conversion basique."
            )

    converter_cls = _pdf2docx_converter()
    if converter_cls is not None:
        engine = "pdf2docx"
        _report(10, "Conversion PDF → Word (pdf2docx)…")
        try:
            converter = converter_cls(str(src), password=password)
            try:
                converter.convert(str(out), start=start - 1, end=end)
            finally:
                converter.close()
        except Exception as exc:  # noqa: BLE001
            logger.warning("pdf2docx a échoué, repli python-docx : %s", exc)
            warnings.append(f"pdf2docx n'a pas abouti ({exc}) ; repli sur reconstruction basique.")
            engine = "python-docx (repli)"
            _fallback_pdf_to_word(src, out, start, end, password, _report, check_cancelled)
    else:
        engine = "python-docx (repli)"
        warnings.append("pdf2docx n'est pas installé ; reconstruction basique (structure moins fidèle).")
        _fallback_pdf_to_word(src, out, start, end, password, _report, check_cancelled)

    if check_cancelled:
        check_cancelled()
    verify_docx_output(out)
    _report(100, "Conversion terminée")
    return ConversionReport(output=out, engine=engine, warnings=warnings, pages_processed=pages_processed)


def _resolve_page_range(page_range: tuple[int, int] | None, total: int) -> tuple[int, int]:
    if page_range is None:
        return 1, total
    start, end = page_range
    start = max(1, int(start))
    end = min(total, int(end))
    if start > end or start > total:
        raise ValidationError("Plage invalide", f"Plage de pages invalide (document : {total} pages).")
    return start, end


def _fallback_pdf_to_word(src: Path, out: Path, start: int, end: int, password: str | None, report, check_cancelled) -> None:
    """Reconstruction basique DOCX via PyMuPDF + python-docx (titres, paragraphes, images, sauts)."""
    document = new_document(title=src.stem)
    doc = pdf_service.open_pdf(src, password)
    tmp_images = out.parent / f".{out.stem}_img_tmp"
    tmp_images.mkdir(parents=True, exist_ok=True)
    try:
        total_pages = end - start + 1
        for n, idx in enumerate(range(start - 1, end)):
            if check_cancelled:
                check_cancelled()
            report(10 + int(80 * n / max(1, total_pages)), f"Page {n + 1}/{total_pages}")
            page = doc.load_page(idx)
            # Titres simples : police plus grande au début de page -> heading.
            blocks = page.get_text("dict").get("blocks", [])
            for block in blocks:
                if block.get("type") == 1:
                    # Image intégrée.
                    try:
                        data = block.get("image")
                        if data:
                            img_path = tmp_images / f"p{idx + 1}_{block.get('number', 0)}.png"
                            img_path.write_bytes(data)
                            add_image(document, img_path)
                    except Exception:  # noqa: BLE001
                        pass
                    continue
                for line in block.get("lines", []):
                    spans = line.get("spans", [])
                    text = "".join(s.get("text", "") for s in spans).strip()
                    if not text:
                        continue
                    size = max((s.get("size", 11) for s in spans), default=11)
                    bold = any(("Bold" in s.get("font", "") or s.get("flags", 0) & 16) for s in spans)
                    if size >= 16:
                        document.add_heading(text, level=1)
                    elif size >= 13:
                        document.add_heading(text, level=2)
                    else:
                        para = document.add_paragraph()
                        run = para.add_run(text)
                        run.bold = bold
            # Tableaux basiques.
            try:
                tables = page.find_tables()
                for table in getattr(tables, "tables", []):
                    rows = table.extract()
                    if rows:
                        from .word_service import add_table
                        add_table(document, [[str(c or "") for c in row] for row in rows])
            except Exception:  # noqa: BLE001
                pass
            if idx < end - 1:
                add_page_break(document)
    finally:
        doc.close()
        shutil.rmtree(tmp_images, ignore_errors=True)
    document.save(str(out))


# ---------------------------------------------------------------------------
# Word → PDF (section 4.6) : LibreOffice local en mode headless
# ---------------------------------------------------------------------------
def find_libreoffice() -> str | None:
    # Chemin confirmé sur cette machine.
    _LO_CONFIRMED = r"C:\Program Files\LibreOffice\program\soffice.exe"
    if Path(_LO_CONFIRMED).exists():
        return _LO_CONFIRMED
    # Fallback : autres emplacements typiques.
    for candidate in [
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        "/usr/bin/soffice",
        "/usr/bin/libreoffice",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    ]:
        if Path(candidate).exists():
            return candidate
    # Fallback : PATH système.
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    return None


def word_to_pdf(
    source: Path | str,
    output: Path | str,
    progress=None,
    check_cancelled=None,
) -> ConversionReport:
    """Ouvre un DOCX et génère un PDF local. Source préservée ; sortie vérifiée."""
    src = validate_input_file(source, {".docx", ".doc"})
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)  # espace disque (section 7)

    soffice = find_libreoffice()
    if soffice is None:
        raise DependencyMissingError(
            "LibreOffice introuvable",
            "LibreOffice est requis pour convertir Word vers PDF localement. "
            "Installez LibreOffice (Microsoft Word non détecté comme moteur).",
        )

    warnings = [WORD_TO_PDF_FONT_WARNING]
    if progress:
        progress(10, "Conversion Word → PDF (LibreOffice)…")

    out_dir = out.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    produced = out_dir / (src.stem + ".pdf")

    # Ne jamais écraser silencieusement un fichier existant sous le nom temporaire.
    tmp_produced = produced
    try:
        cmd = [
            soffice, "--headless", "--norestore", "--nolockcheck",
            "--convert-to", "pdf", "--outdir", str(out_dir), str(src),
        ]
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        logger.info("LibreOffice : %s %s", completed.stdout, completed.stderr)
        if completed.returncode != 0:
            raise ConversionError(f"LibreOffice code {completed.returncode}: {completed.stderr}")
    except subprocess.TimeoutExpired as exc:
        raise ConversionError("LibreOffice : délai dépassé", "La conversion Word→PDF a expiré.") from exc

    if check_cancelled:
        check_cancelled()

    # LibreOffice nomme la sortie <stem>.pdf dans le dossier de sortie.
    if tmp_produced != out and tmp_produced.exists():
        if out.exists():
            out.unlink()  # remplacement déjà confirmé par l'appelant
        shutil.move(str(tmp_produced), str(out))
    elif not out.exists() and tmp_produced.exists():
        shutil.move(str(tmp_produced), str(out))

    # Contrôle du résultat (section 4.6) : existence, taille non nulle, réouverture.
    pdf_service.verify_pdf_output(out)
    if progress:
        progress(100, "Conversion terminée")
    return ConversionReport(output=out, engine="LibreOffice", warnings=warnings, pages_processed=pdf_service.page_count(out))


def libreoffice_available() -> bool:
    return find_libreoffice() is not None

def office_to_pdf(source: Path | str, output: Path | str, progress=None, check_cancelled=None) -> ConversionReport:
    """Convertit un document Office (Word/Excel/PowerPoint/ODF) en PDF via LibreOffice."""
    src = validate_input_file(source, {'.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.odt', '.ods', '.odp'})
    out = prepare_output_path(output, source=src, extension='.pdf')
    check_free_space(out.parent, src.stat().st_size)
    soffice = find_libreoffice()
    if soffice is None:
        raise DependencyMissingError("LibreOffice introuvable", "LibreOffice est requis pour convertir ce document en PDF localement.")
    if progress:
        progress(10, "Conversion Office → PDF (LibreOffice)…")
    out_dir = out.parent
    cmd = [soffice, "--headless", "--norestore", "--nolockcheck", "--convert-to", "pdf", "--outdir", str(out_dir), str(src)]
    try:
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        logger.info("LibreOffice : %s %s", completed.stdout, completed.stderr)
        if completed.returncode != 0:
            raise ConversionError(f"LibreOffice code {completed.returncode}: {completed.stderr}")
    except subprocess.TimeoutExpired as exc:
        raise ConversionError("LibreOffice : délai dépassé", "La conversion a expiré.") from exc
    if check_cancelled:
        check_cancelled()
    produced = out_dir / (src.stem + '.pdf')
    if produced.resolve() != out.resolve() and produced.exists():
        if out.exists():
            out.unlink()
        shutil.move(str(produced), str(out))
    pdf_service.verify_pdf_output(out)
    if progress:
        progress(100, "Conversion terminée")
    return ConversionReport(output=out, engine="LibreOffice", warnings=[WORD_TO_PDF_FONT_WARNING], pages_processed=pdf_service.page_count(out))


def pdf_to_excel(source: Path | str, output: Path | str, progress=None, check_cancelled=None,
                 password: str | None = None) -> ConversionReport:
    """Extrait les tableaux et le contenu structuré d'un PDF vers un classeur Excel.

    Stratégie en 3 passes :
      1. `page.find_tables()` de PyMuPDF  → tableaux structurés (meilleures résultats)
      2. Détection de colonnes par regroupement X (texte aligné en colonnes)
      3. Fallback : texte brut, une ligne par cellule
    """
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
    except ImportError as exc:
        raise DependencyMissingError("openpyxl manquant", "Le module openpyxl est requis pour l'export Excel.") from exc

    src = validate_input_file(source, {'.pdf'})
    out = prepare_output_path(output, source=src, extension='.xlsx')
    check_free_space(out.parent, src.stat().st_size)

    doc = pdf_service.open_pdf(src, password)
    wb  = openpyxl.Workbook()
    wb.remove(wb.active)

    # Style d'en-tête
    HDR_FILL = PatternFill("solid", fgColor="0F4D2E")
    HDR_FONT = Font(color="FFFFFF", bold=True, name="Times New Roman")

    total_sheets = 0

    try:
        for i in range(doc.page_count):
            if check_cancelled:
                check_cancelled()
            if progress:
                progress(int(90 * i / max(1, doc.page_count)), f"Extraction page {i+1}/{doc.page_count}…")

            page = doc.load_page(i)
            page_name = f"Page_{i+1}"

            # ── Passe 1 : tableaux PyMuPDF ────────────────────────────────
            tables_found = []
            try:
                tbl_finder = page.find_tables()
                tables_found = list(getattr(tbl_finder, 'tables', []) or [])
            except Exception:
                tables_found = []

            if tables_found:
                for t_idx, tbl in enumerate(tables_found, start=1):
                    rows = tbl.extract() or []
                    if not rows:
                        continue
                    sheet_name = (f"P{i+1}_T{t_idx}" if len(tables_found) > 1 else page_name)[:31]
                    ws = wb.create_sheet(title=sheet_name)
                    for r_idx, row in enumerate(rows, start=1):
                        for c_idx, cell_val in enumerate(row, start=1):
                            val = str(cell_val).strip() if cell_val is not None else ""
                            ws.cell(row=r_idx, column=c_idx, value=val)
                            # Mettre en forme la première ligne comme en-tête
                            if r_idx == 1:
                                cell = ws.cell(row=1, column=c_idx)
                                cell.fill = HDR_FILL
                                cell.font = HDR_FONT
                                cell.alignment = Alignment(horizontal="center")
                    # Ajuster la largeur des colonnes
                    for col in ws.columns:
                        max_w = max((len(str(c.value or "")) for c in col), default=8)
                        ws.column_dimensions[col[0].column_letter].width = min(max_w + 4, 50)
                    total_sheets += 1
                continue

            # ── Passe 2 : détection de colonnes par position X ────────────
            blocks = page.get_text("dict").get("blocks", [])
            # Collecter tous les spans avec leur bbox
            spans_data = []
            for block in blocks:
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        txt = span.get("text", "").strip()
                        if txt:
                            x0 = span["bbox"][0]
                            y0 = span["bbox"][1]
                            spans_data.append((round(y0), round(x0), txt))

            if not spans_data:
                continue

            # Regrouper par ligne (même Y ± 5 pts)
            spans_data.sort(key=lambda s: (s[0], s[1]))
            lines_grouped: list[list[tuple[int, str]]] = []
            current_y = None
            current_line: list[tuple[int, str]] = []
            for y, x, txt in spans_data:
                if current_y is None or abs(y - current_y) > 5:
                    if current_line:
                        lines_grouped.append(current_line)
                    current_line = [(x, txt)]
                    current_y = y
                else:
                    current_line.append((x, txt))
            if current_line:
                lines_grouped.append(current_line)

            if not lines_grouped:
                continue

            # Détecter les X uniques → colonnes
            all_x = sorted({x for line in lines_grouped for x, _ in line})
            # Regrouper les X proches (seuil 20 pts)
            col_breaks: list[int] = []
            for x in all_x:
                if not col_breaks or x - col_breaks[-1] > 20:
                    col_breaks.append(x)

            is_tabular = len(col_breaks) >= 2 and len(lines_grouped) >= 2

            ws = wb.create_sheet(title=page_name[:31])

            if is_tabular:
                # Disposition en colonnes
                for r_idx, line in enumerate(lines_grouped, start=1):
                    # Trouver la colonne la plus proche pour chaque span
                    for x, txt in line:
                        col_idx = min(range(len(col_breaks)),
                                      key=lambda ci: abs(col_breaks[ci] - x)) + 1
                        existing = ws.cell(row=r_idx, column=col_idx).value
                        ws.cell(row=r_idx, column=col_idx,
                                value=f"{existing} {txt}".strip() if existing else txt)
                # En-tête
                if lines_grouped:
                    for c_idx in range(1, len(col_breaks) + 1):
                        cell = ws.cell(row=1, column=c_idx)
                        cell.fill = HDR_FILL
                        cell.font = HDR_FONT
            else:
                # ── Passe 3 : texte brut structuré ───────────────────────
                for r_idx, line in enumerate(lines_grouped, start=1):
                    full_line = "  ".join(txt for _, txt in sorted(line, key=lambda s: s[0]))
                    ws.cell(row=r_idx, column=1, value=full_line)

            # Ajuster largeurs
            for col in ws.columns:
                max_w = max((len(str(c.value or "")) for c in col), default=8)
                ws.column_dimensions[col[0].column_letter].width = min(max_w + 4, 60)

            total_sheets += 1

        if not wb.sheetnames:
            ws = wb.create_sheet("Vide")
            ws.cell(row=1, column=1, value="Aucun contenu extractible dans ce PDF.")

        wb.save(str(out))

    finally:
        doc.close()

    if progress:
        progress(100, f"Export Excel terminé — {total_sheets} feuille(s)")

    warnings_list = (
        ["Tableaux extraits avec structure détectée."] if total_sheets > 0
        else ["Aucun tableau structuré détecté ; texte exporté colonne par colonne."]
    )
    return ConversionReport(
        output=out,
        engine="PyMuPDF (find_tables + détection colonnes) + openpyxl",
        warnings=warnings_list,
        pages_processed=pdf_service.page_count(src),
    )


def pdf_to_pptx(
    source: Path | str,
    output: Path | str,
    progress=None,
    check_cancelled=None,
    dpi: int = 150,
    mode: str = "hybrid",
    password: str | None = None,
) -> ConversionReport:
    """Convertit un PDF en PowerPoint avec contenu éditable.

    Modes
    ─────
    hybrid  (défaut) : image de fond fidèle + zones de texte transparentes
                       superposées sur chaque bloc de texte détecté.
                       → Mise en page fidèle ET texte sélectionnable/modifiable.

    text    : zones de texte uniquement, pas d'image de fond.
              → Totalement éditable, mise en page approximative.

    image   : ancien mode, chaque page = image pleine.
              → Fidèle mais non éditable (utile pour PDF scannés).
    """
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt, Emu
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
    except ImportError as exc:
        raise DependencyMissingError(
            "python-pptx manquant",
            "Le module python-pptx est requis pour l'export PowerPoint.",
        ) from exc

    src = validate_input_file(source, {'.pdf'})
    out = prepare_output_path(output, source=src, extension='.pptx')
    check_free_space(out.parent, src.stat().st_size)

    doc   = pdf_service.open_pdf(src, password)
    prs   = Presentation()
    total = doc.page_count
    warnings_list: list[str] = []
    is_scanned = pdf_service.is_scanned_pdf(src, password)

    # Si le PDF est scanné → forcer le mode image (aucun texte à extraire)
    if is_scanned and mode != "image":
        mode = "image"
        warnings_list.append(
            "PDF scanné détecté : mode image utilisé (texte non extractible)."
        )

    # Facteur de conversion points PDF → EMU PowerPoint (1 pt = 12700 EMU)
    PT_TO_EMU = 12700

    try:
        for i in range(total):
            if check_cancelled:
                check_cancelled()
            if progress:
                progress(int(95 * i / max(1, total)), f"Diapositive {i+1}/{total}…")

            page     = doc.load_page(i)
            pw_pt    = page.rect.width   # largeur en points PDF
            ph_pt    = page.rect.height  # hauteur en points PDF

            # Dimensionner la présentation sur la première page
            if i == 0:
                prs.slide_width  = int(pw_pt * PT_TO_EMU)
                prs.slide_height = int(ph_pt * PT_TO_EMU)

            # Choisir un layout vide (index 6 = blanc, sinon premier dispo)
            layout = (prs.slide_layouts[6]
                      if len(prs.slide_layouts) > 6
                      else prs.slide_layouts[0])
            slide = prs.slides.add_slide(layout)

            # ── Image de fond (modes hybrid et image) ─────────────────────
            if mode in ("hybrid", "image"):
                scale  = dpi / 72.0
                matrix = pdf_service.fitz.Matrix(scale, scale)
                pix    = page.get_pixmap(matrix=matrix, alpha=False)
                img_bytes = pix.tobytes("png")

                import io as _io
                img_stream = _io.BytesIO(img_bytes)
                slide.shapes.add_picture(
                    img_stream, 0, 0,
                    width=prs.slide_width,
                    height=prs.slide_height,
                )

            # ── Zones de texte éditables (modes hybrid et text) ───────────
            if mode in ("hybrid", "text"):
                blocks = page.get_text("dict").get("blocks", [])

                for block in blocks:
                    if block.get("type") != 0:   # 0 = texte
                        continue
                    for line in block.get("lines", []):
                        for span in line.get("spans", []):
                            txt = span.get("text", "").strip()
                            if not txt:
                                continue

                            # Bbox du span en points PDF
                            x0, y0, x1, y1 = span["bbox"]
                            w_pt = max(x1 - x0, 1.0)
                            h_pt = max(y1 - y0, 1.0)

                            # Convertir en EMU
                            left   = int(x0 * PT_TO_EMU)
                            top    = int(y0 * PT_TO_EMU)
                            width  = int(w_pt * PT_TO_EMU)
                            height = int(h_pt * PT_TO_EMU * 1.3)   # +30 % marge

                            # Créer la zone de texte
                            txBox = slide.shapes.add_textbox(left, top, width, height)
                            tf    = txBox.text_frame
                            tf.word_wrap = False
                            tf.auto_size = None

                            p  = tf.paragraphs[0]
                            r  = p.add_run()
                            r.text = txt

                            # Style : taille de police
                            font_size = span.get("size", 11)
                            r.font.size = Pt(max(6.0, min(72.0, float(font_size))))

                            # Couleur du texte
                            color_int = span.get("color", 0)
                            r_col = (color_int >> 16) & 0xFF
                            g_col = (color_int >>  8) & 0xFF
                            b_col =  color_int        & 0xFF
                            r.font.color.rgb = RGBColor(r_col, g_col, b_col)

                            # Gras/italique
                            flags = span.get("flags", 0)
                            r.font.bold   = bool(flags & 16)
                            r.font.italic = bool(flags & 2)

                            # En mode hybrid : fond de la zone transparent
                            if mode == "hybrid":
                                from pptx.util import Pt as _Pt
                                from pptx.oxml.ns import qn
                                from lxml import etree
                                # Rendre le fond de la textbox transparent
                                sp_tree = txBox._element
                                sp_pr   = sp_tree.find(qn("p:spPr"))
                                if sp_pr is not None:
                                    # Supprimer tout remplissage existant
                                    for fill_tag in ("a:solidFill", "a:noFill", "a:gradFill"):
                                        for el in sp_pr.findall(qn(fill_tag)):
                                            sp_pr.remove(el)
                                    # Insérer noFill
                                    no_fill = etree.SubElement(sp_pr, qn("a:noFill"))
                                    # Supprimer bordure
                                    ln = sp_pr.find(qn("a:ln"))
                                    if ln is None:
                                        ln = etree.SubElement(sp_pr, qn("a:ln"))
                                    for ln_fill in ln.findall(qn("a:solidFill")):
                                        ln.remove(ln_fill)
                                    etree.SubElement(ln, qn("a:noFill"))

        prs.save(str(out))

    finally:
        doc.close()

    if not out.exists() or out.stat().st_size == 0:
        raise ConversionError(
            "Export PowerPoint vide",
            "Le fichier PowerPoint n'a pas pu être créé.",
        )
    if progress:
        progress(100, "Export PowerPoint terminé")

    if mode == "hybrid":
        warnings_list.append(
            "Mode hybride : image de fond fidèle + zones de texte éditables superposées. "
            "Chaque bloc de texte est modifiable indépendamment."
        )
    elif mode == "text":
        warnings_list.append(
            "Mode texte : contenu entièrement éditable, mise en page approximative."
        )
    else:
        warnings_list.append(
            "Mode image : mise en page fidèle, contenu non éditable "
            "(PDF scanné ou mode image explicitement choisi)."
        )

    return ConversionReport(
        output=out,
        engine=f"PyMuPDF + python-pptx (mode {mode})",
        warnings=warnings_list,
        pages_processed=pdf_service.page_count(src),
    )
