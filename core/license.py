"""Moteur de licence PDF & Word Pro.

Niveaux
───────
  FREE        : fonctionnalités de base, 5 opérations/jour, filigrane « Essai »
  PRO         : toutes les fonctionnalités, 1 utilisateur, usage illimité
  ENTERPRISE  : toutes les fonctionnalités + traitement par lots, multi-poste

Format de clé
─────────────
  PWPRO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX
  Chaque groupe : 5 caractères base36 (chiffres + lettres majuscules)
  La clé encode : niveau | empreinte email (g2[:4]) | date_expiration | aléa | HMAC

Secret & émission
─────────────────
  Aucun secret n'est codé en dur dans le code source. Le secret HMAC est propre
  à chaque installation : il est lu depuis ``PDFWORD_LICENSE_SECRET`` ou
  ``config/secrets.json`` (champ ``license_secret``, fichier ignoré par git),
  et généré aléatoirement via ``secrets.token_hex(32)`` à la première demande.
  L'émission de clés est réservée à un émetteur autorisé
  (``PDFWORD_LICENSE_ISSUER=true``) : un client ne peut pas s'auto-émettre
  une clé payante. Les clés sont liées à une adresse email (vérifiée à
  l'activation via g2 = sha256(email)[:4]).

Compatibilité
─────────────
  Les licences déjà activées localement dans ``config/license.json`` restent
  valides telles quelles (leur état est conservé). En revanche, les anciennes
  clés signées avec l'ancien secret codé en dur ne sont plus acceptées : elles
  doivent être réémises par l'émetteur officiel avec le secret de l'installation.

Stockage
────────
  config/license.json — chiffré par XOR avec MACHINE_ID dérivé du hostname
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import platform
import re
import secrets
import string
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

# ── Constantes ────────────────────────────────────────────────────────────────

TIER_FREE       = "free"
TIER_PRO        = "pro"
TIER_ENTERPRISE = "enterprise"

TIER_LABELS = {
    TIER_FREE:       "Gratuit",
    TIER_PRO:        "Pro",
    TIER_ENTERPRISE: "Entreprise",
}

TIER_COLORS = {
    TIER_FREE:       "#64748b",
    TIER_PRO:        "#1b6b3f",
    TIER_ENTERPRISE: "#7c3aed",
}

_TIER_RANK = {TIER_FREE: 0, TIER_PRO: 1, TIER_ENTERPRISE: 2}

# Limites du niveau Free
FREE_DAILY_OPS     = 5       # opérations par jour
FREE_MAX_PAGES     = 20      # pages max par document
FREE_WATERMARK     = True    # filigrane « Essai » sur les sorties

# Accès par fonctionnalité (niveau minimal requis). Une fonctionnalité inconnue
# est traitée comme Premium (échec fermé).
FEATURE_TIERS: dict[str, str] = {
    "free": TIER_FREE, "basic": TIER_FREE, "view": TIER_FREE,
    "merge": TIER_FREE, "split": TIER_FREE, "compress": TIER_FREE,
    "ocr": TIER_FREE, "pdf_to_word": TIER_FREE,
    "premium": TIER_PRO, "batch": TIER_PRO, "batch_processing": TIER_PRO,
    "ocr_unlimited": TIER_PRO, "pdf_to_word_hd": TIER_PRO,
    "advanced_analysis": TIER_PRO, "visual_comparison": TIER_PRO,
    "multi_export": TIER_PRO, "no_watermark": TIER_PRO,
    "advanced_workflows": TIER_PRO, "statistics": TIER_PRO,
    "priority_support": TIER_PRO, "pdf_editor": TIER_PRO,
    "templates": TIER_PRO, "smart_merge": TIER_PRO,
    "security": TIER_PRO, "watermark_remove": TIER_PRO,
    "enterprise": TIER_ENTERPRISE, "multi_poste": TIER_ENTERPRISE,
    "multi_station": TIER_ENTERPRISE, "central_admin": TIER_ENTERPRISE,
    "team_reports": TIER_ENTERPRISE, "api_integration": TIER_ENTERPRISE,
}

_SECRET_ENV  = "PDFWORD_LICENSE_SECRET"
_ISSUER_ENV  = "PDFWORD_LICENSE_ISSUER"
_PLACEHOLDER_MARKERS = ("CHANGE", "VOTRE", "EXAMPLE", "PLACEHOLDER", "GENERER", "XXXX")
_RUNTIME_SECRET: bytes | None = None

# Chemin du fichier de licence
def _license_path() -> Path:
    from config.paths import CONFIG_DIR
    return CONFIG_DIR / "license.json"


def _secrets_path() -> Path:
    from config.paths import CONFIG_DIR
    return CONFIG_DIR / "secrets.json"


# ── Secret par installation ───────────────────────────────────────────────────

def _is_usable_secret(value: object) -> bool:
    """Rejette les valeurs vides ou les placeholders des fichiers d'exemple."""
    if not isinstance(value, str):
        return False
    secret = value.strip()
    return len(secret) >= 16 and not any(m in secret.upper() for m in _PLACEHOLDER_MARKERS)


