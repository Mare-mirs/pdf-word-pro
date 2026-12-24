"""Tests de sécurité : licence, SMTP, chemins, SSRF et paiement manuel."""
from __future__ import annotations

import hashlib
import hmac
import json
import socket
import ssl
from pathlib import Path

import pytest

from core import license as lic
from core.exceptions import ValidationError
from services import html_service, payment_service
from modules.premium.batch_panel import _safe_merge_filename

ROOT = Path(__file__).resolve().parent.parent


# ─────────────────────────────────────────────────────────────────────────────
# Licence : secret par installation, émetteur, liaison email, expirations
# ─────────────────────────────────────────────────────────────────────────────

def test_no_hardcoded_secret_in_license_source():
    src = (ROOT / "core" / "license.py").read_text(encoding="utf-8")
    assert "_SECRET = b\"" not in src
    assert "PDFWordPro_2026" not in src
    assert "secrets.token_hex(32)" in src


def test_secret_is_random_and_persisted(monkeypatch, tmp_path):
    secret_file = tmp_path / "secrets.json"
    monkeypatch.setattr(lic, "_secrets_path", lambda: secret_file)
    monkeypatch.delenv(lic._SECRET_ENV, raising=False)
    monkeypatch.setattr(lic, "_RUNTIME_SECRET", None)

    first = lic._get_secret()
    assert secret_file.exists()
    data = json.loads(secret_file.read_text(encoding="utf-8"))
    assert len(data["license_secret"]) == 64
    assert first == hashlib.sha256(data["license_secret"].encode()).digest()

    # Une seconde installation génère un secret différent.
    other_file = tmp_path / "other_secrets.json"
    monkeypatch.setattr(lic, "_secrets_path", lambda: other_file)
    monkeypatch.setattr(lic, "_RUNTIME_SECRET", None)
    second = lic._get_secret()
    assert second != first


def test_generate_key_requires_issuer_mode(monkeypatch):
    monkeypatch.setenv(lic._SECRET_ENV, "test-secret-" + "x" * 40)
    monkeypatch.delenv(lic._ISSUER_ENV, raising=False)
    with pytest.raises(PermissionError):
        lic.generate_license_key("pro", "client@example.com")


def test_key_is_bound_to_email(monkeypatch, tmp_path):
    monkeypatch.setenv(lic._SECRET_ENV, "test-secret-" + "x" * 40)
    monkeypatch.setenv(lic._ISSUER_ENV, "true")
    monkeypatch.setattr(lic, "_license_path", lambda: tmp_path / "license.json")

    key = lic.generate_license_key("pro", "alice@example.com", days=30)
    assert key.startswith("PWPRO-")

    mgr = lic.LicenseManager()
    ok, _ = mgr.activate(key, "alice@example.com")
    assert ok is True
    assert mgr.info.tier == "pro"

    # Même clé avec un autre email : refus.
    ok, msg = mgr.activate(key, "bob@example.com")
    assert ok is False
    assert "email" in msg.lower()

    # La casse de l'email ne change pas l'empreinte.
    ok, _ = mgr.activate(key, "  ALICE@Example.com  ")
    assert ok is True


def test_parse_key_fails_closed_on_malformed_expiry(monkeypatch):
    secret = "test-secret-" + "y" * 40
    monkeypatch.setenv(lic._SECRET_ENV, secret)
    monkeypatch.setenv(lic._ISSUER_ENV, "true")
    key = lic.generate_license_key("enterprise", "alice@example.com", days=10)
    parts = key[6:].split("-")
    parts[2] = "ZZZZZ"  # base36 invalide / expiration corrompue
    payload = "".join(parts[:4])
    mac = hmac.new(hashlib.sha256(secret.encode()).digest(),
                   payload.encode("ascii"), hashlib.sha256).hexdigest()[:5].upper()
    tampered = "PWPRO-" + "-".join(parts[:4] + [mac])
    assert lic._parse_key(tampered) is None
    assert lic._parse_key("PWPRO-00000-00000-00000-00000-00000") is None
    assert lic._parse_key("not-a-key") is None


