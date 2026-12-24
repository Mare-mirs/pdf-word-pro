"""Tests fusion / gestion des pages / vérification de sortie."""
from pathlib import Path

import pytest

from core.exceptions import ValidationError
from services import pdf_service


def test_open_and_info(simple_pdf):
    info = pdf_service.document_info(simple_pdf)
    assert info.page_count == 2
    assert info.name == "simple.pdf"
    assert info.size_bytes > 0
    assert info.pages[0].width > 0


def test_search(simple_pdf):
    hits = pdf_service.search_text(simple_pdf, "monde")
    assert len(hits) == 1 and hits[0].page_index == 0


def test_merge_order_and_verify(pdf_a, pdf_b, tmp_path):
    out = tmp_path / "merged.pdf"
    result = pdf_service.merge_pdfs([pdf_b, pdf_a], out)
    assert result.exists()
    # ordre respecté : B (4 pages) puis A (3 pages) = 7
    assert pdf_service.page_count(result) == 7
    texts = pdf_service.extract_page_texts(result)
    assert "ajoutée" in texts[3] or "ajout" in texts[3].lower()
    # source préservée
    assert pdf_service.page_count(pdf_a) == 3


def test_merge_requires_source_not_output(pdf_a):
    with pytest.raises(ValidationError):
        pdf_service.merge_pdfs([pdf_a], pdf_a)


def test_extract_pages(pdf_a, tmp_path):
    out = pdf_service.extract_pages(pdf_a, [0, 2], tmp_path / "ex.pdf")
    assert pdf_service.page_count(out) == 2
    assert pdf_service.page_count(pdf_a) == 3  # source intacte


def test_delete_pages_confirmation_is_caller_responsibility(pdf_a, tmp_path):
    out = pdf_service.delete_pages(pdf_a, [1], tmp_path / "del.pdf")
    assert pdf_service.page_count(out) == 2
    assert pdf_service.page_count(pdf_a) == 3


def test_cannot_delete_all_pages(pdf_a, tmp_path):
    with pytest.raises(ValidationError):
        pdf_service.delete_pages(pdf_a, [0, 1, 2], tmp_path / "x.pdf")


def test_rotate(pdf_a, tmp_path):
    out = pdf_service.rotate_pages(pdf_a, [0], 90, tmp_path / "rot.pdf")
    info = pdf_service.document_info(out)
    assert info.pages[0].rotation == 90
    assert info.pages[1].rotation == 0


def test_reorder(pdf_a, tmp_path):
    out = pdf_service.reorder_pages(pdf_a, [2, 0, 1], tmp_path / "re.pdf")
    texts = pdf_service.extract_page_texts(out)
    assert texts[0].startswith("Page trois")


def test_reorder_must_be_permutation(pdf_a, tmp_path):
    with pytest.raises(ValidationError):
        pdf_service.reorder_pages(pdf_a, [0, 1], tmp_path / "x.pdf")


def test_split_by_ranges(pdf_b, tmp_path):
    outs = pdf_service.split_pdf_by_ranges_string(pdf_b, ["1-2", "3-4"], tmp_path, name_prefix="part")
    assert len(outs) == 2
    assert pdf_service.page_count(outs[0]) == 2 and pdf_service.page_count(outs[1]) == 2


def test_split_every(simple_pdf, tmp_path):
    outs = pdf_service.split_pdf_every(simple_pdf, 1, tmp_path, name_prefix="p")
    assert len(outs) == 2 and pdf_service.page_count(outs[0]) == 1


def test_source_not_modified(pdf_a, tmp_path):
    before = Path(pdf_a).read_bytes()
    pdf_service.rotate_pages(pdf_a, [0], 180, tmp_path / "o.pdf")
    pdf_service.delete_pages(pdf_a, [0], tmp_path / "o2.pdf")
    assert Path(pdf_a).read_bytes() == before
