"""Service de paiement et gestion des plans tarifaires PDF & Word Pro.

Architecture
────────────
Ce module gère :
  1. La définition des plans tarifaires (Free / Pro Mensuel / Pro Annuel / Entreprise)
  2. La génération de clés de licence après paiement confirmé
  3. L'ouverture du portail de paiement externe (navigateur)
  4. La vérification de paiement via callback local (serveur HTTP minimal)

En production, le paiement réel passe par un prestataire (Stripe / PayPal).
Ce module prépare l'intégration : les URLs et webhooks sont configurables.

Toutes les fonctions sont 100 % locales et hors ligne sauf :
  - open_payment_portal() : ouvre un navigateur
  - verify_payment_online() : appel HTTP optionnel vers le serveur de licences
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import string
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)

# ── Configuration du portail de paiement ─────────────────────────────────────
# Remplacer par l'URL réelle du serveur de licences en production.
LICENSE_SERVER_URL  = "https://licenses.pdfwordpro.app"
PAYMENT_PORTAL_URL  = "https://pdfwordpro.app/upgrade"
SUPPORT_EMAIL       = "support@pdfwordpro.app"
APP_NAME            = "PDF & Word Pro"

# ── Intégrations Mobile Money / Paiement (à configurer) ──────────────────────
# IMPORTANT:
# - Ne mettez pas de vraies clés secrètes dans un dépôt public.
# - Ces valeurs servent de configuration. Le flux "SMS + confirmation + webhook"
#   nécessite aussi un backend serveur (webhook) pour recevoir la confirmation.
PAYMENT_PROVIDERS = {
    "fedapay": {
        "enabled": False,
        "mode": "sandbox",  # sandbox | live
        "public_key": "",
        "secret_key": "",
        "webhook_secret": "",
        "callback_url": "",  # ex: https://votre-serveur.com/api/payments/fedapay/callback
        "webhook_url": "",   # ex: https://votre-serveur.com/api/payments/fedapay/webhook
    },
    "kkiapay": {
        "enabled": False,
        "mode": "sandbox",
        "public_key": "",
        "private_key": "",
        "secret": "",
        "webhook_secret": "",
        "callback_url": "",
        "webhook_url": "",
    },
    "cinetpay": {
        "enabled": False,
        "mode": "sandbox",
        "site_id": "",
        "api_key": "",
        "secret_key": "",
        "notify_url": "",    # webhook
        "return_url": "",
    },
    "mtn_momo": {
        "enabled": False,
        "mode": "sandbox",
        "subscription_key": "",
        "api_user": "",
        "api_key": "",
        "target_environment": "sandbox",  # sandbox | mtnbenin etc.
        "callback_url": "",
    },
    "orange_money": {
        "enabled": False,
        "mode": "sandbox",
        "client_id": "",
        "client_secret": "",
        "merchant_key": "",
        "callback_url": "",
    },
    "moov_money": {
        "enabled": False,
        "mode": "sandbox",
        "api_key": "",
        "merchant_id": "",
        "callback_url": "",
    },
}

ACTIVE_PAYMENT_PROVIDER = "manual"  # manual | fedapay | kkiapay | cinetpay | mtn_momo | orange_money | moov_money

# ── Configuration email (SMTP) ────────────────────────────────────────────────
# OUTIL PUBLIC : aucun mot de passe n'est codé en dur dans le code source.
# Renseignez vos identifiants dans config/secrets.json (fichier ignore par git)
# ou via les variables d'environnement PDFWORD_SMTP_USER / PDFWORD_SMTP_PASSWORD.
# Pour Gmail : activez "Mot de passe d'application" dans votre compte Google.
def _load_email_config() -> dict:
    import json
    import os

    cfg = {
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 587,
        "smtp_user": "",
        "smtp_password": "",
        "from_name": "PDF & Word Pro",
        "from_addr": "",
        "enabled": False,
    }
    secrets_file = Path(__file__).resolve().parent.parent / "config" / "secrets.json"
    try:
        data = json.loads(secrets_file.read_text(encoding="utf-8"))
        smtp = data.get("smtp", data) if isinstance(data, dict) else {}
        for key in cfg:
            if key in smtp:
                cfg[key] = smtp[key]
    except (OSError, ValueError, TypeError):
        pass
    cfg["smtp_user"] = os.environ.get("PDFWORD_SMTP_USER") or cfg["smtp_user"]
    cfg["smtp_password"] = os.environ.get("PDFWORD_SMTP_PASSWORD") or cfg["smtp_password"]
    cfg["from_addr"] = cfg.get("from_addr") or cfg["smtp_user"] or ""
    cfg["enabled"] = bool(cfg["enabled"] and cfg["smtp_user"] and cfg["smtp_password"])
    return cfg


EMAIL_CONFIG = _load_email_config()

# ── Numéros de réception Mobile Money ────────────────────────────────────────
# Numéro officiel de réception des paiements.
SELLER_PHONE = "+229 01 61 54 94 61"
SELLER_NAME = "AGOSSOU Martial - PDF & Word Pro"
SELLER_NOTIFY_EMAIL = os.environ.get("PDFWORD_SELLER_EMAIL", "")

MOMO_RECEIVERS = {
    "om":    {"number": SELLER_PHONE, "name": SELLER_NAME},
    "moov":  {"number": SELLER_PHONE, "name": SELLER_NAME},
    "mtn":   {"number": SELLER_PHONE, "name": SELLER_NAME},
    "wave":  {"number": SELLER_PHONE, "name": SELLER_NAME},
}

def _payment_config_path() -> Path:
    from config.paths import CONFIG_DIR
    return CONFIG_DIR / "payment_config.json"

def load_payment_config() -> dict:
    path = _payment_config_path()
    cfg = {
        "active_provider": ACTIVE_PAYMENT_PROVIDER,
        "seller": {"name": SELLER_NAME, "phone_receive_money": SELLER_PHONE, "notify_email": SELLER_NOTIFY_EMAIL},
        "providers": PAYMENT_PROVIDERS,
        "webhook": {},
    }
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for k in ("active_provider", "seller", "providers", "webhook"):
                    if k in data:
                        cfg[k] = data[k]
        except Exception as exc:
            logger.warning("Config paiement illisible: %s", exc)
    return cfg

def get_receive_number() -> str:
    cfg = load_payment_config()
    seller = cfg.get("seller") or {}
    return str(seller.get("phone_receive_money") or SELLER_PHONE)

def get_payment_provider_status() -> dict:
    cfg = load_payment_config()
    providers = cfg.get("providers") or {}
    status = {}
    for name, conf in providers.items():
        conf = conf or {}
        enabled = bool(conf.get("enabled"))
        configured = False
        if name == "fedapay":
            configured = bool(conf.get("secret_key") or conf.get("public_key"))
        elif name == "kkiapay":
            configured = bool(conf.get("private_key") or conf.get("public_key"))
        elif name == "cinetpay":
            configured = bool(conf.get("api_key") and conf.get("site_id"))
        elif name == "mtn_momo":
            configured = bool(conf.get("subscription_key") and conf.get("api_user") and conf.get("api_key"))
        elif name == "orange_money":
            configured = bool(conf.get("client_id") and conf.get("client_secret"))
        elif name == "moov_money":
            configured = bool(conf.get("api_key") and conf.get("merchant_id"))
        status[name] = {"enabled": enabled, "configured": configured, "mode": conf.get("mode", "sandbox")}
    return {"active_provider": cfg.get("active_provider", "manual"), "receive_number": get_receive_number(), "providers": status}

# ── Plans tarifaires ──────────────────────────────────────────────────────────

@dataclass
class PlanFeature:
    label:    str
    included: bool
    note:     str = ""


@dataclass
class Plan:
    id:           str
    name:         str
    tier:         str          # "free" | "pro" | "enterprise"
    price_xaf:    int          # Prix en Francs CFA (FCFA)
    price_eur:    float        # Prix en Euros
    price_usd:    float        # Prix en Dollars US
    billing:      str          # "monthly" | "annual" | "lifetime" | "free"
    duration_days: int         # Durée de la licence en jours
    description:  str
    features:     list[PlanFeature] = field(default_factory=list)
    highlight:    bool = False  # Plan mis en avant (meilleure valeur)
    badge:        str  = ""     # Ex: "POPULAIRE", "MEILLEURE VALEUR"

    @property
    def price_label_xaf(self) -> str:
        if self.price_xaf == 0:
            return "Gratuit"
        return f"{self.price_xaf:,} FCFA".replace(",", " ")

    @property
    def price_label_eur(self) -> str:
        if self.price_eur == 0:
            return "Gratuit"
        return f"{self.price_eur:.2f} €"

    @property
    def billing_label(self) -> str:
        return {
            "free":     "",
            "monthly":  "/ mois",
            "annual":   "/ an",
            "lifetime": "paiement unique",
        }.get(self.billing, "")

    @property
    def savings_vs_monthly(self) -> str:
        """Calcule l'économie par rapport au plan mensuel (pour le plan annuel)."""
        monthly = next((p for p in PLANS if p.billing == "monthly" and p.tier == self.tier), None)
        if monthly and self.billing == "annual" and monthly.price_xaf > 0:
            annual_equiv = monthly.price_xaf * 12
            saved = annual_equiv - self.price_xaf
            pct = int(100 * saved / annual_equiv)
            return f"Économisez {saved:,} FCFA ({pct} %)".replace(",", " ")
        return ""


