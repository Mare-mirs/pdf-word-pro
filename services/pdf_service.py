"""Service PDF : lecture, rendu, recherche, propriétés, fusion, gestion des pages.

Basé sur PyMuPDF (rendu/extraction) et pypdf (manipulation des pages).
Principe sécurité (section 7) : le fichier source n'est JAMAIS modifié ;
les opérations destructives produisent un nouveau fichier de sortie
(écrit dans un fichier temporaire puis finalisé après validation).
"""
from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

try:
    import pymupdf as fitz  # PyMuPDF récent
except ImportError:  # pragma: no cover
    try:
        import fitz  # type: ignore
    except ImportError:
        fitz = None  # type: ignore

# pypdf est importé à la demande : il pèse près d'une seconde au démarrage,
# alors qu'il ne sert qu'aux manipulations de pages (fusion, découpe...).
PdfReader = None  # type: ignore
PdfWriter = None  # type: ignore

from core.exceptions import (
    DependencyMissingError,
    PDFCorruptedError,
    PDFEmptyError,
    PDFError,
    PDFProtectedError,
    ValidationError,
)
from core.file_manager import atomic_write, check_free_space, prepare_output_path, validate_input_file

logger = logging.getLogger(__name__)

PDF_EXTENSIONS = {".pdf"}


# ---------------------------------------------------------------------------
# Structures
# ---------------------------------------------------------------------------
@dataclass
class PageInfo:
    index: int
    width: float
    height: float
    rotation: int
    label: str = ""

    @property
    def size_label(self) -> str:
        return f"{self.width:.0f} × {self.height:.0f} pt"


@dataclass
class DocumentInfo:
    """Propriétés du document (section 4.1)."""
    name: str
    path: str
    size_bytes: int
    page_count: int
    pages: list[PageInfo] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    encrypted: bool = False
    is_scanned: bool = False

    def summary(self) -> str:
        first = self.pages[0].size_label if self.pages else "—"
        lines = [
            f"Nom : {self.name}",
            f"Emplacement : {self.path}",
            f"Taille : {self.size_bytes:,} octets",
            f"Nombre de pages : {self.page_count}",
            f"Dimensions page 1 : {first}",
            f"Protégé par mot de passe : {'oui' if self.encrypted else 'non'}",
            f"Type : {'PDF scanné (principalement images)' if self.is_scanned else 'PDF numérique'}",
        ]
        meta = {k: v for k, v in self.metadata.items() if v}
        if meta:
            lines.append("Métadonnées :")
            lines.extend(f"  {k} : {v}" for k, v in sorted(meta.items()))
        return "\n".join(lines)


@dataclass
class SearchHit:
    page_index: int
    rect: tuple[float, float, float, float]
    snippet: str = ""


# ---------------------------------------------------------------------------
# Utilitaires
# ---------------------------------------------------------------------------
def _require_fitz():
    if fitz is None:
        raise DependencyMissingError("PyMuPDF manquant", "Le module PyMuPDF n'est pas installé.")


def _require_pypdf():
    global PdfReader, PdfWriter
    if PdfReader is None or PdfWriter is None:
        try:
            from pypdf import PdfReader as _Reader, PdfWriter as _Writer
        except ImportError:  # pragma: no cover
            raise DependencyMissingError("pypdf manquant", "Le module pypdf n'est pas installé.") from None
        PdfReader, PdfWriter = _Reader, _Writer


def open_pdf(path: Path | str, password: str | None = None):
    """Ouvre un PDF PyMuPDF avec gestion propre des erreurs.

    - PDF endommagé -> PDFCorruptedError
    - PDF protégé   -> PDFProtectedError (sauf mot de passe valide fourni)
    - PDF vide      -> PDFEmptyError
    """
    _require_fitz()
    p = validate_input_file(path, PDF_EXTENSIONS)
    try:
        doc = fitz.open(str(p))
    except Exception as exc:  # noqa: BLE001
        raise PDFCorruptedError(f"Ouverture impossible {p}: {exc}") from exc
    try:
        if doc.needs_pass:
            if password is None:
                doc.close()
                raise PDFProtectedError(f"PDF protégé : {p}")
            if not doc.authenticate(password):
                doc.close()
                raise PDFProtectedError(f"Mot de passe incorrect : {p}", "Mot de passe incorrect.")
        if doc.page_count == 0:
            doc.close()
            raise PDFEmptyError(f"PDF vide : {p}")
    except (PDFProtectedError, PDFEmptyError):
        raise
    except Exception as exc:  # noqa: BLE001
        doc.close()
        raise PDFCorruptedError(f"PDF illisible {p}: {exc}") from exc
    return doc


def page_count(path: Path | str, password: str | None = None) -> int:
    doc = open_pdf(path, password)
    try:
        return doc.page_count
    finally:
        doc.close()


