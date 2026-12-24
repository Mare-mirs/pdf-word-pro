"""Nomenclature exacte tout-en-un (v2).

Unifie les fonctionnalités de l'application pour établir la nomenclature exacte
d'un ou plusieurs documents et produire une version normalisée :

1. Entrée polyvalente : PDF, Word, images, Excel, PowerPoint, HTML.
2. Conversion vers PDF via les services existants (originaux préservés).
3. OCR automatique si le document est scanné (texte invisible inséré dans le PDF).
4. Analyse exacte : métadonnées, type, référence, date, montants, contacts,
   titres/sections, champs de formulaire, annotations, mots-clés, résumé.
5. Nomenclature courte (≤ 20 mots) + nom de fichier normalisé.
6. Normalisation PDF via workflow_service (compression, numérotation, filigrane,
   PDF/A, rotation, recadrage, caviardage, protection).
7. Page de garde de nomenclature + exports (Word, Excel, PowerPoint, images,
   Markdown, résumé IA, traduction).
8. Index global du lot (Markdown + JSON).

Tout s'exécute localement, sans modification des fichiers sources.
"""
from __future__ import annotations

import json
import logging
import re
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from core.exceptions import ValidationError
from core.file_manager import human_size, validate_input_file
from config.paths import cleanup_work_dir, make_work_dir
from config.settings import (
    IMAGE_EXTENSIONS, PDF_EXTENSIONS, WORD_EXTENSIONS,
)

logger = logging.getLogger(__name__)

# ── Libellé du bouton d'accueil : nomenclature de TOUS les modules en ≤ 20 mots ─
NOMENCLATURE_TITLE = "Nomenclature exacte — Tout-en-un"
NOMENCLATURE_MODULES = (
    "Fusion, découpe, compression, conversions, OCR, édition, signature, "
    "filigrane, sécurité, numérotation, IA, PDF/A"
)

SUPPORTED_EXTENSIONS = (
    PDF_EXTENSIONS
    | WORD_EXTENSIONS
    | IMAGE_EXTENSIONS
    | {".xlsx", ".xls", ".pptx", ".ppt", ".html", ".htm"}
)

# Options par défaut du menu de normalisation (cochettes du panneau droit).
DEFAULT_OPTIONS: dict[str, object] = {
    "ocr_auto": True,
    "ocr_language": "fra",
    "compress": True,
    "numbers": True,
    "watermark": False,
    "watermark_text": "NOMENCLATURE EXACTE",
    "pdfa": True,
    "crop": False,
    "rotate": 0,
    "redact": False,
    "redact_terms": "",
    "protect": False,
    "protect_password": "",
    "export_word": False,
    "export_excel": False,
    "export_pptx": False,
    "export_images": False,
    "export_markdown": True,
    "summary": True,
    "translate": False,
    "cover_page": True,
}

_MONTHS_FR = {
    "janvier": "01", "février": "02", "fevrier": "02", "mars": "03",
    "avril": "04", "mai": "05", "juin": "06", "juillet": "07",
    "août": "08", "aout": "08", "septembre": "09", "octobre": "10",
    "novembre": "11", "décembre": "12", "decembre": "12",
}

_STOPWORDS = {
    "le", "la", "les", "de", "des", "du", "un", "une", "et", "ou", "en", "dans",
    "pour", "par", "sur", "avec", "sans", "est", "sont", "au", "aux", "ce", "ces",
    "cette", "que", "qui", "dont", "plus", "comme", "il", "elle", "nous", "vous",
    "page", "pages", "document", "documents", "fait", "faite", "courriel",
}

_TYPE_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("FACTURE", ("facture", "devis", "quittance", "reçu de paiement", "recu de paiement", "bon de commande")),
    ("CONTRAT", ("contrat", "convention", "avenant", "accord-cadre", "engagement")),
    ("DECISION", ("décision", "decision", "arrêté", "arrete", "décret", "decret", "ordonnance", "jugement", "acte")),
    ("ATTESTATION", ("attestation", "certificat", "autorisation", "permis", "visa")),
    ("BULLETIN", ("bulletin de paie", "fiche de paie", "relevé de compte", "releve de compte", "bulletin")),
    ("RAPPORT", ("rapport", "compte rendu", "compte-rendu", "bilan", "synthèse", "synthese", "étude", "etude")),
    ("FORMULAIRE", ("formulaire", "demande d", "fiche d", "dossier de candidature")),
    ("CV", ("curriculum vitae", "expérience professionnelle", "experience professionnelle", "parcours professionnel")),
    ("COURRIER", ("lettre", "courrier", "note de service", "mémo", "memo", "invitation", "convocation")),
]