# ── Catalogue des plans ───────────────────────────────────────────────────────

_FREE_FEATURES = [
    PlanFeature("Lecture et visionneuse PDF",         True),
    PlanFeature("Fusion de PDF (jusqu'à 3 fichiers)", True),
    PlanFeature("Fractionner en 2 parties",           True),
    PlanFeature("Compression basique",                True),
    PlanFeature("OCR (5 pages/jour)",                 True),
    PlanFeature("PDF → Word basique",                 True),
    PlanFeature(f"5 opérations par jour",             True),
    PlanFeature("Filigrane « Essai » sur les sorties",True,  "obligatoire"),
    PlanFeature("Traitement par lots",                False),
    PlanFeature("Analyse avancée de documents",       False),
    PlanFeature("Comparaison avancée",                False),
    PlanFeature("Export multi-formats simultané",     False),
    PlanFeature("Suppression du filigrane",           False),
    PlanFeature("Support prioritaire",                False),
]

_PRO_FEATURES = [
    PlanFeature("Toutes les fonctionnalités Free",    True),
    PlanFeature("Opérations illimitées",              True),
    PlanFeature("OCR illimité toutes langues",        True),
    PlanFeature("PDF → Word haute fidélité",          True),
    PlanFeature("Traitement par lots (Batch)",        True,  "✦ Pro"),
    PlanFeature("Analyse avancée de documents",       True,  "✦ Pro"),
    PlanFeature("Comparaison visuelle avancée",       True,  "✦ Pro"),
    PlanFeature("Export multi-formats simultané",     True,  "✦ Pro"),
    PlanFeature("Sans filigrane « Essai »",           True),
    PlanFeature("Workflows personnalisés avancés",    True,  "✦ Pro"),
    PlanFeature("Statistiques d'utilisation",         True,  "✦ Pro"),
    PlanFeature("Support par email prioritaire",      True),
    PlanFeature("Multi-poste (jusqu'à 3 PC)",         False, "Enterprise uniquement"),
]

