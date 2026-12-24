"""Tests configuration / préférences / fichiers."""
from config.settings import MENUS, NAV_ITEMS, TOOLBAR_ITEMS, Preferences

from core.file_manager import human_size, prepare_output_path


def test_menu_names_match_spec():
    assert MENUS == ["Fichier", "Documents", "Conversion", "Outils", "Comparaison", "Paramètres", "Aide"]


def test_toolbar_names_match_spec():
    assert TOOLBAR_ITEMS == ["Ouvrir PDF", "Ouvrir Word", "Outils PDF", "Fusionner", "Convertir",
                             "Gérer les pages", "Rechercher", "Comparer", "OCR", "Préférences"]


def test_nav_items():
    for item in ["Accueil", "Outils PDF", "Conversion PDF ↔ Word", "OCR (Scan)", "Comparaison", "Paramètres"]:
        assert item in NAV_ITEMS


def test_preferences_roundtrip(tmp_path):
    p = tmp_path / "preferences.json"
    prefs = Preferences(ocr_language="eng", confirm_overwrite=False)
    prefs.save(p)
    loaded = Preferences.load(p)
    assert loaded.ocr_language == "eng" and loaded.confirm_overwrite is False


def test_preferences_load_missing(tmp_path):
    prefs = Preferences.load(tmp_path / "nope.json")
    assert isinstance(prefs, Preferences)


def test_human_size():
    assert human_size(0) == "0 octets"
    assert human_size(1024).endswith("Ko")


def test_prepare_output_rejects_source(tmp_path):
    src = tmp_path / "a.pdf"; src.write_bytes(b"%PDF-1.4")
    import pytest
    from core.exceptions import ValidationError
    with pytest.raises(ValidationError):
        prepare_output_path(src, source=src, extension=".pdf")
