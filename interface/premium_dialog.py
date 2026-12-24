"""Dialogue Premium — plans tarifaires, paiement, activation de clé.

Structure
─────────
  PremiumDialog          : fenêtre principale (3 onglets)
    ├── _PlansTab        : grille des plans avec cartes colorées
    ├── _ActivateTab     : saisie et activation d'une clé existante
    └── _AccountTab      : informations sur la licence active + déconnexion

Usage
─────
  from interface.premium_dialog import PremiumDialog
  dlg = PremiumDialog(parent=self)
  dlg.exec()
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QFrame, QGridLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QScrollArea, QSizePolicy, QTabWidget, QVBoxLayout, QWidget,
)

from core.license import (
    TIER_COLORS, TIER_LABELS, LicenseInfo,
    get_license_manager, is_valid_email, license_info,
)
from services.payment_service import (
    PLANS, Plan, open_payment_portal,
)

_FONT = "Times New Roman"


# ─────────────────────────────────────────────────────────────────────────────
# Carte de plan
# ─────────────────────────────────────────────────────────────────────────────

class _PlanCard(QFrame):
    """Carte visuelle d'un plan tarifaire."""

    upgrade_requested = Signal(str)   # plan_id

    _TIER_BG = {
        "free":       "#f1f5f9",
        "pro":        "#0f4d2e",
        "enterprise": "#4c1d95",
    }
    _TIER_FG = {
        "free":       "#1d2b22",
        "pro":        "#ffffff",
        "enterprise": "#ffffff",
    }

    def __init__(self, plan: Plan, current_tier: str, currency: str = "XAF", parent=None):
        super().__init__(parent)
        self._plan = plan
        self._currency = currency
        self.setObjectName("planCard")
        self.setFrameShape(QFrame.StyledPanel)

        bg  = self._TIER_BG.get(plan.tier, "#f1f5f9")
        fg  = self._TIER_FG.get(plan.tier, "#1d2b22")
        border = "#e2e8f0" if plan.tier == "free" else bg

        self.setStyleSheet(f"""
            QFrame#planCard {{
                background: {bg};
                border: 2px solid {border};
                border-radius: 14px;
            }}
        """)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(10)

        # Badge
        if plan.badge:
            badge_lbl = QLabel(plan.badge)
            badge_lbl.setAlignment(Qt.AlignCenter)
            badge_lbl.setStyleSheet(
                f"background: {'#f39c12' if plan.badge == 'POPULAIRE' else '#e05252'};"
                "color: #ffffff; border-radius: 6px; padding: 3px 10px;"
                f"font-family: '{_FONT}'; font-size: 9pt; font-weight: bold;"
            )
            root.addWidget(badge_lbl)

        # Nom du plan
        name_lbl = QLabel(plan.name)
        name_lbl.setStyleSheet(
            f"color: {fg}; font-family: '{_FONT}'; font-size: 16pt; font-weight: bold;"
            "background: transparent;"
        )
        root.addWidget(name_lbl)

        # Prix
        if currency == "EUR":
            price_str = plan.price_label_eur
        elif currency == "USD":
            price_str = f"${plan.price_usd:.2f}"
        else:
            price_str = plan.price_label_xaf
        billing_lbl = plan.billing_label

        price_row = QHBoxLayout()
        price_lbl = QLabel(price_str)
        price_lbl.setStyleSheet(
            f"color: {fg}; font-family: '{_FONT}'; font-size: 22pt; font-weight: bold;"
            "background: transparent;"
        )
        price_row.addWidget(price_lbl)
        if billing_lbl:
            unit_lbl = QLabel(billing_lbl)
            unit_lbl.setStyleSheet(
                f"color: {'rgba(255,255,255,0.7)' if fg == '#ffffff' else '#64748b'};"
                f"font-family: '{_FONT}'; font-size: 10pt; background: transparent;"
            )
            unit_lbl.setAlignment(Qt.AlignBottom)
            price_row.addWidget(unit_lbl)
        price_row.addStretch(1)
        root.addLayout(price_row)

        # Économie annuelle
        savings = plan.savings_vs_monthly
        if savings:
            sav_lbl = QLabel(f"💰  {savings}")
            sav_lbl.setStyleSheet(
                "color: #fcd116; font-family: '{}'; font-size: 9pt;"
                "background: transparent;".format(_FONT)
            )
            root.addWidget(sav_lbl)

        # Description
        desc_lbl = QLabel(plan.description)
        desc_lbl.setWordWrap(True)
        desc_lbl.setStyleSheet(
            f"color: {'rgba(255,255,255,0.80)' if fg == '#ffffff' else '#64748b'};"
            f"font-family: '{_FONT}'; font-size: 10pt; background: transparent;"
        )
        root.addWidget(desc_lbl)

        # Séparateur
        sep = QFrame(); sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet(
            f"background: {'rgba(255,255,255,0.20)' if fg=='#ffffff' else '#e2e8f0'};"
            "border: none;"
        )
        root.addWidget(sep)

        # Fonctionnalités
        for feat in plan.features[:8]:   # max 8 lignes pour compacité
            icon = "✅" if feat.included else "✗"
            color = fg if feat.included else ("rgba(255,255,255,0.35)" if fg == "#ffffff" else "#94a3b8")
            note = f" <small>({feat.note})</small>" if feat.note else ""
            line = QLabel(f"{icon}  {feat.label}{note}")
            line.setStyleSheet(
                f"color: {color}; font-family: '{_FONT}'; font-size: 9pt; background: transparent;"
            )
            root.addWidget(line)

        root.addStretch(1)

        # Bouton CTA
        is_current = (plan.tier == current_tier and plan.tier == "free") or (
            plan.tier == current_tier and plan.tier != "free")
        if is_current:
            cta = QPushButton("✓  Plan actuel")
            cta.setEnabled(False)
            cta.setStyleSheet(
                f"background: rgba(255,255,255,0.15); color: {fg}; border-radius: 8px;"
                f"padding: 10px; font-family: '{_FONT}'; font-size: 11pt; font-weight: bold;"
            )
        elif plan.tier == "free":
            cta = QPushButton("Rester en Gratuit")
            cta.setStyleSheet(
                f"background: #e2e8f0; color: #475569; border-radius: 8px;"
                f"padding: 10px; font-family: '{_FONT}'; font-size: 11pt;"
            )
            cta.clicked.connect(lambda: None)
        else:
            cta_label = "Passer au Pro" if plan.tier == "pro" else "Contacter l'équipe"
            cta = QPushButton(f"✦  {cta_label}")
            cta.setCursor(Qt.PointingHandCursor)
            cta.setStyleSheet(
                "background: #fcd116; color: #0f4d2e; border-radius: 8px;"
                f"padding: 10px; font-family: '{_FONT}'; font-size: 11pt; font-weight: bold;"
            )
            pid = plan.id
            cta.clicked.connect(lambda _=False, p=pid: self.upgrade_requested.emit(p))
        root.addWidget(cta)


