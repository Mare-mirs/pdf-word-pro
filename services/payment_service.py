"""Service de paiement et gestion des plans tarifaires PDF & Word Pro.

Architecture
────────────
Ce module gère :
  1. La définition des plans tarifaires (Free / Pro Mensuel / Pro Annuel / Entreprise)
  2. L'ouverture de la page de commande locale (resources/payment.html)
  3. L'enregistrement d'une commande manuelle en attente de vérification
  4. Les outils côté vendeur : notification, émission et envoi de la clé

MODÈLE HONNÈTE (mode manuel)
────────────────────────────
Aucun paiement n'est vérifié automatiquement sur le poste client : les Mobile
Money sont confirmés par le VENDEUR après réception effective sur son numéro.
En conséquence, ce module NE génère JAMAIS de clé payante lors d'une commande
client. L'émission de clé nécessite le mode émetteur explicite
(``PDFWORD_LICENSE_ISSUER=true``) et une adresse email liée, puis l'envoi par
``send_license_email()`` une fois le paiement confirmé.

Toutes les fonctions sont locales et hors ligne, à l'exception de :
  - open_payment_portal() : ouvre une page HTML dans le navigateur ;
  - send_license_email() / _notify_seller() : SMTP chiffré, si configuré ;
  - verify_payment_online() : désactivé sans backend signé configuré.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import logging
import os
import re
import secrets
import ssl
import string
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from email.header import Header
from email.utils import formataddr
from pathlib import Path

from core.license import is_valid_email

logger = logging.getLogger(__name__)

# ── Configuration du portail de paiement ─────────────────────────────────────
# Aucune URL de serveur de licences n'est codée en dur : un backend éventuel
# est configuré via les variables d'environnement documentées ci-dessous.
LICENSE_SERVER_URL  = os.environ.get("PDFWORD_LICENSE_SERVER_URL", "").strip()
# Aucun portail externe n'est codé en dur : à renseigner uniquement si le vendeur
# dispose d'une page de commande certifiée hébergée chez un prestataire agréé.
PAYMENT_PORTAL_URL  = os.environ.get("PDFWORD_PAYMENT_PORTAL_URL", "").strip()
SUPPORT_EMAIL       = os.environ.get("PDFWORD_SUPPORT_EMAIL", "").strip()
APP_NAME            = "PDF & Word Pro"

# ── Intégrations Mobile Money / Paiement (à configurer côté serveur) ─────────
# Les prestataires ci-dessous sont désactivés : aucune clé API ni aucun webhook
# n'est simulé côté client. Le mode « manual » repose sur la vérification vendeur.
PAYMENT_PROVIDERS = {
    "fedapay": {
        "enabled": False,
        "mode": "sandbox",  # sandbox | live
        "public_key": "",
        "secret_key": "",
        "webhook_secret": "",
        "callback_url": "",
        "webhook_url": "",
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
        "notify_url": "",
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
# Aucun mot de passe ni aucune adresse personnelle n'est codé en dur.
# Renseignez vos identifiants dans config/secrets.json (ignoré par git)
# ou via PDFWORD_SMTP_USER / PDFWORD_SMTP_PASSWORD.
SMTP_HOST_ALLOWLIST = frozenset({
    "smtp.gmail.com", "smtp.googlemail.com",
    "smtp.office365.com", "smtp.outlook.com", "smtp.live.com",
    "smtp.yahoo.com", "smtp.mail.yahoo.com",
    "smtp.zoho.com", "smtppro.zoho.com",
    "smtp.free.fr", "smtp.orange.fr", "smtp.laposte.net",
})

_CTRL_RE = re.compile(r"[\r\n\x00-\x1f\x7f]")


def _sanitize_header(value: object) -> str:
    """Supprime CR/LF et caractères de contrôle d'une valeur d'en-tête."""
    return _CTRL_RE.sub("", str(value or "")).strip()


def _format_address(name: str, addr: str) -> str:
    """Construit un en-tête From/To sûr (RFC 2047, sans injection CRLF)."""
    safe_addr = _sanitize_header(addr)
    safe_name = _sanitize_header(name)
    encoded_name = str(Header(safe_name, "utf-8")) if safe_name else ""
    return formataddr((encoded_name, safe_addr))


def _load_email_config() -> dict:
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
        smtp = data.get("smtp", {}) if isinstance(data, dict) else {}
        if isinstance(smtp, dict):
            for key in cfg:
                if key in smtp:
                    cfg[key] = smtp[key]
    except (OSError, ValueError, TypeError):
        pass
    cfg["smtp_user"] = os.environ.get("PDFWORD_SMTP_USER") or str(cfg["smtp_user"] or "")
    cfg["smtp_password"] = os.environ.get("PDFWORD_SMTP_PASSWORD") or str(cfg["smtp_password"] or "")
    cfg["from_addr"] = str(cfg.get("from_addr") or cfg["smtp_user"] or "")
    cfg["from_name"] = _sanitize_header(cfg.get("from_name") or "PDF & Word Pro")

    host = _sanitize_header(cfg.get("smtp_host")).lower()
    if not host or any(ch in host for ch in " \t/@"):
        logger.warning("Hôte SMTP invalide : envoi désactivé.")
        cfg["smtp_host"] = ""
        cfg["enabled"] = False
    elif host not in SMTP_HOST_ALLOWLIST:
        logger.warning(
            "Hôte SMTP « %s » hors liste de confiance : la connexion exigera un "
            "certificat valide vérifiant le nom d'hôte.", host
        )
    cfg["smtp_host"] = host
    try:
        cfg["smtp_port"] = int(cfg.get("smtp_port", 587))
    except (TypeError, ValueError):
        cfg["smtp_port"] = 587
        logger.warning("Port SMTP invalide, repli sur 587.")
    cfg["enabled"] = bool(cfg["enabled"] and cfg["smtp_host"] and cfg["smtp_user"] and cfg["smtp_password"])
    return cfg


EMAIL_CONFIG = _load_email_config()

# ── Coordonnées vendeur (fichiers locaux ignorés ou variables d'environnement) ──

def _payment_config_path() -> Path:
    from config.paths import CONFIG_DIR
    return CONFIG_DIR / "payment_config.json"


def _secrets_file_path() -> Path:
    from config.paths import CONFIG_DIR
    return CONFIG_DIR / "secrets.json"


def _load_seller_config() -> dict:
    """Charge les coordonnées vendeur sans jamais les coder en dur dans le code."""
    cfg = {"name": "", "phone_receive_money": "", "notify_email": ""}
    secrets_path = _secrets_file_path()
    try:
        data = json.loads(secrets_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            cfg["notify_email"] = str(data.get("seller_email") or data.get("notify_email") or "").strip()
    except (OSError, ValueError, TypeError):
        pass

    path = _payment_config_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            seller = data.get("seller") if isinstance(data, dict) else None
            if isinstance(seller, dict):
                for key in cfg:
                    if seller.get(key):
                        cfg[key] = str(seller[key]).strip()
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("Config paiement illisible : %s", exc)

    # L'environnement prime sur les fichiers locaux.
    cfg["notify_email"] = os.environ.get("PDFWORD_SELLER_EMAIL", "").strip() or cfg["notify_email"]
    cfg["phone_receive_money"] = os.environ.get("PDFWORD_SELLER_PHONE", "").strip() or cfg["phone_receive_money"]
    cfg["name"] = os.environ.get("PDFWORD_SELLER_NAME", "").strip() or cfg["name"]
    return cfg


def get_seller_email() -> str:
    """Email de notification du vendeur (config/secrets.json ou PDFWORD_SELLER_EMAIL)."""
    return _load_seller_config()["notify_email"]


def get_receive_number() -> str:
    return _load_seller_config()["phone_receive_money"]


def get_seller_name() -> str:
    return _load_seller_config()["name"] or "PDF & Word Pro"


def get_momo_receivers() -> dict:
    """Numéros de réception par opérateur, lus dans la configuration locale."""
    number, name = get_receive_number(), get_seller_name()
    return {m: {"number": number, "name": name} for m in ("om", "moov", "mtn", "wave")}


def load_payment_config() -> dict:
    cfg = {
        "active_provider": ACTIVE_PAYMENT_PROVIDER,
        "seller": _load_seller_config(),
        "providers": PAYMENT_PROVIDERS,
        "webhook": {},
    }
    path = _payment_config_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for k in ("active_provider", "seller", "providers", "webhook"):
                    if k in data:
                        cfg[k] = data[k]
        except (ValueError, TypeError) as exc:
            logger.warning("Config paiement illisible : %s", exc)
    # L'email vendeur reste piloté par secrets.json / environnement.
    if isinstance(cfg.get("seller"), dict):
        cfg["seller"]["notify_email"] = get_seller_email()
    return cfg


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
    return {"active_provider": cfg.get("active_provider", "manual"),
            "receive_number": get_receive_number(), "providers": status}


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
    PlanFeature("5 opérations par jour",              True),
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


# ── Émission de clé (POSTE VENDEUR UNIQUEMENT) ────────────────────────────────

def generate_key_for_plan(plan_id: str, email: str) -> str:
    """Émet une clé pour un plan confirmé — exige le mode émetteur autorisé.

    Ne jamais appeler cette fonction sur une commande client non vérifiée.
    """
    from core.license import generate_license_key
    plan = get_plan(plan_id)
    if plan is None:
        raise ValueError(f"Plan inconnu : {plan_id}")
    return generate_license_key(plan.tier, email, days=plan.duration_days)


# ── Portail de paiement (page de commande manuelle) ───────────────────────────

def build_payment_url(plan_id: str, email: str = "", currency: str = "XAF") -> str:
    """Construit l'URL du portail externe optionnel avec les paramètres du plan."""
    plan = get_plan(plan_id)
    if plan is None or not PAYMENT_PORTAL_URL:
        return PAYMENT_PORTAL_URL
    params = {
        "plan":     plan_id,
        "currency": currency.upper(),
        "app":      "PDFWordPro",
        "v":        "2",
    }
    sep = "&" if "?" in PAYMENT_PORTAL_URL else "?"
    return f"{PAYMENT_PORTAL_URL}{sep}{urllib.parse.urlencode(params)}"


