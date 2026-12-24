"""Service OCR (section 4.5) : Tesseract + pytesseract, Pillow, PyMuPDF.

- détection PDF numérique vs scanné ;
- choix de la langue OCR (français par défaut) ;
- prétraitement des images : redressement, contraste, réduction du bruit ;
- avertissement si résolution trop faible, pages inclinées ou floues ;
- trois modes de sortie : fidélité visuelle / document modifiable / hybride ;
- vérification du texte reconnu avant export Word (à la charge de l'interface).

Tesseract OCR doit être installé localement (fonctionnement hors ligne).
Aucun document n'est envoyé sur Internet.
"""
from __future__ import annotations

import io
import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path

try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None  # type: ignore

try:
    from PIL import Image, ImageFilter, ImageOps
except ImportError:  # pragma: no cover
    Image = None  # type: ignore

from config.settings import OCR_MODE_EDITABLE, OCR_MODE_HYBRID, OCR_MODE_VISUAL
from core.exceptions import DependencyMissingError, OCRError
from core.file_manager import check_free_space

from . import pdf_service
from .word_service import add_image, add_page_break, add_paragraph, new_document, verify_docx_output

logger = logging.getLogger(__name__)

MIN_RECOMMENDED_DPI = 200


@dataclass
class OCRPageResult:
    page_index: int
    text: str
    image_path: str | None = None      # image de page (modes visuel/hybride)
    low_resolution: bool = False
    skewed: bool = False
    blurry: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass
class OCRResult:
    pages: list[OCRPageResult]
    language: str
    mode: str
    is_scanned: bool
    warnings: list[str] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        return "\n\n".join(p.text for p in self.pages)


def tesseract_available() -> bool:
    if pytesseract is None:
        return False
    _ensure_tessdata_prefix()
    # Chemin confirmé sur cette machine.
    _TESSERACT_CONFIRMED = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if Path(_TESSERACT_CONFIRMED).exists():
        pytesseract.pytesseract.tesseract_cmd = _TESSERACT_CONFIRMED
        return True
    # Fallback : autres emplacements typiques Windows.
    for candidate in [
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        r"C:\Users\Martial\AppData\Local\Programs\Tesseract-OCR\tesseract.exe",
    ]:
        if Path(candidate).exists():
            pytesseract.pytesseract.tesseract_cmd = candidate
            return True
    # Fallback : PATH système.
    cmd = pytesseract.pytesseract.tesseract_cmd
    if shutil.which(cmd) or shutil.which("tesseract"):
        return True
    return False


def _ensure_tessdata_prefix() -> None:
    """Pointe TESSDATA_PREFIX vers le dossier tessdata de Tesseract-OCR installé."""
    import os
    if os.environ.get("TESSDATA_PREFIX"):
        return
    # Chemin confirmé sur cette machine.
    _TESSDATA_CONFIRMED = r"C:\Program Files\Tesseract-OCR\tessdata"
    if Path(_TESSDATA_CONFIRMED).is_dir():
        os.environ["TESSDATA_PREFIX"] = _TESSDATA_CONFIRMED
        return
    # Fallback : dossier portable livré avec l'application.
    try:
        from config.paths import DATA_DIR
        local = DATA_DIR / "tessdata"
        if local.is_dir() and any(local.glob("*.traineddata")):
            os.environ["TESSDATA_PREFIX"] = str(local)
    except Exception:  # noqa: BLE001
        pass


def ocr_language_available(language: str = "fra") -> bool:
    """True si le moteur ET les données de la langue (ex. fra) sont disponibles."""
    if not tesseract_available():
        return False
    langs = ocr_languages_available()
    if not langs:
        return True  # impossible de lister ; on laisse tenter
    # ex. « fra+eng » -> toutes les sous-langues requises présentes
    parts = [p for p in language.replace("+", " ").split() if p]
    return all(p in langs for p in parts)


def ocr_languages_available() -> list[str]:
    if not tesseract_available():
        return []
    try:
        return list(pytesseract.get_languages(config=""))
    except Exception:  # noqa: BLE001
        return []