_ENT_FEATURES = [
    PlanFeature("Toutes les fonctionnalités Pro",     True),
    PlanFeature("Multi-poste illimité",               True,  "✦ Enterprise"),
    PlanFeature("Administration centralisée",         True,  "✦ Enterprise"),
    PlanFeature("Rapports d'utilisation équipe",      True,  "✦ Enterprise"),
    PlanFeature("Intégration API (export résultats)", True,  "✦ Enterprise"),
    PlanFeature("Formation et onboarding inclus",     True),
    PlanFeature("Support téléphonique dédié",         True),
    PlanFeature("SLA garanti 99 %",                   True),
]

PLANS: list[Plan] = [
    Plan(
        id="free", name="Gratuit", tier="free",
        price_xaf=0, price_eur=0.0, price_usd=0.0,
        billing="free", duration_days=36500,
        description="Pour découvrir l'application avec les fonctionnalités essentielles.",
        features=_FREE_FEATURES,
    ),
    Plan(
        id="pro_monthly", name="Pro Mensuel", tier="pro",
        price_xaf=4900, price_eur=7.49, price_usd=7.99,
        billing="monthly", duration_days=31,
        description="Accès complet à toutes les fonctionnalités. Sans engagement.",
        features=_PRO_FEATURES,
    ),
    Plan(
        id="pro_annual", name="Pro Annuel", tier="pro",
        price_xaf=39_900, price_eur=59.99, price_usd=64.99,
        billing="annual", duration_days=365,
        description="Toutes les fonctionnalités Pro avec 2 mois offerts vs mensuel.",
        features=_PRO_FEATURES,
        highlight=True, badge="MEILLEURE VALEUR",
    ),
    Plan(
        id="pro_lifetime", name="Pro À vie", tier="pro",
        price_xaf=99_000, price_eur=149.99, price_usd=159.99,
        billing="lifetime", duration_days=36500,
        description="Paiement unique. Mises à jour incluses à vie.",
        features=_PRO_FEATURES,
        badge="POPULAIRE",
    ),
    Plan(
        id="enterprise", name="Entreprise", tier="enterprise",
        price_xaf=149_000, price_eur=229.99, price_usd=249.99,
        billing="annual", duration_days=365,
        description="Solution complète pour les équipes et organisations.",
        features=_ENT_FEATURES,
    ),
]


