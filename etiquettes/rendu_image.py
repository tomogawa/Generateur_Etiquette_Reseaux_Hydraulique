"""Rendu raster (Pillow) : aperçu à l'écran et export PNG."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import Image as PILImage
from PIL import ImageDraw, ImageFont

from .mise_en_page import (
    POLICE_GRAS,
    QR_MARGE_MODULES,
    CodeQR,
    Image,
    Polygone,
    Rendu,
    Texte,
)
from .modele import FONT_BOLD, FONT_BOLD_ITALIC, FONT_ITALIC, FONT_REGULAR
from .pictos import picto


@lru_cache(maxsize=64)
def _police(nom: str, px: int) -> ImageFont.FreeTypeFont:
    from .mise_en_page import POLICE_GRAS_ITALIQUE, POLICE_ITALIQUE
    fichier = {POLICE_GRAS: FONT_BOLD, POLICE_ITALIQUE: FONT_ITALIC, POLICE_GRAS_ITALIQUE: FONT_BOLD_ITALIC}.get(
        nom, FONT_REGULAR)
    return ImageFont.truetype(str(fichier), max(1, px))


def _image_qr(matrice, cote_px: int) -> PILImage.Image:
    n = len(matrice) + 2 * QR_MARGE_MODULES
    petit = PILImage.new("L", (n, n), 255)
    px = petit.load()
    for r, ligne in enumerate(matrice):
        for c, noir in enumerate(ligne):
            if noir:
                px[c + QR_MARGE_MODULES, r + QR_MARGE_MODULES] = 0
    return petit.resize((cote_px, cote_px), PILImage.NEAREST).convert("RGBA")


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def rendre_image(rendu: Rendu, px_par_mm: float, marge_mm: float = 1.5, fond: str | None = "#FFFFFF",
                 sur_echantillonnage: int = 2) -> PILImage.Image:
    """Dessine le rendu dans une image Pillow (antialiasing par sur-échantillonnage)."""
    ep = max((p.epaisseur for p in rendu.primitives if isinstance(p, Polygone)), default=0.0)
    m = marge_mm + ep / 2
    w_mm, h_mm = rendu.largeur + 2 * m, rendu.hauteur + 2 * m
    ss = sur_echantillonnage
    if w_mm * h_mm * (px_par_mm * ss) ** 2 > 40e6:  # garde-fou mémoire
        ss = 1
    k = px_par_mm * ss
    W, H = max(1, round(w_mm * k)), max(1, round(h_mm * k))
    img = PILImage.new("RGBA", (W, H), _rgb(fond) + (255,) if fond else (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def P(x: float, y: float) -> tuple[float, float]:  # mm (origine bas) -> px (origine haut)
        return ((x + m) * k, (h_mm - (y + m)) * k)

    for p in rendu.primitives:
        if isinstance(p, Polygone):
            pts = [P(*pt) for pt in p.points]
            if p.remplissage:
                d.polygon(pts, fill=_rgb(p.remplissage))
            if p.contour and p.epaisseur > 0:
                if p.ferme:
                    pts = pts + pts[:2]  # fermeture avec jonction propre
                d.line(pts, fill=_rgb(p.contour), width=max(1, round(p.epaisseur * k)), joint="curve")
        elif isinstance(p, Texte):
            d.text(P(p.x, p.y), p.texte, font=_police(p.police, round(p.corps * k)), fill=_rgb(p.couleur), anchor="ls")
        elif isinstance(p, Image):
            cote = max(1, round(p.cote * k))
            ico = picto(p.picto, cote)
            if ico.width != cote:
                ico = ico.resize((cote, cote), PILImage.LANCZOS)
            x, y = P(p.x, p.y + p.cote)
            img.alpha_composite(ico, (round(x), round(y)))
        elif isinstance(p, CodeQR):
            cote = max(1, round(p.cote * k))
            x, y = P(p.x, p.y + p.cote)
            img.paste(_image_qr(p.matrice, cote), (round(x), round(y)))

    if ss > 1:
        img = img.resize((max(1, W // ss), max(1, H // ss)), PILImage.LANCZOS)
    return img


def exporter_png(rendu: Rendu, chemin: str | Path, dpi: int = 300, transparent: bool = False) -> Path:
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    img = rendre_image(rendu, dpi / 25.4, fond=None if transparent else "#FFFFFF")
    img.save(chemin, dpi=(dpi, dpi))
    return chemin


def rendre_page(page, dpi: float, rotation: bool = False, numero: int = 1, total: int = 1) -> PILImage.Image:
    """Page complète (planche ou étiquette seule) en image RGB à ``dpi``, échelle 1:1.

    ``rotation`` : pivote la page de 90° (rouleau d'étiquettes alimenté dans le sens de la hauteur).
    """
    k = dpi / 25.4
    W, H = max(1, round(page.largeur * k)), max(1, round(page.hauteur * k))
    img = PILImage.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)

    def P(x: float, y: float) -> tuple[float, float]:
        return (x * k, (page.hauteur - y) * k)

    # Traits de coupe en tirets (2 mm / 1,5 mm), comme dans le PDF
    larg = max(1, round(0.15 * k))
    for x, y, l, h in page.cadres:
        x0, y1 = P(x, y)
        x1, y0 = P(x + l, y + h)
        for (ax, ay), (bx, by) in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
            longueur = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
            pas, trait = 3.5 * k, 2.0 * k
            t = 0.0
            while t < longueur:
                f0, f1 = t / longueur, min(t + trait, longueur) / longueur
                d.line([(ax + (bx - ax) * f0, ay + (by - ay) * f0), (ax + (bx - ax) * f1, ay + (by - ay) * f1)],
                       fill=(153, 153, 153), width=larg)
                t += pas
    for r, x, y in page.elements:
        etq = rendre_image(r, k, marge_mm=0.0, fond=None)
        ep = max((p.epaisseur for p in r.primitives if isinstance(p, Polygone)), default=0.0)
        px, py = P(x, y + r.hauteur + ep)
        img.paste(etq, (round(px), round(py)), etq)
    if page.pied:
        f = _police("regular", max(6, round(7 / 72 * dpi)))
        bx, by = P(page.marge, page.marge - 2)
        d.text((bx, by), page.pied, font=f, fill=(115, 115, 115), anchor="ls")
        ex, _ = P(page.largeur - page.marge, 0)
        d.text((ex, by), f"Page {numero}/{total}", font=f, fill=(115, 115, 115), anchor="rs")
    return img.rotate(90, expand=True) if rotation else img
