"""
PDF & Word Pro — application bureautique locale (PySide6).

Consultation, gestion et conversion de documents PDF et Word, en français,
fonctionnement local / hors ligne, fichiers originaux préservés.

Installation :
    py -m pip install -r requirements.txt
Lancement :
    py main.py [document.pdf|document.docx]

Architecture modulaire recommandée par le cahier des charges (section 6) :
    main.py
    config/   settings.py, paths.py, preferences.json
    core/     application, document_manager, file_manager, task_manager, exceptions
    interface/ main_window, menu, toolbar, sidebar, status_bar, dialogs, styles
    modules/  pdf_viewer, pdf_merge, pdf_pages, pdf_to_word, ocr, word_to_pdf, comparison, search
    services/ pdf_service, word_service, ocr_service, conversion_service
    resources/ icons, images   data/ logs, temp   tests/
"""
from __future__ import annotations

import logging
import sys
import warnings
from pathlib import Path

# ── Supprimer le FutureWarning de l'alias fitz (vient de pdf2docx) ───────────
warnings.filterwarnings(
    "ignore",
    message="The `fitz` API is deprecated",
    category=FutureWarning,
)

from PySide6.QtCore import QTimer

from core.application import Application
from interface.main_window import MainWindow

logger = logging.getLogger(__name__)


def _open_initial_document(window: MainWindow, candidate: Path) -> None:
    """Ouvre le document passé en argument (double-clic, « Ouvrir avec », glisser sur l'.exe)."""
    if not candidate.is_file():
        logger.warning("Document introuvable : %s", candidate)
        return
    try:
        if candidate.suffix.lower() == ".pdf":
            window.open_pdf(str(candidate))
        else:
            window.open_word(str(candidate))
    except Exception:  # noqa: BLE001 - une erreur d'ouverture ne doit pas fermer l'app
        logger.exception("Échec de l'ouverture du document passé en argument : %s", candidate)


def main() -> int:
    app = Application(sys.argv)
    window = MainWindow(app)

    # Pré-charger les modules lourds 500 ms après le premier rendu.
    # Différé = UI visible instantanément, puis pymupdf se charge en silence.
    def _preload():
        try:
            import pymupdf          # noqa: F401
        except Exception:
            pass

    QTimer.singleShot(500, _preload)

    # Premier argument = document à ouvrir dès le démarrage.
    candidates = [arg for arg in sys.argv[1:] if not arg.startswith("-")]
    if candidates:
        target = Path(candidates[0]).expanduser()
        QTimer.singleShot(200, lambda: _open_initial_document(window, target))

    try:
        return app.run(window)   # app.run() appelle window.show() + qt_app.exec()
    finally:
        app.shutdown()


if __name__ == "__main__":
    sys.exit(main())
