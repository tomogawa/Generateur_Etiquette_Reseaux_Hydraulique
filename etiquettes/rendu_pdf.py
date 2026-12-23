"""Rendu PDF vectoriel (ReportLab) : étiquette seule, une par page, ou planche imposée."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from reportlab.lib.pagesizes import A3, A4, landscape
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as rl_canvas

from .mise_en_page import (
    POLICE_NORMALE,
    QR_MARGE_MODULES,
    CodeQR,
    Image,
    Polygone,
    Rendu,
    Texte,
    enregistrer_polices,
    mettre_en_page,
)
from .modele import Etiquette
from .pictos import picto, px_pour_impression

FORMATS = {"A4": A4, "A3": A3}
MARGE_HB_DEFAUT = 5.0   # marge haut et bas d'une étiquette seule (mm) — 3 mm rognait les traits à l'impression
MARGE_GD_DEFAUT = 0.0   # marge gauche et droite : au minimum (le contour reste entier)


class _CacheImages:
    """Un ImageReader par (picto, résolution) : chaque image n'est intégrée qu'une fois au PDF."""

    def __init__(self) -> None:
        self._c: dict[tuple[str, int], ImageReader] = {}

    def get(self, nom: str, cote_mm: float) -> ImageReader:
        cle = (nom, px_pour_impression(cote_mm))
        if cle not in self._c:
            self._c[cle] = ImageReader(picto(*cle))
        return self._c[cle]


def _hex(c: str):
    from reportlab.lib.colors import HexColor
    return HexColor(c)


def _epaisseur_max(rendu: Rendu) -> float:
    return max((p.epaisseur for p in rendu.primitives if isinstance(p, Polygone)), default=0.0)


def dessiner(c: rl_canvas.Canvas, rendu: Rendu, ox_mm: float, oy_mm: float, cache: _CacheImages) -> None:
    """Dessine ``rendu`` sur le canvas, coin bas-gauche en (ox, oy) mm."""
    c.saveState()
    c.translate(ox_mm * mm, oy_mm * mm)
    c.scale(mm, mm)  # à partir d'ici, 1 unité = 1 mm
    # Angles arrondis : avec un trait épais, un angle vif (pointe de flèche) déborde en pic
    # au-delà du contour et peut être rogné en bord de page.
    c.setLineJoin(1)
    c.setLineCap(1)
    for p in rendu.primitives:
        if isinstance(p, Polygone):
            path = c.beginPath()
            path.moveTo(*p.points[0])
            for pt in p.points[1:]:
                path.lineTo(*pt)
            if p.remplissage or p.ferme:
                path.close()
            if p.remplissage:
                c.setFillColor(_hex(p.remplissage))
            if p.contour:
                c.setStrokeColor(_hex(p.contour))
                c.setLineWidth(p.epaisseur)
                c.setDash(1.5, 1.5) if p.tirets else c.setDash()
            c.drawPath(path, fill=1 if p.remplissage else 0, stroke=1 if p.contour else 0)
        elif isinstance(p, Texte):
            c.setFillColor(_hex(p.couleur))
            c.setFont(p.police, p.corps)
            c.drawString(p.x, p.y, p.texte)
        elif isinstance(p, Image):
            c.drawImage(cache.get(p.picto, p.cote), p.x, p.y, p.cote, p.cote, mask="auto")
        elif isinstance(p, CodeQR):
            _dessiner_qr(c, p)
    c.restoreState()


def _dessiner_qr(c: rl_canvas.Canvas, q: CodeQR) -> None:
    """QR 100 % vectoriel : un rectangle par suite de modules noirs (fichier léger, net à toute échelle)."""
    m, z = q.module, QR_MARGE_MODULES
    c.setFillColorRGB(1, 1, 1)
    c.rect(q.x, q.y, q.cote, q.cote, fill=1, stroke=0)
    path = c.beginPath()
    for r, ligne in enumerate(q.matrice):
        y = q.y + q.cote - (r + z + 1) * m
        col = 0
        while col < len(ligne):
            if ligne[col]:
                debut = col
                while col < len(ligne) and ligne[col]:
                    col += 1
                # léger recouvrement vertical : évite les fines lignes blanches de certains lecteurs PDF
                path.rect(q.x + (debut + z) * m, y - 0.004, (col - debut) * m, m + 0.008)
            else:
                col += 1
    c.setFillColorRGB(0, 0, 0)
    c.drawPath(path, fill=1, stroke=0)


def _nouveau_canvas(chemin: Path, taille, titre: str) -> rl_canvas.Canvas:
    enregistrer_polices()
    chemin.parent.mkdir(parents=True, exist_ok=True)
    c = rl_canvas.Canvas(str(chemin), pagesize=taille, pageCompression=1)
    c.setTitle(titre)
    c.setAuthor("Générateur d'étiquettes réseaux hydrauliques")
    c.setSubject("Repérage des tuyauteries — ISO 20560-1 / NF X08-100 / CLP")
    c.setCreator("etiquettes")
    return c


def _deplier(etiquettes: list[Etiquette]) -> list[Etiquette]:
    return [e for e in etiquettes for _ in range(max(1, e.quantite))]


# ---------------------------------------------------------------------------
# Algorithmes de placement. Un bloc = (rendu, épaisseur contour, largeur, hauteur).
# Retour : liste de pages, chaque page = [(rendu, ep, x, y, bw, bh), ...]
# ---------------------------------------------------------------------------
def _placer_dans_l_ordre(blocs, pw, ph, marge, bas, esp):
    """Respecte l'ordre de la liste (pratique pour poser les étiquettes dans l'ordre)."""
    pages: list[list[tuple]] = [[]]
    x, y_haut, h_rangee = marge, ph - marge, 0.0
    for r, ep, bw, bh in blocs:
        if x + bw > pw - marge + 1e-6:  # nouvelle rangée
            x, y_haut, h_rangee = marge, y_haut - h_rangee - esp, 0.0
        if y_haut - bh < bas - 1e-6:  # nouvelle page
            pages.append([])
            x, y_haut, h_rangee = marge, ph - marge, 0.0
        pages[-1].append((r, ep, x, y_haut - bh, bw, bh))
        x += bw + esp
        h_rangee = max(h_rangee, bh)
    return pages


def _placer_optimise(blocs, pw, ph, marge, bas, esp):
    """Rangées « first-fit decreasing height » : économise le papier, ordre non conservé."""
    tri = sorted(blocs, key=lambda b: (-b[3], -b[2]))
    pages: list[dict] = []  # {"rangees": [[y_haut, h, x_libre, items]], "y_libre": float}
    for r, ep, bw, bh in tri:
        place = False
        for page in pages:
            for rg in page["rangees"]:
                if bh <= rg[1] + 1e-6 and rg[2] + bw <= pw - marge + 1e-6:
                    rg[3].append((r, ep, rg[2], rg[0] - bh, bw, bh))
                    rg[2] += bw + esp
                    place = True
                    break
            if not place and page["y_libre"] - bh >= bas - 1e-6:
                y = page["y_libre"]
                page["rangees"].append([y, bh, marge + bw + esp, [(r, ep, marge, y - bh, bw, bh)]])
                page["y_libre"] = y - bh - esp
                place = True
            if place:
                break
        if not place:
            y = ph - marge
            pages.append({"rangees": [[y, bh, marge + bw + esp, [(r, ep, marge, y - bh, bw, bh)]]],
                          "y_libre": y - bh - esp})
    return [[it for rg in p["rangees"] for it in rg[3]] for p in pages]


# ---------------------------------------------------------------------------
# Pages calculées : géométrie commune au PDF, à l'impression directe et à l'aperçu
# ---------------------------------------------------------------------------
@dataclass
class Page:
    largeur: float                 # mm
    hauteur: float                 # mm
    elements: list = field(default_factory=list)   # [(rendu, x, y)] coin bas-gauche du contour, mm
    cadres: list = field(default_factory=list)     # traits de coupe [(x, y, l, h)]
    pied: str = ""                 # texte de pied de page (planches)
    marge: float = 0.0
    format_nom: str = ""           # ex. « A4 paysage » ou « 289 × 56 mm »
    format_papier: str | None = None  # "A4" / "A3" pour les planches, None = format personnalisé
    paysage: bool = False


def rotations(pages: list[Page], rotation, largeur_max_mm: float = 108.0) -> list[bool]:
    """Rotation de chaque page : bool (toutes), liste, ou "auto" = seulement les pages plus larges
    que ``largeur_max_mm`` (ex. 108 mm de tête d'impression TSC) et qui tiennent une fois pivotées."""
    if isinstance(rotation, (list, tuple)):
        return [bool(r) for r in rotation]
    if rotation == "auto":
        return [p.format_papier is None and p.largeur > largeur_max_mm >= p.hauteur for p in pages]
    return [bool(rotation)] * len(pages)


def adapter_au_rouleau(etiquettes: list[Etiquette], largeur_rouleau_mm: float, marge_hb: float = MARGE_HB_DEFAUT,
                       marge_gd: float = MARGE_GD_DEFAUT, rotation="auto",
                       largeur_max_mm: float = 108.0) -> tuple[list[Etiquette], list[str]]:
    """Réduit la hauteur des étiquettes qui, marges comprises, sont plus larges que le rouleau.

    Sans cela, la page envoyée déborde du support : l'imprimante la centre et les bords — donc les
    traits du contour — tombent hors du rouleau (traits haut/bas « mangés »), quelle que soit la marge.
    Retourne (copies adaptées, avertissements).
    """
    import dataclasses
    if not largeur_rouleau_mm or largeur_rouleau_mm <= 0:
        return list(etiquettes), []
    sorties, avert = [], []
    for e in etiquettes:
        h = float(e.hauteur_mm)
        copie = e
        for _ in range(8):
            p = pages_unitaires([dataclasses.replace(copie, quantite=1)], marge_hb, marge_gd)[0]
            rot = rotations([p], rotation, largeur_max_mm)[0]
            travers = p.hauteur if rot else p.largeur
            if travers <= largeur_rouleau_mm + 0.05:
                break
            m = 2 * (marge_hb if rot else marge_gd)
            utile_voulu, utile = largeur_rouleau_mm - m, travers - m
            if utile_voulu <= 0:
                raise ValueError(f"Rouleau de {largeur_rouleau_mm:g} mm trop étroit pour des marges de "
                                 f"{m / 2:g} mm : réduisez les marges.")
            nouvelle = math.floor(copie.hauteur_mm * utile_voulu / utile * 10 - 1e-9) / 10  # au 1/10 mm inférieur
            if nouvelle < 10:
                raise ValueError(f"« {e.libelle} » ne peut pas tenir dans un rouleau de {largeur_rouleau_mm:g} mm "
                                 "(hauteur minimale 10 mm) : texte trop long, marges trop grandes ou rouleau trop étroit.")
            copie = dataclasses.replace(copie, hauteur_mm=nouvelle)
        if copie.hauteur_mm < h:
            avert.append(f"« {e.libelle} » : hauteur réduite de {h:g} à {copie.hauteur_mm:g} mm pour tenir dans le "
                         f"rouleau de {largeur_rouleau_mm:g} mm avec les marges.")
        sorties.append(copie)
    return sorties, avert


def hauteur_pour_ruban(ruban_mm: float, marge_hb: float = MARGE_HB_DEFAUT, referentiel: str = "iso20560") -> float:
    """Plus grande hauteur d'étiquette (au 1/10 mm) tenant, marges et contour compris, sur un ruban continu."""
    modele = Etiquette("Ruban", hauteur_mm=ruban_mm, referentiel=referentiel)
    return adapter_au_rouleau([modele], ruban_mm, marge_hb, 0.0, True)[0][0].hauteur_mm


def centrer_sur_rouleau(pages: list[Page], rots: list[bool], largeur_rouleau_mm: float) -> list[Page]:
    """Élargit chaque page à la largeur du rouleau (dans le sens du travers) et y centre l'étiquette."""
    if not largeur_rouleau_mm or largeur_rouleau_mm <= 0:
        return pages
    out = []
    for p, rot in zip(pages, rots):
        if p.format_papier:
            out.append(p)
            continue
        if rot and p.hauteur < largeur_rouleau_mm:
            d = (largeur_rouleau_mm - p.hauteur) / 2
            np_ = Page(p.largeur, largeur_rouleau_mm, [(r, x, y + d) for r, x, y in p.elements],
                       format_nom=f"{p.largeur:g} × {largeur_rouleau_mm:g} mm")
        elif not rot and p.largeur < largeur_rouleau_mm:
            d = (largeur_rouleau_mm - p.largeur) / 2
            np_ = Page(largeur_rouleau_mm, p.hauteur, [(r, x + d, y) for r, x, y in p.elements],
                       format_nom=f"{largeur_rouleau_mm:g} × {p.hauteur:g} mm")
        else:
            np_ = p
        out.append(np_)
    return out


def resume_pages(pages: list[Page]) -> str:
    """Description lisible du ou des formats calculés."""
    formats: list[str] = []
    for p in pages:
        if p.format_nom not in formats:
            formats.append(p.format_nom)
    txt = ", ".join(formats[:3]) + (f" (+{len(formats) - 3} autres formats)" if len(formats) > 3 else "")
    return f"{len(pages)} page(s) — {txt}"




def pages_unitaires(etiquettes: list[Etiquette], marge_hb: float = MARGE_HB_DEFAUT,
                    marge_gd: float = MARGE_GD_DEFAUT) -> list[Page]:
    """Une étiquette par page (imprimantes d'étiquettes / rouleau).

    Page = étiquette + ``marge_hb`` en haut et en bas + ``marge_gd`` à gauche et à droite
    (+ la demi-épaisseur du contour, pour qu'il ne soit jamais rogné).
    """
    liste = _deplier(etiquettes)
    if not liste:
        raise ValueError("Aucune étiquette à générer.")
    marge_hb, marge_gd = max(0.0, float(marge_hb)), max(0.0, float(marge_gd))
    rendus: dict[int, Rendu] = {}
    pages = []
    for e in liste:
        r = rendus.setdefault(id(e), mettre_en_page(e))
        ep = _epaisseur_max(r)
        w = round(r.largeur + ep + 2 * marge_gd, 1)
        h = round(r.hauteur + ep + 2 * marge_hb, 1)
        x = (w - r.largeur - ep) / 2   # centré (l'arrondi au 1/10 mm est réparti)
        y = (h - r.hauteur - ep) / 2
        pages.append(Page(w, h, [(r, x, y)], format_nom=f"{w:g} × {h:g} mm"))
    return pages


def pages_planche(
    etiquettes: list[Etiquette],
    format_page: str = "A4",
    paysage: bool | None = None,
    marge_mm: float = 10.0,
    espacement_mm: float = 4.0,
    traits_coupe: bool = True,
    pied_de_page: bool = True,
    optimiser: bool = False,
) -> list[Page]:
    """Imposition sur planches A4/A3."""
    liste = _deplier(etiquettes)
    if not liste:
        raise ValueError("Aucune étiquette à générer.")
    cache_rendu: dict[int, Rendu] = {id(e): mettre_en_page(e) for e in etiquettes}  # une mise en page par ligne
    if paysage is None:  # orientation automatique
        portrait_w = FORMATS[format_page][0] / mm - 2 * marge_mm
        plus_large = max(r.largeur + _epaisseur_max(r) for r in cache_rendu.values())
        paysage = plus_large > portrait_w
    taille = FORMATS[format_page]
    if paysage:
        taille = landscape(taille)
    pw, ph = round(taille[0] / mm, 1), round(taille[1] / mm, 1)

    blocs = []
    for e in liste:
        r = cache_rendu.setdefault(id(e), mettre_en_page(e))
        ep = _epaisseur_max(r)
        bw, bh = r.largeur + ep, r.hauteur + ep
        if bw > pw - 2 * marge_mm or bh > ph - 2 * marge_mm:
            raise ValueError(
                f"« {e.nom} » ({bw:.0f} × {bh:.0f} mm) ne tient pas sur une page {format_page}"
                f"{' paysage' if paysage else ''}. Réduisez la hauteur, passez en A3 ou utilisez "
                "le mode « une étiquette par page »."
            )
        blocs.append((r, ep, bw, bh))

    bas = marge_mm + (5 if pied_de_page else 0)
    placements = (_placer_optimise if optimiser else _placer_dans_l_ordre)(
        blocs, pw, ph, marge_mm, bas, espacement_mm)
    horodatage = datetime.now().strftime("%d/%m/%Y %H:%M")
    nom = f"{format_page} {'paysage' if paysage else 'portrait'}"
    pages = []
    d = espacement_mm / 2
    for page in placements:
        pg = Page(pw, ph, marge=marge_mm, format_nom=nom, format_papier=format_page, paysage=bool(paysage))
        for r, _ep, x, y, bw, bh in page:
            pg.elements.append((r, x, y))
            if traits_coupe:
                pg.cadres.append((x - d, y - d, bw + 2 * d, bh + 2 * d))
        if pied_de_page:
            pg.pied = f"Étiquettes réseaux hydrauliques — {len(page)} étiquette(s) — {horodatage}"
        pages.append(pg)
    return pages


def ecrire_pdf(pages: list[Page], chemin: str | Path, titre: str = "Étiquettes", rotation=False) -> Path:
    """Écrit les pages calculées. ``rotation`` : bool, liste par page ou "auto" (pages pivotées de 90°)."""
    chemin = Path(chemin)
    rots = rotations(pages, rotation)
    c = _nouveau_canvas(chemin, (pages[0].largeur * mm, pages[0].hauteur * mm), titre)
    cache = _CacheImages()
    for num, (pg, rot) in enumerate(zip(pages, rots), 1):
        if rot:
            c.setPageSize((pg.hauteur * mm, pg.largeur * mm))
            c.translate(pg.hauteur * mm, 0)
            c.rotate(90)
        else:
            c.setPageSize((pg.largeur * mm, pg.hauteur * mm))
        for x, y, l, h in pg.cadres:
            c.saveState()
            c.setStrokeColorRGB(0.6, 0.6, 0.6)
            c.setLineWidth(0.15 * mm)
            c.setDash(2 * mm, 1.5 * mm)
            c.rect(x * mm, y * mm, l * mm, h * mm)
            c.restoreState()
        for r, x, y in pg.elements:
            ep = _epaisseur_max(r)
            dessiner(c, r, x + ep / 2, y + ep / 2, cache)
        if pg.pied:
            c.setFont(POLICE_NORMALE, 7)
            c.setFillColorRGB(0.45, 0.45, 0.45)
            c.drawString(pg.marge * mm, (pg.marge - 2) * mm, pg.pied)
            c.drawRightString((pg.largeur - pg.marge) * mm, (pg.marge - 2) * mm, f"Page {num}/{len(pages)}")
        c.showPage()
    c.save()
    return chemin


def generer_pdf_unitaire(etiquettes: list[Etiquette], chemin: str | Path, marge_hb: float = MARGE_HB_DEFAUT,
                         marge_gd: float = MARGE_GD_DEFAUT) -> Path:
    """Une étiquette par page, page = taille de l'étiquette + marges (imprimantes d'étiquettes)."""
    pages = pages_unitaires(etiquettes, marge_hb, marge_gd)
    titre = etiquettes[0].nom if len(pages) == 1 else f"{len(pages)} étiquettes"
    return ecrire_pdf(pages, chemin, titre)


def generer_planche(etiquettes: list[Etiquette], chemin: str | Path, format_page: str = "A4",
                    paysage: bool | None = None, marge_mm: float = 10.0, espacement_mm: float = 4.0,
                    traits_coupe: bool = True, pied_de_page: bool = True, optimiser: bool = False) -> tuple[Path, int]:
    """Imposition sur planches. Retourne (chemin, nombre de pages)."""
    pages = pages_planche(etiquettes, format_page, paysage, marge_mm, espacement_mm, traits_coupe, pied_de_page,
                          optimiser)
    n = sum(len(p.elements) for p in pages)
    return ecrire_pdf(pages, chemin, f"Planche — {n} étiquettes"), len(pages)