def document_info(path: Path | str, password: str | None = None) -> DocumentInfo:
    p = Path(path)
    doc = open_pdf(p, password)
    try:
        pages: list[PageInfo] = []
        text_pages = 0
        for i in range(doc.page_count):
            page = doc.load_page(i)
            rect = page.rect
            pages.append(PageInfo(
                index=i, width=rect.width, height=rect.height,
                rotation=page.rotation, label=page_label(doc, i),
            ))
            if page.get_text().strip():
                text_pages += 1
        metadata = {k: str(v) for k, v in (doc.metadata or {}).items()}
        # PDF scanné : aucune page (ou presque) ne contient de texte exploitable.
        # PDF scanné : aucune page avec texte, ou proportion minime. Seuil 0-based (évite de marquer un PDF numérique court).
        is_scanned = text_pages == 0 or text_pages <= max(0, doc.page_count // 10)
        return DocumentInfo(
            name=p.name, path=str(p.resolve()), size_bytes=p.stat().st_size,
            page_count=doc.page_count, pages=pages, metadata=metadata,
            encrypted=doc.is_encrypted, is_scanned=is_scanned,
        )
    finally:
        doc.close()


def page_label(doc, index: int) -> str:
    try:
        label = doc.get_page_labels()  # PyMuPDF >= 1.23
        if label and index < len(label):
            return str(label[index])
    except Exception:  # noqa: BLE001
        pass
    return str(index + 1)


def is_scanned_pdf(path: Path | str, password: str | None = None) -> bool:
    """Détecte si le PDF est principalement composé d'images (section 4.5).

    Échantillonnage volontairement limité : analyser toutes les pages peut
    bloquer plusieurs secondes l'interface sur un gros document. On s'arrête
    dès qu'une page contient du texte (cas le plus courant).
    """
    doc = open_pdf(path, password)
    try:
        n = doc.page_count
        if n <= 0:
            return True
        indexes = [0]
        if n > 2:
            indexes.append(n // 2)
        if n > 1:
            indexes.append(n - 1)
        for i in indexes:
            try:
                if doc.load_page(i).get_text().strip():
                    return False
            except Exception:  # noqa: BLE001 - page illisible : on continue
                continue
        return True
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# Rendu
# ---------------------------------------------------------------------------
def render_page_png(
    path: Path | str,
    page_index: int,
    zoom: float = 1.0,
    password: str | None = None,
    rotation: int = 0,
) -> bytes:
    """Rend une page en PNG (octets)."""
    doc = open_pdf(path, password)
    try:
        page_index = max(0, min(page_index, doc.page_count - 1))
        page = doc.load_page(page_index)
        matrix = fitz.Matrix(zoom, zoom)
        if rotation:
            matrix = matrix.prerotate(rotation)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        return pix.tobytes("png")
    finally:
        doc.close()


def render_page_from_doc(doc, page_index: int, zoom: float = 1.0) -> bytes:
    """Rend une page d'un document déjà ouvert (évite de rouvrir le fichier)."""
    page_index = max(0, min(page_index, doc.page_count - 1))
    page = doc.load_page(page_index)
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    return pix.tobytes("png")


def render_thumbnail(path: Path | str, page_index: int, max_width: int = 150, password: str | None = None) -> bytes:
    doc = open_pdf(path, password)
    try:
        page = doc.load_page(max(0, min(page_index, doc.page_count - 1)))
        zoom = max_width / max(page.rect.width, 1)
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return pix.tobytes("png")
    finally:
        doc.close()


def render_thumbnail_from_doc(doc, page_index: int, max_width: int = 150) -> bytes:
    page = doc.load_page(max(0, min(page_index, doc.page_count - 1)))
    zoom = max_width / max(page.rect.width, 1)
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    return pix.tobytes("png")


def render_page_image(doc, page_index: int, dpi: int = 150):
    """Rend une page en image PIL (pour OCR / comparaison visuelle)."""
    from PIL import Image
    page = doc.load_page(max(0, min(page_index, doc.page_count - 1)))
    zoom = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")


# ---------------------------------------------------------------------------
# Texte et recherche (section 4.8)
# ---------------------------------------------------------------------------
def extract_text(path: Path | str, password: str | None = None) -> str:
    doc = open_pdf(path, password)
    try:
        return "\n".join(doc.load_page(i).get_text() for i in range(doc.page_count))
    finally:
        doc.close()


def extract_page_texts(path: Path | str, password: str | None = None) -> list[str]:
    """Texte par page, pour comparaison page par page (section 4.7)."""
    doc = open_pdf(path, password)
    try:
        return [doc.load_page(i).get_text() for i in range(doc.page_count)]
    finally:
        doc.close()


def search_text(path: Path | str, needle: str, password: str | None = None) -> list[SearchHit]:
    """Recherche un mot ou une expression ; retourne toutes les occurrences."""
    if not needle.strip():
        return []
    doc = open_pdf(path, password)
    hits: list[SearchHit] = []
    try:
        for i in range(doc.page_count):
            page = doc.load_page(i)
            rects = page.search_for(needle)
            text = page.get_text()
            for r in rects:
                hits.append(SearchHit(page_index=i, rect=(r.x0, r.y0, r.x1, r.y1),
                                      snippet=_snippet(text, needle)))
        return hits
    finally:
        doc.close()


def _snippet(text: str, needle: str, width: int = 60) -> str:
    idx = text.lower().find(needle.lower())
    if idx < 0:
        return ""
    start = max(0, idx - width // 2)
    end = min(len(text), idx + len(needle) + width // 2)
    return text[start:end].replace("\n", " ").strip()


def search_in_doc(doc, needle: str) -> list[SearchHit]:
    if not needle.strip():
        return []
    hits: list[SearchHit] = []
    for i in range(doc.page_count):
        page = doc.load_page(i)
        for r in page.search_for(needle):
            hits.append(SearchHit(page_index=i, rect=(r.x0, r.y0, r.x1, r.y1)))
    return hits


def search_page_rects(doc, page_index: int, needle: str) -> list[tuple[float, float, float, float]]:
    """Rectangles d'une seule page pour une recherche (calcul à la demande).

    Chercher les rectangles de toutes les pages d'un gros PDF peut prendre
    plusieurs dizaines de secondes ; on ne les calcule que pour la page
    réellement affichée.
    """
    if not needle.strip() or doc is None:
        return []
    try:
        page = doc.load_page(page_index)
        return [(r.x0, r.y0, r.x1, r.y1) for r in page.search_for(needle)]
    except Exception:  # noqa: BLE001 - une page illisible n'interrompt pas la recherche
        return []


# ---------------------------------------------------------------------------
# Plages de pages (section 4.3) : ex. « 2-5, 8, 10-12 »
# ---------------------------------------------------------------------------
def parse_page_ranges(spec: str, page_count: int) -> list[int]:
    """Convertit « 2-5, 8, 10-12 » en liste d'indices 0-based triés, sans doublon.

    Les numéros sont 1-based pour l'utilisateur. Lève ValidationError si invalide.
    """
    if page_count < 1:
        raise ValidationError("Document vide")
    spec = spec.strip()
    if not spec:
        raise ValidationError("Plage vide", "Indiquez une plage, ex. 2-5, 8, 10-12.")
    pages: set[int] = set()
    for part in re.split(r"[,;\s]+", spec):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a < 1 or b < 1 or a > page_count or b > page_count:
                raise ValidationError(f"Plage hors limites : {part}", f"Pages hors limites (1-{page_count}) : {part}")
            lo, hi = (a, b) if a <= b else (b, a)
            pages.update(range(lo - 1, hi))
        elif part.isdigit():
            n = int(part)
            if n < 1 or n > page_count:
                raise ValidationError(f"Page hors limites : {n}", f"Page {n} hors limites (1-{page_count}).")
            pages.add(n - 1)
        else:
            raise ValidationError(f"Plage invalide : {part}", f"Syntaxe de plage invalide : « {part} ». Ex. 2-5, 8, 10-12.")
    if not pages:
        raise ValidationError("Aucune page", "Aucune page sélectionnée.")
    return sorted(pages)


# ---------------------------------------------------------------------------
# Fusion (section 4.2)
# ---------------------------------------------------------------------------
def merge_pdfs(sources: list[Path | str], output: Path | str, passwords: dict[str, str] | None = None) -> Path:
    """Fusionne les PDF dans l'ordre défini ; vérifie que la sortie peut être rouverte."""
    _require_pypdf()
    if len(sources) < 1:
        raise ValidationError("Aucune source", "Ajoutez au moins un fichier PDF.")
    passwords = passwords or {}
    paths = [validate_input_file(s, PDF_EXTENSIONS) for s in sources]
    out = prepare_output_path(output, extension=".pdf")
    if out.resolve() in {p.resolve() for p in paths}:
        raise ValidationError("Sortie = source", "Le fichier de sortie ne peut pas être l'une des sources.")

    # Vérifier l'espace disque disponible avant traitement (section 7).
    check_free_space(out.parent, sum(p.stat().st_size for p in paths))

    expected_pages = 0
    writer = PdfWriter()

    def _write(tmp_path: Path) -> None:
        nonlocal expected_pages
        for p in paths:
            reader = _open_pypdf(p, passwords.get(str(p)))
            expected_pages += len(reader.pages)
            for page in reader.pages:
                writer.add_page(page)
        with open(tmp_path, "wb") as fh:
            writer.write(fh)

    atomic_write(out, _write)
    # Vérifier que le fichier final existe et peut être rouvert (section 4.2).
    verify_pdf_output(out, expected_pages=expected_pages)
    return out


def _open_pypdf(path: Path, password: str | None):
    _require_pypdf()
    try:
        reader = PdfReader(str(path))
    except Exception as exc:  # noqa: BLE001
        raise PDFCorruptedError(f"Lecture pypdf impossible {path}: {exc}") from exc
    if reader.is_encrypted:
        if password is None or not reader.decrypt(password):
            raise PDFProtectedError(f"PDF protégé : {path}")
    return reader


def verify_pdf_output(output: Path | str, expected_pages: int | None = None, password: str | None = None) -> int:
    """Vérifie qu'un PDF de sortie existe, n'est pas vide et peut être rouvert."""
    out = Path(output)
    if not out.exists():
        raise ValidationError("Sortie absente", "Le fichier de sortie n'a pas été créé.")
    if out.stat().st_size == 0:
        raise ValidationError("Sortie vide", "Le fichier de sortie est vide.")
    n = page_count(out, password=password)
    if n < 1:
        raise ValidationError("Sortie sans page", "Le PDF de sortie ne contient aucune page.")
    if expected_pages is not None and n != expected_pages:
        raise ValidationError(
            f"Pages {n} != {expected_pages}",
            f"Le PDF produit contient {n} pages au lieu de {expected_pages}.",
        )
    return n


# ---------------------------------------------------------------------------
# Gestion des pages (section 4.3)
# ---------------------------------------------------------------------------
def extract_pages(source: Path | str, pages: list[int], output: Path | str, password: str | None = None) -> Path:
    """Extrait des pages (indices 0-based) dans un nouveau PDF. Source préservée."""
    _require_pypdf()
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)  # espace disque (section 7)
    reader = _open_pypdf(src, password)
    total = len(reader.pages)
    valid = sorted({i for i in pages if 0 <= i < total})
    if not valid:
        raise ValidationError("Aucune page valide", "Aucune page valide à extraire.")
    writer = PdfWriter()
    for i in valid:
        writer.add_page(reader.pages[i])

    def _write(tmp_path: Path) -> None:
        with open(tmp_path, "wb") as fh:
            writer.write(fh)

    atomic_write(out, _write)
    verify_pdf_output(out, expected_pages=len(valid))
    return out


def delete_pages(source: Path | str, pages: list[int], output: Path | str, password: str | None = None) -> Path:
    """Supprime des pages (indices 0-based) dans une COPIE ; source préservée.

    La confirmation explicite est à la charge de l'appelant (interface).
    """
    _require_pypdf()
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)  # espace disque (section 7)
    reader = _open_pypdf(src, password)
    total = len(reader.pages)
    remove = {i for i in pages if 0 <= i < total}
    keep = [i for i in range(total) if i not in remove]
    if not keep:
        raise ValidationError("Tout supprimé", "Impossible de supprimer toutes les pages.")
    writer = PdfWriter()
    for i in keep:
        writer.add_page(reader.pages[i])

    def _write(tmp_path: Path) -> None:
        with open(tmp_path, "wb") as fh:
            writer.write(fh)

    atomic_write(out, _write)
    verify_pdf_output(out, expected_pages=len(keep))
    return out


def rotate_pages(source: Path | str, pages: list[int], degrees: int, output: Path | str, password: str | None = None) -> Path:
    """Fait pivoter des pages de 90, 180 ou 270 degrés dans une copie."""
    _require_pypdf()
    if degrees not in (90, 180, 270):
        raise ValidationError("Angle invalide", "Rotation possible : 90°, 180° ou 270°.")
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)  # espace disque (section 7)
    reader = _open_pypdf(src, password)
    total = len(reader.pages)
    targets = {i for i in pages if 0 <= i < total}
    writer = PdfWriter()
    for i, page in enumerate(reader.pages):
        if i in targets:
            page.rotate(degrees)
        writer.add_page(page)

    def _write(tmp_path: Path) -> None:
        with open(tmp_path, "wb") as fh:
            writer.write(fh)

    atomic_write(out, _write)
    verify_pdf_output(out, expected_pages=total)
    return out


def reorder_pages(source: Path | str, new_order: list[int], output: Path | str, password: str | None = None) -> Path:
    """Réorganise les pages selon new_order (liste complète d'indices 0-based)."""
    _require_pypdf()
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)  # espace disque (section 7)
    reader = _open_pypdf(src, password)
    total = len(reader.pages)
    if sorted(new_order) != list(range(total)):
        raise ValidationError(
            "Ordre invalide",
            "La réorganisation doit contenir chaque page exactement une fois.",
        )
    writer = PdfWriter()
    for i in new_order:
        writer.add_page(reader.pages[i])

    def _write(tmp_path: Path) -> None:
        with open(tmp_path, "wb") as fh:
            writer.write(fh)

    atomic_write(out, _write)
    verify_pdf_output(out, expected_pages=total)
    return out