_DATE_PATTERNS = [
    re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})\b"),
    re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"),
    re.compile(
        r"\b(\d{1,2})\s+(janvier|février|fevrier|mars|avril|mai|juin|juillet|"
        r"août|aout|septembre|octobre|novembre|décembre|decembre)\s+(\d{4})\b",
        re.IGNORECASE,
    ),
]

_REF_PATTERN = re.compile(
    r"(?:\b(?:n[°ºo]\s*\.?|num[eé]ro|r[eé]f\.?|r[eé]f[eé]rence|dossier|"
    r"facture|contrat|arr[eê]t[eé]|d[eé]cision|acte|bulletin)\s*[:#]?\s*)"
    r"([A-Z0-9][A-Z0-9\-_/]{1,28})",
    re.IGNORECASE,
)
_AMOUNT_PATTERN = re.compile(
    r"(\d[\d\s.,]*)\s*(FCFA|F\s*CFA|XAF|EUR|€|USD|\$)\b", re.IGNORECASE
)
_EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_PATTERN = re.compile(r"(?:\+229[\s.\-]?)?(?:0[1-9]\d{1}[\s.\-]?\d{2}[\s.\-]?\d{2}[\s.\-]?\d{2}[\s.\-]?\d{2})")
_URL_PATTERN = re.compile(r"https?://[^\s<>\"')]+", re.IGNORECASE)
_ENTITY_PATTERN = re.compile(
    r"(?:soci[eé]t[eé]|entreprise|minist[eè]re|direction|administration|"
    r"organisation|[eé]metteur|destinataire|client|fournisseur)\s*[:]\s*([^\n\r]{3,80})",
    re.IGNORECASE,
)


@dataclass
class NomenclatureFacts:
    """Données exactes relevées sur un document."""
    doc_type: str = "AUTRE"
    reference: str = ""
    date_iso: str = ""
    amounts: list[str] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)
    urls: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    headings: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)
    page_count: int = 0
    size_bytes: int = 0
    encrypted: bool = False
    is_scanned: bool = False
    form_fields: int = 0
    annotations: int = 0
    images: int = 0
    ocr_applied: bool = False
    ocr_language: str = ""
    warnings: list[str] = field(default_factory=list)


@dataclass
class NomenclatureResult:
    """Résultat complet pour un document d'un lot."""
    source: str
    nomenclature: str          # ≤ 20 mots, exacte
    standard_name: str         # nom de fichier normalisé
    facts: NomenclatureFacts
    outputs: list[str] = field(default_factory=list)
    modules_applied: list[str] = field(default_factory=list)
    error: str = ""


# ── Helpers texte / nomenclature ──────────────────────────────────────────────

def word_count(text: str) -> int:
    return len([w for w in re.split(r"\s+", text.strip()) if w])


def limit_words(text: str, maximum: int = 20) -> str:
    """Tronque proprement à ``maximum`` mots sans couper au milieu d'un mot."""
    words = [w for w in re.split(r"\s+", text.strip()) if w]
    if len(words) <= maximum:
        return " ".join(words)
    return " ".join(words[:maximum]).rstrip(",;:- ") + "…"


def assert_button_label_valid() -> None:
    """Garantit que le libellé complet du bouton respecte la limite de 20 mots."""
    label = f"{NOMENCLATURE_TITLE} : {NOMENCLATURE_MODULES}"
    if word_count(label) > 20:
        raise AssertionError(f"Libellé du bouton > 20 mots : {word_count(label)}")


