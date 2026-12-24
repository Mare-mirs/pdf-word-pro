"""Boîtes de dialogue : confirmations (section 7 du rapport), messages simples."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox

from config.settings import APP_NAME
from core.file_manager import is_large_file

PDF_FILTER = "Documents PDF (*.pdf)"
WORD_FILTER = "Documents Word (*.docx *.doc)"
IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.gif *.webp)"
ALL_FILTER = "Tous les fichiers (*.*)"


def confirm(parent, title: str, message: str) -> bool:
    """Confirmation explicite avant suppression / écrasement / opération irréversible."""
    reply = QMessageBox.question(
        parent, title, message,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return reply == QMessageBox.StandardButton.Yes


def confirm_destructive(parent, message: str, title: str = "Confirmation") -> bool:
    return confirm(parent, title, message)


def confirm_overwrite(parent, output: Path | str) -> bool:
    """Demander confirmation avant de remplacer un fichier existant."""
    p = Path(output)
    if not p.exists():
        return True
    return confirm(parent, "Remplacer le fichier ?",
                   f"Le fichier existe déjà :\n{p}\n\nVoulez-vous le remplacer ?")


def info(parent, title: str, message: str) -> None:
    QMessageBox.information(parent, title, message)


def warn(parent, title: str, message: str) -> None:
    QMessageBox.warning(parent, title, message)


def error(parent, title: str, message: str, detail: str | None = None) -> None:
    """Message simple à l'utilisateur (le détail technique va dans le journal)."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle(title)
    box.setText(message)
    if detail:
        box.setDetailedText(detail)
    box.exec()


def choose_open_pdfs(parent, title="Ouvrir des fichiers PDF", start_dir="") -> list[str]:
    paths, _ = QFileDialog.getOpenFileNames(parent, title, start_dir, f"{PDF_FILTER};;{ALL_FILTER}")
    return paths


def choose_open_pdf(parent, title="Ouvrir un PDF", start_dir="") -> str:
    path, _ = QFileDialog.getOpenFileName(parent, title, start_dir, PDF_FILTER)
    return path


def choose_open_word(parent, title="Ouvrir un document Word", start_dir="") -> str:
    path, _ = QFileDialog.getOpenFileName(parent, title, start_dir, f"{WORD_FILTER};;{ALL_FILTER}")
    return path


def choose_open_document(parent, title="Ouvrir un document", start_dir="") -> str:
    path, _ = QFileDialog.getOpenFileName(
        parent, title, start_dir, f"{PDF_FILTER};;{WORD_FILTER};;{IMAGE_FILTER};;{ALL_FILTER}")
    return path


def choose_save_pdf(parent, title="Enregistrer le PDF", suggested="document.pdf", start_dir="") -> str:
    path, _ = QFileDialog.getSaveFileName(parent, title, _join(start_dir, suggested), PDF_FILTER)
    return path


def choose_save_docx(parent, title="Enregistrer le document Word", suggested="document.docx", start_dir="") -> str:
    path, _ = QFileDialog.getSaveFileName(parent, title, _join(start_dir, suggested), "Documents Word (*.docx)")
    return path


def choose_save_text(parent, title="Enregistrer", suggested="rapport.txt", start_dir="") -> str:
    path, _ = QFileDialog.getSaveFileName(parent, title, _join(start_dir, suggested), "Texte (*.txt);;Tous les fichiers (*.*)")
    return path


def choose_output_dir(parent, title="Choisir le dossier de destination", start_dir="") -> str:
    return QFileDialog.getExistingDirectory(parent, title, start_dir)


def _join(start_dir: str, name: str) -> str:
    return str(Path(start_dir) / name) if start_dir else name


def warn_large_file(parent, path: str) -> None:
    if is_large_file(path):
        warn(parent, "Fichier volumineux",
             "Ce fichier est volumineux. Le traitement peut être lent et consommer beaucoup de mémoire.\n"
             "Un traitement par lots et une progression visible sont appliqués.")


def app_title(document_name: str | None) -> str:
    """Barre de titre : nom de l'application + nom du document actif."""
    return f"{document_name} — {APP_NAME}" if document_name else APP_NAME