def _page_query_params() -> str:
    """Paramètres transmis à la page locale au moment de l'ouverture (jamais codés dedans)."""
    params = {}
    receive = get_receive_number()
    seller = get_seller_name()
    if receive:
        params["rx"] = receive
    if seller:
        params["rxname"] = seller
    support = SUPPORT_EMAIL or get_seller_email()
    if is_valid_email(support):
        params["support"] = support
    return urllib.parse.urlencode(params)


def get_payment_page_uri() -> str:
    """URI de la page locale de commande, avec les paramètres vendeur à l'exécution."""
    path = Path(__file__).resolve().parent.parent / "resources" / "payment.html"
    if not path.exists():
        return ""
    uri = path.as_uri()
    query = _page_query_params()
    return f"{uri}?{query}" if query else uri


def open_payment_portal(plan_id: str, email: str = "", currency: str = "XAF") -> bool:
    """Ouvre la page de commande manuelle dans le navigateur par défaut.

    Le numéro de réception du vendeur est transmis à l'exécution via l'URL de
    la page locale : il n'est pas codé en dur dans ``resources/payment.html``.
    """
    import webbrowser
    import os
    import tempfile

    plan = get_plan(plan_id)
    plan_name  = plan.name if plan else plan_id
    plan_price = plan.price_label_xaf if plan else ""
    external_url = build_payment_url(plan_id, email, currency)

    local_html: str | None = None
    try:
        candidates = [
            Path(__file__).resolve().parent.parent / "resources" / "payment.html",
            Path(__file__).resolve().parent.parent / "resources" / "payment" / "index.html",
        ]
        for c in candidates:
            if c.exists():
                local_html = get_payment_page_uri() if c.name == "payment.html" else c.as_uri()
                break
    except Exception as exc:
        logger.warning("Recherche de la page de paiement impossible : %s", exc)

    if local_html is None and external_url:
        try:
            html = _build_fallback_html(plan_name, plan_price, external_url)
            fd, tmp = tempfile.mkstemp(suffix=".html", prefix="pdfwordpro_payment_")
            os.close(fd)
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(html)
            local_html = Path(tmp).as_uri()
        except Exception as exc:
            logger.warning("Page temporaire impossible : %s", exc)

    target = local_html or external_url
    if not target:
        logger.warning("Aucune page de commande disponible.")
        return False

    # Méthode 1 : webbrowser.open (cross-platform)
    try:
        if webbrowser.open(target, new=2):
            logger.info("Page de commande ouverte dans le navigateur")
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


