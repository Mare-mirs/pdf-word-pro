# -*- mode: python ; coding: utf-8 -*-
"""Spécification PyInstaller — PDF & Word Pro (Windows, fenêtre unique, hors ligne).

Construction :
    python -m PyInstaller --noconfirm --clean PDF_Word_Pro.spec

Produit deux livrables dans dist/ :
  - dist/PDF_Word_Pro/        dossier autonome (démarrage rapide, RECOMMANDÉ)
    -> dist/PDF_Word_Pro/PDF_Word_Pro.exe
  - dist/PDF_Word_Pro.exe     fichier unique (pratique à transporter, démarrage plus lent)

Les composants externes Tesseract OCR et LibreOffice restent à installer
séparément sur le poste (voir README, section 10).
"""
from PyInstaller.utils.hooks import collect_all

datas = [
    ("version.txt", "."),
    ("resources/icons/app.ico", "resources/icons"),
    # Langues OCR locales (fra, eng, osd, deu, spa, ita) : l'OCR fonctionne
    # même si Tesseract installé sur le poste n'a que l'anglais.
    ("data/tessdata", "data/tessdata"),
]
binaries = []
hiddenimports = []

# Bibliothèques à données/extension modules difficiles à détecter automatiquement.
for package in ("pymupdf", "pdf2docx", "docx", "cv2", "PIL", "pytesseract", "pypdf", "openpyxl", "pptx"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

hiddenimports += [
    "fitz",
    # Numérisation Windows (WIA) — optionnelle si pywin32 est installé.
    "win32com",
    "win32com.client",
    "pythoncom",
    "pywintypes",
]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "pytest",
        # Non utilisés par l'application (allègent fortement l'exécutable) :
        "onnxruntime",
        "pymupdf.layout",
        "pymupdf4llm",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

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
    icon="resources/icons/app.ico",
    version="packaging/version_info.txt",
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
    icon="resources/icons/app.ico",
    version="packaging/version_info.txt",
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