def _get_secret() -> bytes:
    """Secret HMAC par installation (jamais codé en dur).

    Ordre de priorité : variable d'environnement ``PDFWORD_LICENSE_SECRET``,
    champ ``license_secret`` de ``config/secrets.json``, puis génération
    aléatoire ``secrets.token_hex(32)`` persistée dans ce même fichier ignoré.
    """
    global _RUNTIME_SECRET

    env_secret = os.environ.get(_SECRET_ENV, "").strip()
    if env_secret:
        return hashlib.sha256(env_secret.encode("utf-8")).digest()

    path = _secrets_path()
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and _is_usable_secret(data.get("license_secret")):
                return hashlib.sha256(data["license_secret"].strip().encode("utf-8")).digest()
    except (OSError, ValueError, TypeError) as exc:
        logger.warning("Lecture du secret de licence impossible : %s", exc)

    if _RUNTIME_SECRET is not None:
        return _RUNTIME_SECRET

    generated = secrets.token_hex(32)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        data: dict = {}
        if path.exists():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = loaded
            except (OSError, ValueError, TypeError):
                pass
        data["license_secret"] = generated
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except OSError as exc:
        logger.error("Impossible de persister le secret de licence : %s", exc)
        logger.warning("Secret de licence éphémère : les clés ne survivront pas au redémarrage.")

    _RUNTIME_SECRET = hashlib.sha256(generated.encode("utf-8")).digest()
    return _RUNTIME_SECRET


# ── Clé de machine ────────────────────────────────────────────────────────────

def _machine_id() -> bytes:
    """Dérive un identifiant de machine reproductible (hostname + username)."""
    raw = f"{platform.node()}:{os.environ.get('USERNAME', os.environ.get('USER', 'user'))}"
    return hashlib.sha256(raw.encode("utf-8")).digest()


def _xor_bytes(data: bytes, key: bytes) -> bytes:
    if not key:
        return data
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


# ── Validation email & génération de clé ─────────────────────────────────────

_B36 = string.digits + string.ascii_uppercase
_GROUP_RE = re.compile(r"^[0-9A-Z]{5}$")
_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)


def is_valid_email(email: str) -> bool:
    """Valide une adresse email (rejette CR/LF, caractères de contrôle et formats invalides)."""
    if not isinstance(email, str):
        return False
    value = email.strip()
    if not value or len(value) > 254:
        return False
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        return False
    return bool(_EMAIL_RE.fullmatch(value))


def _email_hash(email: str) -> str:
    """Empreinte courte de l'email lié à la clé (4 caractères hexadécimaux)."""
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()[:4].upper()


