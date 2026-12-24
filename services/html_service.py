"""Conversion HTML → PDF locale (sans navigateur externe).

Utilise le moteur de rendu HTML de PyMuPDF (``Story``) : aucun service en
ligne, aucun moteur Web embarqué. Les fichiers HTML locaux et leurs ressources
relatives (CSS, images) sont pris en charge. Pour une URL, le code HTML est
téléchargé ; les ressources distantes peuvent manquer hors ligne.
"""
from __future__ import annotations

import gc
import logging
import os
import tempfile
import time
import urllib.request
from pathlib import Path

import pymupdf as fitz

from core.exceptions import PDFWordProError, ValidationError
from core.file_manager import check_free_space, prepare_output_path
from services import pdf_service

logger = logging.getLogger(__name__)


def _load_html(source: str) -> tuple[str, fitz.Archive | None]:
    if source.startswith(("http://", "https://")):
        req = urllib.request.Request(source, headers={"User-Agent": "PDFWordPro/2.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            charset = resp.headers.get_content_charset() or "utf-8"
        return raw.decode(charset, errors="replace"), None
    path = Path(source)
    if not path.exists():
        raise ValidationError("Fichier introuvable", f"Le fichier HTML indiqué n'existe pas : {path}")
    html = path.read_text(encoding="utf-8", errors="replace")
    return html, fitz.Archive(str(path.parent))


def html_to_pdf(source: str, output: Path | str, *, page_size: str = "a4",
                margin: int = 36, progress=None) -> Path:
    """Convertit un fichier HTML local ou une URL en PDF."""
    out = prepare_output_path(output, extension=".pdf")
    html, archive = _load_html(source)
    if not html.strip():
        raise ValidationError("HTML vide", "Le contenu HTML est vide.")
    check_free_space(out.parent, len(html.encode("utf-8")))
    if progress:
        progress(20, "Mise en page HTML…")
    mediabox = fitz.paper_rect(page_size)
    content_rect = fitz.Rect(margin, margin, mediabox.width - margin, mediabox.height - margin)

    fd, tmp_name = tempfile.mkstemp(prefix=out.name + ".", suffix=".pdf", dir=str(out.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    device = story = writer = None
    try:
        story = fitz.Story(html=html, archive=archive)
        writer = fitz.DocumentWriter(str(tmp_path))
        pages = 0
        more = 1
        while more:
            device = writer.begin_page(mediabox)
            more, _ = story.place(content_rect)
            story.draw(device)
            writer.end_page()
            pages += 1
            if pages > 500:
                raise PDFWordProError("HTML trop long", "Le document dépasse la limite de 500 pages.")
            if progress and pages % 5 == 0:
                progress(min(95, 20 + pages), f"Page {pages}…")
        writer.close()
        # Sous Windows, DocumentWriter garde le fichier ouvert tant que l'objet
        # n'est pas détruit : on force sa libération avant de remplacer la cible.
        del device, story, writer
        for _ in range(20):
            gc.collect()
            try:
                os.replace(tmp_path, out)
                break
            except PermissionError:
                time.sleep(0.05)
        else:
            raise PDFWordProError(
                "Conversion HTML impossible",
                "Le fichier PDF temporaire est verrouillé par le système.",
            )
        pdf_service.verify_pdf_output(out)
    except PDFWordProError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise PDFWordProError(f"Conversion HTML impossible : {exc}",
                              "Le contenu HTML n'a pas pu être converti en PDF.") from exc
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
    if progress:
        progress(100, "Conversion HTML terminée")
    return out
