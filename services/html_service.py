"""Conversion HTML → PDF locale (sans navigateur externe).

Utilise le moteur de rendu HTML de PyMuPDF (``Story``) : aucun service en
ligne, aucun moteur Web embarqué. Les fichiers HTML locaux et leurs ressources
relatives (CSS, images) sont pris en charge.

ATTENTION — exception au principe « 100 % local » : la conversion d'une URL
``http://`` / ``https://`` télécharge le HTML via le réseau. Par sécurité
(SSRF), seules les URL publiques sont autorisées : les hôtes loopback, privés,
link-local (dont 169.254.169.254), réservés et les redirections vers de tels
hôtes sont bloqués après résolution DNS. Les ressources distantes peuvent
manquer hors ligne.
"""
from __future__ import annotations

import gc
import ipaddress
import logging
import os
import socket
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pymupdf as fitz

from core.exceptions import PDFWordProError, ValidationError
from core.file_manager import check_free_space, prepare_output_path
from services import pdf_service

logger = logging.getLogger(__name__)

_MAX_HTML_BYTES = 20 * 1024 * 1024


def _is_forbidden_ip(ip_str: str) -> bool:
    """True pour toute adresse non publique (loopback, privée, link-local, metadata…)."""
    try:
        ip = ipaddress.ip_address(ip_str.split("%")[0])
    except ValueError:
        return True
    if (ip.is_loopback or ip.is_private or ip.is_link_local
            or ip.is_multicast or ip.is_reserved or ip.is_unspecified):
        return True
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped and _is_forbidden_ip(str(ip.ipv4_mapped)):
            return True
        if ip.sixtofour or ip.teredo:
            return True
    return False


def _validate_public_url(url: str) -> str:
    """Bloque les URL non publiques avant tout accès réseau (protection SSRF)."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValidationError(
            "URL non autorisée",
            "Seules les URL http(s) publiques sont acceptées pour la conversion HTML.",
        )
    if parsed.username or parsed.password:
        raise ValidationError("URL non autorisée", "Les identifiants intégrés à l'URL ne sont pas acceptés.")
    try:
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    except ValueError as exc:
        raise ValidationError("URL non autorisée", "Port invalide dans l'URL.") from exc
    if port not in (80, 443):
        raise ValidationError("URL non autorisée", "Seuls les ports 80 (HTTP) et 443 (HTTPS) sont autorisés.")

    host = parsed.hostname.rstrip(".")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if _is_forbidden_ip(str(literal)):
            raise ValidationError(
                "URL non autorisée",
                "Les adresses IP privées, locales ou réservées sont bloquées.",
            )
        return url

    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError) as exc:
        raise ValidationError("Hôte introuvable", f"Impossible de résoudre l'hôte : {host}") from exc
    addresses = [info[4][0] for info in infos]
    if not addresses or any(_is_forbidden_ip(addr) for addr in addresses):
        raise ValidationError(
            "URL non autorisée",
            "Cet hôte résout vers une adresse privée, locale ou réservée (accès bloqué).",
        )
    return url


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Revalide chaque redirection avant de la suivre."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_public_url(urllib.parse.urljoin(req.full_url, newurl))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_SAFE_OPENER = urllib.request.build_opener(_SafeRedirectHandler())


def _load_html(source: str) -> tuple[str, fitz.Archive | None]:
    if source.lower().startswith(("http://", "https://")):
        _validate_public_url(source)
        req = urllib.request.Request(source, headers={"User-Agent": "PDFWordPro/2.0"})
        try:
            with _SAFE_OPENER.open(req, timeout=30) as resp:
                raw = resp.read(_MAX_HTML_BYTES + 1)
                charset = resp.headers.get_content_charset() or "utf-8"
        except urllib.error.URLError as exc:
            raise ValidationError(
                "Téléchargement impossible",
                f"Le contenu HTML n'a pas pu être téléchargé : {exc.reason}",
            ) from exc
        if len(raw) > _MAX_HTML_BYTES:
            raise ValidationError("HTML trop volumineux", "Le contenu dépasse la limite de 20 Mo.")
        return raw.decode(charset, errors="replace"), None
    path = Path(source)
    if not path.exists():
        raise ValidationError("Fichier introuvable", f"Le fichier HTML indiqué n'existe pas : {path}")
    html = path.read_text(encoding="utf-8", errors="replace")
    return html, fitz.Archive(str(path.parent))


def html_to_pdf(source: str, output: Path | str, *, page_size: str = "a4",
                margin: int = 36, progress=None) -> Path:
    """Convertit un fichier HTML local ou une URL publique en PDF.

    Note : les fichiers locaux sont traités hors ligne ; une URL déclenche un
    téléchargement réseau filtré contre le SSRF (voir docstring du module).
    """
    out = prepare_output_path(output, extension=".pdf")
    html, archive = _load_html(source)
    if not html.strip():
        raise ValidationError("HTML vide", "Le contenu HTML est vide.")
    check_free_space(out.parent, len(html.encode("utf-8")))
    if progress:
        progress(20, "Mise en page HTML…")
    mediabox = fitz.paper_rect(page_size)
    content_rect = fitz.Rect(margin, margin, mediabox.width - margin, mediabox.height - margin)

    fd, tmp_name = tempfile.mkstemp(prefix=out.name + ".", suffix=".pdf", dir=str(out.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    device = story = writer = None
    try:
        story = fitz.Story(html=html, archive=archive)
        writer = fitz.DocumentWriter(str(tmp_path))
        pages = 0
        more = 1
        while more:
            device = writer.begin_page(mediabox)
            more, _ = story.place(content_rect)
            story.draw(device)
            writer.end_page()
            pages += 1
            if pages > 500:
                raise PDFWordProError("HTML trop long", "Le document dépasse la limite de 500 pages.")
            if progress and pages % 5 == 0:
                progress(min(95, 20 + pages), f"Page {pages}…")
        writer.close()
        # Sous Windows, DocumentWriter garde le fichier ouvert tant que l'objet
        # n'est pas détruit : on force sa libération avant de remplacer la cible.
        del device, story, writer
        for _ in range(20):
            gc.collect()
            try:
                os.replace(tmp_path, out)
                break
            except PermissionError:
                time.sleep(0.05)
        else:
            raise PDFWordProError(
                "Conversion HTML impossible",
                "Le fichier PDF temporaire est verrouillé par le système.",
            )
        pdf_service.verify_pdf_output(out)
    except PDFWordProError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise PDFWordProError(f"Conversion HTML impossible : {exc}",
                              "Le contenu HTML n'a pas pu être converti en PDF.") from exc
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
    if progress:
        progress(100, "Conversion HTML terminée")
    return out
