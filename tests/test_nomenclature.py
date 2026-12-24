"""Tests du module Nomenclature exacte tout-en-un."""
from __future__ import annotations

from pathlib import Path

import fitz

from services import nomenclature_service as ns


def _make_invoice(path):
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((60, 80), "FACTURE N° F2026-0142", fontsize=20, fontname="hebo")
    page.insert_text((60, 115), "Date : 12/03/2026", fontsize=12)
    page.insert_text((60, 145), "Montant total : 2 450 000 FCFA", fontsize=12)
    doc.save(str(path))
    doc.close()
    return path


def test_button_label_respects_20_words():
    label = f"{ns.NOMENCLATURE_TITLE} : {ns.NOMENCLATURE_MODULES}"
    assert ns.word_count(label) <= 20


def test_exact_facts_and_short_nomenclature(tmp_path):
    src = _make_invoice(tmp_path / "facture.pdf")
    facts = ns.analyze_pdf(src)
    assert facts.doc_type == "FACTURE"
    assert facts.reference == "F2026-0142"
    assert facts.date_iso == "2026-03-12"
    assert facts.amounts == ["2 450 000 FCFA"]
    label, standard = ns.build_nomenclature(facts, src.name)
    assert ns.word_count(label) <= 20
    assert "FACTURE" in label and "F2026-0142" in label
    assert standard == "2026-03-12_FACTURE_F2026_0142"


def test_batch_normalizes_multiple_documents_without_overwrite(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    a = _make_invoice(src_dir / "a.pdf")
    b = _make_invoice(src_dir / "b.pdf")
    out = tmp_path / "out"
    opts = {
        "compress": False, "numbers": False, "pdfa": False,
        "summary": False, "export_markdown": False, "cover_page": True,
    }
    results = ns.normalize_batch([a, b], out, opts)
    assert len(results) == 2
    assert all(not r.error for r in results)
    assert results[0].standard_name != results[1].standard_name
    assert (out / "INDEX_NOMENCLATURE.md").exists()
    assert (out / "INDEX_NOMENCLATURE.json").exists()
    for r in results:
        assert ns.word_count(r.nomenclature) <= 20
        assert all(Path(p).exists() for p in r.outputs)