def _require_tesseract():
    if pytesseract is None:
        raise DependencyMissingError("pytesseract manquant", "Le module pytesseract n'est pas installé.")
    if not tesseract_available():
        raise DependencyMissingError(
            "Tesseract introuvable",
            "Le moteur Tesseract OCR n'est pas installé ou introuvable. "
            "Installez Tesseract OCR (avec les données françaises « fra ») localement.",
        )


# ---------------------------------------------------------------------------
# Prétraitement d'image (section 4.5) : redressement, contraste, débruitage
# ---------------------------------------------------------------------------
def preprocess_image(image, deskew: bool = True, enhance_contrast: bool = True, denoise: bool = True):
    """Améliore une image PIL avant OCR."""
    if Image is None:
        return image
    img = image.convert("L")  # niveaux de gris
    if enhance_contrast:
        img = ImageOps.autocontrast(img)
    if denoise:
        img = img.filter(ImageFilter.MedianFilter(size=3))
    if deskew:
        img = _deskew(img)
    # Binarisation douce pour les scans.
    img = img.point(lambda x: 0 if x < 140 else 255)
    return img


def _deskew(img):
    """Redressement léger via variance de projection (sans OpenCV obligatoire)."""
    try:
        import numpy as np
    except ImportError:
        return img
    try:
        angle = _estimate_skew(np.asarray(img))
        if abs(angle) >= 0.3:
            return img.rotate(angle, expand=True, fillcolor=255)
    except Exception:  # noqa: BLE001
        pass
    return img


