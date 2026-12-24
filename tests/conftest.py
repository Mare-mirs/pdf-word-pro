"""Fixtures : exemples de fichiers de test non confidentiels générés à la volée."""
from __future__ import annotations

import pymupdf as fitz
import pytest


def make_pdf(path, pages: list[str], title: str = "test"):
    doc = fitz.open()
    for text in pages:
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), text, fontsize=12)
    doc.set_metadata({"title": title})
    doc.save(str(path))
    doc.close()
    return str(path)


@pytest.fixture
def pdf_a(tmp_path):
    return make_pdf(tmp_path / "a.pdf", ["Page un", "Page deux", "Page trois"], title="A")


@pytest.fixture
def pdf_b(tmp_path):
    return make_pdf(tmp_path / "b.pdf", ["Page un", "Page deux modifiée", "Page trois", "Page quatre ajoutée"], title="B")


@pytest.fixture
def simple_pdf(tmp_path):
    return make_pdf(tmp_path / "simple.pdf", ["Bonjour le monde", "Deuxième page"], title="simple")