# ─────────────────────────────────────────────────────────────────────────────
# Onglet Plans
# ─────────────────────────────────────────────────────────────────────────────

class _PlansTab(QWidget):
    upgrade_requested = Signal(str)

    def __init__(self, currency: str = "XAF", parent=None):
        super().__init__(parent)
        self._currency = currency
        self._build()

    def _build(self):
        info = license_info()
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # En-tête
        header = QLabel("Choisissez votre plan")
        header.setStyleSheet(
            f"font-family: '{_FONT}'; font-size: 18pt; font-weight: bold; color: #0f4d2e;"
        )
        root.addWidget(header)

        sub = QLabel(
            "Le traitement des documents est 100 % local. La commande et le paiement "
            "sont manuels : la vérification et l'émission de la clé sont effectuées par le vendeur."
        )
        sub.setWordWrap(True)
        sub.setStyleSheet(f"color: #64748b; font-family: '{_FONT}'; font-size: 10pt;")
        root.addWidget(sub)

        # Sélecteur de devise
        cur_row = QHBoxLayout()
        cur_row.addWidget(QLabel("Devise :"))
        self._cur_combo = QComboBox()
        self._cur_combo.addItems(["FCFA (XAF)", "Euro (EUR)", "Dollar (USD)"])
        self._cur_combo.currentIndexChanged.connect(self._on_currency_changed)
        cur_row.addWidget(self._cur_combo)
        cur_row.addStretch(1)
        root.addLayout(cur_row)

        # Scroll + grille de cartes
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        cards_widget = QWidget()
        self._grid = QGridLayout(cards_widget)
        self._grid.setSpacing(14)
        self._refresh_cards(info.tier)
        scroll.setWidget(cards_widget)
        root.addWidget(scroll, 1)

    def _refresh_cards(self, current_tier: str):
        # Vider la grille
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        cur_map = {"FCFA (XAF)": "XAF", "Euro (EUR)": "EUR", "Dollar (USD)": "USD"}
        currency = cur_map.get(self._cur_combo.currentText(), "XAF")
        for col, plan in enumerate(PLANS):
            card = _PlanCard(plan, current_tier, currency)
            card.upgrade_requested.connect(self.upgrade_requested.emit)
            self._grid.addWidget(card, 0, col)
        for col in range(len(PLANS)):
            self._grid.setColumnStretch(col, 1)

    def _on_currency_changed(self):
        self._refresh_cards(license_info().tier)


