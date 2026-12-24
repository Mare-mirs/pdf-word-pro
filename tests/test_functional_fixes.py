"""Tests de régression des corrections fonctionnelles (caviardage, flux, plages, PDF chiffrés)."""
from __future__ import annotations

import ast
import inspect
from pathlib import Path
from types import SimpleNamespace

import pymupdf as fitz
import pytest

from core.exceptions import PDFProtectedError, ValidationError
from interface.home import ALL_TOOLS
from services import conversion_service, nomenclature_service as ns, ocr_service, pdf_service, workflow_service as wf


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _make_pdf(path: Path, lines: list[str], *, password: str | None = None, metadata: dict | None = None) -> Path:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    for i, line in enumerate(lines):
        page.insert_text((60, 80 + i * 24), line, fontsize=12)
    if metadata:
        doc.set_metadata(metadata)
    if password:
        doc.save(str(path), encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password)
    else:
        doc.save(str(path))
    doc.close()
    return path


def _make_scanned_pdf(path: Path, pages: int = 2) -> Path:
    """PDF sans texte sélectionnable (une image par page) pour déclencher l'OCR."""
    doc = fitz.open()
    for _ in range(pages):
        page = doc.new_page(width=595, height=842)
        pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 400, 400), False)
        pix.clear_with(255)
        page.insert_image(fitz.Rect(50, 50, 450, 450), stream=pix.tobytes("png"))
    doc.save(str(path))
    doc.close()
    return path


# ── 1. Caviardage automatique de la nomenclature ──────────────────────────────

def test_workflow_steps_redact_transmet_les_termes_et_ignore_champ_vide(caplog):
    steps, modules = ns._workflow_steps({
        "redact": True, "redact_terms": "SecretA; SecretB,  SecretA ",
        "compress": False, "numbers": False, "pdfa": False,
    })
    redact = [s for s in steps if s["kind"] == "redact"]
    assert len(redact) == 1
    assert redact[0]["params"]["terms"] == ["SecretA", "SecretB"]
    assert wf.WORKFLOW_ACTIONS["redact"]["label"] in modules

    steps_empty, modules_empty = ns._workflow_steps({"redact": True, "redact_terms": " ; , "})
    assert all(s["kind"] != "redact" for s in steps_empty)
    assert wf.WORKFLOW_ACTIONS["redact"]["label"] not in modules_empty


def test_nomenclature_redact_on_avec_termes_supprime_le_texte(tmp_path):
    src = _make_pdf(
        tmp_path / "facture.pdf",
        ["FACTURE N° F2026-0142", "Titulaire : SecretAlpha et SecretBeta", "Montant : 1 500 EUR"],
    )
    opts = {
        "compress": False, "numbers": False, "pdfa": False,
        "summary": False, "export_markdown": False, "cover_page": False,
        "redact": True, "redact_terms": "SecretAlpha; SecretBeta",
    }
    result = ns.normalize_one(src, tmp_path / "out", opts)
    assert not result.error
    assert wf.WORKFLOW_ACTIONS["redact"]["label"] in result.modules_applied
    out_pdf = next(Path(p) for p in result.outputs if Path(p).suffix == ".pdf")
    text = pdf_service.extract_text(out_pdf)
    assert "SecretAlpha" not in text and "SecretBeta" not in text
    assert "FACTURE" in text


def test_nomenclature_redact_off_et_sans_termes_sont_valides(tmp_path):
    src = _make_pdf(tmp_path / "facture.pdf", ["FACTURE N° F2026-0142", "Titulaire : SecretAlpha"])
    base = {
        "compress": False, "numbers": False, "pdfa": False,
        "summary": False, "export_markdown": False, "cover_page": False,
    }
    off = ns.normalize_one(src, tmp_path / "off", {**base, "redact": False, "redact_terms": "SecretAlpha"})
    assert not off.error
    assert wf.WORKFLOW_ACTIONS["redact"]["label"] not in off.modules_applied
    out_pdf = next(Path(p) for p in off.outputs if Path(p).suffix == ".pdf")
    assert "SecretAlpha" in pdf_service.extract_text(out_pdf)

    empty = ns.normalize_one(src, tmp_path / "empty", {**base, "redact": True, "redact_terms": ""})
    assert not empty.error
    assert wf.WORKFLOW_ACTIONS["redact"]["label"] not in empty.modules_applied
    out_pdf_empty = next(Path(p) for p in empty.outputs if Path(p).suffix == ".pdf")
    assert "SecretAlpha" in pdf_service.extract_text(out_pdf_empty)