def _estimate_skew(arr, limit: float = 5.0, step: float = 0.5) -> float:
    import numpy as np
    from PIL import Image as PILImage
    best_angle, best_score = 0.0, -1.0
    h, w = arr.shape[:2]
    # Sous-échantillonnage pour la vitesse.
    scale = max(1, int(max(h, w) / 800))
    small = PILImage.fromarray(arr).resize((max(1, w // scale), max(1, h // scale)))
    base = np.asarray(small)
    angle = -limit
    while angle <= limit:
        rotated = np.asarray(small.rotate(angle, expand=True, fillcolor=255))
        score = float(np.var(rotated.sum(axis=1)))
        if score > best_score:
            best_score, best_angle = score, angle
        angle += step
    return best_angle


def _detect_skewed(img, threshold: float = 0.5) -> bool:
    """True si une inclinaison notable est estimée."""
    try:
        import numpy as np
        angle = _estimate_skew(np.asarray(img.convert("L")))
        return abs(angle) >= threshold
    except Exception:  # noqa: BLE001
        return False


def _blur_score(img) -> float:
    """Variance du Laplacien si numpy disponible ; sinon heuristique."""
    try:
        import numpy as np
        arr = np.asarray(img, dtype="float64")
        lap = (-4 * arr + np.roll(arr, 1, 0) + np.roll(arr, -1, 0) + np.roll(arr, 1, 1) + np.roll(arr, -1, 1))
        return float(lap.var())
    except Exception:  # noqa: BLE001
        return 1e9


def _effective_dpi(img, page_rect) -> float:
    """Estime la résolution effective en DPI à partir des pixels vs taille de page."""
    try:
        px_w, px_h = img.size
        w_in = max(page_rect.width / 72.0, 0.01)
        h_in = max(page_rect.height / 72.0, 0.01)
        return min(px_w / w_in, px_h / h_in)
    except Exception:  # noqa: BLE001
        return float(MIN_RECOMMENDED_DPI)


# ---------------------------------------------------------------------------
# OCR d'une image / d'une page
# ---------------------------------------------------------------------------
def ocr_image(image, language: str = "fra", preprocess: bool = True) -> str:
    _require_tesseract()
    img = preprocess_image(image) if preprocess else image
    try:
        return pytesseract.image_to_string(img, lang=language) or ""
    except Exception as exc:  # noqa: BLE001
        raise OCRError(f"Tesseract : {exc}") from exc


def ocr_pdf(
    source: Path | str,
    language: str = "fra",
    mode: str = OCR_MODE_EDITABLE,
    pages: list[int] | None = None,
    dpi: int = 300,
    preprocess: bool = True,
    password: str | None = None,
    work_dir: Path | str | None = None,
    progress=None,            # callable(percent:int, message:str)
    check_cancelled=None,     # callable() -> raises
) -> OCRResult:
    """OCR d'un PDF scanné (ou d'une image) ; retourne texte + images + avertissements."""
    _require_tesseract()
    if Image is None:
        raise DependencyMissingError("Pillow manquant", "Le module Pillow n'est pas installé.")

    src = Path(source)
    suffix = src.suffix.lower()
    results: list[OCRPageResult] = []
    global_warnings: list[str] = []

    # Détection document numérique vs scanné (pour PDF).
    is_scanned = True
    if suffix == ".pdf":
        try:
            is_scanned = pdf_service.is_scanned_pdf(src, password)
        except Exception:  # noqa: BLE001
            is_scanned = True
        if not is_scanned:
            global_warnings.append(
                "Ce PDF contient déjà du texte sélectionnable ; l'OCR n'est peut-être pas nécessaire "
                "(la conversion PDF vers Word peut suffire)."
            )

    images_dir = Path(work_dir) if work_dir else src.parent / "ocr_tmp"
    images_dir.mkdir(parents=True, exist_ok=True)

    # Liste des pages à traiter.
    if suffix == ".pdf":
        total = pdf_service.page_count(src, password)
        indices = pages if pages is not None else list(range(total))
        doc = pdf_service.open_pdf(src, password)
    else:
        total = 1
        indices = [0]
        doc = None

    try:
        for n, idx in enumerate(indices):
            if check_cancelled:
                check_cancelled()
            if progress:
                progress(int(100 * n / max(1, len(indices))), f"OCR page {n + 1}/{len(indices)}")

            if doc is not None:
                page = doc.load_page(idx)
                pil = pdf_service.render_page_image(doc, idx, dpi=dpi)
                page_rect = page.rect
            else:
                pil = Image.open(src).convert("RGB")
                page_rect = None

            page_warnings: list[str] = []

            # Résolution trop faible (section 4.5).
            low_resolution = False
            if page_rect is not None:
                eff_dpi = _effective_dpi(pil, page_rect)
                low_resolution = eff_dpi < MIN_RECOMMENDED_DPI
            else:
                low_resolution = min(pil.size) < 800
            if low_resolution:
                page_warnings.append("Résolution trop faible pour un OCR fiable.")

            # Flou (variance du Laplacien faible).
            blurry = _blur_score(pil.convert("L")) < 100.0
            if blurry:
                page_warnings.append("Page possiblement floue.")

            # Inclinaison détectée (section 4.5) : estimation d'angle avant prétraitement.
            skewed = _detect_skewed(pil)
            if skewed:
                page_warnings.append("Page possiblement inclinée (redressement appliqué).")

            # Image de page conservée pour les modes visuel/hybride.
            image_path = None
            if mode in (OCR_MODE_VISUAL, OCR_MODE_HYBRID):
                image_path = str(images_dir / f"page_{idx + 1:04d}.png")
                pil.save(image_path)

            # OCR du texte.
            text = ""
            if mode != OCR_MODE_VISUAL:
                text = ocr_image(pil, language=language, preprocess=preprocess)

            results.append(OCRPageResult(
                page_index=idx, text=text.strip(), image_path=image_path,
                low_resolution=low_resolution, skewed=skewed, blurry=blurry,
                warnings=page_warnings,
            ))
    finally:
        if doc is not None:
            doc.close()

    if progress:
        progress(100, "OCR terminé")

    # Avertissements agrégés.
    n_low = sum(1 for r in results if r.low_resolution)
    n_blur = sum(1 for r in results if r.blurry)
    if n_low:
        global_warnings.append(f"{n_low} page(s) à résolution trop faible.")
    if n_blur:
        global_warnings.append(f"{n_blur} page(s) possiblement floues ou inclinées.")
    if mode != OCR_MODE_VISUAL and not any(r.text for r in results):
        global_warnings.append("Aucun texte reconnu. Vérifiez la qualité du scan ou la langue OCR.")

    return OCRResult(pages=results, language=language, mode=mode, is_scanned=is_scanned, warnings=global_warnings)


def ocr_to_docx(
    source: Path | str,
    output: Path | str,
    language: str = "fra",
    mode: str = OCR_MODE_EDITABLE,
    pages: list[int] | None = None,
    dpi: int = 300,
    preprocess: bool = True,
    password: str | None = None,
    recognized_text_override: str | None = None,
    work_dir: Path | str | None = None,
    progress=None,
    check_cancelled=None,
) -> tuple[Path, OCRResult]:
    """OCR puis export Word selon le mode (section 4.5). Source préservée.

    ``recognized_text_override`` : texte vérifié/corrigé par l'utilisateur
    avant export (mode document modifiable / hybride).
    """
    result = ocr_pdf(
        source, language=language, mode=mode, pages=pages, dpi=dpi,
        preprocess=preprocess, password=password, work_dir=work_dir,
        progress=progress, check_cancelled=check_cancelled,
    )
    out = build_docx_from_ocr(
        result, output, title=Path(source).stem,
        recognized_text_override=recognized_text_override, check_cancelled=check_cancelled,
    )
    return out, result


def build_docx_from_ocr(
    result: OCRResult,
    output: Path | str,
    title: str | None = None,
    recognized_text_override: str | None = None,
    check_cancelled=None,
) -> Path:
    """Construit un DOCX à partir d'un OCRResult déjà reconnu.

    ``recognized_text_override`` : texte vérifié/corrigé par l'utilisateur
    avant export (mode document modifiable / hybride).
    """
    mode = result.mode
    document = new_document(title=title)
    out = Path(output)
    if out.suffix.lower() != ".docx":
        out = out.with_suffix(".docx")

    for i, page_res in enumerate(result.pages):
        if check_cancelled:
            check_cancelled()
        if mode == OCR_MODE_VISUAL:
            # Fidélité visuelle : chaque page insérée comme image.
            if page_res.image_path:
                add_image(document, page_res.image_path, width_inches=6.0)
        elif mode == OCR_MODE_EDITABLE:
            text = _page_text(result, page_res, recognized_text_override, i)
            for block in _paragraphs(text):
                add_paragraph(document, block)
        else:  # hybride : texte reconnu + images conservées lorsque nécessaire
            text = _page_text(result, page_res, recognized_text_override, i)
            for block in _paragraphs(text):
                add_paragraph(document, block)
            if page_res.image_path:
                add_image(document, page_res.image_path, width_inches=6.0)
        if i < len(result.pages) - 1:
            add_page_break(document)

    out.parent.mkdir(parents=True, exist_ok=True)
    check_free_space(out.parent, 5 * 1024 * 1024)  # espace disque (section 7)
    document.save(str(out))
    verify_docx_output(out)
    return out


def _page_text(result: OCRResult, page_res: OCRPageResult, override: str | None, index: int) -> str:
    if override is not None:
        # Le texte vérifié par l'utilisateur (mode document modifiable) remplace l'OCR brut.
        if result.mode == OCR_MODE_EDITABLE and len(result.pages) == 1:
            return override
        # Si plusieurs pages, on ne remplace que si pas de séparation fournie.
        return override if len(result.pages) == 1 else page_res.text
    return page_res.text


def _paragraphs(text: str) -> list[str]:
    """Reconstruit des paragraphes à partir du texte OCR brut."""
    blocks: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        if line.strip():
            current.append(line.strip())
        else:
            if current:
                blocks.append(" ".join(current))
                current = []
    if current:
        blocks.append(" ".join(current))
    return blocks
