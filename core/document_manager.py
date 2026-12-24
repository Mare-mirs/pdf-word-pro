"""Gestion des documents ouverts (une fenêtre unique, onglets par document)."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class DocumentType(Enum):
    PDF = "pdf"
    WORD = "word"
    IMAGE = "image"
    UNKNOWN = "unknown"


@dataclass
class OpenDocument:
    path: Path
    doc_type: DocumentType
    title: str = ""
    page_count: int = 0
    modified: bool = False
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.title:
            self.title = self.path.name


class DocumentManager:
    """Suit les documents ouverts dans la fenêtre principale."""

    def __init__(self):
        self._documents: dict[str, OpenDocument] = {}
        self.active_path: str | None = None

    @staticmethod
    def key(path: Path | str) -> str:
        return str(Path(path).resolve())

    def add(self, document: OpenDocument) -> OpenDocument:
        self._documents[self.key(document.path)] = document
        self.active_path = self.key(document.path)
        return document

    def remove(self, path: Path | str) -> None:
        k = self.key(path)
        self._documents.pop(k, None)
        if self.active_path == k:
            self.active_path = next(iter(self._documents), None)

    def get(self, path: Path | str) -> OpenDocument | None:
        return self._documents.get(self.key(path))

    def active(self) -> OpenDocument | None:
        return self._documents.get(self.active_path) if self.active_path else None

    def set_active(self, path: Path | str) -> None:
        k = self.key(path)
        if k in self._documents:
            self.active_path = k

    def all(self) -> list[OpenDocument]:
        return list(self._documents.values())

    def __len__(self) -> int:
        return len(self._documents)


def detect_type(path: Path | str) -> DocumentType:
    suffix = Path(path).suffix.lower()
    if suffix == ".pdf":
        return DocumentType.PDF
    if suffix in {".docx", ".doc"}:
        return DocumentType.WORD
    if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp"}:
        return DocumentType.IMAGE
    return DocumentType.UNKNOWN