def _build_fallback_html(plan_name: str, plan_price: str, external_url: str) -> str:
    """Page HTML minimale si resources/payment.html est absent (lien externe)."""
    safe_name = html.escape(str(plan_name))
    safe_price = html.escape(str(plan_price))
    safe_url = html.escape(str(external_url), quote=True)
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8">
  <title>Commande — PDF &amp; Word Pro</title>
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
  </style>
</head>
<body>
  <div class="card">
    <h1>✦ PDF &amp; Word Pro</h1>
    <p>Plan sélectionné : <strong>{safe_name}</strong></p>
    <div class="price">{safe_price}</div>
    <p>Commande manuelle : le paiement est vérifié par le vendeur avant l'émission de votre clé.</p>
    <a class="btn" href="{safe_url}">Ouvrir la page de commande →</a>
  </div>
</body>
</html>"""


# ── Vérification de paiement (backend signé uniquement) ───────────────────────

@dataclass
class PaymentVerification:
    success:  bool
    plan_id:  str  = ""
    email:    str  = ""
    key:      str  = ""
    message:  str  = ""


def verify_payment_online(transaction_id: str, email: str) -> PaymentVerification:
    """Vérifie un paiement auprès d'un backend authentifié, si configuré.

    En mode manuel (défaut), aucune requête réseau n'est effectuée et aucun
    paiement n'est considéré comme confirmé : c'est le vendeur qui vérifie la
    réception effective avant d'émettre la clé.

    Pour un backend réel, définir ``PDFWORD_VERIFY_URL`` (HTTPS),
    ``PDFWORD_VERIFY_TOKEN`` (secret partagé) et un ``active_provider`` non
    manuel. La requête JSON est alors signée HMAC-SHA256 ; cette fonction ne
    retourne jamais de clé, l'émission restant du ressort du poste vendeur.
    """
    url = LICENSE_SERVER_URL or os.environ.get("PDFWORD_VERIFY_URL", "").strip()
    token = os.environ.get("PDFWORD_VERIFY_TOKEN", "").strip()
    cfg = load_payment_config()
    if (not url.startswith("https://") or not token
            or cfg.get("active_provider", "manual") == "manual"
            or not is_valid_email(email)):
        return PaymentVerification(
            success=False,
            message=(
                "Aucun backend de vérification automatique n'est configuré.\n\n"
                "Le vendeur vérifie manuellement la réception du paiement Mobile Money "
                "avant d'émettre et de vous transmettre votre clé de licence."
            ),
        )
    body = json.dumps(
        {"transaction_id": _sanitize_header(transaction_id), "email": email.strip()},
        separators=(",", ":"),
    ).encode("utf-8")
    signature = hmac.new(token.encode("utf-8"), body, hashlib.sha256).hexdigest()
    try:
        req = urllib.request.Request(
            url, data=body,
            headers={
                "Content-Type": "application/json",
                "X-PDFWordPro-Signature": signature,
                "User-Agent": "PDFWordPro/2",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if (data.get("status") == "ok"
                and str(data.get("email", "")).strip().lower() == email.strip().lower()):
            return PaymentVerification(
                success=True,
                plan_id=_sanitize_header(data.get("plan_id", "")),
                email=email.strip(),
                key="",
                message="Paiement confirmé par le prestataire. La clé sera émise par le vendeur.",
            )
        return PaymentVerification(success=False, message="Paiement non confirmé par le prestataire.")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Vérification distante indisponible : %s", exc)
        return PaymentVerification(
            success=False,
            message="Impossible de joindre le serveur de vérification. Contactez le vendeur avec votre reçu.",
        )


# ── Envoi email de licence (outil vendeur) ────────────────────────────────────

def _send_via_smtp(cfg: dict, recipients: list[str], message_str: str) -> None:
    """Envoie un message par SMTP avec vérification TLS (certificat + nom d'hôte)."""
    import smtplib

    ctx = ssl.create_default_context()
    host = cfg["smtp_host"]
    port = int(cfg.get("smtp_port", 587))
    user = cfg["smtp_user"]
    password = cfg["smtp_password"]
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=20, context=ctx) as server:
            server.login(user, password)
            server.sendmail(user, recipients, message_str)
    else:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.ehlo()
            server.starttls(context=ctx)
            server.ehlo()
            server.login(user, password)
            server.sendmail(user, recipients, message_str)