def get_plan(plan_id: str) -> Plan | None:
    return next((p for p in PLANS if p.id == plan_id), None)


# ── Génération de clé après paiement ─────────────────────────────────────────

def generate_key_for_plan(plan_id: str, email: str) -> str:
    """Génère une clé de licence pour un plan donné après paiement confirmé."""
    from core.license import generate_license_key
    plan = get_plan(plan_id)
    if plan is None:
        raise ValueError(f"Plan inconnu : {plan_id}")
    return generate_license_key(plan.tier, email, days=plan.duration_days)


# ── Portail de paiement ───────────────────────────────────────────────────────

def build_payment_url(plan_id: str, email: str = "", currency: str = "XAF") -> str:
    """Construit l'URL du portail de paiement externe avec les paramètres du plan."""
    plan = get_plan(plan_id)
    if plan is None:
        return PAYMENT_PORTAL_URL
    params = {
        "plan":     plan_id,
        "currency": currency.upper(),
        "email":    email,
        "app":      "PDFWordPro",
        "v":        "2",
    }
    return f"{PAYMENT_PORTAL_URL}?{urllib.parse.urlencode(params)}"


def open_payment_portal(plan_id: str, email: str = "", currency: str = "XAF") -> bool:
    """Ouvre le portail de paiement dans le navigateur par défaut.

    Stratégie :
      1. Essaie d'ouvrir la page HTML locale (resources/payment.html) — toujours disponible.
      2. L'URL externe y est intégrée comme lien cliquable.
      3. Fallback : ouvre directement l'URL externe si la page locale est absente.
      4. Dernier recours : os.startfile sur Windows.
    """
    import webbrowser
    import os
    import tempfile

    plan = get_plan(plan_id)
    plan_name  = plan.name if plan else plan_id
    plan_price = plan.price_label_xaf if plan else ""
    external_url = build_payment_url(plan_id, email, currency)

    # ── Chercher la page HTML locale ────────────────────────────────────────
    local_html: str | None = None
    try:
        from pathlib import Path as _Path
        # Chercher dans resources/
        candidates = [
            _Path(__file__).resolve().parent.parent / "resources" / "payment.html",
            _Path(__file__).resolve().parent.parent / "resources" / "payment" / "index.html",
        ]
        for c in candidates:
            if c.exists():
                local_html = c.as_uri()   # file:///... compatible Windows
                break
    except Exception:
        pass

    # ── Construire une page temporaire si introuvable ────────────────────────
    if local_html is None:
        try:
            html = _build_fallback_html(plan_name, plan_price, external_url, email, plan_id)
            fd, tmp = tempfile.mkstemp(suffix=".html", prefix="pdfwordpro_payment_")
            os.close(fd)
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(html)
            from pathlib import Path as _Path
            local_html = _Path(tmp).as_uri()
        except Exception as exc:
            logger.warning("Page temporaire impossible : %s", exc)

    # ── Tentatives d'ouverture ───────────────────────────────────────────────
    target = local_html or external_url

    # Méthode 1 : webbrowser.open (cross-platform)
    try:
        result = webbrowser.open(target, new=2)   # new=2 → nouvel onglet de préférence
        if result:
            logger.info("Navigateur ouvert : %s", target)
            return True
    except Exception as exc:
        logger.warning("webbrowser.open a échoué : %s", exc)

    # Méthode 2 : webbrowser.open_new_tab
    try:
        webbrowser.open_new_tab(target)
        return True
    except Exception as exc:
        logger.warning("webbrowser.open_new_tab a échoué : %s", exc)

    # Méthode 3 : os.startfile (Windows uniquement)
    try:
        os.startfile(target)   # type: ignore[attr-defined]
        return True
    except Exception as exc:
        logger.warning("os.startfile a échoué : %s", exc)

    # Méthode 4 : subprocess start (Windows)
    try:
        import subprocess
        subprocess.Popen(["cmd", "/c", "start", "", target], shell=False)
        return True
    except Exception as exc:
        logger.error("Toutes les méthodes d'ouverture ont échoué : %s", exc)
        return False


