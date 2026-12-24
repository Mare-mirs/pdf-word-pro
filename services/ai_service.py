"""Résumé automatique local et traduction de PDF (hors ligne, au mieux).

- Le résumé est **extractif** : il sélectionne les phrases les plus
  représentatives du document. Aucun envoi de données, aucun service externe.
- La traduction utilise un moteur local s'il est installé :
  * Argos Translate (``pip install argostranslate`` + modèles de langue) ;
  * sinon un serveur Ollama local (``ollama serve``) s'il est disponible.
  Aucun appel réseau externe n'est effectué.
"""
from __future__ import annotations

import json
import logging
import re
import urllib.request
from pathlib import Path

import pymupdf as fitz

from core.exceptions import DependencyMissingError, ValidationError
from core.file_manager import atomic_write, check_free_space, prepare_output_path, validate_input_file
from services import pdf_service

logger = logging.getLogger(__name__)

PDF_EXTENSIONS = {".pdf"}

# Mots vides français + anglais (pour le score de fréquence).
STOPWORDS = {
    "le", "la", "les", "un", "une", "des", "du", "de", "d", "l", "et", "ou", "mais", "donc",
    "or", "ni", "car", "que", "qui", "quoi", "dont", "où", "à", "au", "aux", "en", "dans",
    "par", "pour", "sur", "sous", "avec", "sans", "chez", "vers", "entre", "est", "sont",
    "était", "étaient", "être", "avoir", "a", "ont", "avait", "avaient", "ce", "cet", "cette",
    "ces", "son", "sa", "ses", "leur", "leurs", "il", "elle", "ils", "elles", "on", "nous",
    "vous", "je", "tu", "se", "s", "ne", "pas", "plus", "moins", "très", "tout", "tous",
    "toute", "toutes", "aussi", "comme", "pour", "par", "the", "of", "and", "to", "in",
    "is", "are", "was", "were", "be", "been", "being", "a", "an", "for", "on", "with",
    "as", "at", "by", "from", "that", "this", "these", "those", "it", "its", "or", "not",
    "but", "if", "then", "than", "so", "such", "can", "could", "may", "might", "will",
    "would", "shall", "should", "have", "has", "had", "do", "does", "did", "their", "they",
    "we", "you", "he", "she", "his", "her", "our", "your", "i",
}

_SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+|\n+")
_WORD_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9']+")


def _split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENTENCE_RE.split(text) if p and p.strip()]
    # regrouper les fragments trop courts
    merged: list[str] = []
    for part in parts:
        if merged and len(part) < 25:
            merged[-1] = merged[-1] + " " + part
        else:
            merged.append(part)
    return merged


def _score_sentences(sentences: list[str]) -> list[float]:
    freq: dict[str, int] = {}
    for sentence in sentences:
        for word in _WORD_RE.findall(sentence.lower()):
            if len(word) < 3 or word in STOPWORDS:
                continue
            freq[word] = freq.get(word, 0) + 1
    if not freq:
        return [0.0 for _ in sentences]
    max_freq = max(freq.values())
    scores: list[float] = []
    for sentence in sentences:
        words = [w for w in _WORD_RE.findall(sentence.lower()) if len(w) >= 3 and w not in STOPWORDS]
        if not words:
            scores.append(0.0)
            continue
        raw = sum(freq.get(w, 0) / max_freq for w in words)
        scores.append(raw / (len(words) ** 0.6))
    return scores