def send_license_email(to_email: str, to_name: str, plan_id: str, license_key: str) -> tuple[bool, str]:
    """Envoie la clé de licence par email via SMTP (à utiliser APRÈS vérification du paiement).

    Retourne (True, "") si l'envoi réussit, (False, message_erreur) sinon.
    Les en-têtes sont assainis et le corps HTML échappé.
    """
    cfg = EMAIL_CONFIG
    if not cfg.get("enabled"):
        return False, (
            "L'envoi email n'est pas configuré.\n\n"
            "Renseignez votre SMTP dans config/secrets.json "
            "(voir config/secrets.example.json) et mettez \"enabled\": true."
        )
    if not is_valid_email(to_email):
        return False, "Adresse email du destinataire invalide."

    safe_email = to_email.strip()
    safe_name = _sanitize_header(to_name) or "Client"
    plan = get_plan(plan_id)
    plan_name = plan.name if plan else _sanitize_header(plan_id)
    support = _sanitize_header(SUPPORT_EMAIL or get_seller_email())

    # Échappement HTML de toutes les valeurs interpolées dans le corps.
    esc_name = html.escape(safe_name)
    esc_plan = html.escape(plan_name)
    esc_email = html.escape(safe_email)
    esc_key = html.escape(_sanitize_header(license_key))
    esc_support = html.escape(support)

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
      <p style="font-size:1.1em;color:#1d2b22;">Bonjour <strong>{esc_name}</strong>,</p>
      <p style="color:#374151;line-height:1.7;margin:16px 0;">
        Merci pour votre commande <strong>{esc_plan}</strong>.<br>
        Voici votre clé de licence personnelle :
      </p>
      <div style="background:#f0f9f4;border:2px solid #0f4d2e;border-radius:12px;
                  padding:20px;text-align:center;margin:20px 0;">
        <p style="font-size:0.85em;color:#64748b;margin-bottom:8px;">CLEF DE LICENCE</p>
        <code style="font-size:1.3em;font-weight:bold;color:#0f4d2e;letter-spacing:2px;
                     font-family:'Courier New',monospace;">{esc_key}</code>
      </div>
      <div style="background:#f8fafc;border-radius:8px;padding:16px;margin:16px 0;">
        <p style="font-weight:bold;color:#0f4d2e;margin-bottom:8px;">Comment activer :</p>
        <ol style="color:#374151;line-height:1.9;margin:0;padding-left:20px;">
          <li>Ouvrez PDF &amp; Word Pro</li>
          <li>Cliquez sur <strong>Plans &amp; Licences</strong> dans le menu</li>
          <li>Sélectionnez l'onglet <strong>Activer une clé</strong></li>
          <li>Collez la clé ci-dessus avec votre email d'achat et cliquez <strong>Activer</strong></li>
        </ol>
      </div>
      <p style="color:#64748b;font-size:0.9em;line-height:1.6;">
        Plan : <strong>{esc_plan}</strong><br>
        Email : {esc_email}<br>
        Support : {f'<a href="mailto:{html.escape(support, quote=True)}" style="color:#0f4d2e;">{esc_support}</a>' if is_valid_email(support) else esc_support}
      </p>
    </div>
    <div style="background:#0f4d2e;padding:16px;text-align:center;color:rgba(255,255,255,0.6);font-size:0.82em;">
      © 2026 PDF &amp; Word Pro — Traitement des documents 100 % local
    </div>
  </div>