# ─────────────────────────────────────────────────────────────────────────────
# Onglet Activation de clé
# ─────────────────────────────────────────────────────────────────────────────

class _ActivateTab(QWidget):
    license_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(14)

        title = QLabel("Activer une clé de licence")
        title.setStyleSheet(
            f"font-family: '{_FONT}'; font-size: 16pt; font-weight: bold; color: #0f4d2e;"
        )
        root.addWidget(title)

        info_lbl = QLabel(
            "Après vérification de votre paiement par le vendeur, celui-ci vous "
            "transmet votre clé de licence. Saisissez-la ci-dessous avec l'email "
            "d'achat pour activer votre version Pro."
        )
        info_lbl.setWordWrap(True)
        info_lbl.setStyleSheet(f"color: #64748b; font-family: '{_FONT}'; font-size: 10pt;")
        root.addWidget(info_lbl)

        grp = QGroupBox("Activation")
        form = QVBoxLayout(grp)
        form.setSpacing(10)

        self._email_edit = QLineEdit()
        self._email_edit.setPlaceholderText("Votre adresse email (utilisée lors de l'achat)")
        form.addWidget(QLabel("Email d'achat :"))
        form.addWidget(self._email_edit)

        self._key_edit = QLineEdit()
        self._key_edit.setPlaceholderText("PWPRO-XXXXX-XXXXX-XXXXX-XXXXX")
        self._key_edit.setFont(_mono_font())
        form.addWidget(QLabel("Clé de licence :"))
        form.addWidget(self._key_edit)

        self._status_lbl = QLabel("")
        self._status_lbl.setWordWrap(True)
        self._status_lbl.setStyleSheet(f"font-family: '{_FONT}'; font-size: 10pt;")
        form.addWidget(self._status_lbl)

        activate_btn = QPushButton("✦  Activer la licence")
        activate_btn.setObjectName("primaryButton")
        activate_btn.setFixedHeight(42)
        activate_btn.clicked.connect(self._activate)
        form.addWidget(activate_btn)

        root.addWidget(grp)

        # Lien vers le portail
        portal_grp = QGroupBox("Pas encore de clé ?")
        portal_lay = QVBoxLayout(portal_grp)
        portal_lbl = QLabel(
            "Ouvrez la page de commande manuelle Mobile Money.\n"
            "La clé est émise par le vendeur uniquement après vérification du paiement."
        )
        portal_lbl.setWordWrap(True)
        portal_lbl.setStyleSheet(f"color: #64748b; font-family: '{_FONT}'; font-size: 10pt;")
        portal_lay.addWidget(portal_lbl)
        portal_btn = QPushButton("🌐  Accéder au portail de paiement")
        portal_btn.setCursor(Qt.PointingHandCursor)
        portal_btn.clicked.connect(lambda: open_payment_portal("pro_annual"))
        portal_lay.addWidget(portal_btn)
        root.addWidget(portal_grp)

        root.addStretch(1)

    def _activate(self):
        email = self._email_edit.text().strip()
        key   = self._key_edit.text().strip()
        if not is_valid_email(email):
            self._show_status("Indiquez une adresse email valide (celle utilisée lors de l'achat).", error=True); return
        if not key:
            self._show_status("Saisissez votre clé de licence.", error=True); return
        # Validation basique du format avant d'appeler le moteur
        key_up = key.upper().replace(" ", "")
        if not key_up.startswith("PWPRO-") or len(key_up) < 30:
            self._show_status(
                "Format invalide. La clé doit commencer par PWPRO- "
                "et être fournie après un vrai paiement.", error=True
            ); return
        try:
            mgr = get_license_manager()
            ok, msg = mgr.activate(key, email)
        except Exception as exc:   # noqa: BLE001
            self._show_status(
                f"Clé invalide ou corrompue ({exc}). "
                "Vérifiez la clé reçue par email après votre paiement.", error=True
            ); return
        self._show_status(msg, error=not ok)
        if ok:
            self.license_changed.emit()

    def _show_status(self, msg: str, error: bool = False):
        color = "#c0392b" if error else "#1b6b3f"
        self._status_lbl.setStyleSheet(
            f"color: {color}; font-family: '{_FONT}'; font-size: 10pt; font-weight: bold;"
        )
        self._status_lbl.setText(("❌  " if error else "✅  ") + msg)


