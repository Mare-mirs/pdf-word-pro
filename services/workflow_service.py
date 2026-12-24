"""Flux de travail personnalisés (v2).

Un flux est une suite d'étapes appliquées à un PDF source. Chaque étape produit
un nouveau fichier (les sources ne sont jamais modifiées). Les flux peuvent être
enregistrés/chargés au format JSON.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from core.exceptions import ValidationError
from core.file_manager import prepare_output_path

logger = logging.getLogger(__name__)

# Catalogue des actions disponibles : identifiant -> libellé + paramètres par défaut.
WORKFLOW_ACTIONS: dict[str, dict] = {
    "compress": {
        "label": "Compresser",
        "defaults": {"image_quality": 60, "dpi": 150},
    },
    "watermark": {
        "label": "Filigrane",
        "defaults": {"text": "CONFIDENTIEL", "opacity": 0.2, "font_size": 48, "position": "diagonale"},
    },
    "numbers": {
        "label": "Numéros de page",
        "defaults": {"start_at": 1, "position": "bas-centre", "fmt": "Page {n} / {total}"},
    },
    "rotate": {
        "label": "Pivoter",
        "defaults": {"degrees": 90, "pages": ""},
    },
    "crop": {
        "label": "Recadrer",
        "defaults": {"margins": [36, 36, 36, 36]},
    },
    "redact": {
        "label": "Caviarder",
        "defaults": {"terms": []},
        # Au moins un terme est obligatoire : une étape vide échouerait à coup sûr.
        "required": ("terms",),
    },
    "pdfa": {
        "label": "Convertir en PDF/A (au mieux)",
        "defaults": {},
    },
    "protect": {
        "label": "Protéger par mot de passe",
        "defaults": {"password": ""},
        # Un mot de passe choisi par l'utilisateur est obligatoire avant exécution.
        "required": ("password",),
    },
    "pdf_to_word": {
        "label": "Convertir en Word",
        "defaults": {},
    },
    "pdf_to_excel": {
        "label": "Convertir en Excel",
        "defaults": {},
    },
    "pdf_to_pptx": {
        "label": "Convertir en PowerPoint",
        "defaults": {"dpi": 150},
    },
    "pdf_to_images": {
        "label": "Exporter en images",
        "defaults": {"fmt": "png", "dpi": 150},
    },
    "pdf_to_markdown": {
        "label": "Exporter en Markdown",
        "defaults": {},
    },
    "summarize": {
        "label": "Résumé automatique",
        "defaults": {"sentence_count": 10},
    },
}

# Flux prêts à l'emploi.
# « Diffusion sécurisée » n'inclut pas d'étape « protect » avec mot de passe vide
# (qui échouait systématiquement) : l'utilisateur ajoute cette étape avec son
# propre mot de passe via l'interface ; validate_workflow_steps vérifie alors
# systématiquement les paramètres requis avant tout traitement.
WORKFLOW_PRESETS: dict[str, list[dict]] = {
    "Diffusion sécurisée": [
        {"kind": "compress", "params": {"image_quality": 65, "dpi": 150}},
        {"kind": "watermark", "params": {"text": "CONFIDENTIEL", "opacity": 0.2}},
        {"kind": "numbers", "params": {"start_at": 1}},
        {"kind": "pdfa", "params": {}},
    ],
    "Préparation web": [
        {"kind": "compress", "params": {"image_quality": 55, "dpi": 120}},
        {"kind": "pdf_to_images", "params": {"fmt": "png", "dpi": 120}},
    ],
    "Archivage": [
        {"kind": "pdfa", "params": {}},
        {"kind": "numbers", "params": {"start_at": 1}},
    ],
    "Extraction de contenu": [
        {"kind": "pdf_to_word", "params": {}},
        {"kind": "pdf_to_markdown", "params": {}},
        {"kind": "summarize", "params": {"sentence_count": 12}},
    ],
}


@dataclass
class WorkflowStep:
    kind: str
    params: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"kind": self.kind, "params": dict(self.params)}

    @classmethod
    def from_dict(cls, data: dict) -> "WorkflowStep":
        kind = str(data.get("kind", "")).strip()
        if kind not in WORKFLOW_ACTIONS:
            raise ValidationError("Étape inconnue", f"L'action « {kind} » n'existe pas.")
        params = dict(WORKFLOW_ACTIONS[kind]["defaults"])
        params.update(data.get("params") or {})
        return cls(kind=kind, params=params)


@dataclass
class Workflow:
    name: str = "Mon flux"
    steps: list[WorkflowStep] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"name": self.name, "steps": [s.to_dict() for s in self.steps]}

    @classmethod
    def from_dict(cls, data: dict) -> "Workflow":
        steps = [WorkflowStep.from_dict(s) for s in data.get("steps", [])]
        validate_workflow_steps(steps)
        return cls(name=str(data.get("name", "Mon flux")), steps=steps)

    def save(self, path: Path | str) -> Path:
        out = prepare_output_path(path, extension=".json")
        out.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return out

    @classmethod
    def load(cls, path: Path | str) -> "Workflow":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_dict(data)


def parse_terms(value) -> list[str]:
    """Normalise des termes à caviarder (chaîne séparée par « ; » ou « , », ou liste)."""
    if value is None:
        raw: list = []
    elif isinstance(value, str):
        raw = re.split(r"[;,]", value)
    elif isinstance(value, (list, tuple, set)):
        raw = []
        for item in value:
            raw.extend(re.split(r"[;,]", item) if isinstance(item, str) else [item])
    else:
        raw = [value]
    return list(dict.fromkeys(t.strip() for t in raw if str(t).strip()))


def validate_workflow_steps(steps) -> None:
    """Valide les paramètres obligatoires AVANT d'exécuter (ou de charger) un flux.

    Évite les étapes invalides par construction (protection sans mot de passe,
    caviardage sans texte) et renvoie un message utilisateur explicite.
    """
    for step in steps:
        kind = getattr(step, "kind", None)
        params = getattr(step, "params", None)
        if kind is None and isinstance(step, dict):
            kind = str(step.get("kind", "")).strip()
            params = step.get("params") or {}
        meta = WORKFLOW_ACTIONS.get(str(kind))
        if meta is None:
            raise ValidationError("Étape inconnue", f"L'action « {kind} » n'existe pas.")
        params = params or {}
        if "password" in meta.get("required", ()) and not str(params.get("password") or "").strip():
            raise ValidationError(
                "Mot de passe manquant",
                "L'étape « Protéger par mot de passe » nécessite un mot de passe : "
                "renseignez le paramètre « password » ou retirez cette étape du flux.",
            )
        if "terms" in meta.get("required", ()) and not parse_terms(params.get("terms")):
            raise ValidationError(
                "Textes à caviarder manquants",
                "L'étape « Caviarder » nécessite au moins un texte à masquer : "
                "renseignez le paramètre « terms » ou retirez cette étape du flux.",
            )


def _next_pdf_path(current: Path, output_dir: Path, step_index: int, kind: str) -> Path:
    return output_dir / f"{current.stem}_etape{step_index:02d}_{kind}.pdf"


def run_workflow(source: Path | str, output_dir: Path | str, workflow: Workflow | list[dict],
                 *, password: str | None = None, progress=None, check_cancelled=None) -> list[Path]:
    """Exécute un flux et renvoie tous les fichiers produits."""
    # Imports différés : le catalogue des flux reste instantané à afficher.
    from services import ai_service, conversion_service, pdf_service
    src = Path(source)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    steps = workflow.steps if isinstance(workflow, Workflow) else [WorkflowStep.from_dict(s) for s in workflow]
    if not steps:
        raise ValidationError("Flux vide", "Ajoutez au moins une étape au flux de travail.")
    validate_workflow_steps(steps)

    current = src
    current_password = password
    produced: list[Path] = []
    total = len(steps)

    for index, step in enumerate(steps, start=1):
        if check_cancelled:
            check_cancelled()
        kind = step.kind
        params = step.params
        if progress:
            progress(int(100 * (index - 1) / total), f"Étape {index}/{total} : {WORKFLOW_ACTIONS[kind]['label']}")

        if kind in {"pdf_to_word", "pdf_to_excel", "pdf_to_pptx", "pdf_to_images", "pdf_to_markdown", "summarize"}:
            ext = {"pdf_to_word": ".docx", "pdf_to_excel": ".xlsx", "pdf_to_pptx": ".pptx",
                   "pdf_to_markdown": ".md", "summarize": ".md"}.get(kind, "")
            if kind == "pdf_to_images":
                target_dir = out_dir / f"{src.stem}_images"
                files = pdf_service.pdf_to_images(current, target_dir, fmt=params.get("fmt", "png"),
                                                  dpi=int(params.get("dpi", 150)), password=current_password,
                                                  progress=progress, check_cancelled=check_cancelled)
                produced.extend(files)
                continue
            out = out_dir / f"{src.stem}_{kind}{ext}"
            if kind == "pdf_to_word":
                report = conversion_service.pdf_to_word(current, out, password=current_password,
                                                        progress=progress, check_cancelled=check_cancelled)
            elif kind == "pdf_to_excel":
                report = conversion_service.pdf_to_excel(current, out, progress=progress,
                                                        check_cancelled=check_cancelled,
                                                        password=current_password)
            elif kind == "pdf_to_pptx":
                report = conversion_service.pdf_to_pptx(current, out, progress=progress,
                                                        check_cancelled=check_cancelled,
                                                        dpi=int(params.get("dpi", 150)),
                                                        password=current_password)
            elif kind == "pdf_to_markdown":
                produced.append(pdf_service.pdf_to_markdown(current, out, password=current_password))
                continue
            else:
                produced.append(ai_service.summarize_pdf(current, out, sentence_count=int(params.get("sentence_count", 10)),
                                                         password=current_password, progress=progress,
                                                         check_cancelled=check_cancelled))
                continue
            produced.append(report.output)
            continue

        # étapes qui produisent un PDF
        out = _next_pdf_path(src, out_dir, index, kind)
        if kind == "compress":
            result = pdf_service.compress_pdf(current, out, image_quality=int(params.get("image_quality", 60)),
                                              dpi=int(params.get("dpi", 150)), password=current_password,
                                              progress=progress, check_cancelled=check_cancelled)
        elif kind == "watermark":
            result = pdf_service.watermark_pdf(current, out, str(params.get("text", "CONFIDENTIEL")),
                                               opacity=float(params.get("opacity", 0.2)),
                                               font_size=int(params.get("font_size", 48)),
                                               position=str(params.get("position", "diagonale")),
                                               password=current_password)
        elif kind == "numbers":
            result = pdf_service.add_page_numbers(current, out, start_at=int(params.get("start_at", 1)),
                                                  position=str(params.get("position", "bas-centre")),
                                                  fmt=str(params.get("fmt", "Page {n} / {total}")),
                                                  password=current_password)
        elif kind == "rotate":
            total_pages = pdf_service.page_count(current, current_password)
            spec = str(params.get("pages", "")).strip()
            pages = pdf_service.parse_page_ranges(spec, total_pages) if spec else list(range(total_pages))
            result = pdf_service.rotate_pages(current, pages, int(params.get("degrees", 90)), out,
                                              password=current_password)
        elif kind == "crop":
            margins = params.get("margins") or [36, 36, 36, 36]
            result = pdf_service.crop_pdf(current, out, margins=tuple(float(m) for m in margins),
                                          password=current_password)
        elif kind == "redact":
            terms = parse_terms(params.get("terms"))
            if not terms:
                raise ValidationError(
                    "Textes à caviarder manquants",
                    "Renseignez au moins un texte à masquer dans l'étape « Caviarder ».",
                )
            result = pdf_service.redact_areas(current, out, search_texts=terms, password=current_password)
        elif kind == "pdfa":
            result = pdf_service.convert_to_pdfa(current, out, password=current_password)
        elif kind == "protect":
            pwd = str(params.get("password", "")).strip()
            if not pwd:
                raise ValidationError(
                    "Mot de passe manquant",
                    "Renseignez le mot de passe de l'étape « Protéger ».",
                )
            result = pdf_service.protect_pdf(current, out, pwd, password=current_password)
            current_password = pwd
        else:  # pragma: no cover
            raise ValidationError("Étape inconnue", f"Action non gérée : {kind}")
        produced.append(result)
        current = result

    if progress:
        progress(100, "Flux de travail terminé")
    return produced