def test_can_use_per_feature_tier_gating():
    free = lic.LicenseInfo(tier=lic.TIER_FREE)
    assert free.can_use("merge")[0] is True
    assert free.can_use("batch")[0] is False
    assert free.can_use("multi_poste")[0] is False
    assert free.can_use("fonctionnalite_inconnue")[0] is False  # échec fermé

    pro = lic.LicenseInfo(tier=lic.TIER_PRO, activated=True)
    assert pro.can_use("batch")[0] is True
    assert pro.can_use("no_watermark")[0] is True
    assert pro.can_use("multi_poste")[0] is False
    assert pro.can_use("fonctionnalite_inconnue")[0] is True

    ent = lic.LicenseInfo(tier=lic.TIER_ENTERPRISE, activated=True)
    assert ent.can_use("multi_poste")[0] is True
    assert ent.can_use("api_integration")[0] is True

    expired = lic.LicenseInfo(tier=lic.TIER_PRO, expiry="2000-01-01", activated=True)
    assert expired.is_expired is True
    assert expired.can_use("batch")[0] is False
    assert lic.LicenseInfo(tier="pro", expiry="pas-une-date").is_expired is True


def test_transient_read_error_keeps_license_state(monkeypatch, tmp_path):
    monkeypatch.setenv(lic._SECRET_ENV, "test-secret-" + "z" * 40)
    monkeypatch.setenv(lic._ISSUER_ENV, "true")
    path = tmp_path / "license.json"
    monkeypatch.setattr(lic, "_license_path", lambda: path)

    key = lic.generate_license_key("pro", "alice@example.com", days=30)
    mgr = lic.LicenseManager()
    assert mgr.activate(key, "alice@example.com")[0] is True

    # Rend la lecture impossible (répertoire à la place du fichier).
    path.unlink()
    path.mkdir()
    mgr._load()
    assert mgr.info.tier == "pro"
    assert mgr.info.email == "alice@example.com"


def test_email_validation_rejects_crlf():
    assert lic.is_valid_email("user@example.com") is True
    assert lic.is_valid_email("user@example.com\r\nBcc: evil@example.com") is False
    assert lic.is_valid_email("user\n@example.com") is False
    assert lic.is_valid_email("not-an-email") is False
    assert lic.is_valid_email("a@b") is False


# ─────────────────────────────────────────────────────────────────────────────
# SMTP : en-têtes, échappement HTML, TLS vérifié
# ─────────────────────────────────────────────────────────────────────────────

def _enable_smtp(monkeypatch):
    cfg = {
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 587,
        "smtp_user": "sender@example.com",
        "smtp_password": "app-password",
        "from_name": "PDF & Word Pro",
        "from_addr": "sender@example.com",
        "enabled": True,
    }
    monkeypatch.setattr(payment_service, "EMAIL_CONFIG", cfg)
    return cfg


def test_smtp_header_sanitization_and_html_escape(monkeypatch):
    _enable_smtp(monkeypatch)
    captured = {}

    def fake_send(cfg, recipients, message_str):
        captured["recipients"] = recipients
        captured["message"] = message_str

    monkeypatch.setattr(payment_service, "_send_via_smtp", fake_send)

    ok, _ = payment_service.send_license_email(
        "buyer@example.com",
        "Bob\r\nBcc: attacker@example.com",
        "<script>alert(1)</script>",
        "PWPRO-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE",
    )
    assert ok is True
    assert captured["recipients"] == ["buyer@example.com"]
    msg = captured["message"]
    header_part, _ = msg.split("\n\n", 1)
    assert "Bcc: attacker@example.com" not in header_part
    assert "\r\nBcc:" not in msg
    assert "PDF & Word Pro <sender@example.com>" in header_part

    # Le corps HTML est encodé dans la partie MIME : on le décode pour vérifier l'échappement.
    from email import policy
    from email.parser import BytesParser
    parsed = BytesParser(policy=policy.default).parsebytes(msg.encode("utf-8"))
    html_part = parsed.get_body(preferencelist=("html",))
    assert html_part is not None
    body_html = html_part.get_content()
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body_html
    assert "<script>alert(1)</script>" not in body_html
    assert "Bob" in body_html  # nom conservé mais nettoyé


def test_smtp_rejects_crlf_in_recipient(monkeypatch):
    _enable_smtp(monkeypatch)
    called = []
    monkeypatch.setattr(payment_service, "_send_via_smtp",
                        lambda cfg, recipients, msg: called.append(msg))
    ok, _ = payment_service.send_license_email(
        "buyer@example.com\r\nBcc: evil@example.com", "Bob", "pro_annual", "KEY"
    )
    assert ok is False
    assert not called