def test_nomenclature_protect_produit_un_pdf_chiffre(tmp_path):
    src = _make_pdf(tmp_path / "facture.pdf", ["FACTURE N° F2026-0142", "Montant : 500 EUR"])
    opts = {
        "compress": False, "numbers": False, "pdfa": False,
        "summary": False, "export_markdown": False, "cover_page": False,
        "protect": True, "protect_password": "secret456",
    }
    result = ns.normalize_one(src, tmp_path / "out", opts)
    assert not result.error
    assert wf.WORKFLOW_ACTIONS["protect"]["label"] in result.modules_applied
    out_pdf = next(Path(p) for p in result.outputs if Path(p).suffix == ".pdf")
    with pytest.raises(PDFProtectedError):
        pdf_service.open_pdf(out_pdf)
    assert "FACTURE" in pdf_service.extract_text(out_pdf, "secret456")


def test_panel_nomenclature_champ_caviardage_et_validation(qapp, tmp_path, monkeypatch):
    from modules.nomenclature.panel import NomenclaturePanel
    from interface import dialogs

    panel = NomenclaturePanel()
    assert not panel.redact_terms.isEnabled()
    panel.checks["redact"].setChecked(True)
    assert panel.redact_terms.isEnabled()
    panel.checks["redact"].setChecked(False)
    assert not panel.redact_terms.isEnabled()

    src = _make_pdf(tmp_path / "doc.pdf", ["Document de test"])
    panel.add_paths([src])
    panel.out_edit.setText(str(tmp_path / "out"))
    panel.checks["redact"].setChecked(True)
    panel.redact_terms.setText("SecretA ; SecretB")
    assert panel._options()["redact_terms"] == "SecretA ; SecretB"
    assert ns.parse_redact_terms(panel._options()["redact_terms"]) == ["SecretA", "SecretB"]

    warnings: list[tuple] = []
    monkeypatch.setattr(dialogs, "warn", lambda parent, title, msg: warnings.append((title, msg)))
    panel.redact_terms.clear()
    panel.run()
    assert warnings and warnings[0][0] == "Textes à caviarder manquants"
    assert panel._task is None
    panel.shutdown()


# ── 2. Flux de travail : modèles et paramètres requis ─────────────────────────

def test_tous_les_presets_workflow_sont_executables(tmp_path):
    src = _make_pdf(
        tmp_path / "source.pdf",
        ["Facture de test avec une phrase suffisamment longue pour le résumé automatique local."],
    )
    for name, steps in wf.WORKFLOW_PRESETS.items():
        produced = wf.run_workflow(src, tmp_path / name.replace(" ", "_"), steps)
        assert produced, f"Le modèle « {name} » n'a produit aucun fichier"
        assert all(Path(p).exists() for p in produced)


def test_workflow_valide_mot_de_passe_et_termes_avant_execution(tmp_path):
    src = _make_pdf(tmp_path / "source.pdf", ["Texte public et SecretCaviarder"])

    with pytest.raises(ValidationError, match="(?i)mot de passe"):
        wf.Workflow.from_dict({"steps": [{"kind": "protect", "params": {"password": ""}}]})
    with pytest.raises(ValidationError, match="[Tt]exte"):
        wf.Workflow.from_dict({"steps": [{"kind": "redact", "params": {"terms": []}}]})
    with pytest.raises(ValidationError, match="(?i)mot de passe"):
        wf.run_workflow(src, tmp_path / "bad", [{"kind": "protect", "params": {"password": ""}}])

    produced = wf.run_workflow(
        src, tmp_path / "ok",
        [
            {"kind": "redact", "params": {"terms": ["SecretCaviarder"]}},
            {"kind": "protect", "params": {"password": "motdepasse123"}},
        ],
    )
    out = produced[-1]
    assert "SecretCaviarder" not in pdf_service.extract_text(out, "motdepasse123")
    assert "Texte public" in pdf_service.extract_text(out, "motdepasse123")
    with pytest.raises(PDFProtectedError):
        pdf_service.open_pdf(out)


# ── 3. Routage de l'accueil vers le déverrouillage ────────────────────────────

