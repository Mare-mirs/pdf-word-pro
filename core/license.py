"""Moteur de licence PDF & Word Pro.

Niveaux
───────
  FREE        : fonctionnalités de base, 5 opérations/jour, filigrane « Essai »
  PRO         : toutes les fonctionnalités, 1 utilisateur, usage illimité
  ENTERPRISE  : toutes les fonctionnalités + traitement par lots, multi-poste

Format de clé
─────────────
  PWPRO-XXXXX-XXXXX-XXXXX-XXXXX
  Chaque groupe : 5 caractères base36 (chiffres + lettres majuscules)
  La clé encode : niveau | email_hash | date_expiration | checksum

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
import random
import string
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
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

# Limites du niveau Free
FREE_DAILY_OPS     = 5       # opérations par jour
FREE_MAX_PAGES     = 20      # pages max par document
FREE_WATERMARK     = True    # filigrane « Essai » sur les sorties

# Secret interne de dérivation (ne jamais exposer)
_SECRET = b"PDFWordPro_2026_@MartialM"

# Chemin du fichier de licence
def _license_path() -> Path:
    from config.paths import CONFIG_DIR
    return CONFIG_DIR / "license.json"


# ── Clé de machine ────────────────────────────────────────────────────────────

def _machine_id() -> bytes:
    """Dérive un identifiant de machine reproductible (hostname + username)."""
    raw = f"{platform.node()}:{os.environ.get('USERNAME', os.environ.get('USER', 'user'))}"
    return hashlib.sha256(raw.encode("utf-8")).digest()


def _xor_bytes(data: bytes, key: bytes) -> bytes:
    if not key:
        return data
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


# ── Génération et validation de clé ──────────────────────────────────────────

_B36 = string.digits + string.ascii_uppercase


def _to_base36(n: int, width: int = 5) -> str:
    result = ""
    while n:
        result = _B36[n % 36] + result
        n //= 36
    return result.zfill(width)


def _from_base36(s: str) -> int:
    return int(s, 36)


def generate_license_key(tier: str, email: str, days: int = 365) -> str:
    """Génère une clé de licence valide.

    Structure interne des 25 caractères (5 groupes de 5) :
      G1 : tier_id (1 car) + 4 chars aléatoires
      G2 : 5 premiers chars du hash email
      G3 : date expiration (jours depuis epoch / 100, base36)
      G4 : 5 chars aléatoires
      G5 : checksum HMAC tronqué à 5 chars
    """
    tier_id = {"free": "0", "pro": "1", "enterprise": "2"}.get(tier, "0")
    email_hash = hashlib.sha256(email.lower().encode()).hexdigest()[:4].upper()
    rand1 = "".join(random.choices(_B36, k=4))
    rand2 = "".join(random.choices(_B36, k=5))

    expiry_days = int(time.time() // 86400) + days  # jours depuis epoch unix
    g3 = _to_base36(expiry_days, 5)

    g1 = f"{tier_id}{rand1}"
    g2 = f"{email_hash}1"   # +1 char padding
    g4 = rand2
    payload = f"{g1}{g2}{g3}{g4}"
    mac = hmac.new(_SECRET, payload.encode(), hashlib.sha256).hexdigest()[:5].upper()

    groups = [g1, g2, g3, g4, mac]
    return "PWPRO-" + "-".join(groups)


def _parse_key(key: str) -> dict | None:
    """Parse et valide une clé. Retourne None si invalide."""
    key = key.strip().upper().replace(" ", "")
    if not key.startswith("PWPRO-"):
        return None
    parts = key[6:].split("-")
    if len(parts) != 5 or any(len(p) != 5 for p in parts):
        return None

    g1, g2, g3, g4, g5 = parts
    tier_id = g1[0]
    tier = {"0": TIER_FREE, "1": TIER_PRO, "2": TIER_ENTERPRISE}.get(tier_id)
    if tier is None:
        return None

    try:
        expiry_days = _from_base36(g3)
    except ValueError:
        return None

    # Windows: date.fromtimestamp() échoue si le timestamp dépasse 32503680000 (~an 3000)
    # On borne l'expiry à une valeur raisonnable avant la conversion.
    try:
        ts = expiry_days * 86400
        # Borne max : 32503680000 (01/01/3000) pour compatibilité Windows
        if ts < 0 or ts > 32503680000:
            return None
        expiry_date = date.fromtimestamp(ts)
    except (OSError, OverflowError, ValueError):
        return None

    # Vérification du checksum
    payload = f"{g1}{g2}{g3}{g4}"
    expected_mac = hmac.new(_SECRET, payload.encode(), hashlib.sha256).hexdigest()[:5].upper()
    if not hmac.compare_digest(g5, expected_mac):
        return None

    return {"tier": tier, "expiry": expiry_date}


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
        except ValueError:
            return False

    @property
    def days_remaining(self) -> int:
        if not self.expiry:
            return 0
        try:
            delta = date.fromisoformat(self.expiry) - date.today()
            return max(0, delta.days)
        except ValueError:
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
            decrypted = _xor_bytes(raw, _machine_id())
            data = json.loads(decrypted.decode("utf-8"))
            known = {k: v for k, v in data.items() if k in LicenseInfo.__dataclass_fields__}
            self._info = LicenseInfo(**known)
        except Exception as exc:   # noqa: BLE001
            logger.warning("Licence illisible, réinitialisation Free : %s", exc)
            self._info = LicenseInfo()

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
        """Tente d'activer une clé de licence. Retourne (succès, message)."""
        parsed = _parse_key(key)
        if parsed is None:
            return False, "Clé de licence invalide. Vérifiez la saisie."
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
        """Vérifie si une fonctionnalité est accessible."""
        ok, msg = self._info.can_perform_operation()
        return ok, msg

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