def split_pdf(source: Path | str, ranges: list[list[int]], output_dir: Path | str,
              name_prefix: str = "partie", password: str | None = None) -> list[Path]:
    """Scinde un document par plages de pages (liste de listes d'indices 0-based)."""
    _require_pypdf()
    src = validate_input_file(source, PDF_EXTENSIONS)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    check_free_space(out_dir, src.stat().st_size)  # espace disque (section 7)
    reader = _open_pypdf(src, password)
    total = len(reader.pages)
    outputs: list[Path] = []
    for idx, group in enumerate(ranges, start=1):
        pages = sorted({i for i in group if 0 <= i < total})
        if not pages:
            continue
        writer = PdfWriter()
        for i in pages:
            writer.add_page(reader.pages[i])
        out = out_dir / f"{name_prefix}_{idx:02d}.pdf"
        if out.resolve() == src.resolve():
            raise ValidationError("Sortie = source")
        # ne jamais écraser silencieusement une source existante
        def _write(tmp_path: Path, _writer=writer) -> None:
            with open(tmp_path, "wb") as fh:
                _writer.write(fh)
        atomic_write(out, _write)
        verify_pdf_output(out, expected_pages=len(pages))
        outputs.append(out)
    if not outputs:
        raise ValidationError("Rien à scinder", "Aucune plage valide à scinder.")
    return outputs


