"""Tests des thèmes de l'interface (couleurs, polices, normalisation)."""
from interface.themes import (
    PALETTES, THEME_LABELS, THEME_ORDER, build_stylesheet, normalize_theme, theme_font,
)


def test_theme_order_and_labels_are_consistent():
    assert THEME_ORDER == ["clair", "sombre", "signature"]
    assert set(THEME_ORDER) == set(PALETTES) == set(THEME_LABELS)


def test_normalize_theme_accepte_les_anciens_noms():
    assert normalize_theme("bleu") == "clair"
    assert normalize_theme("dark") == "sombre"
    assert normalize_theme("inconnu") == "clair"
    assert normalize_theme(None) == "clair"
    assert normalize_theme("Signature") == "signature"


def test_build_stylesheet_contient_les_couleurs_du_theme():
    for key in THEME_ORDER:
        qss = build_stylesheet(key)
        assert qss.strip()
        assert PALETTES[key]["accent"] in qss
        assert PALETTES[key]["bg"] in qss
        # Aucune icône : la feuille de style ne référence aucune image.
        assert "url(" not in qss


def test_theme_font():
    assert theme_font("signature") == "Georgia"
    assert theme_font("clair") == "Segoe UI"
    assert theme_font("sombre") == "Segoe UI"
