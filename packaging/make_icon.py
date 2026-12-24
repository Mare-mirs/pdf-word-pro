"""Génère resources/icons/app.ico (icône de l'exécutable Windows).

Usage : python packaging/make_icon.py
Dessin vectoriel simple (document blanc sur fond bleu foncé), suréchantillonné
puis réduit pour rester net à toutes les tailles (16 → 256 px).
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "resources" / "icons" / "app.ico"

SIZE = 1024
BLUE_DARK = "#123a63"
BLUE = "#1f5f9e"
WHITE = "#ffffff"
RED = "#c0392b"


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.load_default(size=size)


def build() -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Fond : carré arrondi bleu foncé avec liseré plus clair.
    d.rounded_rectangle((32, 32, SIZE - 32, SIZE - 32), radius=190, fill=BLUE_DARK)
    d.rounded_rectangle((32, 32, SIZE - 32, SIZE - 32), radius=190, outline=BLUE, width=26)

    # Feuille blanche avec coin replié.
    left, top, right, bottom = 250, 190, 774, 860
    fold = 150
    d.rounded_rectangle((left, top, right - fold + 6, bottom), radius=28, fill=WHITE)
    d.polygon(
        [(right - fold, top), (right, top + fold), (right - fold, top + fold)],
        fill="#dbe6f2",
    )
    d.rounded_rectangle((left, top, right, bottom), radius=28, outline="#c7d4e3", width=8)

    # Texte "PDF" et "& Word".
    d.text(((left + right) / 2 - 20, 430), "PDF", font=font(190), fill=RED, anchor="mm")
    d.text(((left + right) / 2 - 20, 620), "& Word", font=font(120), fill=BLUE_DARK, anchor="mm")

    return img


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    icon = build()
    # Réduction de qualité pour chaque taille incluse dans le .ico.
    icon.save(OUT, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"Icône générée : {OUT}")


if __name__ == "__main__":
    main()