def split_pdf_by_ranges_string(source: Path | str, ranges_specs: list[str], output_dir: Path | str,
                               name_prefix: str = "partie", password: str | None = None) -> list[Path]:
    """Scinder à partir de chaînes type « 1-3 », « 4-6 »..."""
    total = page_count(source, password)
    ranges = [parse_page_ranges(spec, total) for spec in ranges_specs if spec.strip()]
    return split_pdf(source, ranges, output_dir, name_prefix, password)


def split_pdf_every(source: Path | str, pages_per_chunk: int, output_dir: Path | str,
                    name_prefix: str = "partie", password: str | None = None) -> list[Path]:
    """Règle de scission : N pages par fichier."""
    if pages_per_chunk < 1:
        raise ValidationError("Règle invalide", "Le nombre de pages par fichier doit être >= 1.")
    total = page_count(source, password)
    ranges = [list(range(start, min(start + pages_per_chunk, total))) for start in range(0, total, pages_per_chunk)]
    return split_pdf(source, ranges, output_dir, name_prefix, password)


def split_pdf_in_two(source: Path | str, output_dir: Path | str,
                     password: str | None = None) -> list[Path]:
    """Divise un PDF en exactement 2 fractions égales.

    - Coupe au milieu (la première fraction contient la moitié supérieure,
      arrondie au supérieur si le nombre de pages est impair).
    - Noms de sortie : ``Fraction 1 - <nom>.pdf`` et ``Fraction 2 - <nom>.pdf``.
    - Le fichier source n'est jamais modifié.
    """
    _require_pypdf()
    src = validate_input_file(source, PDF_EXTENSIONS)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    check_free_space(out_dir, src.stat().st_size)

    reader = _open_pypdf(src, password)
    total = len(reader.pages)
    if total < 2:
        raise ValidationError(
            "Fractionnement impossible",
            "Le document doit contenir au moins 2 pages pour être divisé en deux.",
        )

    cut = (total + 1) // 2  # moitié supérieure dans la fraction 1
    ranges = [list(range(0, cut)), list(range(cut, total))]
    outputs: list[Path] = []
    for idx, pages in enumerate(ranges, start=1):
        writer = PdfWriter()
        for i in pages:
            writer.add_page(reader.pages[i])
        out = out_dir / f"Fraction {idx} - {src.stem}.pdf"
        if out.resolve() == src.resolve():
            raise ValidationError("Sortie = source")

        def _write(tmp_path: Path, _writer=writer) -> None:
            with open(tmp_path, "wb") as fh:
                _writer.write(fh)

        atomic_write(out, _write)
        verify_pdf_output(out, expected_pages=len(pages))
        outputs.append(out)
    return outputs


