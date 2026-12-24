"""Gestion fiable des fichiers (section 7 du rapport).

- jamais modifier le fichier source par défaut : produire un nouveau fichier ;
- vérifier chemins, extensions, droits d'accès et espace disponible ;
- écrire dans un fichier temporaire puis finaliser après validation ;
- nettoyer les fichiers temporaires.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from config.settings import LARGE_FILE_WARNING_BYTES

from .exceptions import FileAccessError, UnsupportedFormatError, ValidationError

# Pour les opérations destructives, on travaille sur une copie de travail.
def copy_to_work(source: Path | str, work_dir: Path | str) -> Path:
    source = Path(source)
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    destination = work_dir / source.name
    shutil.copy2(source, destination)
    return destination


def validate_input_file(path: Path | str, extensions: set[str] | None = None) -> Path:
    """Vérifie qu'un fichier d'entrée existe, est lisible et a la bonne extension."""
    p = Path(path)
    if not p.exists():
        raise FileAccessError(f"Fichier introuvable : {p}", "Le fichier indiqué n'existe pas.")
    if not p.is_file():
        raise FileAccessError(f"Ce n'est pas un fichier : {p}", "Le chemin indiqué n'est pas un fichier.")
    if extensions is not None and p.suffix.lower() not in extensions:
        raise UnsupportedFormatError(
            f"Extension non supportée : {p.suffix}",
            f"Extension « {p.suffix} » non prise en charge. Attendu : {', '.join(sorted(extensions))}.",
        )
    if not os.access(p, os.R_OK):
        raise FileAccessError(f"Lecture refusée : {p}", "Droits de lecture insuffisants sur ce fichier.")
    return p


def check_writable_directory(directory: Path | str) -> Path:
    """Vérifie qu'un dossier de sortie existe / peut être créé et est inscriptible."""
    d = Path(directory)
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise FileAccessError(f"Impossible de créer {d}: {exc}", "Dossier de destination inaccessible.") from exc
    if not os.access(d, os.W_OK):
        raise FileAccessError(f"Écriture refusée : {d}", "Droits d'écriture insuffisants dans le dossier de destination.")
    return d


def check_free_space(directory: Path | str, needed_bytes: int = 0) -> None:
    """Vérifie l'espace disque disponible."""
    d = Path(directory)
    probe = d if d.exists() else d.parent
    try:
        free = shutil.disk_usage(probe).free
    except OSError:
        return
    if needed_bytes and free < needed_bytes:
        raise FileAccessError(
            f"Espace insuffisant : {free} octets libres, {needed_bytes} requis",
            "Espace disque insuffisant pour produire le fichier de sortie.",
        )


def is_large_file(path: Path | str) -> bool:
    """Avertissement fichier volumineux (section 7)."""
    try:
        return Path(path).stat().st_size >= LARGE_FILE_WARNING_BYTES
    except OSError:
        return False


def human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ["octets", "Ko", "Mo", "Go", "To"]:
        if size < 1024 or unit == "To":
            return f"{size:,.0f} {unit}" if unit == "octets" else f"{size:,.1f} {unit}"
        size /= 1024
    return f"{size:,.1f} To"


def prepare_output_path(output: Path | str, source: Path | str | None = None, extension: str | None = None) -> Path:
    """Valide et normalise un chemin de sortie ; refuse d'écraser la source."""
    out = Path(output)
    if extension:
        if out.suffix.lower() != extension.lower():
            out = out.with_suffix(extension)
    if source is not None:
        src = Path(source).resolve()
        if out.resolve() == src:
            raise ValidationError(
                "Sortie identique à la source",
                "Le fichier de sortie ne peut pas être le fichier source. Choisissez un nouveau nom.",
            )
    check_writable_directory(out.parent if str(out.parent) else Path("."))
    return out


def atomic_write(target: Path | str, writer) -> Path:
    """Écrit via un fichier temporaire puis renomme après validation.

    ``writer`` reçoit le chemin temporaire et doit y produire le fichier.
    """
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        writer(tmp_path)
        if not tmp_path.exists() or tmp_path.stat().st_size == 0:
            raise ValidationError("Fichier temporaire vide", "Le fichier produit est vide.")
        os.replace(tmp_path, target)  # renommage atomique
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return target


def safe_remove(path: Path | str) -> None:
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass
