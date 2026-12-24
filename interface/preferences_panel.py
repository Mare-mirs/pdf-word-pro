"""Panneau Paramètres / Préférences (persistées dans config/preferences.json)."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from config.settings import OCR_LANGUAGES, Preferences
from interface import dialogs
from interface.themes import (
    THEME_DESCRIPTIONS, THEME_LABELS, THEME_ORDER, normalize_theme,
)
from services import diagnostics_service


class PreferencesPanel(QWidget):
    preferences_saved = Signal()
    theme_changed = Signal(str)

    def __init__(self, preferences: Preferences | None = None, parent=None):
        super().__init__(parent)
        self.preferences = preferences or Preferences.load()

        root = QVBoxLayout(self); root.setContentsMargins(14, 14, 14, 14); root.setSpacing(10)
        title = QLabel("Paramètres"); title.setObjectName("panelTitle"); root.addWidget(title)

        box = QGroupBox("Préférences"); layout = QVBoxLayout(box)

        lang_row = QHBoxLayout(); lang_row.addWidget(QLabel("Langue OCR par défaut :"))
        self.ocr_lang = QComboBox()
        for code, label in OCR_LANGUAGES:
            self.ocr_lang.addItem(f"{label} ({code})", code)
        self._select(self.ocr_lang, self.preferences.ocr_language)
        lang_row.addWidget(self.ocr_lang); lang_row.addStretch(1); layout.addLayout(lang_row)

        out_row = QHBoxLayout(); out_row.addWidget(QLabel("Dossier de sortie par défaut :"))
        self.output_dir = QLineEdit(self.preferences.default_output_dir)
        btn = QPushButton("…"); btn.clicked.connect(self._choose_dir); btn.setMaximumWidth(36)
        out_row.addWidget(self.output_dir, 1); out_row.addWidget(btn); layout.addLayout(out_row)

        self.confirm_overwrite = QCheckBox("Demander confirmation avant de remplacer un fichier")
        self.confirm_overwrite.setChecked(self.preferences.confirm_overwrite); layout.addWidget(self.confirm_overwrite)
        self.confirm_destructive = QCheckBox("Demander confirmation avant toute suppression / opération irréversible")
        self.confirm_destructive.setChecked(self.preferences.confirm_destructive); layout.addWidget(self.confirm_destructive)

        zoom_row = QHBoxLayout(); zoom_row.addWidget(QLabel("Pas de zoom :"))
        self.zoom_step = QDoubleSpinBox(); self.zoom_step.setRange(1.05, 2.0); self.zoom_step.setSingleStep(0.05)
        self.zoom_step.setValue(self.preferences.zoom_step); zoom_row.addWidget(self.zoom_step); zoom_row.addStretch(1); layout.addLayout(zoom_row)

        theme_row = QHBoxLayout(); theme_row.addWidget(QLabel("Thème de l'interface :"))
        self.theme = QComboBox()
        for key in THEME_ORDER:
            self.theme.addItem(THEME_LABELS[key], key)
            self.theme.setItemData(
                self.theme.count() - 1,
                THEME_DESCRIPTIONS.get(key, ""),
                Qt.ToolTipRole,
            )
        self._select(self.theme, normalize_theme(self.preferences.theme))
        self.theme.currentIndexChanged.connect(lambda _i: self.theme_changed.emit(self.theme.currentData()))
        theme_row.addWidget(self.theme); theme_row.addStretch(1); layout.addLayout(theme_row)

        root.addWidget(box)

        diag_box = QGroupBox("Diagnostic des composants")
        diag_layout = QVBoxLayout(diag_box)
        diag_help = QLabel(
            "Vérifie localement les moteurs disponibles : PDF, Office, OCR, "
            "traduction, numérisation. Aucune donnée n'est envoyée."
        )
        diag_help.setWordWrap(True); diag_help.setObjectName("muted")
        diag_layout.addWidget(diag_help)
        self.diagnostics = QPlainTextEdit()
        self.diagnostics.setReadOnly(True)
        self.diagnostics.setPlaceholderText("Cliquez sur « Vérifier les composants » pour afficher l'état des moteurs.")
        self.diagnostics.setMinimumHeight(150)
        diag_layout.addWidget(self.diagnostics)
        diag_btn = QPushButton("Vérifier les composants")
        diag_btn.clicked.connect(self.run_diagnostics)
        diag_layout.addWidget(diag_btn)
        root.addWidget(diag_box)

        save = QPushButton("Enregistrer les préférences"); save.setObjectName("primaryButton"); save.clicked.connect(self.save)
        root.addWidget(save); root.addStretch(1)

    def run_diagnostics(self) -> None:
        """Affiche l'état des dépendances locales sans quitter l'application."""
        self.diagnostics.setPlainText("Vérification en cours…")
        try:
            self.diagnostics.setPlainText(diagnostics_service.as_text())
        except Exception as exc:  # noqa: BLE001
            self.diagnostics.setPlainText(f"Diagnostic impossible : {exc}")

    def _select(self, combo: QComboBox, value: str):
        idx = combo.findData(value)
        if idx >= 0: combo.setCurrentIndex(idx)

    def set_theme(self, name: str) -> None:
        """Synchronise le sélecteur sans réémettre le signal."""
        idx = self.theme.findData(normalize_theme(name))
        if idx >= 0 and idx != self.theme.currentIndex():
            self.theme.blockSignals(True)
            self.theme.setCurrentIndex(idx)
            self.theme.blockSignals(False)

    def _choose_dir(self):
        d = dialogs.choose_output_dir(self, "Dossier de sortie par défaut")
        if d: self.output_dir.setText(d)

    def save(self):
        self.preferences.ocr_language = self.ocr_lang.currentData()
        self.preferences.default_output_dir = self.output_dir.text().strip()
        self.preferences.confirm_overwrite = self.confirm_overwrite.isChecked()
        self.preferences.confirm_destructive = self.confirm_destructive.isChecked()
        self.preferences.zoom_step = self.zoom_step.value()
        self.preferences.theme = normalize_theme(self.theme.currentData())
        self.preferences.save()
        self.preferences_saved.emit()
        dialogs.info(self, "Préférences", "Préférences enregistrées.")