# ---------------------------------------------------------------------------
# Compression (images + nettoyage)
# ---------------------------------------------------------------------------
def compress_pdf(source: Path | str, output: Path | str, *, image_quality: int = 60, dpi: int = 150,
                 password: str | None = None, progress=None, check_cancelled=None) -> Path:
    """Compresse un PDF en recompressant les images et en nettoyant les objets inutiles."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    quality = max(10, min(95, int(image_quality)))
    target_dpi = max(72, min(300, int(dpi)))
    doc = open_pdf(src, password)
    try:
        total = doc.page_count
        for i in range(total):
            if check_cancelled:
                check_cancelled()
            if progress:
                progress(int(70 * i / max(1, total)), f"Compression page {i + 1}/{total}")
            page = doc.load_page(i)
            for img in page.get_images(full=True):
                xref = img[0]
                try:
                    pix = fitz.Pixmap(doc, xref)
                    if pix.n >= 5:  # CMYK etc.
                        pix = fitz.Pixmap(fitz.csRGB, pix)
                    if pix.alpha:
                        pix = fitz.Pixmap(pix, 0)
                    # réduire si très grande
                    max_side = max(pix.width, pix.height)
                    scale = 1.0
                    # approx: viser target_dpi par rapport à 72dpi de rendu; borne simple
                    if max_side > 2200:
                        scale = 2200 / max_side
                    if scale < 1.0:
                        pix = fitz.Pixmap(pix, int(pix.width * scale), int(pix.height * scale), None)
                    img_bytes = pix.tobytes("jpeg", jpg_quality=quality)
                    doc.update_stream(xref, img_bytes)
                    doc.xref_set_key(xref, "Filter", "/DCTDecode")
                    doc.xref_set_key(xref, "DecodeParms", "null")
                except Exception:  # noqa: BLE001
                    continue
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True, clean=True, no_new_id=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    if progress:
        progress(100, "Compression terminée")
    return out


# ---------------------------------------------------------------------------
# Filigrane / numéros de page / tampon
# ---------------------------------------------------------------------------
def watermark_pdf(source: Path | str, output: Path | str, text: str, *, opacity: float = 0.2,
                  font_size: int = 48, rotation: int = 45, color=(0.6, 0.1, 0.1),
                  position: str = "centre", password: str | None = None) -> Path:
    """Ajoute un filigrane texte sur chaque page (nouveau fichier)."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    if not text.strip():
        raise ValidationError("Filigrane vide", "Indiquez le texte du filigrane.")
    doc = open_pdf(src, password)
    try:
        for page in doc:
            rect = page.rect
            if position == "diagonale":
                # texte en diagonale centré (rotation via morph, robuste selon version PyMuPDF)
                p = fitz.Point(rect.width * 0.15, rect.height * 0.6)
                mat = fitz.Matrix(rotation)
                shape = page.new_shape()
                shape.insert_text(p, text, fontsize=font_size, color=color, fontname="helv", morph=(p, mat))
                shape.finish(fill_opacity=opacity, stroke_opacity=opacity)
                shape.commit(overlay=True)
            else:
                # centré
                tw = fitz.get_text_length(text, fontname="helv", fontsize=font_size)
                p = fitz.Point(max(20, (rect.width - tw) / 2), rect.height / 2)
                page.insert_text(p, text, fontsize=font_size, rotate=0, color=color,
                                 fill_opacity=opacity, stroke_opacity=opacity, overlay=True,
                                 fontname="helv")
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


def add_page_numbers(source: Path | str, output: Path | str, *, start_at: int = 1,
                     position: str = "bas-centre", fmt: str = "Page {n} / {total}",
                     font_size: int = 10, margin: int = 24,
                     password: str | None = None) -> Path:
    """Ajoute des numéros de page sur toutes les pages."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    doc = open_pdf(src, password)
    try:
        total = doc.page_count
        for i, page in enumerate(doc):
            n = start_at + i
            text = fmt.format(n=n, total=total + start_at - 1)
            rect = page.rect
            tw = fitz.get_text_length(text, fontname="helv", fontsize=font_size)
            if position == "bas-gauche":
                p = fitz.Point(margin, rect.height - margin)
            elif position == "bas-droite":
                p = fitz.Point(rect.width - margin - tw, rect.height - margin)
            elif position == "haut-centre":
                p = fitz.Point(max(margin, (rect.width - tw) / 2), margin + font_size)
            else:  # bas-centre
                p = fitz.Point(max(margin, (rect.width - tw) / 2), rect.height - margin)
            page.insert_text(p, text, fontsize=font_size, color=(0, 0, 0), overlay=True, fontname="helv")
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


def stamp_signature_image(source: Path | str, output: Path | str, image_path: Path | str, *,
                          page_index: int = 0, x: float = 350, y: float = 700,
                          width: float = 180, password: str | None = None) -> Path:
    """Appose une image (signature/tampon) sur une page (signature locale)."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    img = validate_input_file(image_path, {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tif', '.tiff'})
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size + img.stat().st_size)
    doc = open_pdf(src, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise ValidationError("Page invalide", f"Page hors limites (1-{doc.page_count}).")
        page = doc.load_page(page_index)
        pix = fitz.Pixmap(str(img))
        h = width * (pix.height / max(1, pix.width))
        rect = fitz.Rect(x, y, x + width, y + h)
        page.insert_image(rect, filename=str(img), overlay=True)
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


# ---------------------------------------------------------------------------
# Protection / déverrouillage
# ---------------------------------------------------------------------------
def protect_pdf(source: Path | str, output: Path | str, user_password: str, owner_password: str | None = None,
                password: str | None = None) -> Path:
    """Protège un PDF par mot de passe (chiffrement)."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    if not user_password:
        raise ValidationError("Mot de passe vide", "Indiquez un mot de passe.")
    check_free_space(out.parent, src.stat().st_size)
    doc = open_pdf(src, password)
    try:
        perm = fitz.PDF_PERM_ACCESSIBILITY | fitz.PDF_PERM_PRINT
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), encryption=fitz.PDF_ENCRYPT_AES_256,
                     owner_pw=owner_password or user_password, user_pw=user_password,
                     permissions=perm)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out, password=user_password)
    return out


def unlock_pdf(source: Path | str, output: Path | str, password: str) -> Path:
    """Déverrouille un PDF (nécessite le mot de passe connu)."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    doc = open_pdf(src, password)  # lèvera si mot de passe incorrect
    try:
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), encryption=fitz.PDF_ENCRYPT_NONE)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


