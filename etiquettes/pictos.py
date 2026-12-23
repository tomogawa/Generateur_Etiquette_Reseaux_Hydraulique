"""Chargement des pictogrammes GHS avec mise en cache.

Les PNG fournis ont un intérieur transparent : posés sur la zone de sécurité
jaune, le losange deviendrait jaune, ce qui n'est pas conforme (le fond du
pictogramme CLP doit être blanc). On remplit donc l'intérieur du losange en
blanc une fois pour toutes, puis on met en cache chaque résolution demandée.

Signaux incendie (ISO 7010, dessins du domaine public repris de Wikimedia Commons) : carrés rouges opaques.
Le suffixe ``-noir`` donne leur version au trait pour l'impression noire : un aplat rouge sortirait en gris
tramé. Sur ruban rouge, le fond du signal est alors celui du ruban.
"""
from __future__ import annotations

from functools import lru_cache

from PIL import Image, ImageDraw

from .modele import PICTOS_DIR


@lru_cache(maxsize=None)
def picto_source(nom: str) -> Image.Image:
    if nom.endswith("-noir"):
        src = picto_source(nom.removesuffix("-noir"))
        symbole = src.getchannel("G").point(lambda v: max(0, (v - 60) * 255 // 195))  # rouge -> vide, blanc -> opaque
        ImageDraw.Draw(symbole).rectangle((0, 0, src.width - 1, src.height - 1), outline=255, width=round(src.width * 0.03))
        noir = Image.new("RGBA", src.size, (0, 0, 0, 0))
        noir.putalpha(symbole)
        return noir
    chemin = PICTOS_DIR / f"{nom}.png"
    if not chemin.exists():
        raise FileNotFoundError(f"Pictogramme introuvable : {chemin}")
    src = Image.open(chemin).convert("RGBA")
    if nom.startswith("incendie-"):
        return src
    w, h = src.size
    bbox = src.getchannel("A").getbbox() or (0, 0, w, h)
    x0, y0, x1, y1 = bbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    r = (x1 - x0) / 2 * 0.97  # légèrement à l'intérieur de la bordure rouge
    fond = Image.new("RGBA", src.size, (0, 0, 0, 0))
    ImageDraw.Draw(fond).polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=(255, 255, 255, 255))
    return Image.alpha_composite(fond, src)


@lru_cache(maxsize=256)
def picto(nom: str, px: int) -> Image.Image:
    """Pictogramme carré de ``px`` pixels (rééchantillonnage haute qualité)."""
    src = picto_source(nom)
    px = max(8, int(px))
    if px >= src.width:
        return src
    return src.resize((px, px), Image.LANCZOS)


def px_pour_impression(cote_mm: float, dpi: int = 300) -> int:
    """Résolution utile pour imprimer à ``dpi`` (évite d'embarquer 900 px pour un picto de 20 mm)."""
    return int(min(900, max(150, cote_mm / 25.4 * dpi)))