# ─────────────────────────────────────────────────────────────────────────────
# Onglet Paiement
# ─────────────────────────────────────────────────────────────────────────────

class _PaymentTab(QWidget):
    """Onglet de paiement : sélection du plan, moyen de paiement MoMo, envoi commande."""

    license_changed = Signal()

    # Méthodes Mobile Money (mode manuel ; carte/PayPal via prestataire certifié uniquement)
    _METHOD_KEYS = ["om", "moov", "wave", "mtn"]
    _METHOD_LABELS = [
        "📱  Orange Money",
        "📱  Moov Money",
        "🌊  Wave",
        "📱  MTN MoMo",
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("Procéder au paiement")
        title.setStyleSheet(
            f"font-family: '{_FONT}'; font-size: 16pt; font-weight: bold; color: #0f4d2e;"
        )
        root.addWidget(title)

        # ── 1 · Plan ─────────────────────────────────────────────────────────
        plan_grp = QGroupBox("1 · Plan souhaité")
        plan_lay = QVBoxLayout(plan_grp)
        self._plan_combo = QComboBox()
        from services.payment_service import PLANS as _PLANS
        for plan in _PLANS:
            if plan.id != "free":
                label = f"{plan.name}  —  {plan.price_label_xaf}  {plan.billing_label}"
                self._plan_combo.addItem(label.strip(), plan.id)
        for i in range(self._plan_combo.count()):
            if self._plan_combo.itemData(i) == "pro_annual":
                self._plan_combo.setCurrentIndex(i)
                break
        plan_lay.addWidget(self._plan_combo)
        self._plan_desc = QLabel("")
        self._plan_desc.setObjectName("muted")
        self._plan_desc.setWordWrap(True)
        plan_lay.addWidget(self._plan_desc)
        self._plan_combo.currentIndexChanged.connect(self._on_plan_changed)
        root.addWidget(plan_grp)

        # ── 2 · Vos informations ──────────────────────────────────────────────
        info_grp = QGroupBox("2 · Vos informations")
        info_lay = QFormLayout(info_grp)
        info_lay.setSpacing(10)
        self._name_edit  = QLineEdit(); self._name_edit.setPlaceholderText("Prénom Nom")
        self._email_edit = QLineEdit(); self._email_edit.setPlaceholderText("votre@email.com")
        info_lay.addRow("Nom complet *", self._name_edit)
        info_lay.addRow("Email *",       self._email_edit)
        root.addWidget(info_grp)

        # ── 3 · Méthode de paiement ───────────────────────────────────────────
        method_grp = QGroupBox("3 · Moyen de paiement")
        method_lay = QVBoxLayout(method_grp)
        self._method_combo = QComboBox()
        self._method_combo.addItems(self._METHOD_LABELS)
        self._method_combo.currentIndexChanged.connect(self._on_method_changed)
        method_lay.addWidget(self._method_combo)

        # Numéro receveur (affiché pour Mobile Money)
        self._receiver_frame = QFrame()
        self._receiver_frame.setStyleSheet(
            "background: #fff9e6; border: 2px solid #fcd116; border-radius: 8px; padding: 10px;"
        )
        rx_lay = QVBoxLayout(self._receiver_frame)
        rx_lay.setContentsMargins(12, 10, 12, 10)
        rx_lay.setSpacing(4)
        self._receiver_title_lbl = QLabel("📲  Numéro de réception du paiement :")
        self._receiver_title_lbl.setStyleSheet("font-weight: bold; color: #7c5500; font-size: 9pt; border: none;")
        rx_lay.addWidget(self._receiver_title_lbl)
        self._receiver_number_lbl = QLabel("")
        self._receiver_number_lbl.setStyleSheet(
            "font-size: 15pt; font-weight: bold; color: #0f4d2e; "
            "font-family: 'Courier New'; letter-spacing: 2px; border: none;"
        )
        rx_lay.addWidget(self._receiver_number_lbl)
        self._receiver_name_lbl = QLabel("")
        self._receiver_name_lbl.setStyleSheet("color: #64748b; font-size: 9pt; border: none;")
        rx_lay.addWidget(self._receiver_name_lbl)
        rx_note = QLabel("⚠ Le montant doit correspondre exactement au plan choisi.")
        rx_note.setStyleSheet("color: #7c5500; font-size: 8.5pt; border: none;")
        rx_note.setWordWrap(True)
        rx_lay.addWidget(rx_note)
        method_lay.addWidget(self._receiver_frame)

        # Champ numéro de téléphone payeur
        self._phone_frame = QFrame()
        ph_lay = QFormLayout(self._phone_frame)
        ph_lay.setContentsMargins(0, 6, 0, 0)
        self._phone_edit = QLineEdit()
        self._phone_edit.setPlaceholderText("+229 XX XX XX XX  (numéro utilisé pour le paiement)")
        ph_lay.addRow("Votre numéro *", self._phone_edit)
        method_lay.addWidget(self._phone_frame)

        # Référence de transaction (preuve côté client)
        self._tx_frame = QFrame()
        tx_lay = QFormLayout(self._tx_frame)
        tx_lay.setContentsMargins(0, 0, 0, 0)
        self._tx_edit = QLineEdit()
        self._tx_edit.setPlaceholderText("ID / référence de transaction Mobile Money (recommandé)")
        tx_lay.addRow("Référence transaction", self._tx_edit)
        method_lay.addWidget(self._tx_frame)

        card_note = QLabel(
            "Paiement par carte bancaire / PayPal : uniquement via une page certifiée "
            "d'un prestataire agréé. Aucune donnée de carte n'est collectée ici."
        )
        card_note.setWordWrap(True)
        card_note.setStyleSheet(f"color: #64748b; font-family: '{_FONT}'; font-size: 8.5pt;")
        method_lay.addWidget(card_note)
        root.addWidget(method_grp)

        # ── Résumé ────────────────────────────────────────────────────────────
        self._summary_lbl = QLabel("")
        self._summary_lbl.setStyleSheet(
            f"background: #f0f9f4; border-radius: 8px; padding: 12px 16px;"
            f"font-family: '{_FONT}'; font-size: 10pt; color: #0f4d2e;"
        )
        self._summary_lbl.setWordWrap(True)
        root.addWidget(self._summary_lbl)

        # ── Boutons ───────────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        browser_btn = QPushButton("🌐  Ouvrir la page de paiement complète")
        browser_btn.setObjectName("primaryButton")
        browser_btn.setFixedHeight(44)
        browser_btn.clicked.connect(self._open_browser)
        self._order_btn = QPushButton("✉  Envoyer ma commande au vendeur")
        self._order_btn.setObjectName("primaryButton")
        self._order_btn.setFixedHeight(44)
        self._order_btn.clicked.connect(self._submit_order)
        btn_row.addWidget(browser_btn)
        root.addLayout(btn_row)
        root.addWidget(self._order_btn)

        note = QLabel(
            "Après paiement envoyé : cliquez « Envoyer ma commande au vendeur ».\n"
            "Le vendeur vérifie la réception du paiement avant d'émettre et de vous "
            "transmettre votre clé. Aucune clé n'est générée automatiquement."
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"color: #64748b; font-family: '{_FONT}'; font-size: 9pt;")
        root.addWidget(note)
        root.addStretch(1)

        # Init
        self._on_plan_changed()
        self._on_method_changed()

    # ── Slots ─────────────────────────────────────────────────────────────────

    def _on_plan_changed(self):
        from services.payment_service import get_plan
        plan_id = self._plan_combo.currentData()
        plan = get_plan(plan_id)
        if plan:
            savings = plan.savings_vs_monthly
            desc    = plan.description + (f"  💰 {savings}" if savings else "")
            self._plan_desc.setText(desc)
            self._summary_lbl.setText(
                f"Plan : {plan.name}   ·   "
                f"Prix : {plan.price_label_xaf} {plan.billing_label}   ·   "
                f"Durée : {plan.duration_days} jours"
            )

    def _on_method_changed(self):
        idx = self._method_combo.currentIndex()
        key = self._METHOD_KEYS[idx] if idx < len(self._METHOD_KEYS) else "om"
        from services.payment_service import get_momo_receivers
        rec = get_momo_receivers().get(key) or {}
        number = str(rec.get("number") or "").strip()
        name   = str(rec.get("name") or "").strip()
        if number:
            self._receiver_title_lbl.setText("📲  Envoyez le paiement à ce numéro :")
            self._receiver_number_lbl.setText(number)
            self._receiver_name_lbl.setText(name)
        else:
            self._receiver_title_lbl.setText("📲  Numéro de réception non configuré")
            self._receiver_number_lbl.setText("Contactez le vendeur")
            self._receiver_name_lbl.setText(
                "Demandez le numéro Mobile Money au vendeur avant d'effectuer le paiement."
            )

    def _open_browser(self):
        email   = self._email_edit.text().strip()
        plan_id = self._plan_combo.currentData()
        from services.payment_service import open_payment_portal
        ok = open_payment_portal(plan_id, email=email, currency="XAF")
        if not ok:
            from services.payment_service import build_payment_url, get_payment_page_uri
            url = get_payment_page_uri() or build_payment_url(plan_id, currency="XAF")
            from PySide6.QtWidgets import QMessageBox
            msg = QMessageBox(self)
            msg.setWindowTitle("Ouvrir manuellement")
            msg.setText("⚠  Impossible d'ouvrir le navigateur.\n\nCopiez l'URL ci-dessous :")
            msg.setDetailedText(url)
            msg.exec()

    def _submit_order(self):
        """Enregistre la commande manuelle ; aucune clé n'est émise côté client."""
        email    = self._email_edit.text().strip()
        fullname = self._name_edit.text().strip()
        idx      = self._method_combo.currentIndex()
        method   = self._METHOD_KEYS[idx] if idx < len(self._METHOD_KEYS) else "om"
        phone    = self._phone_edit.text().strip()
        plan_id  = self._plan_combo.currentData()

        # Validation
        if not fullname:
            from interface import dialogs as _dlg
            _dlg.warn(self, "Nom manquant", "Veuillez saisir votre nom complet.")
            self._name_edit.setFocus()
            return
        if not is_valid_email(email):
            from interface import dialogs as _dlg
            _dlg.warn(self, "Email invalide", "Veuillez saisir une adresse email valide.")
            self._email_edit.setFocus()
            return
        if not phone:
            from interface import dialogs as _dlg
            _dlg.warn(self, "Numéro manquant", "Veuillez saisir le numéro Mobile Money utilisé pour le paiement.")
            self._phone_edit.setFocus()
            return

        # Confirmation
        from services.payment_service import get_plan, get_receive_number
        plan = get_plan(plan_id)
        plan_name  = plan.name if plan else plan_id
        plan_price = plan.price_label_xaf if plan else ""
        receive    = get_receive_number()
        tx_ref = self._tx_edit.text().strip() if hasattr(self, "_tx_edit") else ""

        from PySide6.QtWidgets import QMessageBox
        reply = QMessageBox.question(
            self,
            "Confirmer la commande",
            f"Plan : {plan_name}\n"
            f"Montant : {plan_price}\n"
            f"Numéro de réception : {receive or 'contactez le vendeur'}\n"
            f"Email client : {email}\n"
            f"Méthode : {self._METHOD_LABELS[idx]}\n"
            + (f"Votre numéro : {phone}\n" if phone else "")
            + (f"Référence transaction : {tx_ref}\n" if tx_ref else "")
            + "\nConfirmez-vous avoir envoyé le paiement Mobile Money ?\n"
              "La commande sera enregistrée pour vérification par le vendeur. "
              "Aucune clé n'est émise automatiquement.",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        self._order_btn.setEnabled(False)
        self._order_btn.setText("Enregistrement en cours...")

        from services.payment_service import process_order
        result = process_order(plan_id, email, fullname, method, phone, tx_ref)

        self._order_btn.setEnabled(True)
        self._order_btn.setText("✉  Envoyer ma commande au vendeur")

        if result.get("ok"):
            msg = QMessageBox(self)
            msg.setWindowTitle("Commande enregistrée ✅")
            msg.setIcon(QMessageBox.Information)
            msg.setText(result["message"])
            msg.exec()
        else:
            from interface import dialogs as _dlg
            _dlg.error(self, "Erreur de commande", result.get("message", "Erreur inconnue."))


# ─────────────────────────────────────────────────────────────────────────────
# Onglet Mon compte
# ─────────────────────────────────────────────────────────────────────────────

class _AccountTab(QWidget):
    license_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(14)

        title = QLabel("Mon compte & licence")
        title.setStyleSheet(
            f"font-family: '{_FONT}'; font-size: 16pt; font-weight: bold; color: #0f4d2e;"
        )
        root.addWidget(title)

        info = license_info()

        # Carte de statut
        card = QFrame()
        card.setFrameShape(QFrame.StyledPanel)
        tier_color = info.tier_color
        card.setStyleSheet(
            f"QFrame {{ background: {tier_color}; border-radius: 12px; }}"
        )
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(20, 16, 20, 16)

        tier_lbl = QLabel(f"✦  Licence {info.tier_label}")
        tier_lbl.setStyleSheet(
            "color: #ffffff; font-family: '{}'; font-size: 18pt;"
            "font-weight: bold; background: transparent;".format(_FONT)
        )
        card_lay.addWidget(tier_lbl)

        if info.email:
            email_lbl = QLabel(info.email)
            email_lbl.setStyleSheet(
                "color: rgba(255,255,255,0.80); font-family: '{}'; font-size: 10pt;"
                "background: transparent;".format(_FONT)
            )
            card_lay.addWidget(email_lbl)

        if info.expiry:
            exp_lbl = QLabel(
                f"Expire le : {info.expiry}  ({info.days_remaining} jours restants)"
                if info.days_remaining > 0 else "⚠  Licence expirée"
            )
            exp_lbl.setStyleSheet(
                "color: rgba(255,255,255,0.80); font-family: '{}'; font-size: 10pt;"
                "background: transparent;".format(_FONT)
            )
            card_lay.addWidget(exp_lbl)
        root.addWidget(card)

        # Compteur quotidien (Free)
        if info.is_free:
            from core.license import FREE_DAILY_OPS
            from datetime import date as _date
            today = _date.today().isoformat()
            count = info.daily_ops if info.ops_date == today else 0
            counter_grp = QGroupBox("Utilisation aujourd'hui")
            counter_lay = QVBoxLayout(counter_grp)
            counter_lbl = QLabel(
                f"{count} / {FREE_DAILY_OPS} opérations utilisées\n"
                "Passez en Pro pour un usage illimité."
            )
            counter_lbl.setWordWrap(True)
            counter_lay.addWidget(counter_lbl)
            root.addWidget(counter_grp)

        # Clé active
        if info.key:
            key_grp = QGroupBox("Clé de licence active")
            key_lay = QVBoxLayout(key_grp)
            key_lbl = QLabel(info.key)
            key_lbl.setFont(_mono_font())
            key_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            key_lay.addWidget(key_lbl)
            root.addWidget(key_grp)

        root.addStretch(1)

        # Bouton déactivation
        if not info.is_free:
            deact_btn = QPushButton("Désactiver la licence (repasser en Gratuit)")
            deact_btn.setObjectName("dangerButton")
            deact_btn.clicked.connect(self._deactivate)
            root.addWidget(deact_btn)

    def _deactivate(self):
        reply = QMessageBox.question(
            self, "Désactiver la licence",
            "Voulez-vous désactiver votre licence et repasser en version Gratuite ?\n\n"
            "Votre clé de licence reste valide et peut être réactivée à tout moment.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            get_license_manager().deactivate()
            self.license_changed.emit()
            QMessageBox.information(self, "Désactivé", "Licence désactivée. Mode Gratuit actif.")


# ─────────────────────────────────────────────────────────────────────────────
# Dialogue principal
# ─────────────────────────────────────────────────────────────────────────────

class PremiumDialog(QDialog):
    """Fenêtre complète de gestion du Premium : plans, activation, compte."""

    license_changed = Signal()

    def __init__(self, parent=None, start_tab: int = 0):
        super().__init__(parent)
        self.setWindowTitle("PDF & Word Pro — Plans & Licences")
        self.setMinimumSize(900, 640)
        self.resize(1000, 700)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # En-tête vert M.M
        header = QFrame()
        header.setStyleSheet("background: #0f4d2e; border: none;")
        header.setFixedHeight(60)
        hlay = QHBoxLayout(header)
        hlay.setContentsMargins(20, 0, 20, 0)
        htitle = QLabel("✦  PDF & Word Pro — Licences")
        htitle.setStyleSheet(
            f"color: #ffffff; font-family: '{_FONT}'; font-size: 16pt;"
            "font-weight: bold; background: transparent;"
        )
        hlay.addWidget(htitle)
        hlay.addStretch(1)
        info = license_info()
        badge = QLabel(f"  {info.tier_label}  ")
        badge.setStyleSheet(
            f"background: {info.tier_color}; color: #ffffff; border-radius: 6px;"
            f"padding: 4px 10px; font-family: '{_FONT}'; font-size: 10pt; font-weight: bold;"
        )
        hlay.addWidget(badge)
        root.addWidget(header)

        # Barre tricolore
        tri = QFrame(); tri.setFixedHeight(4)
        tri.setStyleSheet(
            "background: qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            "stop:0.000 #008751, stop:0.333 #008751,"
            "stop:0.333 #FCD116, stop:0.666 #FCD116,"
            "stop:0.666 #E8112D, stop:1.000 #E8112D); border: none;"
        )
        root.addWidget(tri)

        # Onglets
        self._tabs = QTabWidget()
        self._plans_tab = _PlansTab()
        self._plans_tab.upgrade_requested.connect(self._on_upgrade)
        self._activate_tab = _ActivateTab()
        self._activate_tab.license_changed.connect(self._on_license_changed)
        self._account_tab = _AccountTab()
        self._account_tab.license_changed.connect(self._on_license_changed)
        self._payment_tab = _PaymentTab()
        self._payment_tab.license_changed.connect(self._on_license_changed)

        self._tabs.addTab(self._plans_tab,    "✦  Plans")
        self._tabs.addTab(self._payment_tab,  "💳  Paiement")
        self._tabs.addTab(self._activate_tab, "🔑  Activer une clé")
        self._tabs.addTab(self._account_tab,  "👤  Mon compte")
        self._tabs.setCurrentIndex(start_tab)
        root.addWidget(self._tabs, 1)

        # Pied de page
        footer = QFrame()
        footer.setStyleSheet("background: #f8fafc; border-top: 1px solid #e2e8f0;")
        flay = QHBoxLayout(footer)
        flay.setContentsMargins(16, 8, 16, 8)
        flay.addWidget(QLabel("© 2026 PDF & Word Pro — Traitement des documents 100 % local"))
        flay.addStretch(1)
        close_btn = QPushButton("Fermer")
        close_btn.clicked.connect(self.accept)
        flay.addWidget(close_btn)
        root.addWidget(footer)

    def _on_upgrade(self, plan_id: str):
        """Ouvre la page de commande manuelle et bascule sur l'onglet Paiement."""
        open_payment_portal(plan_id)
        QMessageBox.information(
            self, "Commande manuelle Mobile Money",
            "La page de commande s'est ouverte dans votre navigateur.\n\n"
            "Envoyez le paiement Mobile Money puis transmettez la référence de "
            "transaction au vendeur. Après vérification de la réception, le vendeur "
            "vous transmettra votre clé. Revenez ici pour l'activer dans l'onglet "
            "« Activer une clé ».",
        )
        self._tabs.setCurrentIndex(1)

    def _on_license_changed(self):
        self.license_changed.emit()
        self.accept()


# ── Utilitaire ────────────────────────────────────────────────────────────────

def _mono_font():
    from PySide6.QtGui import QFont
    f = QFont("Courier New")
    f.setPointSize(10)
    return f


# ── Fonction d'accès rapide ───────────────────────────────────────────────────

def show_premium_dialog(parent=None, start_tab: int = 0) -> bool:
    """Affiche le dialogue Premium. Retourne True si la licence a changé."""
    changed = False
    dlg = PremiumDialog(parent=parent, start_tab=start_tab)
    dlg.license_changed.connect(lambda: None)
    result = dlg.exec()
    return result == QDialog.Accepted