# ---------------------------------------------------------------------------
# Recadrage / rédaction
# ---------------------------------------------------------------------------
def crop_pdf(source: Path | str, output: Path | str, *, margins: tuple[float, float, float, float] = (36, 36, 36, 36),
             pages: list[int] | None = None, password: str | None = None) -> Path:
    """Recadre les marges (gauche, haut, droite, bas en points) sur les pages choisies."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    left, top, right, bottom = [max(0.0, float(m)) for m in margins]
    doc = open_pdf(src, password)
    try:
        targets = set(pages) if pages else set(range(doc.page_count))
        for i in range(doc.page_count):
            if i not in targets:
                continue
            page = doc.load_page(i)
            r = page.rect
            new_rect = fitz.Rect(r.x0 + left, r.y0 + top, r.x1 - right, r.y1 - bottom)
            if new_rect.is_empty or new_rect.width < 20 or new_rect.height < 20:
                continue
            page.set_cropbox(new_rect)
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


def redact_areas(source: Path | str, output: Path | str, *, search_texts: list[str] | None = None,
                 page_index: int | None = None, password: str | None = None) -> Path:
    """Caviarde (supprime définitivement) les occurrences de textes donnés."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    terms = [t for t in (search_texts or []) if t.strip()]
    if not terms:
        raise ValidationError("Aucun texte", "Indiquez au moins un texte à caviarder.")
    doc = open_pdf(src, password)
    try:
        indices = [page_index] if page_index is not None else list(range(doc.page_count))
        for i in indices:
            if i < 0 or i >= doc.page_count:
                continue
            page = doc.load_page(i)
            for term in terms:
                for rect in page.search_for(term):
                    page.add_redact_annot(rect, fill=(0, 0, 0))
            page.apply_redactions()
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


# ---------------------------------------------------------------------------
# Réparation / PDF-A (au mieux)
# ---------------------------------------------------------------------------
def redact_zones(source: Path | str, output: Path | str, zones: list[dict], *,
                 fill=(0, 0, 0), password: str | None = None) -> Path:
    """Caviarde des zones rectangulaires. ``zones`` : {page(1-based), rect:[x0,y0,x1,y1]}."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    if not zones:
        raise ValidationError("Aucune zone", "Définissez au moins une zone à caviarder.")
    doc = open_pdf(src, password)
    try:
        touched: set[int] = set()
        for zone in zones:
            page_no = int(zone.get("page", 1))
            rect = zone.get("rect") or []
            if len(rect) != 4:
                raise ValidationError("Zone invalide", "Chaque zone doit contenir [x0, y0, x1, y1].")
            if page_no < 1 or page_no > doc.page_count:
                raise ValidationError("Page invalide", f"Zone sur une page inexistante ({page_no}).")
            page = doc.load_page(page_no - 1)
            page.add_redact_annot(fitz.Rect(*[float(v) for v in rect]), fill=fill)
            touched.add(page_no - 1)
        for index in touched:
            page = doc.load_page(index)
            try:
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE)
            except TypeError:
                page.apply_redactions()
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


def repair_pdf(source: Path | str, output: Path | str, password: str | None = None) -> Path:
    """Tente de réparer/reconstruire un PDF endommagé."""
    _require_fitz()
    src = Path(source)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size if src.exists() else 0)
    try:
        doc = fitz.open(str(src))
    except Exception as exc:
        raise PDFCorruptedError(f"PDF illisible, réparation impossible : {exc}") from exc
    try:
        if doc.needs_pass and password:
            doc.authenticate(password)
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True, clean=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


def convert_to_pdfa(source: Path | str, output: Path | str, password: str | None = None) -> Path:
    """Conversion PDF/A au mieux (nettoyage + métadonnées)."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    doc = open_pdf(src, password)
    try:
        # PyMuPDF ne garantit pas une conformité PDF/A stricte sans profil ICC complet;
        # on produit un PDF normalisé/nettoyé (au mieux) et on signale la limite.
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True, clean=True, no_new_id=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


# ---------------------------------------------------------------------------
# Images <-> PDF
# ---------------------------------------------------------------------------
def images_to_pdf(images: list[Path | str], output: Path | str, *, page_size: str = "A4",
                  margin: int = 36) -> Path:
    """Convertit des images en un seul PDF."""
    _require_fitz()
    if not images:
        raise ValidationError("Aucune image", "Ajoutez au moins une image.")
    paths = [validate_input_file(p, {'.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp', '.gif', '.webp'}) for p in images]
    out = prepare_output_path(output, extension=".pdf")
    check_free_space(out.parent, sum(p.stat().st_size for p in paths))
    sizes = {"A4": fitz.paper_size("a4"), "A3": fitz.paper_size("a3"), "LETTER": fitz.paper_size("letter")}
    pw, ph = sizes.get(page_size.upper(), fitz.paper_size("a4"))
    doc = fitz.open()
    try:
        for p in paths:
            page = doc.new_page(width=pw, height=ph)
            rect = fitz.Rect(margin, margin, pw - margin, ph - margin)
            page.insert_image(rect, filename=str(p), keep_proportion=True)
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out, expected_pages=len(paths))
    return out


