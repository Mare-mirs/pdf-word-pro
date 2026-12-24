"""Chemins du projet et dossiers de travail.

Conformément au cahier des charges (section 7) :
- dossier temporaire contrôlé, nettoyé après réussite ou échec ;
- journaux d'erreurs dans ``data/logs`` ;
- ressources dans ``resources/``.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

# Mode exécutable (PyInstaller) : les ressources embarquées sont extraites dans
# ``sys._MEIPASS`` (dossier temporaire, effacé à la fermeture). Les données
# utilisateur (journal, préférences, temporaires) doivent donc rester À CÔTÉ de
# l'exécutable afin d'être persistantes.
FROZEN = getattr(sys, "frozen", False)


def _writable_root() -> Path:
    """Dossier inscriptible pour les données utilisateur en mode .exe."""
    exe_dir = Path(sys.executable).resolve().parent
    try:
        probe = exe_dir / ".pdfwordpro_write_test"
        probe.touch()
        probe.unlink()
        return exe_dir
    except OSError:
        # Exécutable installé dans un dossier protégé (ex. Program Files).
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
        return base / "PDFWordPro"


if FROZEN:
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    ROOT_DIR = _writable_root()
else:
    # Racine du projet (dossier contenant main.py).
    BUNDLE_DIR = ROOT_DIR = Path(__file__).resolve().parent.parent

# Ressources embarquées (lecture seule) : dans le bundle en mode .exe.
RESOURCES_DIR = BUNDLE_DIR / "resources"
ICONS_DIR = RESOURCES_DIR / "icons"
IMAGES_DIR = RESOURCES_DIR / "images"

CONFIG_DIR = ROOT_DIR / "config"
PREFERENCES_FILE = CONFIG_DIR / "preferences.json"

DATA_DIR = ROOT_DIR / "data"
LOGS_DIR = DATA_DIR / "logs"
TEMP_ROOT = DATA_DIR / "temp"

VERSION_FILE = BUNDLE_DIR / "version.txt"


def app_version() -> str:
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip() or "1.0.0"
    except OSError:
        return "1.0.0"


def ensure_directories() -> None:
    """Crée les dossiers nécessaires au fonctionnement local."""
    # Dossiers inscriptibles (données utilisateur, préférences).
    for directory in (CONFIG_DIR, DATA_DIR, LOGS_DIR, TEMP_ROOT):
        directory.mkdir(parents=True, exist_ok=True)
    # Ressources : présentes dans le bundle ; création optionnelle, jamais bloquante.
    for directory in (RESOURCES_DIR, ICONS_DIR, IMAGES_DIR):
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass


def make_work_dir(prefix: str = "pdfwordpro_") -> Path:
    """Crée un dossier temporaire contrôlé et unique."""
    ensure_directories()
    return Path(tempfile.mkdtemp(prefix=prefix, dir=str(TEMP_ROOT)))


def cleanup_work_dir(path: Path | str | None) -> None:
    """Supprime un dossier temporaire (après réussite OU échec)."""
    if not path:
        return
    shutil.rmtree(str(path), ignore_errors=True)


def system_temp_fallback(prefix: str = "pdfwordpro_") -> Path:
    """Dossier temporaire système contrôlé (repli si data/temp indisponible)."""
    return Path(tempfile.mkdtemp(prefix=prefix))