def _secure_b36(length: int) -> str:
    return "".join(secrets.choice(_B36) for _ in range(length))


def _to_base36(n: int, width: int = 5) -> str:
    result = ""
    while n:
        result = _B36[n % 36] + result
        n //= 36
    return result.zfill(width)


def _from_base36(s: str) -> int:
    return int(s, 36)


def generate_license_key(tier: str, email: str, days: int = 365) -> str:
    """Génère une clé de licence — RÉSERVÉ À L'ÉMETTEUR AUTORISÉ.

    Nécessite ``PDFWORD_LICENSE_ISSUER=true`` (serveur / poste du propriétaire) :
    l'application cliente ne peut pas s'auto-émettre de clé payante.
    La clé est liée à ``email`` et signée avec le secret de l'installation.

    Structure interne des 25 caractères (5 groupes de 5) :
      G1 : tier_id (1 car) + 4 chars aléatoires
      G2 : 4 premiers chars du sha256(email) + 1 char de remplissage
      G3 : date expiration (jours depuis epoch UTC, base36)
      G4 : 5 chars aléatoires
      G5 : HMAC-SHA256 tronqué à 5 chars
    """
    if os.environ.get(_ISSUER_ENV, "").strip().lower() not in ("1", "true", "yes", "on"):
        raise PermissionError(
            "L'émission de clés est réservée à l'émetteur officiel "
            "(PDFWORD_LICENSE_ISSUER=true)."
        )
    if tier not in _TIER_RANK:
        raise ValueError(f"Niveau de licence inconnu : {tier}")
    if not is_valid_email(email):
        raise ValueError("Adresse email invalide pour l'émission de la clé.")
    if not isinstance(days, int) or days <= 0 or days > 36500:
        raise ValueError("Durée de licence invalide.")

    tier_id = {TIER_FREE: "0", TIER_PRO: "1", TIER_ENTERPRISE: "2"}[tier]
    g1 = f"{tier_id}{_secure_b36(4)}"
    g2 = f"{_email_hash(email)}1"
    g3 = _to_base36(int(time.time() // 86400) + days, 5)
    g4 = _secure_b36(5)
    payload = f"{g1}{g2}{g3}{g4}"
    mac = hmac.new(_get_secret(), payload.encode("ascii"), hashlib.sha256).hexdigest()[:5].upper()
    return "PWPRO-" + "-".join([g1, g2, g3, g4, mac])


def _parse_key(key: str) -> dict | None:
    """Parse et valide une clé (HMAC, format, expiration). Retourne None si invalide."""
    if not isinstance(key, str):
        return None
    key = key.strip().upper().replace(" ", "")
    if not key.startswith("PWPRO-"):
        return None
    parts = key[6:].split("-")
    if len(parts) != 5 or any(not _GROUP_RE.fullmatch(p) for p in parts):
        return None

    g1, g2, g3, g4, g5 = parts
    tier = {"0": TIER_FREE, "1": TIER_PRO, "2": TIER_ENTERPRISE}.get(g1[0])
    if tier is None:
        return None

    try:
        expiry_days = _from_base36(g3)
    except ValueError:
        return None
    # Échec fermé sur toute date d'expiration invalide ou hors bornes Windows.
    ts = expiry_days * 86400
    if expiry_days <= 0 or ts > 32503680000:  # 01/01/3000
        return None
    try:
        expiry_date = datetime.fromtimestamp(ts, tz=timezone.utc).date()
    except (OSError, OverflowError, ValueError):
        return None

    payload = f"{g1}{g2}{g3}{g4}"
    expected_mac = hmac.new(
        _get_secret(), payload.encode("ascii"), hashlib.sha256
    ).hexdigest()[:5].upper()
    if not hmac.compare_digest(g5, expected_mac):
        return None

    return {"tier": tier, "expiry": expiry_date, "email_hash": g2[:4]}


# ── Modèle de licence ─────────────────────────────────────────────────────────

@dataclass
class LicenseInfo:
    tier:       str   = TIER_FREE
    email:      str   = ""
    key:        str   = ""
    expiry:     str   = ""   # ISO date string "YYYY-MM-DD" ou ""
    activated:  bool  = False
    daily_ops:  int   = 0    # opérations effectuées aujourd'hui
    ops_date:   str   = ""   # date du compteur quotidien "YYYY-MM-DD"

    # ── Propriétés dérivées ───────────────────────────────────────────────────

    @property
    def is_free(self) -> bool:
        return self.tier == TIER_FREE

    @property
    def is_pro(self) -> bool:
        return self.tier in (TIER_PRO, TIER_ENTERPRISE)

    @property
    def is_enterprise(self) -> bool:
        return self.tier == TIER_ENTERPRISE

    @property
    def is_expired(self) -> bool:
        if not self.expiry:
            return False
        try:
            return date.today() > date.fromisoformat(self.expiry)
        except (ValueError, TypeError):
            # Date d'expiration corrompue : échec fermé.
            return True

    @property
    def days_remaining(self) -> int:
        if not self.expiry:
            return 0
        try:
            delta = date.fromisoformat(self.expiry) - date.today()
            return max(0, delta.days)
        except (ValueError, TypeError):
            return 0

    @property
    def tier_label(self) -> str:
        if self.is_expired and not self.is_free:
            return f"{TIER_LABELS.get(self.tier, self.tier)} (expiré)"
        return TIER_LABELS.get(self.tier, self.tier)

    @property
    def tier_color(self) -> str:
        return TIER_COLORS.get(self.tier, "#64748b")

    # ── Vérifications de permission ───────────────────────────────────────────

    def can_use_premium(self) -> bool:
        """True si les fonctionnalités Premium sont débloquées."""
        return self.is_pro and not self.is_expired

    def can_perform_operation(self) -> tuple[bool, str]:
        """Vérifie si une nouvelle opération est autorisée."""
        if self.can_use_premium():
            return True, ""
        # Niveau Free : limite quotidienne
        today = date.today().isoformat()
        count = self.daily_ops if self.ops_date == today else 0
        if count >= FREE_DAILY_OPS:
            return False, (
                f"Limite gratuite atteinte ({FREE_DAILY_OPS} opérations/jour). "
                "Passez en version Pro pour un usage illimité."
            )
        return True, ""

    def check_page_limit(self, page_count: int) -> tuple[bool, str]:
        """Vérifie la limite de pages pour le niveau Free."""
        if self.can_use_premium():
            return True, ""
        if page_count > FREE_MAX_PAGES:
            return False, (
                f"Le niveau gratuit est limité à {FREE_MAX_PAGES} pages par document "
                f"(ce document en contient {page_count}). Passez en Pro."
            )
        return True, ""

    def can_use(self, feature: str = "") -> tuple[bool, str]:
        """Vérifie l'accès à une fonctionnalité selon le niveau de licence.

        Sans argument, conserve le comportement historique (compteur quotidien).
        Une fonctionnalité inconnue exige au minimum le niveau Pro (échec fermé).
        """
        if self.is_expired and not self.is_free:
            return False, "Votre licence est expirée. Renouvelez-la pour continuer."
        if not feature:
            return self.can_perform_operation()

        name = str(feature).strip().lower()
        required = FEATURE_TIERS.get(name, TIER_PRO)
        if _TIER_RANK.get(self.tier, -1) < _TIER_RANK[required]:
            label = TIER_LABELS.get(required, required)
            return False, (
                f"✦ {feature} est réservée à la version {label}.\n\n"
                f"Passez en version {label} pour débloquer cette fonctionnalité."
            )
        if self.is_free:
            return self.can_perform_operation()
        return True, ""


# ── Gestionnaire de licence ───────────────────────────────────────────────────

class LicenseManager:
    """Charge, sauvegarde et vérifie la licence de l'application."""

    def __init__(self):
        self._info: LicenseInfo = LicenseInfo()
        self._load()

    # ── Persistance ──────────────────────────────────────────────────────────

    def _load(self) -> None:
        path = _license_path()
        if not path.exists():
            return
        try:
            raw = path.read_bytes()
        except OSError as exc:
            # Erreur transitoire (permission, verrouillage) : on ne rétrograde
            # pas silencieusement l'utilisateur en mode Gratuit.
            logger.error("Lecture de la licence impossible, état conservé : %s", exc)
            return
        try:
            decrypted = _xor_bytes(raw, _machine_id())
            data = json.loads(decrypted.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Structure de licence invalide")
            known = {k: v for k, v in data.items() if k in LicenseInfo.__dataclass_fields__}
            self._info = LicenseInfo(**known)
        except (ValueError, TypeError, UnicodeDecodeError) as exc:
            logger.error("Licence corrompue, état conservé : %s", exc)

    def _save(self) -> None:
        path = _license_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(asdict(self._info), ensure_ascii=False, indent=2).encode("utf-8")
        encrypted = _xor_bytes(raw, _machine_id())
        path.write_bytes(encrypted)

    # ── API publique ──────────────────────────────────────────────────────────

    @property
    def info(self) -> LicenseInfo:
        return self._info

    def activate(self, key: str, email: str) -> tuple[bool, str]:
        """Tente d'activer une clé liée à ``email``. Retourne (succès, message)."""
        if not is_valid_email(email):
            return False, "Adresse email invalide. Indiquez l'email utilisé lors de l'achat."
        parsed = _parse_key(key)
        if parsed is None:
            return False, "Clé de licence invalide. Vérifiez la saisie."
        if not hmac.compare_digest(_email_hash(email), parsed["email_hash"]):
            return False, (
                "Cette clé n'est pas associée à cette adresse email. "
                "Vérifiez l'email utilisé lors de la commande."
            )
        if parsed["expiry"] < date.today():
            return False, "Cette clé de licence est expirée."
        self._info.tier      = parsed["tier"]
        self._info.email     = email.strip()
        self._info.key       = key.strip().upper()
        self._info.expiry    = parsed["expiry"].isoformat()
        self._info.activated = True
        self._save()
        label = TIER_LABELS.get(parsed["tier"], parsed["tier"])
        return True, f"Licence {label} activée jusqu'au {parsed['expiry'].strftime('%d/%m/%Y')}."

    def deactivate(self) -> None:
        """Repasse en niveau Free."""
        self._info = LicenseInfo()
        path = _license_path()
        if path.exists():
            path.unlink(missing_ok=True)

    def record_operation(self) -> None:
        """Incrémente le compteur quotidien d'opérations (niveau Free)."""
        today = date.today().isoformat()
        if self._info.ops_date != today:
            self._info.daily_ops = 0
            self._info.ops_date  = today
        self._info.daily_ops += 1
        self._save()

    def can_use(self, feature: str = "") -> tuple[bool, str]:
        """Vérifie si une fonctionnalité est accessible pour le niveau actuel."""
        return self._info.can_use(feature)

    def require_premium(self, feature_name: str = "") -> tuple[bool, str]:
        """Retourne (False, message) si Premium requis non satisfait."""
        if self._info.can_use_premium():
            return True, ""
        label = feature_name or "cette fonctionnalité"
        return False, (
            f"✦ {label} est réservée à la version Pro.\n\n"
            "Passez en Pro pour débloquer toutes les fonctionnalités avancées."
        )


# ── Singleton global ──────────────────────────────────────────────────────────

_manager: LicenseManager | None = None


def get_license_manager() -> LicenseManager:
    global _manager
    if _manager is None:
        _manager = LicenseManager()
    return _manager


def license_info() -> LicenseInfo:
    return get_license_manager().info
