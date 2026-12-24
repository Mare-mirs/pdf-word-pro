"""Chargement différé des services lourds du centre d'outils.

Importer PyMuPDF, les bibliothèques OCR ou les convertisseurs peut prendre
plusieurs secondes. Le hub doit s'ouvrir instantanément : chaque service n'est
donc chargé qu'au premier appel réel (ouverture d'un outil / exécution).
"""
from __future__ import annotations

import importlib


class LazyModule:
    """Proxy de module : le vrai module est importé au premier attribut utilisé."""

    __slots__ = ("_name", "_module")

    def __init__(self, name: str):
        object.__setattr__(self, "_name", name)
        object.__setattr__(self, "_module", None)

    def _load(self):
        module = object.__getattribute__(self, "_module")
        if module is None:
            module = importlib.import_module(object.__getattribute__(self, "_name"))
            object.__setattr__(self, "_module", module)
        return module

    def __getattr__(self, attr: str):
        return getattr(self._load(), attr)

    def __repr__(self) -> str:
        return f"<LazyModule {object.__getattribute__(self, '_name')}>"