def _build_fallback_html(plan_name: str, plan_price: str,
                         external_url: str, email: str, plan_id: str) -> str:
    """Page HTML minimale de redirection si resources/payment.html est absent."""
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8">
  <meta http-equiv="refresh" content="3;url={external_url}">
  <title>Paiement — PDF & Word Pro</title>
  <style>
    body {{ font-family: 'Times New Roman', serif; background: #0f4d2e;
           color: #fff; display:flex; align-items:center; justify-content:center;
           height:100vh; margin:0; flex-direction:column; gap:20px; }}
    .card {{ background: rgba(255,255,255,0.1); border-radius:16px;
             padding:40px 60px; text-align:center; max-width:500px; }}
    h1 {{ font-size:2em; margin-bottom:8px; }}
    p  {{ color:rgba(255,255,255,0.8); font-size:1.1em; }}
    .price {{ font-size:2.4em; font-weight:bold; color:#fcd116; margin:16px 0; }}
    .btn {{ display:inline-block; background:#fcd116; color:#0f4d2e;
            padding:14px 36px; border-radius:10px; font-size:1.2em;
            font-weight:bold; text-decoration:none; margin-top:20px; }}
    .redirect {{ font-size:0.9em; color:rgba(255,255,255,0.5); margin-top:16px; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>✦ PDF &amp; Word Pro</h1>
    <p>Plan sélectionné : <strong>{plan_name}</strong></p>
    <div class="price">{plan_price}</div>
    <p>Vous allez être redirigé vers le portail de paiement sécurisé.</p>
    <a class="btn" href="{external_url}">Procéder au paiement →</a>
    <p class="redirect">Redirection automatique dans 3 secondes…</p>
  </div>
</body>
</html>"""


# ── Vérification de paiement ──────────────────────────────────────────────────

@dataclass
class PaymentVerification:
    success:  bool
    plan_id:  str  = ""
    email:    str  = ""
    key:      str  = ""
    message:  str  = ""


def verify_payment_online(transaction_id: str, email: str) -> PaymentVerification:
    """Vérifie un paiement auprès du serveur de licences.

    En mode hors ligne ou si le serveur est inaccessible, retourne un résultat
    d'échec avec un message d'instruction manuelle.
    """
    url = f"{LICENSE_SERVER_URL}/api/verify"
    payload = json.dumps({"transaction_id": transaction_id, "email": email}).encode()
    try:
        req = urllib.request.Request(
            url, data=payload,
            headers={"Content-Type": "application/json", "User-Agent": "PDFWordPro/2"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("status") == "ok":
            return PaymentVerification(
                success=True,
                plan_id=data.get("plan_id", ""),
                email=email,
                key=data.get("license_key", ""),
                message="Paiement vérifié. Clé de licence reçue.",
            )
        return PaymentVerification(
            success=False,
            message=data.get("message", "Paiement non confirmé."),
        )
    except Exception:   # noqa: BLE001
        return PaymentVerification(
            success=False,
            message=(
                "Impossible de joindre le serveur de licences.\n\n"
                f"Contactez {SUPPORT_EMAIL} avec votre reçu de paiement "
                "pour recevoir votre clé par email."
            ),
        )


# ── Résumé de facturation ─────────────────────────────────────────────────────

# ── Envoi email de licence ────────────────────────────────────────────────────

def send_license_email(to_email: str, to_name: str, plan_id: str, license_key: str) -> tuple[bool, str]:
    """Envoie la clé de licence par email via SMTP.

    Retourne (True, "") si l'envoi réussit, (False, message_erreur) sinon.
    Si EMAIL_CONFIG["enabled"] est False, retourne (False, "Email non configuré").
    """
    cfg = EMAIL_CONFIG
    if not cfg.get("enabled"):
        return False, (
            "L'envoi email n'est pas encore configuré.\n\n"
            "Pour activer l'envoi automatique, renseignez votre SMTP dans\n"
            "config/secrets.json (voir config/secrets.example.json) et\n"
            "mets \"enabled\": true.\n\n"
            f"Clé à transmettre manuellement : {license_key}"
        )

    plan = get_plan(plan_id)
    plan_name = plan.name if plan else plan_id

    subject = f"✦ Votre licence PDF & Word Pro — {plan_name}"
    body_html = f"""<!DOCTYPE html>
<html lang="fr">
<head><meta charset="UTF-8"><title>Votre licence PDF &amp; Word Pro</title></head>
<body style="font-family:'Times New Roman',Georgia,serif;background:#f4f8f5;margin:0;padding:24px;">
  <div style="max-width:600px;margin:0 auto;background:#fff;border-radius:16px;
              box-shadow:0 4px 24px rgba(0,0,0,0.1);overflow:hidden;">
    <div style="background:linear-gradient(135deg,#0f4d2e,#1b6b3f);padding:32px;text-align:center;color:#fff;">
      <h1 style="margin:0;font-size:1.8em;">✦ PDF &amp; Word Pro</h1>
      <p style="margin:8px 0 0;opacity:0.85;">Votre licence Pro est prête</p>
    </div>
    <div style="padding:32px;">
      <p style="font-size:1.1em;color:#1d2b22;">Bonjour <strong>{to_name}</strong>,</p>
      <p style="color:#374151;line-height:1.7;margin:16px 0;">
        Merci pour votre commande <strong>{plan_name}</strong>.<br>
        Voici votre clé de licence personnelle :
      </p>
      <div style="background:#f0f9f4;border:2px solid #0f4d2e;border-radius:12px;
                  padding:20px;text-align:center;margin:20px 0;">
        <p style="font-size:0.85em;color:#64748b;margin-bottom:8px;">CLEF DE LICENCE</p>
        <code style="font-size:1.3em;font-weight:bold;color:#0f4d2e;letter-spacing:2px;
                     font-family:'Courier New',monospace;">{license_key}</code>
      </div>
      <div style="background:#f8fafc;border-radius:8px;padding:16px;margin:16px 0;">
        <p style="font-weight:bold;color:#0f4d2e;margin-bottom:8px;">Comment activer :</p>
        <ol style="color:#374151;line-height:1.9;margin:0;padding-left:20px;">
          <li>Ouvrez PDF &amp; Word Pro</li>
          <li>Cliquez sur <strong>Plans &amp; Licences</strong> dans le menu</li>
          <li>Sélectionnez l'onglet <strong>Activer une clé</strong></li>
          <li>Collez la clé ci-dessus et cliquez <strong>Activer</strong></li>
        </ol>
      </div>
      <p style="color:#64748b;font-size:0.9em;line-height:1.6;">
        Plan : <strong>{plan_name}</strong><br>
        Email : {to_email}<br>
        Support : <a href="mailto:{SUPPORT_EMAIL}" style="color:#0f4d2e;">{SUPPORT_EMAIL}</a>
      </p>
    </div>
    <div style="background:#0f4d2e;padding:16px;text-align:center;color:rgba(255,255,255,0.6);font-size:0.82em;">
      © 2026 PDF &amp; Word Pro — Application 100 % locale
    </div>
  </div>
</body>
</html>"""

    body_text = (
        f"Bonjour {to_name},\n\n"
        f"Merci pour votre commande {plan_name}.\n\n"
        f"Votre clé de licence :\n{license_key}\n\n"
        "Comment activer :\n"
        "1. Ouvrez PDF & Word Pro\n"
        "2. Allez dans Plans & Licences → Activer une clé\n"
        "3. Collez la clé et cliquez Activer\n\n"
        f"Support : {SUPPORT_EMAIL}"
    )

    try:
        import smtplib
        from email.mime.multipart import MIMEMultipart
        from email.mime.text import MIMEText

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"]    = f"{cfg['from_name']} <{cfg['from_addr'] or cfg['smtp_user']}>"
        msg["To"]      = f"{to_name} <{to_email}>"

        msg.attach(MIMEText(body_text, "plain", "utf-8"))
        msg.attach(MIMEText(body_html, "html",  "utf-8"))

        port = int(cfg.get("smtp_port", 587))
        host = cfg["smtp_host"]

        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=20) as server:
                server.login(cfg["smtp_user"], cfg["smtp_password"])
                server.sendmail(cfg["smtp_user"], to_email, msg.as_string())
        else:
            with smtplib.SMTP(host, port, timeout=20) as server:
                server.ehlo()
                server.starttls()
                server.login(cfg["smtp_user"], cfg["smtp_password"])
                server.sendmail(cfg["smtp_user"], to_email, msg.as_string())

        logger.info("Email de licence envoyé à %s", to_email)
        return True, ""

    except Exception as exc:  # noqa: BLE001
        logger.error("Envoi email échoué : %s", exc)
        return False, (
            f"Impossible d'envoyer l'email : {exc}\n\n"
            f"Transmettez manuellement la clé :\n{license_key}"
        )


def _log_order(record: dict) -> None:
    """Enregistre la commande localement (trace de contrôle)."""
    try:
        from config.paths import DATA_DIR
        log_file = DATA_DIR / "orders.json"
        orders = []
        if log_file.exists():
            try:
                orders = json.loads(log_file.read_text(encoding="utf-8"))
            except Exception:
                orders = []
        orders.append(record)
        log_file.write_text(json.dumps(orders, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Impossible d'enregistrer la commande : %s", exc)


def _notify_seller(ref: str, plan_id: str, email: str, fullname: str, method: str, phone: str, key: str, tx_ref: str = "") -> None:
    """Notifie le vendeur par email (copie de contrôle). N'empêche pas la commande si ça échoue."""
    cfg = EMAIL_CONFIG
    if not cfg.get("enabled"):
        return
    seller = SELLER_NOTIFY_EMAIL.strip()
    if not seller or seller.lower() == email.lower().strip():
        return
    plan = get_plan(plan_id)
    plan_name = plan.name if plan else plan_id
    price = plan.price_label_xaf if plan else ""
    method_label = {"om": "Orange Money", "moov": "Moov Money", "mtn": "MTN MoMo", "wave": "Wave", "card": "Carte bancaire", "paypal": "PayPal"}.get(method, method)
    subject = f"[PDF & Word Pro] Nouvelle commande {ref} - {plan_name}"
    body = (
        f"Nouvelle commande reçue dans l'application.\n\n"
        f"Référence : {ref}\n"
        f"Plan : {plan_name} ({price})\n"
        f"Client : {fullname}\n"
        f"Email client : {email}\n"
        f"Méthode : {method_label}\n"
        f"Numéro payeur : {phone or '-'}\n"
        f"Référence transaction : {tx_ref or '-'}\n"
        f"Numéro de réception : {SELLER_PHONE}\n\n"
        f"Clé générée : {key}\n\n"
        "Action : vérifiez la réception du paiement Mobile Money avant de considérer la vente comme acquise. "
        "La clé a aussi été envoyée au client par email (si l'envoi a réussi)."
    )
    try:
        import smtplib
        from email.mime.text import MIMEText
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = f"{cfg['from_name']} <{cfg['from_addr'] or cfg['smtp_user']}>"
        msg["To"] = seller
        port = int(cfg.get("smtp_port", 587))
        host = cfg["smtp_host"]
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=20) as server:
                server.login(cfg["smtp_user"], cfg["smtp_password"])
                server.sendmail(cfg["smtp_user"], seller, msg.as_string())
        else:
            with smtplib.SMTP(host, port, timeout=20) as server:
                server.ehlo(); server.starttls()
                server.login(cfg["smtp_user"], cfg["smtp_password"])
                server.sendmail(cfg["smtp_user"], seller, msg.as_string())
        logger.info("Notification vendeur envoyée pour %s", ref)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Notification vendeur non envoyée : %s", exc)


def process_order(plan_id: str, email: str, fullname: str,
                  method: str, phone: str = "", tx_ref: str = "") -> dict:
    """Traite une commande : génère la clé, notifie le vendeur et envoie la clé au client.

    IMPORTANT (modèle actuel) : la confirmation du paiement Mobile Money est déclarative
    (le client confirme avoir payé). La clé est générée pour permettre l'activation après
    vérification. Le vendeur reçoit une notification pour contrôler la réception du paiement
    sur le numéro configuré.
    """
    import string as _string
    import time
    from datetime import datetime

    ts = int(time.time())
    rnd = "".join(random.choices(_string.ascii_uppercase + _string.digits, k=6))
    ref = f"PWPRO-{ts}-{rnd}"

    email = (email or "").strip()
    fullname = (fullname or "").strip()
    phone = (phone or "").strip()

    plan = get_plan(plan_id)
    if plan is None or plan_id == "free":
        return {"ok": False, "key": "", "ref": ref, "email_sent": False,
                "message": "Plan invalide."}

    try:
        key = generate_key_for_plan(plan_id, email)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "key": "", "ref": ref, "email_sent": False,
                "message": f"Erreur de génération de clé : {exc}"}

    record = {
        "ref": ref,
        "date": datetime.now().isoformat(timespec="seconds"),
        "plan_id": plan_id,
        "plan_name": plan.name,
        "amount_xaf": plan.price_xaf,
        "email": email,
        "fullname": fullname,
        "method": method,
        "phone": phone,
        "tx_ref": (tx_ref or "").strip(),
        "receiver": get_receive_number(),
        "key": key,
    }
    _log_order(record)
    _notify_seller(ref, plan_id, email, fullname, method, phone, key, (tx_ref or "").strip())

    email_ok, email_msg = send_license_email(email, fullname, plan_id, key)
    logger.info("Commande traitée : ref=%s plan=%s email=%s email_sent=%s", ref, plan_id, email, email_ok)

    plan_name = plan.name
    if email_ok:
        message = (
            f"Commande enregistrée.\n\n"
            f"Plan : {plan_name}\n"
            f"Montant : {plan.price_label_xaf}\n"
            f"Référence : {ref}\n"
            f"Paiement à envoyer au : {SELLER_PHONE}\n\n"
            f"Votre clé de licence a été envoyée à {email}.\n"
            "Vérifiez votre boîte de réception (et les spams).\n\n"
            "Important : activez la clé seulement après confirmation du paiement reçu."
        )
    else:
        detail = f"\n\nDétail technique : {email_msg}" if email_msg else ""
        message = (
            f"Commande enregistrée (réf. : {ref}).\n\n"
            f"Plan : {plan_name}\n"
            f"Montant : {plan.price_label_xaf}\n"
            f"Paiement à envoyer au : {SELLER_PHONE}\n\n"
            f"Votre clé de licence :\n\n  {key}\n\n"
            "L'email automatique n'a pas pu être envoyé. "
            "Copiez cette clé et conservez-la. Activez-la après confirmation du paiement."
            f"{detail}"
        )

    return {
        "ok": True,
        "key": key,
        "ref": ref,
        "email_sent": email_ok,
        "message": message,
        "plan_name": plan_name,
        "receiver": get_receive_number(),
    }


def billing_summary(plan_id: str, currency: str = "XAF") -> str:
    """Génère un résumé de facturation lisible."""
    plan = get_plan(plan_id)
    if plan is None:
        return "Plan inconnu"
    cur = currency.upper()
    if cur == "EUR":
        price_str = plan.price_label_eur
    elif cur == "USD":
        price_str = f"${plan.price_usd:.2f}"
    else:
        price_str = plan.price_label_xaf

    lines = [
        f"Plan : {plan.name}",
        f"Prix : {price_str} {plan.billing_label}".strip(),
        f"Durée : {plan.duration_days} jours",
    ]
    savings = plan.savings_vs_monthly
    if savings:
        lines.append(f"Économie : {savings}")
    return "\n".join(lines)