def test_smtp_uses_verified_tls_context(monkeypatch):
    contexts = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=20):
            self.host, self.port = host, port
            self.calls = []

        def ehlo(self):
            self.calls.append("ehlo")

        def starttls(self, context=None):
            self.calls.append("starttls")
            contexts.append(context)

        def login(self, user, password):
            self.calls.append("login")

        def sendmail(self, user, recipients, msg):
            self.calls.append("sendmail")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr("smtplib.SMTP", FakeSMTP)
    cfg = _enable_smtp(monkeypatch)
    payment_service._send_via_smtp(cfg, ["buyer@example.com"], "From: a@b.com\r\n\r\nTest")
    assert len(contexts) == 1
    assert isinstance(contexts[0], ssl.SSLContext)
    assert contexts[0].check_hostname is True
    assert contexts[0].verify_mode == ssl.CERT_REQUIRED


# ─────────────────────────────────────────────────────────────────────────────
# Traitement par lots : traversée de chemin
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("raw,expected", [
    ("../../evil.pdf", "evil.pdf"),
    (r"..\..\evil.pdf", "evil.pdf"),
    ("../../../etc/passwd", "passwd.pdf"),
    ("a/b/../rapport final!.pdf", "rapport_final.pdf"),
    ("", "fusion_batch.pdf"),
    (".../.../", "fusion_batch.pdf"),
])
def test_merge_filename_blocks_path_traversal(raw, expected, tmp_path):
    safe = _safe_merge_filename(raw)
    assert safe == expected
    assert "/" not in safe and "\\" not in safe and ".." not in safe
    out = (tmp_path.resolve() / safe).resolve()
    assert out.is_relative_to(tmp_path.resolve())


# ─────────────────────────────────────────────────────────────────────────────
# HTML → PDF : protection SSRF
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("url", [
    "http://127.0.0.1/admin",
    "http://localhost/",
    "http://169.254.169.254/latest/meta-data/",
    "http://10.0.0.5/secret",
    "http://192.168.1.1/",
    "http://[::1]/",
    "http://[::ffff:127.0.0.1]/",
    "ftp://example.com/page",
    "file:///C:/windows/win.ini",
    "http://example.com:8080/",
    "http://user:pass@example.com/",
])
def test_ssrf_blocked_urls(url):
    with pytest.raises(ValidationError):
        html_service._validate_public_url(url)


def test_ssrf_dns_resolution_to_private_ip_blocked(monkeypatch):
    monkeypatch.setattr(
        socket, "getaddrinfo",
        lambda host, port, **kwargs: [(2, 1, 6, "", ("169.254.169.254", port))],
    )
    with pytest.raises(ValidationError):
        html_service._validate_public_url("https://metadata.example.com/")
    assert html_service._is_forbidden_ip("8.8.8.8") is False
    assert html_service._is_forbidden_ip("::ffff:127.0.0.1") is True


def test_html_to_pdf_does_not_fetch_loopback(monkeypatch, tmp_path):
    def fail_open(*args, **kwargs):
        raise AssertionError("urlopen ne doit pas être appelé pour une URL locale")

    monkeypatch.setattr(html_service._SAFE_OPENER, "open", fail_open)
    with pytest.raises(ValidationError):
        html_service.html_to_pdf("http://127.0.0.1:8000/page.html", tmp_path / "out.pdf")


def test_public_url_allowed_and_safe_redirect_handler(monkeypatch):
    monkeypatch.setattr(
        socket, "getaddrinfo",
        lambda host, port, **kwargs: [(2, 1, 6, "", ("93.184.216.34", port))],
    )
    assert html_service._validate_public_url("https://example.com/doc.html").endswith("/doc.html")
    import urllib.request
    handler = html_service._SafeRedirectHandler()
    with pytest.raises(ValidationError):
        handler.redirect_request(
            urllib.request.Request("https://example.com/"),
            None, 302, "Found", {}, "http://169.254.169.254/latest/meta-data/",
        )


# ─────────────────────────────────────────────────────────────────────────────
# Paiement manuel honnête : pas d'auto-émission ni de fausse vérification
# ─────────────────────────────────────────────────────────────────────────────

