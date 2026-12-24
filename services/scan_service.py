"""Numérisation locale vers PDF (Windows WIA).

Utilise l'interface Windows Image Acquisition via COM (pywin32). Le dialogue
de numérisation du pilote s'ouvre : l'utilisateur choisit le scanner, la
source et les réglages. Les pages numérisées sont assemblées en PDF.
"""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from core.exceptions import DependencyMissingError, PDFWordProError
from core.file_manager import prepare_output_path, validate_input_file
from services import pdf_service

logger = logging.getLogger(__name__)

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}


def _require_wia():
    try:
        import win32com.client  # type: ignore
    except ImportError as exc:  # pragma: no cover - dépend de l'environnement Windows
        raise DependencyMissingError(
            "Numérisation indisponible",
            "Le module pywin32 est requis pour numériser avec Windows (pip install pywin32).",
        ) from exc
    return win32com.client


def list_scanners() -> list[str]:
    """Liste les scanners installés (noms conviviaux)."""
    client = _require_wia()
    try:
        manager = client.Dispatch("WIA.DeviceManager")
    except Exception as exc:  # noqa: BLE001
        raise PDFWordProError(f"WIA indisponible : {exc}", "Le service de numérisation Windows n'est pas accessible.") from exc
    names: list[str] = []
    for info in manager.DeviceInfos:
        try:
            if int(info.Type) == 1:  # scanner
                names.append(str(info.Properties("Name").Value))
        except Exception:  # noqa: BLE001
            continue
    return names


def acquire_images(output_dir: Path | str, *, pages: int = 1, dpi: int = 200,
                   progress=None, check_cancelled=None) -> list[Path]:
    """Ouvre le dialogue de numérisation Windows et enregistre les pages en images."""
    client = _require_wia()
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    page_count = max(1, min(100, int(pages)))
    images: list[Path] = []
    try:
        dialog = client.Dispatch("WIA.CommonDialog")
    except Exception as exc:  # noqa: BLE001
        raise PDFWordProError(f"WIA indisponible : {exc}", "Le dialogue de numérisation Windows est indisponible.") from exc

    # Réglage de la résolution si possible via le périphérique par défaut.
    device = None
    try:
        manager = client.Dispatch("WIA.DeviceManager")
        for info in manager.DeviceInfos:
            if int(info.Type) == 1:
                device = info.Connect()
                break
        if device is not None:
            item = device.Items[1]
            for prop_id in (6147, 6148):  # résolutions horizontale / verticale
                try:
                    item.Properties.Item(prop_id).Value = int(dpi)
                except Exception:  # noqa: BLE001
                    pass
    except Exception:  # noqa: BLE001
        device = None

    try:
        for index in range(page_count):
            if check_cancelled:
                check_cancelled()
            if progress:
                progress(int(100 * index / page_count), f"Numérisation page {index + 1}/{page_count}")
            try:
                if device is not None:
                    image = dialog.ShowTransfer(device.Items[1], "{B96B3CAE-0728-11D3-9D7B-0000F81EF32E}", False)
                else:
                    image = dialog.ShowAcquireImage(1, 0, 0, "", True, True)
            except Exception as exc:  # noqa: BLE001
                if images:
                    break  # l'utilisateur a annulé après la première page
                raise PDFWordProError(
                    f"Numérisation annulée ou échouée : {exc}",
                    "Aucune page n'a été numérisée. Vérifiez le scanner puis réessayez.",
                ) from exc
            path = out_dir / f"scan_{index + 1:03d}.png"
            try:
                image.SaveFile(str(path))
            except Exception as exc:  # noqa: BLE001
                raise PDFWordProError(f"Enregistrement impossible : {exc}", "La page numérisée n'a pas pu être enregistrée.") from exc
            if path.exists() and path.stat().st_size > 0:
                images.append(path)
            elif images:
                break
    finally:
        try:
            if device is not None:
                device = None
        except Exception:  # noqa: BLE001
            pass
    if not images:
        raise PDFWordProError("Aucune page numérisée", "Le scanner n'a renvoyé aucune image.")
    return images


def scan_to_pdf(output: Path | str, *, pages: int = 1, dpi: int = 200,
                progress=None, check_cancelled=None) -> Path:
    """Numérise et assemble les pages en un PDF unique."""
    out = prepare_output_path(output, extension=".pdf")
    with tempfile.TemporaryDirectory(prefix="pdfwordpro_scan_") as tmp:
        images = acquire_images(tmp, pages=pages, dpi=dpi, progress=progress, check_cancelled=check_cancelled)
        for image in images:
            validate_input_file(image, IMAGE_EXTENSIONS)
        return pdf_service.images_to_pdf(images, out, page_size="A4", margin=24)
