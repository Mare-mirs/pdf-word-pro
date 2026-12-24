"""Bootstrap de l'application : QApplication, journalisation, hook d'erreurs.

Journalisation des erreurs techniques + message simple à l'utilisateur
(section 7 du rapport). Procédure de diagnostic : voir README.
"""
from __future__ import annotations

import logging
import sys
import traceback
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from config.paths import LOGS_DIR, ensure_directories
from config.settings import APP_NAME, APP_VERSION, ORG_NAME, Preferences

from .document_manager import DocumentManager
from .task_manager import TaskManager, shutdown_tasks

logger = logging.getLogger(__name__)


def setup_logging() -> Path:
    """Journal fichier (data/logs) + console. Retourne le chemin du journal."""
    ensure_directories()
    log_file = LOGS_DIR / "pdf_word_pro.log"
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    # Éviter les doublons si appelé plusieurs fois.
    for handler in list(root.handlers):
        root.removeHandler(handler)
    formatter = logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)
    # En mode --windowed (exécutable), sys.stderr peut être absent.
    if sys.stderr is not None:
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        root.addHandler(console)
    logging.getLogger("PySide6").setLevel(logging.WARNING)
    logger.info("=== %s %s démarré ===", APP_NAME, APP_VERSION)
    return log_file


def install_exception_hook(app: QApplication) -> None:
    """Capture les exceptions non gérées : log + message, pas de fermeture brutale."""
    def hook(exc_type, exc_value, exc_tb):
        detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.critical("Exception non gérée :\n%s", detail)
        try:
            QMessageBox.critical(
                None,
                "Erreur inattendue",
                "Une erreur inattendue est survenue. Elle a été enregistrée dans le journal.\n\n"
                f"{exc_value}",
            )
        except Exception:  # noqa: BLE001
            pass

    sys.excepthook = hook


class Application:
    """Contexte applicatif partagé."""

    def __init__(self, argv: list[str]):
        ensure_directories()
        self.log_file = setup_logging()
        self.qt_app = QApplication(argv)
        self.qt_app.setApplicationName(APP_NAME)
        self.qt_app.setApplicationVersion(APP_VERSION)
        self.qt_app.setOrganizationName(ORG_NAME)
        self.preferences = Preferences.load()
        self.documents = DocumentManager()
        self.tasks = TaskManager()
        install_exception_hook(self.qt_app)

    def run(self, window) -> int:
        window.show()
        return self.qt_app.exec()

    def shutdown(self) -> None:
        self.tasks.cancel_all()
        shutdown_tasks()
        self.preferences.save()