</body>
</html>"""

    body_text = (
        f"Bonjour {safe_name},\n\n"
        f"Merci pour votre commande {plan_name}.\n\n"
        f"Votre clé de licence :\n{_sanitize_header(license_key)}\n\n"
        "Comment activer :\n"
        "1. Ouvrez PDF & Word Pro\n"
        "2. Allez dans Plans & Licences → Activer une clé\n"
        "3. Collez la clé avec votre email d'achat et cliquez Activer\n\n"
        + (f"Support : {support}\n" if support else "")
    )

    try:
        from email.mime.multipart import MIMEMultipart
        from email.mime.text import MIMEText

        msg = MIMEMultipart("alternative")
        msg["Subject"] = Header(subject, "utf-8")
        msg["From"]    = _format_address(cfg["from_name"], cfg["from_addr"] or cfg["smtp_user"])
        msg["To"]      = _format_address("", safe_email)

        msg.attach(MIMEText(body_text, "plain", "utf-8"))
        msg.attach(MIMEText(body_html, "html", "utf-8"))

        _send_via_smtp(cfg, [safe_email], msg.as_string())
        logger.info("Email de licence envoyé (plan=%s)", plan_id)
        return True, ""
    except Exception as exc:  # noqa: BLE001
        logger.error("Envoi email échoué : %s", exc)
        return False, (
            f"Impossible d'envoyer l'email : {exc}\n\n"
            "Transmettez la clé manuellement au client après vérification du paiement."
        )


# ── Journal des commandes (trace minimale, non sensible) ──────────────────────

def _log_order(record: dict) -> None:
    """Enregistre une trace minimale : aucune clé ni donnée personnelle n'est stockée."""
    try:
        from config.paths import DATA_DIR
        log_file = DATA_DIR / "orders.json"
        orders = []
        if log_file.exists():
            try:
                orders = json.loads(log_file.read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError):
                orders = []
        safe_record = {
            "ref": _sanitize_header(record.get("ref", "")),
            "date": _sanitize_header(record.get("date", "")),
            "plan_id": _sanitize_header(record.get("plan_id", "")),
            "amount_xaf": record.get("amount_xaf", 0),
            "status": _sanitize_header(record.get("status", "en_attente")),
        }
        orders.append(safe_record)
        log_file.write_text(json.dumps(orders, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Impossible d'enregistrer la commande : %s", exc)


def _notify_seller(ref: str, plan_id: str, method: str,
                   buyer_email: str, tx_ref: str = "") -> None:
    """Notifie le vendeur d'une commande à vérifier. N'émet aucune clé."""
    cfg = EMAIL_CONFIG
    if not cfg.get("enabled"):
        return
    seller = get_seller_email().strip()
    if not seller or not is_valid_email(seller) or seller.lower() == buyer_email.strip().lower():
        return
    plan = get_plan(plan_id)
    plan_name = plan.name if plan else _sanitize_header(plan_id)
    price = plan.price_label_xaf if plan else ""
    method_label = {"om": "Orange Money", "moov": "Moov Money", "mtn": "MTN MoMo", "wave": "Wave"}.get(method, method)
    subject = f"[PDF & Word Pro] Commande manuelle {ref} à vérifier - {plan_name}"
    body = (
        "Nouvelle commande manuelle déclarée dans l'application.\n\n"
        f"Référence : {_sanitize_header(ref)}\n"
        f"Plan : {plan_name} ({price})\n"
        f"Méthode : {_sanitize_header(method_label)}\n"
        f"Référence transaction : {_sanitize_header(tx_ref) or '-'}\n"
        f"Email du client (pour l'envoi de la clé) : {buyer_email.strip()}\n\n"
        "Action : vérifiez la réception effective du paiement Mobile Money avant "
        "d'émettre la clé depuis le poste vendeur (PDFWORD_LICENSE_ISSUER=true)."
    )
    try:
        from email.mime.text import MIMEText
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = Header(_sanitize_header(subject), "utf-8")
        msg["From"] = _format_address(cfg["from_name"], cfg["from_addr"] or cfg["smtp_user"])
        msg["To"] = _format_address("", seller)
        _send_via_smtp(cfg, [seller], msg.as_string())
        logger.info("Notification vendeur envoyée pour %s", _sanitize_header(ref))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Notification vendeur non envoyée : %s", exc)


def process_order(plan_id: str, email: str, fullname: str,
                  method: str, phone: str = "", tx_ref: str = "") -> dict:
    """Enregistre une commande manuelle en attente de vérification du vendeur.

    Aucune clé n'est générée ni envoyée automatiquement : la clé est émise
    uniquement après que le vendeur a confirmé la réception du paiement.
    """
    import time
    from datetime import datetime

    ts = int(time.time())
    rnd = "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))
    ref = f"PWPRO-{ts}-{rnd}"

    email = (email or "").strip()
    plan = get_plan(plan_id)
    if plan is None or plan_id == "free":
        return {"ok": False, "key": "", "ref": ref, "email_sent": False,
                "message": "Plan invalide."}
    if not is_valid_email(email):
        return {"ok": False, "key": "", "ref": ref, "email_sent": False,
                "message": "Adresse email invalide."}

    _log_order({
        "ref": ref,
        "date": datetime.now().isoformat(timespec="seconds"),
        "plan_id": plan_id,
        "amount_xaf": plan.price_xaf,
        "status": "en_attente_de_verification_vendeur",
    })
    _notify_seller(ref, plan_id, method, email, (tx_ref or "").strip())
    logger.info("Commande manuelle enregistrée : ref=%s plan=%s", ref, plan_id)

    receive = get_receive_number()
    receiver_line = (
        f"Numéro de réception : {receive}\n"
        if receive else "Numéro de réception : contactez le vendeur depuis l'application.\n"
    )
    message = (
        "Commande enregistrée, en attente de vérification.\n\n"
        f"Plan : {plan.name}\n"
        f"Montant : {plan.price_label_xaf}\n"
        f"Référence : {ref}\n"
        f"{receiver_line}\n"
        "Envoyez le montant exact par Mobile Money et conservez la référence de "
        "transaction. Aucune clé n'est générée automatiquement : le vendeur "
        "vérifie la réception du paiement avant d'émettre et de vous transmettre "
        "votre clé de licence.\n\n"
        "Une fois la clé reçue, activez-la dans : Plans & Licences → Activer une clé."
    )
    return {
        "ok": True,
        "key": "",
        "ref": ref,
        "email_sent": False,
        "status": "pending_seller_verification",
        "message": message,
        "plan_name": plan.name,
        "receiver": receive,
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
