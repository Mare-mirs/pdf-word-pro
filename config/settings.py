"""Paramètres de l'application et préférences persistantes."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .paths import PREFERENCES_FILE, app_version, ensure_directories

APP_NAME = "PDF & Word Pro"
APP_VERSION = app_version()
ORG_NAME = "PDFWordPro"

# Clés des fonctionnalités Premium (badge PRO affiché sur la carte + verrou dans le panneau).
# Doit correspondre exactement aux clés Pro dans ALL_TOOLS de interface/home.py.
PREMIUM_FEATURES = {
    "batch",        # Traitement par lots
    "analysis",     # Analyse avancée
    "multi_export", # Export multi-formats
    "smart_merge",  # Fusion intelligente Pro
    "pdf_editor",   # Éditeur PDF avancé
    "security",     # Audit & Sécurité
    "template",     # Modèles de documents
}

# Extensions gérées (vérification des extensions, section 7 du rapport).
PDF_EXTENSIONS = {".pdf"}
WORD_EXTENSIONS = {".docx", ".doc"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp"}

# Avertissement fichier volumineux (section 7) : 200 Mo.
LARGE_FILE_WARNING_BYTES = 200 * 1024 * 1024

# Langues OCR proposées (Tesseract). Français par défaut.
OCR_LANGUAGES = [
    ("fra", "Français"),
    ("eng", "Anglais"),
    ("fra+eng", "Français + Anglais"),
    ("deu", "Allemand"),
    ("spa", "Espagnol"),
    ("ita", "Italien"),
]

# Modes de conversion OCR (section 4.5 du rapport).
OCR_MODE_VISUAL = "fidelite_visuelle"     # page insérée comme image
OCR_MODE_EDITABLE = "document_modifiable"  # texte reconstruit en paragraphes
OCR_MODE_HYBRID = "hybride"                # texte reconnu + images conservées
OCR_MODES = [OCR_MODE_VISUAL, OCR_MODE_EDITABLE, OCR_MODE_HYBRID]

DEFAULT_OCR_LANGUAGE = "fra"

# Navigation latérale (section 3.1) : ordre exact du rapport + À propos.
# Navigation latérale.
NAV_ITEMS = [
    "Accueil",
    "Outils PDF",
    "Conversion PDF ↔ Word",
    "OCR (Scan)",
    "Comparaison",
    "Paramètres",
    "À propos",
]

# Barre d'outils (section 3.1 du rapport) : libellés exacts.
# Barre d'outils.
TOOLBAR_ITEMS = [
    "Ouvrir PDF",
    "Ouvrir Word",
    "Outils PDF",
    "Fusionner",
    "Convertir",
    "Gérer les pages",
    "Rechercher",
    "Comparer",
    "OCR",
    "Préférences",
]

# Menus principaux (section 3.1 du rapport) : ordre exact.
MENUS = ["Fichier", "Documents", "Conversion", "Outils", "Comparaison", "Paramètres", "Aide"]


@dataclass
class Preferences:
    """Préférences utilisateur persistées dans preferences.json."""
    language_ui: str = "fr"
    ocr_language: str = DEFAULT_OCR_LANGUAGE
    default_output_dir: str = ""
    confirm_overwrite: bool = True
    confirm_destructive: bool = True
    last_open_dir: str = ""
    zoom_step: float = 1.15
    theme: str = "clair"  # thème appliqué au démarrage (clair, sombre, signature)
    recent_files: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path | None = None) -> "Preferences":
        path = path or PREFERENCES_FILE
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
            return cls(**known)
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self, path: Path | None = None) -> None:
        path = path or PREFERENCES_FILE
        ensure_directories()
        try:
            Path(path).write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
