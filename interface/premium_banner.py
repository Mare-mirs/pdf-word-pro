"""Bannière Premium — affichée en haut des fonctionnalités réservées au Pro.

Deux variantes
──────────────
  PremiumBanner       : bandeau compact intégré dans une page d'opération
  PremiumGate         : overlay pleine largeur bloquant l'accès (feature lockée)

Usage
─────
  # Dans un outil qui nécessite Premium :
  from interface.premium_banner import PremiumGate
  gate = PremiumGate("Traitement par lots", parent=self)
  if gate.is_locked():
      layout.addWidget(gate)
      return

  # Bannière non bloquante (rappel discret) :
  from interface.premium_banner import PremiumBanner
  layout.insertWidget(0, PremiumBanner("Comparaison avancée"))
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from core.license import license_info

_FONT = "Times New Roman"


# ─────────────────────────────────────────────────────────────────────────────
# Bannière compacte (non bloquante)
# ─────────────────────────────────────────────────────────────────────────────

class PremiumBanner(QFrame):
    """Bandeau jaune doré discret rappelant que la fonctionnalité est Pro."""

    upgrade_clicked = Signal()

    def __init__(self, feature_name: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("premiumBanner")
        self.setFixedHeight(44)
        self.setStyleSheet(
            "QFrame#premiumBanner {"
            "  background: #fef9c3;"
            "  border-left: 4px solid #fcd116;"
            "  border-radius: 0px;"
            "}"
        )

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 14, 0)
        lay.setSpacing(10)

        star = QLabel("✦")
        star.setStyleSheet(
            f"color: #b45309; font-size: 14pt; background: transparent; font-family: '{_FONT}';"
        )
        lay.addWidget(star)

        info = license_info()
        if info.is_free:
            msg = (f"<b>{feature_name}</b> est disponible en version Pro. " if feature_name else "")
            ops = info.daily_ops
            from core.license import FREE_DAILY_OPS
            from datetime import date
            today = date.today().isoformat()
            count = ops if info.ops_date == today else 0
            msg += f"Mode Gratuit : {count}/{FREE_DAILY_OPS} opérations utilisées aujourd'hui."
        else:
            msg = f"✦  Fonctionnalité Pro active — {info.tier_label} jusqu'au {info.expiry}"

        lbl = QLabel(msg)
        lbl.setWordWrap(False)
        lbl.setStyleSheet(
            f"color: #78350f; font-family: '{_FONT}'; font-size: 10pt; background: transparent;"
        )
        lay.addWidget(lbl, 1)

        if info.is_free:
            btn = QPushButton("✦  Passer en Pro")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(28)
            btn.setStyleSheet(
                "background: #0f4d2e; color: #ffffff; border-radius: 6px;"
                f"padding: 2px 14px; font-family: '{_FONT}'; font-size: 10pt; font-weight: bold;"
            )
            btn.clicked.connect(self._open_upgrade)
            lay.addWidget(btn)

    def _open_upgrade(self):
        from interface.premium_dialog import show_premium_dialog
        show_premium_dialog(self.window())
        self.upgrade_clicked.emit()


# ─────────────────────────────────────────────────────────────────────────────
# Verrou Premium (bloquant)
# ─────────────────────────────────────────────────────────────────────────────

class PremiumGate(QWidget):
    """Overlay pleine largeur affiché à la place d'un outil réservé au Pro.

    Usage type
    ──────────
      gate = PremiumGate("Traitement par lots")
      if gate.is_locked():
          layout.addWidget(gate)
          return          # on n'ajoute pas le vrai contenu
      # sinon ajouter le vrai contenu normalement
    """

    unlock_requested = Signal()

    def __init__(self, feature_name: str, description: str = "", parent=None):
        super().__init__(parent)
        self._feature  = feature_name
        self._locked   = not license_info().can_use_premium()
        if not self._locked:
            return   # rien à afficher

        root = QVBoxLayout(self)
        root.setAlignment(Qt.AlignCenter)
        root.setContentsMargins(40, 40, 40, 40)
        root.setSpacing(20)

        # Icône cadenas
        lock_lbl = QLabel("🔒")
        lock_lbl.setAlignment(Qt.AlignCenter)
        lock_lbl.setStyleSheet("font-size: 48pt; background: transparent;")
        root.addWidget(lock_lbl)

        # Titre
        title = QLabel(f"✦  {feature_name}")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet(
            f"color: #0f4d2e; font-family: '{_FONT}'; font-size: 20pt; font-weight: bold;"
            "background: transparent;"
        )
        root.addWidget(title)

        # Sous-titre
        sub_text = description or (
            f"<b>{feature_name}</b> est exclusivement disponible dans la version Pro.<br>"
            "Passez en Pro pour débloquer cette fonctionnalité et toutes les autres "
            "fonctionnalités avancées, sans limite d'utilisation."
        )
        sub = QLabel(sub_text)
        sub.setAlignment(Qt.AlignCenter)
        sub.setWordWrap(True)
        sub.setTextFormat(Qt.RichText)
        sub.setStyleSheet(
            f"color: #475569; font-family: '{_FONT}'; font-size: 12pt; background: transparent;"
        )
        sub.setMaximumWidth(560)
        root.addWidget(sub)

        # Liste des avantages Pro
        perks = [
            "✅  Opérations illimitées — aucune limite quotidienne",
            "✅  Traitement par lots de documents",
            "✅  Analyse et statistiques avancées",
            "✅  Comparaison visuelle haute fidélité",
            "✅  Export multi-formats simultané",
            "✅  Sans filigrane « Essai »",
            "✅  Support prioritaire par email",
        ]
        perks_frame = QFrame()
        perks_frame.setStyleSheet(
            "background: #f0f9f4; border: 1px solid #d5e0d7; border-radius: 10px;"
        )
        perks_lay = QVBoxLayout(perks_frame)
        perks_lay.setContentsMargins(20, 14, 20, 14)
        perks_lay.setSpacing(6)
        for perk in perks:
            pl = QLabel(perk)
            pl.setStyleSheet(
                f"color: #1d2b22; font-family: '{_FONT}'; font-size: 10pt; background: transparent;"
            )
            perks_lay.addWidget(pl)
        root.addWidget(perks_frame, 0, Qt.AlignCenter)
        perks_frame.setMaximumWidth(420)

        # Boutons CTA
        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)
        btn_row.setAlignment(Qt.AlignCenter)

        upgrade_btn = QPushButton("✦  Passer en Pro maintenant")
        upgrade_btn.setCursor(Qt.PointingHandCursor)
        upgrade_btn.setFixedHeight(46)
        upgrade_btn.setMinimumWidth(240)
        upgrade_btn.setStyleSheet(
            "background: #0f4d2e; color: #ffffff; border-radius: 10px;"
            f"font-family: '{_FONT}'; font-size: 13pt; font-weight: bold;"
        )
        upgrade_btn.clicked.connect(self._open_upgrade)
        btn_row.addWidget(upgrade_btn)

        key_btn = QPushButton("🔑  J'ai une clé de licence")
        key_btn.setCursor(Qt.PointingHandCursor)
        key_btn.setFixedHeight(46)
        key_btn.setMinimumWidth(200)
        key_btn.setStyleSheet(
            "background: #ffffff; color: #0f4d2e; border: 2px solid #0f4d2e;"
            f"border-radius: 10px; font-family: '{_FONT}'; font-size: 12pt;"
        )
        key_btn.clicked.connect(self._activate_key)
        btn_row.addWidget(key_btn)

        root.addLayout(btn_row)

        # Note prix
        price_note = QLabel("À partir de 4 900 FCFA / mois · Annulation à tout moment")
        price_note.setAlignment(Qt.AlignCenter)
        price_note.setStyleSheet(
            f"color: #94a3b8; font-family: '{_FONT}'; font-size: 9pt; background: transparent;"
        )
        root.addWidget(price_note)

    def is_locked(self) -> bool:
        """True si l'accès est bloqué (niveau Free ou licence expirée)."""
        return self._locked

    def _open_upgrade(self):
        from interface.premium_dialog import show_premium_dialog
        show_premium_dialog(self.window(), start_tab=0)
        self.unlock_requested.emit()

    def _activate_key(self):
        from interface.premium_dialog import show_premium_dialog
        show_premium_dialog(self.window(), start_tab=1)
        self.unlock_requested.emit()


# ─────────────────────────────────────────────────────────────────────────────
# Décorateur utilitaire pour les méthodes d'outils
# ─────────────────────────────────────────────────────────────────────────────

def require_premium_or_warn(parent_widget, feature_name: str) -> bool:
    """Vérifie la licence et affiche le dialogue si besoin.

    Retourne True si l'opération peut continuer, False sinon.
    """
    info = license_info()
    ok, msg = info.can_perform_operation()
    if not ok:
        from interface.premium_dialog import show_premium_dialog
        from interface import dialogs
        dialogs.warn(parent_widget, f"✦ {feature_name} — Limite atteinte", msg)
        show_premium_dialog(parent_widget.window() if parent_widget else None)
        return False
    # Enregistrer l'opération
    get_license_manager().record_operation()
    return True


def get_license_manager():
    from core.license import get_license_manager as _glm
    return _glm()
