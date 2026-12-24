"""Tests des thèmes de l'interface (couleurs, polices, normalisation)."""
from interface.themes import (
    PALETTES, THEME_LABELS, THEME_ORDER, build_stylesheet, normalize_theme, theme_font,
)


def test_theme_order_and_labels_are_consistent():
    assert THEME_ORDER == ["classique", "moderne", "festif"]
    assert set(THEME_ORDER) == set(PALETTES) == set(THEME_LABELS)


def test_normalize_theme_accepte_les_anciens_noms():
    assert normalize_theme("bleu") == "classique"
    assert normalize_theme("clair") == "moderne"
    assert normalize_theme("sombre") == "classique"
    assert normalize_theme("dark") == "classique"
    assert normalize_theme("inconnu") == "classique"
    assert normalize_theme(None) == "classique"
    assert normalize_theme("Signature") == "classique"


def test_build_stylesheet_contient_les_couleurs_du_theme():
    for key in THEME_ORDER:
        qss = build_stylesheet(key)
        assert qss.strip()
        assert PALETTES[key]["accent"] in qss
        assert PALETTES[key]["bg"] in qss
        # Aucune icône : la feuille de style ne référence aucune image.
        assert "url(" not in qss


def test_theme_font():
    assert theme_font("signature") == "Times New Roman"
    assert theme_font("classique") == "Times New Roman"
    assert theme_font("moderne") == "Times New Roman"
    assert theme_font("festif") == "Times New Roman"