def summarize_pdf(source: Path | str, output: Path | str, *, sentence_count: int = 10,
                  password: str | None = None, progress=None, check_cancelled=None) -> Path:
    """Produit un résumé extractif local au format Markdown."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".md")
    check_free_space(out.parent, src.stat().st_size)
    n = max(3, min(80, int(sentence_count)))
    pages = pdf_service.extract_page_texts(src, password)
    total = len(pages)
    all_sentences: list[tuple[int, str]] = []
    for i, text in enumerate(pages):
        if check_cancelled:
            check_cancelled()
        if progress:
            progress(int(40 * i / max(1, total)), f"Analyse page {i + 1}/{total}")
        for sentence in _split_sentences(text):
            if len(sentence) >= 20:
                all_sentences.append((i + 1, sentence))
    if not all_sentences:
        raise ValidationError("PDF sans texte", "Aucun texte exploitable : utilisez l'OCR si le PDF est scanné.")
    scores = _score_sentences([s for _, s in all_sentences])
    if progress:
        progress(70, "Sélection des phrases clés…")
    ranked = sorted(range(len(all_sentences)), key=lambda idx: scores[idx], reverse=True)[:n]
    chosen = sorted(ranked)
    lines = [
        f"# Résumé automatique — {src.name}",
        "",
        f"- Pages analysées : {total}",
        f"- Phrases sélectionnées : {len(chosen)} sur {len(all_sentences)}",
        "- Méthode : résumé extractif local (aucune donnée envoyée).",
        "",
        "## Points clés",
        "",
    ]
    for idx in chosen:
        page_no, sentence = all_sentences[idx]
        lines.append(f"- {sentence} *(page {page_no})*")
    lines += ["", "## Texte des pages sélectionnées", ""]
    for idx in chosen:
        page_no, sentence = all_sentences[idx]
        lines.append(f"> {sentence}")
        lines.append(f"> — page {page_no}")
        lines.append("")
    content = "\n".join(lines).rstrip() + "\n"
    out.write_text(content, encoding="utf-8")
    if progress:
        progress(100, "Résumé terminé")
    return out


# ---------------------------------------------------------------------------
# Traduction locale
# ---------------------------------------------------------------------------
def _installed_argos():
    try:
        _configure_argos_env()
        import argostranslate.translate as argos_translate  # type: ignore
        import argostranslate.package  # noqa: F401
    except ImportError:
        return None
    return argos_translate


def _argos_models_dir():
    """Dossier des modèles Argos, sans importer le moteur (torch est lourd).

    Priorité à un dossier portable livré avec l'application
    (``data/argos-models``) puis au dossier utilisateur d'Argos.
    """
    import os
    try:
        from config.paths import DATA_DIR
        local = DATA_DIR / "argos-models"
        if local.is_dir() and any(local.glob("*/metadata.json")):
            return local
    except Exception:  # noqa: BLE001
        pass
    base = Path(os.getenv("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))
    return base / "argos-translate" / "packages"


def _configure_argos_env() -> None:
    """Indique à Argos le dossier de modèles portable, avant son import."""
    import os
    try:
        from config.paths import DATA_DIR
        local = DATA_DIR / "argos-models"
        if local.is_dir() and any(local.glob("*/metadata.json")):
            os.environ.setdefault("ARGOS_PACKAGES_DIR", str(local))
    except Exception:  # noqa: BLE001
        pass


def argos_pairs() -> list[str]:
    """Paires de langues Argos installées, ex. ``FR → EN`` (lecture disque seule)."""
    import json
    folder = _argos_models_dir()
    pairs: list[str] = []
    if not folder.is_dir():
        return pairs
    for meta in sorted(folder.glob("*/metadata.json")):
        try:
            data = json.loads(meta.read_text(encoding="utf-8"))
            src = str(data.get("from_code") or "?").upper()
            dst = str(data.get("to_code") or "?").upper()
            pairs.append(f"{src} → {dst}")
        except Exception:  # noqa: BLE001
            continue
    return pairs


def translation_available() -> tuple[bool, str]:
    """Indique si un moteur de traduction local est disponible.

    On vérifie d'abord les fichiers sans importer Argos : son import charge
    torch et ralentirait fortement le démarrage de l'interface.
    """
    try:
        import importlib.util
        engine_installed = importlib.util.find_spec("argostranslate") is not None
    except Exception:  # noqa: BLE001
        engine_installed = False
    if engine_installed:
        pairs = argos_pairs()
        if pairs:
            return True, "Argos Translate (local) — " + ", ".join(pairs)
        if _ollama_alive():
            return True, "Ollama (modèle local)"
        return False, (
            "Argos Translate est installé mais aucun modèle de langue n'est encore "
            "téléchargé. Installez au moins FR → EN et EN → FR (une fois en ligne)."
        )
    if _ollama_alive():
        return True, "Ollama (modèle local)"
    return False, (
        "Aucun moteur de traduction local détecté. Installez Argos Translate "
        "(pip install argostranslate) avec les modèles de langue, ou démarrez Ollama."
    )


def _ollama_alive() -> bool:
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=0.5) as resp:
            return resp.status == 200
    except Exception:  # noqa: BLE001
        return False


def _translate_argos(texts: list[str], from_code: str, to_code: str) -> list[str]:
    argos = _installed_argos()
    if argos is None:
        raise DependencyMissingError("Argos Translate manquant", "Le moteur Argos Translate n'est pas installé.")
    langs = argos.get_installed_languages()
    source_lang = next((l for l in langs if l.code == from_code), None)
    target_lang = next((l for l in langs if l.code == to_code), None)
    if source_lang is None or target_lang is None:
        raise DependencyMissingError(
            "Modèle de traduction manquant",
            f"Les modèles locaux {from_code} → {to_code} ne sont pas installés. "
            f"Téléchargez-les dans Argos Translate puis réessayez.",
        )
    translation = source_lang.get_translation(target_lang)
    return [translation.translate(t) if t.strip() else t for t in texts]


def _translate_ollama(texts: list[str], from_code: str, to_code: str) -> list[str]:
    import os
    model = os.environ.get("PDFWORDPRO_OLLAMA_MODEL", "llama3.2")
    results: list[str] = []
    for text in texts:
        if not text.strip():
            results.append(text)
            continue
        prompt = (
            f"Traduis le texte suivant du {from_code} vers le {to_code}. "
            "Réponds uniquement avec la traduction, sans commentaire.\n\n" + text
        )
        payload = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/generate", data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                results.append((data.get("response") or "").strip() or text)
        except Exception as exc:  # noqa: BLE001
            raise DependencyMissingError(
                "Traduction locale impossible",
                f"Ollama n'a pas répondu ({exc}). Vérifiez qu'il est démarré et que le modèle « {model} » est installé.",
            ) from exc
    return results


def translate_pdf(source: Path | str, output: Path | str, *, target_lang: str = "en",
                  source_lang: str = "fr", engine: str = "auto", password: str | None = None,
                  progress=None, check_cancelled=None) -> Path:
    """Traduit le texte d'un PDF en conservant images et mise en page approximative."""
    src = validate_input_file(source, PDF_EXTENSIONS)
    out = prepare_output_path(output, source=src, extension=".pdf")
    check_free_space(out.parent, src.stat().st_size)
    doc = pdf_service.open_pdf(src, password)
    try:
        # 1. Collecte des blocs de texte
        pages: list[list[dict]] = []
        total_blocks = 0
        for i in range(doc.page_count):
            page = doc.load_page(i)
            data = page.get_text("dict")
            blocks: list[dict] = []
            for block in data.get("blocks", []):
                if block.get("type") != 0:
                    continue
                text = " ".join(
                    span.get("text", "")
                    for line in block.get("lines", [])
                    for span in line.get("spans", [])
                ).strip()
                if not text:
                    continue
                sizes = [span.get("size", 10) for line in block.get("lines", []) for span in line.get("spans", [])]
                blocks.append({"rect": fitz.Rect(block["bbox"]), "text": text, "size": max(sizes or [10])})
                total_blocks += 1
            pages.append(blocks)

        if total_blocks == 0:
            raise ValidationError("PDF sans texte", "Aucun texte à traduire : utilisez l'OCR pour les PDF scannés.")

        # 2. Traduction
        engine_name = engine
        if engine == "auto":
            # Argos n'est choisi que si des modèles de langue sont réellement
            # présents ; sinon on bascule sur Ollama s'il répond.
            if argos_pairs():
                engine_name = "argos"
            elif _ollama_alive():
                engine_name = "ollama"
            else:
                engine_name = ""
        texts = [b["text"] for blocks in pages for b in blocks]
        translated: list[str] = []
        chunk = 40
        for start in range(0, len(texts), chunk):
            if check_cancelled:
                check_cancelled()
            batch = texts[start:start + chunk]
            if engine_name == "argos":
                translated.extend(_translate_argos(batch, source_lang, target_lang))
            elif engine_name == "ollama":
                translated.extend(_translate_ollama(batch, source_lang, target_lang))
            else:
                raise DependencyMissingError(
                    "Aucun moteur de traduction",
                    "Installez Argos Translate ou démarrez Ollama pour traduire hors ligne.",
                )
            if progress:
                progress(int(70 * (start + len(batch)) / max(1, len(texts))), "Traduction…")

        # 3. Remplacement du texte dans le PDF
        idx = 0
        for i, blocks in enumerate(pages):
            if check_cancelled:
                check_cancelled()
            page = doc.load_page(i)
            for b in blocks:
                page.add_redact_annot(b["rect"], fill=(1, 1, 1))
            try:
                page.apply_redactions(images=pdf_service.fitz.PDF_REDACT_IMAGE_NONE)
            except TypeError:
                page.apply_redactions()
            for b in blocks:
                text = translated[idx] if idx < len(translated) else b["text"]
                idx += 1
                rect = b["rect"]
                size = max(6.0, min(18.0, float(b["size"])))
                for attempt in range(4):
                    rc = page.insert_textbox(rect, text, fontsize=size, fontname="helv",
                                             color=(0, 0, 0), align=0, overlay=True)
                    if rc >= 0:
                        break
                    size *= 0.8
            if progress:
                progress(70 + int(28 * (i + 1) / max(1, len(pages))), f"Page {i + 1}/{len(pages)}")
        def _write(tmp_path: Path) -> None:
            doc.save(str(tmp_path), garbage=4, deflate=True)
        atomic_write(out, _write)
    finally:
        doc.close()
    pdf_service.verify_pdf_output(out)
    if progress:
        progress(100, "Traduction terminée")
    return out