def pdf_to_images(source: Path | str, output_dir: Path | str, *, fmt: str = "png", dpi: int = 150,
                  password: str | None = None, progress=None, check_cancelled=None) -> list[Path]:
    """Exporte chaque page en image (PNG/JPG)."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out_dir = Path(output_dir); out_dir.mkdir(parents=True, exist_ok=True)
    fmt = fmt.lower().lstrip('.')
    if fmt not in {"png", "jpg", "jpeg"}:
        fmt = "png"
    doc = open_pdf(src, password)
    outputs: list[Path] = []
    try:
        total = doc.page_count
        for i in range(total):
            if check_cancelled:
                check_cancelled()
            if progress:
                progress(int(100 * i / max(1, total)), f"Export page {i + 1}/{total}")
            page = doc.load_page(i)
            pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72.0, dpi / 72.0), alpha=(fmt == "png"))
            ext = "jpg" if fmt == "jpeg" else fmt
            out = out_dir / f"{src.stem}_page_{i + 1:03d}.{ext}"
            pix.save(str(out))
            outputs.append(out)
    finally:
        doc.close()
    if progress:
        progress(100, "Export terminé")
    return outputs


def extract_images_from_pdf(source: Path | str, output_dir: Path | str, password: str | None = None) -> list[Path]:
    """Extrait les images intégrées d'un PDF."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out_dir = Path(output_dir); out_dir.mkdir(parents=True, exist_ok=True)
    doc = open_pdf(src, password)
    outputs: list[Path] = []
    seen = set()
    try:
        for i in range(doc.page_count):
            for img in doc.get_page_images(i):
                xref = img[0]
                if xref in seen:
                    continue
                seen.add(xref)
                pix = fitz.Pixmap(doc, xref)
                if pix.n >= 5:
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                out = out_dir / f"{src.stem}_img_{xref}.png"
                pix.save(str(out))
                outputs.append(out)
    finally:
        doc.close()
    if not outputs:
        raise ValidationError("Aucune image", "Aucune image intégrée n'a été trouvée dans ce PDF.")
    return outputs


