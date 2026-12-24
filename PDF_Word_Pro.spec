# -*- mode: python ; coding: utf-8 -*-
"""Spécification PyInstaller — PDF & Word Pro (Windows, hors ligne).

Construction :
    python -m PyInstaller --noconfirm --clean PDF_Word_Pro.spec

Produit deux livrables dans dist/ :
  - dist/PDF_Word_Pro/        dossier autonome (démarrage rapide, RECOMMANDÉ)
    -> dist/PDF_Word_Pro/PDF_Word_Pro.exe
  - dist/PDF_Word_Pro.exe     fichier unique (pratique à transporter, démarrage plus lent)

Les composants externes Tesseract OCR et LibreOffice restent à installer
séparément sur le poste (voir README, sections 1 et 10).
Les modèles OCR `data/tessdata` sont téléchargés par la CI Windows
(`.github/workflows/windows-build.yml`) ou présents localement ; ils ne sont
jamais versionnés dans le dépôt.

Aucun fichier de configuration sensible (secrets.json, payment_config.json,
preferences.json, orders.json, logs) n'est embarqué dans le bundle.
"""
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH) if "SPECPATH" in globals() else Path.cwd()

datas = []
binaries = []
hiddenimports = []
excludes = [
    "tkinter",
    "pytest",
    # Non utilisés par l'application (allègent fortement l'exécutable) :
    "reportlab",
    "onnxruntime",
    "pymupdf.layout",
    "pymupdf4llm",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
]


def add_file(relative_source: str, dest: str) -> None:
    """Ajoute une ressource si elle existe, sans faire échouer le build."""
    src = ROOT / relative_source
    if src.is_file():
        datas.append((str(src), dest))
    else:
        print(f"AVERTISSEMENT : ressource absente, ignorée : {relative_source}")


def add_dir(relative_source: str, dest: str) -> None:
    """Ajoute un dossier de ressources s'il existe et n'est pas vide."""
    src = ROOT / relative_source
    if src.is_dir() and any(src.iterdir()):
        datas.append((str(src), dest))
    else:
        print(f"AVERTISSEMENT : dossier absent ou vide, ignoré : {relative_source}")


# --- Ressources embarquées (lecture seule, aucun secret) ---------------------
add_file("version.txt", ".")
add_file("resources/icons/app.ico", "resources/icons")
# Page HTML du portail de paiement utilisée par services/payment_service.py
# (cherchée dans _MEIPASS/resources/payment.html en mode exécutable).
add_file("resources/payment.html", "resources")
# Langues OCR locales (fra minimum ; eng/osd utiles)
# Fournies par la CI ou présentes localement avant build.
add_dir("data/tessdata", "data/tessdata")

# Bibliothèques à données/extension modules difficiles à détecter automatiquement.
for package in ("pymupdf", "pdf2docx", "docx", "cv2", "PIL", "pytesseract", "pypdf", "openpyxl", "pptx"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

# collect_all("pymupdf") remonte les modules optionnels de pymupdf.layout qui
# ne sont pas installés et sont volontairement exclus ci-dessus.
hiddenimports = [name for name in hiddenimports if not name.startswith("pymupdf.layout")]
hiddenimports.append("fitz")

# Numérisation Windows (WIA) — présents uniquement sur Windows.
if sys.platform == "win32":
    hiddenimports += [
        "win32com",
        "win32com.client",
        "pythoncom",
        "pywintypes",
    ]

# Argos Translate : import dynamique dans services/ai_service.py.
# Moteur volumineux (stanza/torch + modèles ~1,5 Go) : NON embarqué par défaut ;
# l'application propose alors Ollama ou l'installation locale d'Argos Translate.
# Définir PDFWORD_BUNDLE_ARGOS=1 pour l'inclure si le paquet est installé.
if os.environ.get("PDFWORD_BUNDLE_ARGOS") == "1":
    try:
        import argostranslate  # noqa: F401
    except ImportError:
        print("AVERTISSEMENT : argostranslate non installé, exclu du bundle.")
        excludes += ["argostranslate", "stanza", "torch", "ctranslate2"]
    else:
        argos_datas, argos_binaries, argos_hidden = collect_all("argostranslate")
        datas += argos_datas
        binaries += argos_binaries
        hiddenimports += argos_hidden
else:
    excludes += ["argostranslate", "stanza", "torch", "torchvision", "ctranslate2"]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

ICON = str(ROOT / "resources/icons/app.ico")
VERSION_INFO = str(ROOT / "packaging/version_info.txt")

# --- Livrable 1 : fichier unique -------------------------------------------
exe_onefile = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="PDF_Word_Pro",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON,
    version=VERSION_INFO,
)

# --- Livrable 2 : dossier autonome (démarrage rapide) ----------------------
exe_onedir = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PDF_Word_Pro",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON,
    version=VERSION_INFO,
)

coll = COLLECT(
    exe_onedir,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="PDF_Word_Pro",
)