def _norm_text(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").replace("\r", "\n")


def _clean_ref(value: str) -> str:
    """Conserve la référence exacte (lettres, chiffres, tirets, slashs)."""
    return re.sub(r"[^A-Za-z0-9\-_/]", "", (value or "").strip().upper())[:30]


def _slug(value: str, fallback: str = "DOC") -> str:
    cleaned = unicodedata.normalize("NFKD", value or "")
    cleaned = "".join(c for c in cleaned if not unicodedata.combining(c))
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", cleaned).strip("_").upper()
    return cleaned[:40] or fallback


def _parse_date(match: re.Match) -> str:
    groups = match.groups()
    if len(groups) == 3 and groups[1] in _MONTHS_FR:
        day, month_name, year = groups
        month = _MONTHS_FR[month_name.lower()]
    elif match.re.pattern.startswith(r"\b(\d{4})"):
        year, month, day = groups
    else:
        day, month, year = groups
    year = int(year)
    if year < 100:
        year += 2000 if year <= 30 else 1900
    try:
        datetime(year, int(month), int(day))
        return f"{year:04d}-{int(month):02d}-{int(day):02d}"
    except ValueError:
        return ""


def _unique(values: list[str], limit: int = 8) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for v in values:
        key = v.strip().casefold()
        if key and key not in seen:
            seen.add(key)
            out.append(v.strip())
            if len(out) >= limit:
                break
    return out


# ── Analyse exacte ─────────────────────────────────────────────────────────────

def _extract_headings(doc, limit: int = 12) -> list[str]:
    """Repère les titres/sections par taille de police (au-dessus de la médiane)."""
    sizes: list[float] = []
    candidates: list[tuple[float, int, str]] = []
    for pno in range(doc.page_count):
        try:
            d = doc.load_page(pno).get_text("dict")
        except Exception:  # noqa: BLE001
            continue
        for block in d.get("blocks", []):
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    txt = (span.get("text") or "").strip()
                    size = float(span.get("size", 0))
                    if not txt or size <= 0:
                        continue
                    sizes.append(size)
                    if 3 <= len(txt) <= 120:
                        candidates.append((size, pno + 1, txt))
    if not sizes or not candidates:
        return []
    sizes.sort()
    median = sizes[len(sizes) // 2]
    threshold = max(median + 2.0, 11.0)
    headings = [f"p.{pno} — {txt}" for size, pno, txt in candidates if size >= threshold]
    return _unique(headings, limit)


def _top_keywords(text: str, limit: int = 12) -> list[str]:
    words = re.findall(r"[A-Za-zÀ-ÿ]{4,}", _norm_text(text).casefold())
    counts = Counter(w for w in words if w not in _STOPWORDS)
    return [w for w, _ in counts.most_common(limit)]


def analyze_pdf(
    pdf_path: Path | str,
    *,
    source_name: str = "",
    password: str | None = None,
    ocr_applied: bool = False,
    ocr_language: str = "",
    page_texts: list[str] | None = None,
    progress=None,
    check_cancelled=None,
) -> NomenclatureFacts:
    """Extrait les faits exacts d'un PDF (texte natif ou issu de l'OCR)."""
    from services import pdf_service

    p = Path(pdf_path)
    facts = NomenclatureFacts(
        size_bytes=p.stat().st_size if p.exists() else 0,
        ocr_applied=ocr_applied,
        ocr_language=ocr_language,
    )
    if progress:
        progress(45, "Lecture des métadonnées et de la structure…")
    info = pdf_service.document_info(p, password)
    facts.page_count = info.page_count
    facts.encrypted = info.encrypted
    facts.is_scanned = info.is_scanned and not ocr_applied
    facts.metadata = {k: v for k, v in (info.metadata or {}).items() if v}

    if page_texts is None:
        page_texts = pdf_service.extract_page_texts(p, password)
    text = _norm_text("\n".join(page_texts))

    if progress:
        progress(55, "Relevé des références, dates, montants et entités…")
    filename_hint = _norm_text(source_name or p.stem)
    haystack = f"{filename_hint}\n{text}\n" + " ".join(facts.metadata.values())

    # Type de document : priorité au texte, repli sur le nom de fichier.
    facts.doc_type = "AUTRE"
    for label, needles in _TYPE_RULES:
        if any(n in text.casefold() for n in needles):
            facts.doc_type = label
            break
    if facts.doc_type == "AUTRE":
        for label, needles in _TYPE_RULES:
            if any(n in filename_hint.casefold() for n in needles):
                facts.doc_type = label
                break

    refs = [m.group(1).strip(" .:-#") for m in _REF_PATTERN.finditer(text)]
    facts.reference = _clean_ref(refs[0]) if refs else ""

    dates = [d for pat in _DATE_PATTERNS for m in pat.finditer(text) for d in [_parse_date(m)] if d]
    facts.date_iso = dates[0] if dates else datetime.now().strftime("%Y-%m-%d")

    amounts = [
        f"{re.sub(r'\s+', ' ', m.group(1)).strip()} {m.group(2).upper()}"
        for m in _AMOUNT_PATTERN.finditer(text)
    ]
    facts.amounts = _unique(amounts, 5)
    facts.emails = _unique([m.group(0) for m in _EMAIL_PATTERN.finditer(text)], 5)
    facts.phones = _unique([re.sub(r"[\s.\-]", "", m.group(0)) for m in _PHONE_PATTERN.finditer(text)], 5)
    facts.urls = _unique([m.group(0) for m in _URL_PATTERN.finditer(text)], 3)
    facts.entities = _unique([m.group(1).strip() for m in _ENTITY_PATTERN.finditer(text)], 5)

    if check_cancelled:
        check_cancelled()
    doc = pdf_service.open_pdf(p, password)
    try:
        facts.headings = _extract_headings(doc)
        facts.annotations = len(pdf_service.list_annotations(p, password))
        facts.form_fields = len(pdf_service.list_form_fields(p, password))
        facts.images = sum(len(doc.load_page(i).get_images(full=True)) for i in range(doc.page_count))
    except Exception as exc:  # noqa: BLE001 - analyse complémentaire non bloquante
        logger.warning("Analyse structurelle partielle de %s : %s", p, exc)
        facts.warnings.append(f"Analyse structurelle partielle : {exc}")
    finally:
        doc.close()

    facts.keywords = _top_keywords(text)
    if not text.strip():
        facts.warnings.append("Aucun texte exploitable : activez l'OCR pour une nomenclature exacte.")
    return facts


def build_nomenclature(facts: NomenclatureFacts, source_name: str) -> tuple[str, str]:
    """Construit la nomenclature exacte (≤ 20 mots) et le nom normalisé."""
    parts = [facts.doc_type]
    if facts.reference:
        parts.append(f"N° {facts.reference}")
    if facts.date_iso:
        parts.append(f"du {facts.date_iso}")
    if facts.amounts:
        parts.append(f"montant {facts.amounts[0]}")
    if facts.keywords:
        parts.append("· " + ", ".join(facts.keywords[:3]))
    parts.append(f"{facts.page_count} page{'s' if facts.page_count > 1 else ''}")
    label = limit_words(" ".join(parts), 20)

    base_date = facts.date_iso or datetime.now().strftime("%Y-%m-%d")
    ref_part = _slug(facts.reference, "") or _slug(Path(source_name).stem, "DOC")
    standard = f"{base_date}_{facts.doc_type}_{ref_part}"
    return label, limit_words(standard, 12).replace(" ", "_").replace("…", "")


# ── Conversion d'entrée vers PDF ──────────────────────────────────────────────

def _to_pdf(source: Path, work_dir: Path, progress=None, check_cancelled=None) -> Path:
    """Convertit toute entrée supportée en PDF dans le dossier de travail."""
    ext = source.suffix.lower()
    target = work_dir / f"{source.stem}_source.pdf"
    if ext in PDF_EXTENSIONS:
        return source

    from services import conversion_service, html_service, pdf_service

    if progress:
        progress(10, f"Conversion de {source.name} en PDF…")
    if ext in WORD_EXTENSIONS:
        report = conversion_service.word_to_pdf(source, target)
        return Path(report.output)
    if ext in IMAGE_EXTENSIONS:
        return pdf_service.images_to_pdf([source], target)
    if ext in {".xlsx", ".xls", ".pptx", ".ppt"}:
        report = conversion_service.office_to_pdf(source, target)
        return Path(report.output)
    if ext in {".html", ".htm"}:
        return html_service.html_to_pdf(str(source), target)
    raise ValidationError("Format non pris en charge", f"Extension non gérée : {ext}")


def _make_searchable_pdf(
    pdf_path: Path, page_texts: list[str], work_dir: Path,
) -> Path:
    """Insère le texte OCR en calque invisible (PDF consultable et sélectionnable)."""
    import fitz

    out = work_dir / f"{pdf_path.stem}_ocr.pdf"
    doc = fitz.open(str(pdf_path))
    try:
        for i, txt in enumerate(page_texts):
            if i >= doc.page_count or not txt.strip():
                continue
            page = doc.load_page(i)
            rect = page.rect
            # Les lignes sont placées en calque invisible (render_mode=3).
            y = 20.0
            for line in txt.splitlines()[:120]:
                if y > rect.height - 15:
                    break
                line = line.strip()
                if line:
                    try:
                        page.insert_text(
                            (12, y), line[:200], fontsize=8,
                            fontname="helv", render_mode=3,
                        )
                    except Exception as exc:  # noqa: BLE001 - ligne OCR non insérée, on continue
                        logger.debug("Insertion d'une ligne OCR impossible : %s", exc)
                y += 10
        doc.save(str(out), garbage=3, deflate=True)
    finally:
        doc.close()
    return out


def _build_cover_page(
    label: str, facts: NomenclatureFacts, modules: list[str], source_name: str,
    work_dir: Path,
) -> Path:
    """Page de garde PDF reprenant la nomenclature exacte (≤ 20 mots)."""
    import fitz

    out = work_dir / "nomenclature_couverture.pdf"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4
    green = (0.106, 0.420, 0.247)
    page.draw_rect(fitz.Rect(0, 0, 595, 12), color=None, fill=green)
    page.draw_rect(fitz.Rect(0, 12, 198, 17), color=None, fill=(0.0, 0.529, 0.314))
    page.draw_rect(fitz.Rect(198, 12, 396, 17), color=None, fill=(0.988, 0.820, 0.086))
    page.draw_rect(fitz.Rect(396, 12, 595, 17), color=None, fill=(0.910, 0.067, 0.176))

    y = 52
    page.insert_text((42, y), "PDF & WORD PRO — NOMENCLATURE EXACTE", fontsize=11, fontname="hebo", color=green)
    y += 32
    page.insert_text((42, y), "Dénomination normalisée (20 mots maximum)", fontsize=9, fontname="helv", color=(0.35, 0.35, 0.35))
    y += 26
    # Encadré principal avec la nomenclature exacte
    rect = fitz.Rect(42, y - 18, 553, y + 54)
    page.draw_rect(rect, color=green, fill=(0.96, 0.98, 0.96), width=1.2)
    for i, chunk in enumerate(_wrap_label(label, 68)):
        page.insert_text((54, y + 8 + i * 20), chunk, fontsize=13, fontname="hebo", color=(0.08, 0.20, 0.12))
    y += 88

    rows = [
        ("Document source", source_name),
        ("Type détecté", facts.doc_type),
        ("Référence", facts.reference or "Non relevée"),
        ("Date", facts.date_iso or "Non relevée"),
        ("Montant", facts.amounts[0] if facts.amounts else "Non relevé"),
        ("Pages", str(facts.page_count)),
        ("Taille source", human_size(facts.size_bytes)),
        ("OCR appliqué", f"Oui ({facts.ocr_language})" if facts.ocr_applied else "Non (texte natif)"),
        ("Formulaires / Annotations / Images",
         f"{facts.form_fields} / {facts.annotations} / {facts.images}"),
        ("Modules appliqués", ", ".join(modules) or "Aucun"),
    ]
    page.insert_text((42, y), "FICHE DE NOMENCLATURE", fontsize=11, fontname="hebo", color=green)
    y += 24
    for key, value in rows:
        if y > 760:
            break
        page.insert_text((42, y), f"{key} :", fontsize=9.5, fontname="hebo")
        page.insert_text((205, y), str(value)[:90], fontsize=9.5, fontname="helv")
        page.draw_line(fitz.Point(42, y + 6), fitz.Point(553, y + 6), color=(0.85, 0.87, 0.85), width=0.5)
        y += 24

    if facts.headings:
        y += 10
        page.insert_text((42, y), "Sections repérées", fontsize=11, fontname="hebo", color=green)
        y += 20
        for h in facts.headings[:8]:
            if y > 785:
                break
            page.insert_text((48, y), f"• {h[:100]}", fontsize=9, fontname="helv")
            y += 15

    page.insert_text((42, 812), "Fichiers originaux préservés — traitement local hors ligne", fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))
    doc.save(str(out), garbage=3, deflate=True)
    doc.close()
    return out


def _merge_pdfs_with_password(
    sources: list[Path], output: Path, password: str | None = None,
) -> Path:
    """Fusionne des PDF via PyMuPDF, y compris chiffrés (pypdf sans cryptography échoue sur AES)."""
    import pymupdf as fitz

    merged = fitz.open()
    try:
        for src in sources:
            doc = fitz.open(str(src))
            try:
                if doc.needs_pass:
                    if not password or not doc.authenticate(password):
                        raise ValidationError(
                            "PDF protégé",
                            f"Mot de passe requis ou incorrect pour « {src.name} ».",
                        )
                merged.insert_pdf(doc)
            finally:
                doc.close()
        merged.save(str(output), garbage=4, deflate=True)
    finally:
        merged.close()
    return output


def _wrap_label(label: str, width: int) -> list[str]:
    words = label.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        if len(cur) + len(w) + 1 > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines[:3]


def _write_reports(
    folder: Path, base: str, facts: NomenclatureFacts,
    label: str, standard: str, modules: list[str], outputs: list[Path],
    source_name: str,
) -> tuple[Path, Path]:
    md = folder / f"{base}_rapport.md"
    js = folder / f"{base}_donnees.json"
    lines = [
        f"# Nomenclature exacte — {source_name}",
        "",
        f"**Nomenclature (≤ 20 mots, {word_count(label)} mots) :** {label}",
        "",
        f"- Nom normalisé : `{standard}`",
        f"- Type : {facts.doc_type}",
        f"- Référence : {facts.reference or 'Non relevée'}",
        f"- Date : {facts.date_iso or 'Non relevée'}",
        f"- Montant : {facts.amounts[0] if facts.amounts else 'Non relevé'}",
        f"- Pages : {facts.page_count} | Taille source : {human_size(facts.size_bytes)}",
        f"- OCR : {'Oui (' + facts.ocr_language + ')' if facts.ocr_applied else 'Non'}",
        f"- Champs de formulaire : {facts.form_fields} | Annotations : {facts.annotations} | Images : {facts.images}",
        "",
        "## Métadonnées exactes",
        "",
    ]
    for k, v in facts.metadata.items():
        lines.append(f"- {k} : {v}")
    for title, items in [
        ("Montants", facts.amounts), ("Références / contacts", facts.emails + facts.phones),
        ("Liens", facts.urls), ("Entités", facts.entities),
        ("Titres et sections", facts.headings), ("Mots-clés", facts.keywords),
        ("Modules appliqués", modules),
        ("Fichiers produits", [p.name for p in outputs]),
        ("Avertissements", facts.warnings),
    ]:
        if items:
            lines += ["", f"## {title}", ""] + [f"- {x}" for x in items]
    md.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    data = {
        "source": source_name,
        "nomenclature": label,
        "nomenclature_word_count": word_count(label),
        "standard_name": standard,
        "facts": asdict(facts),
        "modules_applied": modules,
        "outputs": [str(p) for p in outputs],
    }
    js.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return md, js


# ── Exécution d'un document ────────────────────────────────────────────────────

def parse_redact_terms(value) -> list[str]:
    """Termes à caviarder saisis dans le panneau (séparés par « ; » ou « , »)."""
    from services.workflow_service import parse_terms
    return parse_terms(value)


def _workflow_steps(options: dict) -> tuple[list[dict], list[str]]:
    """Traduit les cochettes du menu droit en étapes workflow_service."""
    from services.workflow_service import WORKFLOW_ACTIONS

    steps: list[dict] = []
    modules: list[str] = []
    if options.get("compress"):
        steps.append({"kind": "compress", "params": {"image_quality": 65, "dpi": 150}})
        modules.append(WORKFLOW_ACTIONS["compress"]["label"])
    if options.get("crop"):
        steps.append({"kind": "crop", "params": {"margins": [36, 36, 36, 36]}})
        modules.append(WORKFLOW_ACTIONS["crop"]["label"])
    if int(options.get("rotate") or 0) % 360:
        steps.append({"kind": "rotate", "params": {"degrees": int(options["rotate"]), "pages": ""}})
        modules.append(WORKFLOW_ACTIONS["rotate"]["label"])
    if options.get("redact"):
        terms = parse_redact_terms(options.get("redact_terms"))
        if terms:
            steps.append({"kind": "redact", "params": {"terms": terms}})
            modules.append(WORKFLOW_ACTIONS["redact"]["label"])
        else:
            # Ne jamais émettre une étape « redact » vide : elle ferait échouer le lot.
            logger.warning("Caviardage demandé sans texte : étape ignorée.")
    if options.get("numbers"):
        steps.append({"kind": "numbers", "params": {"start_at": 1, "position": "bas-centre"}})
        modules.append(WORKFLOW_ACTIONS["numbers"]["label"])
    if options.get("watermark"):
        steps.append({"kind": "watermark", "params": {
            "text": str(options.get("watermark_text") or "NOMENCLATURE EXACTE"),
            "opacity": 0.2, "font_size": 48, "position": "diagonale",
        }})
        modules.append(WORKFLOW_ACTIONS["watermark"]["label"])
    if options.get("pdfa"):
        steps.append({"kind": "pdfa", "params": {}})
        modules.append(WORKFLOW_ACTIONS["pdfa"]["label"])
    if options.get("protect") and str(options.get("protect_password") or "").strip():
        steps.append({"kind": "protect", "params": {"password": str(options["protect_password"])}})
        modules.append(WORKFLOW_ACTIONS["protect"]["label"])
    return steps, modules


def normalize_one(
    source: Path | str,
    output_dir: Path | str,
    options: dict | None = None,
    *,
    password: str | None = None,
    progress=None,
    check_cancelled=None,
) -> NomenclatureResult:
    """Norme un document et retourne sa nomenclature exacte + fichiers produits."""
    from services import ai_service, conversion_service, pdf_service, workflow_service
    from services import ocr_service

    opts = dict(DEFAULT_OPTIONS)
    opts.update(options or {})
    src = validate_input_file(source, SUPPORTED_EXTENSIONS)
    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    work = make_work_dir("nomenclature_")
    outputs: list[Path] = []
    modules: list[str] = []

    def report(pct: int, msg: str):
        if progress:
            progress(pct, msg)

    try:
        report(5, f"Préparation : {src.name}")
        pdf = _to_pdf(src, work, progress=report, check_cancelled=check_cancelled)
        if check_cancelled:
            check_cancelled()

        # ── OCR automatique si le document est scanné ──────────────────────────
        page_texts: list[str] | None = None
        ocr_applied = False
        if opts.get("ocr_auto"):
            scanned = pdf_service.is_scanned_pdf(pdf, password)
            if scanned and ocr_service.tesseract_available():
                report(20, f"OCR ({opts.get('ocr_language', 'fra')}) : {src.name}")
                ocr = ocr_service.ocr_pdf(
                    pdf, language=str(opts.get("ocr_language", "fra")),
                    mode=ocr_service.OCR_MODE_EDITABLE,
                    password=password, progress=report,
                    check_cancelled=check_cancelled, work_dir=work / "ocr",
                )
                page_texts = [p.text for p in ocr.pages]
                if any(t.strip() for t in page_texts):
                    pdf = _make_searchable_pdf(pdf, page_texts, work)
                    ocr_applied = True
                    modules.append(f"OCR ({ocr.language})")
        if check_cancelled:
            check_cancelled()

        # ── Analyse exacte ─────────────────────────────────────────────────────
        facts = analyze_pdf(
            pdf, source_name=src.name, password=password,
            ocr_applied=ocr_applied,
            ocr_language=str(opts.get("ocr_language", "fra")) if ocr_applied else "",
            page_texts=page_texts, progress=report, check_cancelled=check_cancelled,
        )
        label, standard = build_nomenclature(facts, src.name)
        report(65, f"Nomenclature : {label}")

        # ── Étapes de normalisation PDF (workflow_service) ─────────────────────
        steps, step_modules = _workflow_steps(opts)
        modules.extend(step_modules)
        source_password = password
        protect_pwd = str(opts.get("protect_password") or "").strip()
        final_password = protect_pwd if (opts.get("protect") and protect_pwd) else source_password
        current = pdf
        if steps:
            report(68, "Application des modules de normalisation…")
            produced = workflow_service.run_workflow(
                current, work / "steps", steps, password=source_password,
                progress=report, check_cancelled=check_cancelled,
            )
            current = produced[-1] if produced else current
        if check_cancelled:
            check_cancelled()

        # ── Page de garde + PDF final ──────────────────────────────────────────
        # Évite qu'un second document portant la même nomenclature écrase le premier.
        folder = out_root / standard
        if folder.exists() and any(folder.glob("*.pdf")):
            suffix = 2
            while (out_root / f"{standard}_{suffix}").exists():
                suffix += 1
            standard = f"{standard}_{suffix}"
            folder = out_root / standard
        folder.mkdir(parents=True, exist_ok=True)
        base = f"Nomenclature - {src.stem}"
        final_pdf = folder / f"{standard}.pdf"
        merge_sources = [current]
        if opts.get("cover_page", True):
            merge_sources.insert(0, _build_cover_page(label, facts, modules, src.name, work))
        _merge_pdfs_with_password(merge_sources, final_pdf, final_password)
        pdf_service.verify_pdf_output(final_pdf)
        # La fusion produit un PDF non chiffré : on réapplique la protection
        # demandée (ou celle du PDF source) sur le PDF final.
        if final_password:
            protected = final_pdf.with_name(final_pdf.stem + "_protected.pdf")
            pdf_service.protect_pdf(final_pdf, protected, final_password)
            protected.replace(final_pdf)
            password = final_password
        else:
            password = None
        outputs.append(final_pdf)
        report(78, f"PDF normalisé : {final_pdf.name}")

        # ── Exports complémentaires (tous les modules de l'application) ────────
        if opts.get("export_word"):
            modules.append("PDF vers Word")
            outputs.append(conversion_service.pdf_to_word(final_pdf, folder / f"{base}.docx",
                                                         password=password).output)
        if opts.get("export_excel"):
            modules.append("PDF vers Excel")
            outputs.append(conversion_service.pdf_to_excel(final_pdf, folder / f"{base}.xlsx",
                                                          password=password).output)
        if opts.get("export_pptx"):
            modules.append("PDF vers PowerPoint")
            outputs.append(conversion_service.pdf_to_pptx(final_pdf, folder / f"{base}.pptx",
                                                         password=password).output)
        if opts.get("export_images"):
            modules.append("PDF vers JPG")
            outputs.extend(pdf_service.pdf_to_images(final_pdf, folder / f"{base}_images",
                                                    fmt="jpg", password=password))
        if opts.get("export_markdown"):
            modules.append("PDF vers Markdown")
            outputs.append(pdf_service.pdf_to_markdown(final_pdf, folder / f"{base}.md",
                                                      password=password))
        if opts.get("summary") and any(t.strip() for t in (page_texts or pdf_service.extract_page_texts(final_pdf, password))):
            modules.append("Résumé IA")
            outputs.append(ai_service.summarize_pdf(final_pdf, folder / f"{base}_resume.md", password=password))
        if opts.get("translate"):
            available, reason = ai_service.translation_available()
            if available:
                modules.append("Traduire PDF")
                outputs.append(ai_service.translate_pdf(final_pdf, folder / f"{base}_EN.pdf", target_lang="en", password=password))
            else:
                facts.warnings.append(f"Traduction indisponible : {reason}")

        # ── Rapports exacts (Markdown + JSON) ──────────────────────────────────
        outputs.extend(_write_reports(folder, base, facts, label, standard, modules, outputs, src.name))
        report(95, f"Terminé : {standard}")
        return NomenclatureResult(
            source=str(src), nomenclature=label, standard_name=standard,
            facts=facts, outputs=[str(p) for p in outputs],
            modules_applied=modules,
        )
    finally:
        cleanup_work_dir(work)


# ── Traitement par lot ─────────────────────────────────────────────────────────

def normalize_batch(
    sources: list[Path | str],
    output_dir: Path | str,
    options: dict | None = None,
    *,
    progress=None,
    check_cancelled=None,
    log=None,
) -> list[NomenclatureResult]:
    """Norme plusieurs documents à la suite, sans interrompre le lot en cas d'erreur."""
    srcs = [Path(s) for s in sources]
    if not srcs:
        raise ValidationError("Aucun document", "Ajoutez au moins un document à normer.")
    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    results: list[NomenclatureResult] = []
    total = len(srcs)

    for idx, src in enumerate(srcs, start=1):
        if check_cancelled:
            check_cancelled()

        def item_progress(pct: int, msg: str, _i=idx, _n=total, _s=src):
            overall = int(100 * (_i - 1 + pct / 100.0) / _n)
            if progress:
                progress(overall, f"[{_i}/{_n}] {_s.name} — {msg}")

        if log:
            log(f"[{idx}/{total}] Normalisation : {src.name}")
        try:
            result = normalize_one(
                src, out_root, options,
                progress=item_progress, check_cancelled=check_cancelled,
            )
        except Exception as exc:  # noqa: BLE001 - un document ne bloque pas le lot
            logger.exception("Échec nomenclature : %s", src)
            message = getattr(exc, "user_message", str(exc))
            if log:
                log(f"Échec : {src.name} — {message}")
            results.append(NomenclatureResult(
                source=str(src), nomenclature="", standard_name="",
                facts=NomenclatureFacts(), error=message,
            ))
        else:
            results.append(result)
            if log:
                log(f"Nomenclature : {result.nomenclature}")
    _write_batch_index(out_root, results)
    if progress:
        progress(100, f"Lot terminé : {sum(1 for r in results if not r.error)}/{total} document(s)")
    return results


def _write_batch_index(out_root: Path, results: list[NomenclatureResult]) -> None:
    """Index global du lot : récapitule les nomenclatures exactes de tous les documents."""
    ok = [r for r in results if not r.error]
    lines = [
        "# Index de nomenclature exacte",
        "",
        f"- Date : {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- Documents : {len(results)} | Réussis : {len(ok)} | Échecs : {len(results) - len(ok)}",
        "",
        "| Document | Nomenclature exacte (≤ 20 mots) | Dossier |",
        "|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {Path(r.source).name} | {r.nomenclature or 'Échec : ' + r.error} | "
            f"{r.standard_name or '—'} |"
        )
    (out_root / "INDEX_NOMENCLATURE.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out_root / "INDEX_NOMENCLATURE.json").write_text(
        json.dumps([asdict(r) for r in results], ensure_ascii=False, indent=2), encoding="utf-8"
    )


assert_button_label_valid()