def test_process_order_does_not_issue_key_or_store_pii(monkeypatch, tmp_path):
    monkeypatch.setenv(lic._ISSUER_ENV, "false")
    monkeypatch.setattr(payment_service, "EMAIL_CONFIG", {"enabled": False})
    monkeypatch.setattr(payment_service, "_notify_seller", lambda *a, **kw: None)
    monkeypatch.setattr("config.paths.DATA_DIR", tmp_path)

    result = payment_service.process_order(
        "pro_annual", "acheteur@example.com", "Jean Dupont", "om", "+229 01 00 00 00 00", "TX123"
    )
    assert result["ok"] is True
    assert result["key"] == ""
    assert result["email_sent"] is False
    assert "vérification" in result["message"].lower()

    orders = json.loads((tmp_path / "orders.json").read_text(encoding="utf-8"))
    assert len(orders) == 1
    serialized = json.dumps(orders)
    for sensitive in ("acheteur@example.com", "Jean Dupont", "TX123", '"key"', "license_key"):
        assert sensitive not in serialized
    assert "PWPRO-XXXXX-" not in serialized  # aucune clé de licence


def test_verify_payment_online_does_not_call_dead_server(monkeypatch):
    def fail_urlopen(*args, **kwargs):
        raise AssertionError("Aucune requête réseau ne doit être faite en mode manuel")

    monkeypatch.setattr(payment_service.urllib.request, "urlopen", fail_urlopen)
    monkeypatch.delenv("PDFWORD_VERIFY_URL", raising=False)
    monkeypatch.delenv("PDFWORD_VERIFY_TOKEN", raising=False)
    res = payment_service.verify_payment_online("TX123", "acheteur@example.com")
    assert res.success is False
    assert res.key == ""


def test_payment_html_is_honest_and_has_no_card_fields():
    page = (ROOT / "resources" / "payment.html").read_text(encoding="utf-8")
    assert "setTimeout" not in page
    assert "SMS envoyé" not in page
    assert "validation automatique" not in page.lower()
    assert "Paiement 100 % sécurisé" not in page
    assert 'id="card-number"' not in page
    assert 'id="card-cvv"' not in page
    assert 'id="card-exp"' not in page
    assert "+229 01 61 54 94 61" not in page
    assert "URLSearchParams" in page  # numéro fourni à l'exécution uniquement
    assert "vérification" in page.lower()


def test_payment_page_uri_carries_runtime_receiver_only(monkeypatch):
    monkeypatch.setattr(payment_service, "get_receive_number", lambda: "+229 99 99 99 99 99")
    monkeypatch.setattr(payment_service, "get_seller_name", lambda: "Vendeur Test")
    monkeypatch.setattr(payment_service, "get_seller_email", lambda: "vendeur@example.com")
    monkeypatch.setattr(payment_service, "SUPPORT_EMAIL", "")
    uri = payment_service.get_payment_page_uri()
    assert "payment.html?" in uri
    assert "rx=%2B229+99+99+99+99+99" in uri
    assert "rxname=Vendeur+Test" in uri
    assert "support=vendeur%40example.com" in uri
    page = (ROOT / "resources" / "payment.html").read_text(encoding="utf-8")
    assert "+229 99 99 99 99 99" not in page
    assert "URLSearchParams" in page


def test_no_external_payment_url_by_default():
    assert payment_service.PAYMENT_PORTAL_URL == ""
    assert payment_service.build_payment_url("pro_annual") == ""


def test_config_examples_are_valid_json_without_real_secrets():
    for name in ("config/secrets.example.json", "config/payment_config.example.json"):
        data = json.loads((ROOT / name).read_text(encoding="utf-8"))
        assert isinstance(data, dict)
    secrets = json.loads((ROOT / "config/secrets.example.json").read_text(encoding="utf-8"))
    assert "license_secret" in secrets
    assert "CHANGE" in secrets["license_secret"]  # placeholder uniquement
    payment = json.loads((ROOT / "config/payment_config.example.json").read_text(encoding="utf-8"))
    assert payment["active_provider"] == "manual"
    assert "local_test_url" not in payment["webhook"]


def test_no_personal_secrets_in_tracked_sources():
    payment_src = (ROOT / "services" / "payment_service.py").read_text(encoding="utf-8")
    dialog_src = (ROOT / "interface" / "premium_dialog.py").read_text(encoding="utf-8")
    for src in (payment_src, dialog_src):
        assert "reruis26@gmail.com" not in src
        assert "+229 01 61 54 94 61" not in src
        assert "vamd semq" not in src
    assert "generate_key_for_plan" not in dialog_src
    assert "https://licenses.pdfwordpro.app/api/verify" not in payment_src