def test_accueil_et_routing_pointent_vers_unlock():
    keys = {key: title for key, title, _ in ALL_TOOLS}
    assert keys["unlock"] == "Déverrouiller PDF"
    assert "redact" not in keys

    src = (Path(__file__).resolve().parents[1] / "interface" / "main_window.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    routes = None
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "_ROUTES":
            routes = ast.literal_eval(node.value)
    assert routes is not None
    assert routes["unlock"][2] == "tools:unlock"
    assert routes["redact"][2] == "tools:unlock"


# ── 4. Plage de pages pour les PDF scannés (OCR → Word) ───────────────────────

def test_pdf_to_word_scanne_honore_la_plage_de_pages(tmp_path, monkeypatch):
    src = _make_scanned_pdf(tmp_path / "scan.pdf", pages=3)
    assert pdf_service.is_scanned_pdf(src)
    assert "pages" in inspect.signature(ocr_service.ocr_to_docx).parameters

    captured: dict = {}

    def fake_ocr_to_docx(source, output, **kwargs):
        captured.update(kwargs)
        from services.word_service import new_document
        out = Path(output)
        new_document(title="scan").save(str(out))
        return out, SimpleNamespace(warnings=[])

    monkeypatch.setattr(ocr_service, "ocr_language_available", lambda lang: True)
    monkeypatch.setattr(ocr_service, "ocr_to_docx", fake_ocr_to_docx)

    report = conversion_service.pdf_to_word(src, tmp_path / "sortie.docx", page_range=(2, 3))
    assert report.pages_processed == 2
    assert captured["pages"] == [1, 2]

    captured.clear()
    conversion_service.pdf_to_word(src, tmp_path / "une_page.docx", page_range=(1, 1))
    assert captured["pages"] == [0]


# ── 5. Panneau Audit & Sécurité : PDF chiffrés ────────────────────────────────

@pytest.fixture
def security_qapp(qapp, monkeypatch):
    from interface.premium_banner import PremiumGate
    monkeypatch.setattr(PremiumGate, "is_locked", lambda self: False)
    return qapp


def test_security_panel_ouvre_chiffre_et_nettoie_sans_erreur_brute(
    security_qapp, tmp_path, monkeypatch
):
    from interface import dialogs
    from modules.premium.security_panel import SecurityPanel
    from PySide6.QtWidgets import QInputDialog

    src = _make_pdf(
        tmp_path / " chiffré.pdf".strip(),
        ["Contact : jean.dupont@example.com"],
        password="bonpass",
        metadata={"author": "Auteur caché"},
    )
    panel = SecurityPanel()
    panel.set_source(str(src))
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("bonpass", True))
    monkeypatch.setattr(dialogs, "confirm_overwrite", lambda *a, **k: True)
    monkeypatch.setattr(dialogs, "info", lambda *a, **k: None)

    doc = panel._open_source_pdf()
    assert doc is not None
    doc.close()

    panel._clean_metadata()
    cleaned = Path(src).with_name(src.stem + "_clean_meta.pdf")
    assert cleaned.exists()
    # Le chiffrement d'origine est préservé.
    with pytest.raises(PDFProtectedError):
        pdf_service.open_pdf(cleaned)
    clean_doc = pdf_service.open_pdf(cleaned, "bonpass")
    try:
        assert not (clean_doc.metadata or {}).get("author")
        assert "jean.dupont@example.com" in pdf_service.extract_text(cleaned, "bonpass")
    finally:
        clean_doc.close()

    # Rédaction effective sur un PDF chiffré, sans exception PyMuPDF.
    report = SecurityPanel._redact_job(
        lambda p, m: None, lambda: None,
        src=str(src), out=str(tmp_path / "redacte.pdf"),
        pat_list=[(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b", "Adresses email")],
        password="bonpass",
    )
    assert "Occurrences rédactées : 1" in report
    out = tmp_path / "redacte.pdf"
    with pytest.raises(PDFProtectedError):
        pdf_service.open_pdf(out)
    assert "jean.dupont@example.com" not in pdf_service.extract_text(out, "bonpass")


def test_security_panel_mauvais_mot_de_passe_affiche_un_message_propre(
    security_qapp, tmp_path, monkeypatch
):
    from interface import dialogs
    from modules.premium.security_panel import SecurityPanel
    from PySide6.QtWidgets import QInputDialog

    src = _make_pdf(tmp_path / "verrouille.pdf", ["Texte"], password="bonpass")
    panel = SecurityPanel()
    panel.set_source(str(src))
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("mauvais", True))
    warns: list[tuple] = []
    monkeypatch.setattr(dialogs, "warn", lambda parent, title, msg: warns.append((title, msg)))

    assert panel._open_source_pdf() is None
    assert warns and warns[-1][0] == "PDF protégé"
    assert "incorrect" in warns[-1][1].lower()

    with pytest.raises(ValidationError, match="(?i)mot de passe incorrect"):
        SecurityPanel._redact_job(
            lambda p, m: None, lambda: None,
            src=str(src), out=str(tmp_path / "nope.pdf"),
            pat_list=[], password="mauvais",
        )
