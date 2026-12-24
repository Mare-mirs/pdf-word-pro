"""Diagnostic local des composants utilisés par les modules.

Aucun accès réseau : on vérifie seulement ce qui est installé sur la machine.
L'interface « Paramètres » affiche ce rapport pour savoir, module par module,
si tout est prêt (OCR français, conversion Office, traduction locale, etc.).
"""
from __future__ import annotations

import importlib.util
import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ComponentStatus:
    name: str
    ok: bool
    detail: str
    hint: str = ""


def _module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _version(name: str) -> str:
    try:
        from importlib.metadata import version
        return version(name)
    except Exception:  # noqa: BLE001
        return "?"


def _argos_package_dir() -> Path | None:
    """Dossier des paquets Argos (même logique que le service de traduction)."""
    from services import ai_service
    folder = ai_service._argos_models_dir()
    return folder if folder.is_dir() else None


def argos_pairs() -> list[str]:
    """Paires de langues Argos installées, ex. ``fr → en``."""
    from services import ai_service
    return ai_service.argos_pairs()


def check_all() -> list[ComponentStatus]:
    statuses: list[ComponentStatus] = []

    # --- Moteurs PDF ---
    pymupdf = _module("pymupdf") or _module("fitz")
    statuses.append(ComponentStatus(
        "Moteur PDF (PyMuPDF)", pymupdf,
        f"version {_version('pymupdf') or _version('PyMuPDF')}" if pymupdf else "absent",
        "Réinstallez les dépendances : pip install -r requirements.txt",
    ))
    pypdf = _module("pypdf")
    statuses.append(ComponentStatus(
        "Manipulation PDF (pypdf)", pypdf,
        f"version {_version('pypdf')}" if pypdf else "absent",
        "pip install pypdf",
    ))

    # --- Conversions bureautiques ---
    statuses.append(ComponentStatus(
        "PDF → Word (pdf2docx)", _module("pdf2docx"),
        f"version {_version('pdf2docx')}" if _module("pdf2docx") else "absent",
        "pip install pdf2docx",
    ))
    statuses.append(ComponentStatus(
        "Word (python-docx)", _module("docx"),
        f"version {_version('python-docx')}" if _module("docx") else "absent",
        "pip install python-docx",
    ))
    statuses.append(ComponentStatus(
        "Excel (openpyxl)", _module("openpyxl"),
        f"version {_version('openpyxl')}" if _module("openpyxl") else "absent",
        "pip install openpyxl",
    ))
    statuses.append(ComponentStatus(
        "PowerPoint (python-pptx)", _module("pptx"),
        f"version {_version('python-pptx')}" if _module("pptx") else "absent",
        "pip install python-pptx",
    ))

    # --- LibreOffice ---
    from services import conversion_service
    soffice = conversion_service.find_libreoffice()
    statuses.append(ComponentStatus(
        "LibreOffice (Office → PDF)", bool(soffice),
        soffice or "non détecté",
        "Installez LibreOffice depuis libreoffice.org, ou Microsoft Word.",
    ))

    # --- OCR ---
    from services import ocr_service
    tesseract = False
    tesseract_detail = "non détecté"
    try:
        tesseract = ocr_service.tesseract_available()
        if tesseract:
            langs = ocr_service.ocr_languages_available()
            tesseract_detail = "langues : " + (", ".join(langs) if langs else "aucune")
    except Exception:  # noqa: BLE001
        pass
    statuses.append(ComponentStatus(
        "Tesseract OCR", tesseract, tesseract_detail,
        "Installez Tesseract OCR puis les données « fra » (voir README).",
    ))
    statuses.append(ComponentStatus(
        "OCR français (fra)", ocr_service.ocr_language_available("fra"),
        "disponible" if ocr_service.ocr_language_available("fra") else "données fra absentes",
        "Téléchargez fra.traineddata dans le dossier tessdata.",
    ))

    # --- Traduction locale ---
    argos_installed = _module("argostranslate")
    pairs = argos_pairs() if argos_installed else []
    if argos_installed and pairs:
        statuses.append(ComponentStatus(
            "Traduction locale (Argos)", True,
            "modèles installés : " + ", ".join(pairs),
        ))
    elif argos_installed:
        statuses.append(ComponentStatus(
            "Traduction locale (Argos)", False,
            "moteur installé, aucun modèle de langue",
            "Onglet Traduire : installez au moins FR → EN et EN → FR.",
        ))
    else:
        ollama = shutil.which("ollama")
        statuses.append(ComponentStatus(
            "Traduction locale (Argos / Ollama)", bool(ollama),
            "Ollama installé (pensez à le démarrer)" if ollama else "aucun moteur",
            "pip install argostranslate, puis installez les modèles FR ↔ EN.",
        ))

    # --- Scan ---
    try:
        from services import scan_service
        scanners = scan_service.list_scanners()
        scan_detail = f"{len(scanners)} scanner(s) : " + ", ".join(scanners) if scanners else "aucun scanner détecté"
        scan_ok = True
    except Exception as exc:  # noqa: BLE001
        scan_detail = f"indisponible ({exc})"
        scan_ok = False
    statuses.append(ComponentStatus(
        "Numérisation WIA", scan_ok, scan_detail,
        "Branchez un scanner compatible WIA (Windows).",
    ))

    return statuses


def as_text() -> str:
    lines: list[str] = []
    for s in check_all():
        mark = "OK " if s.ok else "KO "
        lines.append(f"{mark}{s.name} — {s.detail}")
        if not s.ok and s.hint:
            lines.append(f"     → {s.hint}")
    return "\n".join(lines)