# ---------------------------------------------------------------------------
# PDF -> Markdown / texte structuré
# ---------------------------------------------------------------------------
def pdf_to_markdown(source: Path | str, output: Path | str, password: str | None = None) -> Path:
    """Exporte un PDF en Markdown (au mieux)."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, extension=".md")
    doc = open_pdf(src, password)
    parts = []
    try:
        for i in range(doc.page_count):
            page = doc.load_page(i)
            try:
                text = page.get_text("markdown")
            except Exception:
                text = page.get_text("text")
            if text and text.strip():
                parts.append(f"<!-- Page {i + 1} -->\n\n{text.strip()}\n")
        content = "\n---\n\n".join(parts).strip() + "\n"
        out.write_text(content, encoding="utf-8")
    finally:
        doc.close()
    return out



# ---------------------------------------------------------------------------
# Édition : texte, annotations, formes, images, surlignage
# ---------------------------------------------------------------------------
def add_text_box(source: Path | str, output: Path | str, text: str, *, page_index: int = 0,
                 x: float = 72, y: float = 72, width: float = 300, height: float = 120,
                 font_size: int = 12, color=(0, 0, 0), password: str | None = None) -> Path:
    """Insère un bloc de texte sur une page (nouveau fichier)."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    if not text.strip():
        raise ValidationError("Texte vide", "Saisissez le texte à insérer.")
    doc = open_pdf(src, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise ValidationError("Page invalide", f"Page hors limites (1-{doc.page_count}).")
        page = doc.load_page(page_index)
        rect = fitz.Rect(x, y, x + width, y + height)
        rc = page.insert_textbox(rect, text, fontsize=font_size, color=color,
                                 fontname="helv", overlay=True)
        if rc < 0:
            raise ValidationError("Texte trop long", "Le texte ne tient pas dans la zone indiquée.")
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


def add_freetext_annotation(source: Path | str, output: Path | str, text: str, *,
                            page_index: int = 0, x: float = 72, y: float = 72,
                            width: float = 260, height: float = 80, font_size: int = 11,
                            text_color=(0, 0, 0), fill_color=(1, 1, 0.7),
                            password: str | None = None) -> Path:
    """Ajoute une annotation de texte libre (modifiable dans un lecteur PDF)."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    if not text.strip():
        raise ValidationError("Texte vide", "Saisissez le texte de l'annotation.")
    doc = open_pdf(src, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise ValidationError("Page invalide", f"Page hors limites (1-{doc.page_count}).")
        page = doc.load_page(page_index)
        rect = fitz.Rect(x, y, x + width, y + height)
        annot = page.add_freetext_annot(rect, text, fontsize=font_size,
                                        text_color=text_color, fill_color=fill_color)
        annot.set_info(title="PDF & Word Pro")
        annot.update()
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


def add_shape(source: Path | str, output: Path | str, *, page_index: int = 0,
              shape: str = "rectangle", x: float = 72, y: float = 72,
              width: float = 200, height: float = 100, color=(0.85, 0.1, 0.1),
              fill=None, line_width: float = 2, password: str | None = None) -> Path:
    """Dessine une forme (rectangle, ellipse, ligne) sur une page."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    doc = open_pdf(src, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise ValidationError("Page invalide", f"Page hors limites (1-{doc.page_count}).")
        page = doc.load_page(page_index)
        rect = fitz.Rect(x, y, x + max(1, width), y + max(1, height))
        if shape == "ellipse":
            page.draw_ellipse(rect, color=color, fill=fill, width=line_width, overlay=True)
        elif shape == "ligne":
            page.draw_line(fitz.Point(x, y), fitz.Point(x + width, y + height),
                           color=color, width=line_width, overlay=True)
        else:
            page.draw_rect(rect, color=color, fill=fill, width=line_width, overlay=True)
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


def insert_image_on_page(source: Path | str, output: Path | str, image_path: Path | str, *,
                         page_index: int = 0, x: float = 72, y: float = 72,
                         width: float = 220, password: str | None = None) -> Path:
    """Insère une image sur une page en conservant ses proportions."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    img = validate_input_file(image_path, {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tif', '.tiff', '.gif'})
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size + img.stat().st_size)
    doc = open_pdf(src, password)
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise ValidationError("Page invalide", f"Page hors limites (1-{doc.page_count}).")
        page = doc.load_page(page_index)
        pix = fitz.Pixmap(str(img))
        h = width * (pix.height / max(1, pix.width))
        rect = fitz.Rect(x, y, x + width, y + h)
        page.insert_image(rect, filename=str(img), keep_proportion=True, overlay=True)
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


def highlight_text(source: Path | str, output: Path | str, terms: list[str], *,
                   page_index: int | None = None, color=(1, 1, 0.2),
                   password: str | None = None) -> Path:
    """Surligne les occurrences de texte (annotations surlignées)."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    clean = [t for t in terms if t.strip()]
    if not clean:
        raise ValidationError("Aucun texte", "Indiquez au moins un texte à surligner.")
    doc = open_pdf(src, password)
    try:
        indices = [page_index] if page_index is not None else list(range(doc.page_count))
        total = 0
        for i in indices:
            if i < 0 or i >= doc.page_count:
                continue
            page = doc.load_page(i)
            for term in clean:
                for rect in page.search_for(term):
                    annot = page.add_highlight_annot(rect)
                    annot.set_colors(stroke=color)
                    annot.update()
                    total += 1
        if total == 0:
            # Aucune occurrence : on avertit mais on ne lève pas d'exception bloquante.
            # Le fichier source n'est pas modifié ; on retourne le chemin source pour
            # que l'appelant puisse informer l'utilisateur proprement.
            from core.exceptions import ValidationError as _VE
            raise _VE(
                "Aucune occurrence",
                f"Le texte « {', '.join(clean[:3])} » n'a pas été trouvé dans ce PDF.\n"
                "Vérifiez l'orthographe ou utilisez la recherche (Ctrl+F) pour confirmer sa présence.",
            )
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


def list_annotations(source: Path | str, password: str | None = None) -> list[dict]:
    """Liste les annotations existantes (type, page, contenu)."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    doc = open_pdf(src, password)
    items: list[dict] = []
    try:
        for i in range(doc.page_count):
            page = doc.load_page(i)
            for annot in page.annots() or []:
                info = annot.info or {}
                items.append({
                    "page": i + 1,
                    "type": annot.type[1] if isinstance(annot.type, tuple) else str(annot.type),
                    "content": info.get("content", ""),
                    "rect": list(annot.rect),
                })
    finally:
        doc.close()
    return items


# ---------------------------------------------------------------------------
# Formulaires PDF : détection, remplissage, création de champs
# ---------------------------------------------------------------------------
def list_form_fields(source: Path | str, password: str | None = None) -> list[dict]:
    """Liste les champs de formulaire (nom, type, valeur, page, position)."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    doc = open_pdf(src, password)
    fields: list[dict] = []
    try:
        for i in range(doc.page_count):
            page = doc.load_page(i)
            for w in page.widgets() or []:
                fields.append({
                    "page": i + 1,
                    "name": w.field_name or "",
                    "type": w.field_type_string,
                    "value": "" if w.field_value is None else str(w.field_value),
                    "rect": [round(v, 2) for v in w.rect],
                })
    finally:
        doc.close()
    return fields


def fill_form_fields(source: Path | str, output: Path | str, values: dict[str, str], *,
                     password: str | None = None, flatten: bool = False) -> Path:
    """Remplit les champs de formulaire correspondants aux clés de ``values``."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    if not values:
        raise ValidationError("Aucune valeur", "Indiquez au moins un champ à remplir.")
    doc = open_pdf(src, password)
    updated = 0
    try:
        for i in range(doc.page_count):
            page = doc.load_page(i)
            for w in page.widgets() or []:
                name = w.field_name or ""
                if name in values:
                    w.field_value = values[name]
                    w.update()
                    updated += 1
        if updated == 0:
            raise ValidationError("Champ introuvable", "Aucun champ ne correspond aux noms fournis.")
        if flatten:
            # aplatir les annotations de formulaire (rendu non modifiable)
            for i in range(doc.page_count):
                page = doc.load_page(i)
                for w in list(page.widgets() or []):
                    w.field_flags = 1  # readonly
                    w.update()
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out


def create_form_fields(source: Path | str, output: Path | str, fields: list[dict], *,
                       password: str | None = None) -> Path:
    """Crée des champs de texte simples. ``fields`` : {name, page(1-based), rect[x0,y0,x1,y1], value}."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    if not fields:
        raise ValidationError("Aucun champ", "Définissez au moins un champ à créer.")
    doc = open_pdf(src, password)
    try:
        for spec in fields:
            name = str(spec.get("name", "")).strip()
            rect = spec.get("rect") or []
            if not name or len(rect) != 4:
                raise ValidationError("Champ invalide", "Chaque champ doit avoir un nom et un rectangle [x0,y0,x1,y1].")
            page_no = int(spec.get("page", 1))
            if page_no < 1 or page_no > doc.page_count:
                raise ValidationError("Page invalide", f"Le champ {name} référence une page inexistante.")
            page = doc.load_page(page_no - 1)
            w = fitz.Widget()
            w.field_type = fitz.PDF_WIDGET_TYPE_TEXT
            w.field_name = name
            w.field_value = str(spec.get("value", ""))
            w.rect = fitz.Rect(*[float(v) for v in rect])
            w.text_fontsize = float(spec.get("font_size", 11))
            w.text_font = "Helv"
            page.add_widget(w)
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    verify_pdf_output(out)
    return out
