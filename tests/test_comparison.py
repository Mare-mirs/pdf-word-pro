"""Tests comparaison de PDF (section 4.7)."""
from modules.comparison.comparison_service import compare_pdfs


def test_detect_modified_and_added(pdf_a, pdf_b):
    report = compare_pdfs(pdf_a, pdf_b)
    # B a une page ajoutée
    assert len(report.added) >= 1
    # au moins une page modifiée
    assert len(report.modified) >= 1
    # rapport lisible + avertissement non-fidélité parfaite
    text = report.to_text()
    assert "COMPARAISON" in text and "détecter parfaitement" in text


def test_same_file_rejected(pdf_a):
    import pytest
    from core.exceptions import ValidationError
    with pytest.raises(ValidationError):
        compare_pdfs(pdf_a, pdf_a)
