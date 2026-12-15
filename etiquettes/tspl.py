"""Impression directe en langage TSPL (imprimantes TSC : TC210, TE210, TX210, DA210…).

Le programme envoie lui-même les commandes à l'imprimante (mode « RAW ») : format de chaque
étiquette, type de support, densité et surtout **découpe** (``SET CUTTER``), sans dépendre
des réglages du pilote Windows.

Chaque page calculée devient une étiquette TSPL :

    SIZE <largeur> mm,<longueur> mm     largeur = travers de la tête, longueur = sens d'avance
    GAP / BLINE                          type de support
    SET CUTTER 1 | BATCH | OFF           découpe après chaque étiquette / en fin de travail / aucune
    CLS
    BITMAP x,y,largeur_octets,hauteur,0,<données>   image 1 bit, bit 0 = point imprimé
    PRINT 1,<copies>

Référence : TSPL/TSPL2 Programming Manual (TSC Auto ID Technology).
"""
from __future__ import annotations

from dataclasses import dataclass

from PIL import Image as PILImage

from .rendu_image import rendre_page
from .rendu_pdf import Page, rotations

DECOUPES = {
    "chaque": "Après chaque étiquette",
    "fin": "En fin de travail",
    "aucune": "Aucune découpe",
}
SUPPORTS = {
    "gap": "Étiquettes séparées par un espace",
    "continu": "Rouleau continu",
    "marque": "Marque noire",
}


@dataclass
class ReglagesTSPL:
    dpi: int = 203                 # TC210 / TC200 : 203 dpi (8 points/mm) ; TC300/TC310 : 300 dpi
    largeur_tete_mm: float = 108.0  # largeur d'impression maxi (TC210 : 108 mm)
    longueur_max_mm: float = 2286.0  # longueur d'impression maxi (TC210 : 2 286 mm)
    decoupe: str = "chaque"
    support: str = "continu"
    espace_mm: float = 3.0         # espace entre étiquettes ou hauteur de la marque noire
    largeur_support_mm: float = 0.0  # 0 = largeur de la page ; sinon l'étiquette est centrée
    densite: int = 8               # 0 (clair) à 15 (foncé)
    vitesse: int = 4               # pouces / seconde
    direction: int = 1             # 0 ou 1 : sens de sortie de l'impression
    tramage: bool = True           # couleurs -> niveaux de gris tramés (imprimante monochrome)

    @property
    def points_par_mm(self) -> float:
        return 8.0 if self.dpi <= 203 else 12.0

    def valider(self) -> "ReglagesTSPL":
        if self.decoupe not in DECOUPES:
            raise ValueError(f"Découpe inconnue : {self.decoupe}")
        if self.support not in SUPPORTS:
            raise ValueError(f"Support inconnu : {self.support}")
        self.densite = max(0, min(15, int(self.densite)))
        self.vitesse = max(1, min(6, int(self.vitesse)))
        self.direction = 1 if int(self.direction) else 0
        return self


def dimensions_tete(page: Page, rotation: bool) -> tuple[float, float]:
    """(largeur en travers de la tête, longueur dans le sens d'avance) en mm."""
    return (page.hauteur, page.largeur) if rotation else (page.largeur, page.hauteur)


def verifier(pages: list[Page], rotation, r: ReglagesTSPL) -> list[str]:
    """Erreurs bloquantes (étiquette plus large que la tête d'impression…)."""
    erreurs = []
    for p, rot in zip(pages, rotations(pages, rotation, r.largeur_tete_mm)):
        l, _ = dimensions_tete(p, rot)
        largeur = max(l, r.largeur_support_mm or 0)
        if largeur > r.largeur_tete_mm + 0.05:
            conseil = (" Choisissez la rotation « Auto » ou « 90° »." if not rot and p.hauteur <= r.largeur_tete_mm
                       else " Réduisez la hauteur de l'étiquette.")
            erreurs.append(f"Largeur {largeur:.1f} mm > {r.largeur_tete_mm:g} mm imprimables par la tête "
                           f"({p.format_nom}).{conseil}")
            break
        _, longueur = dimensions_tete(p, rot)
        if longueur > r.longueur_max_mm:
            erreurs.append(f"Longueur {longueur:.0f} mm > {r.longueur_max_mm:g} mm imprimables par l'imprimante "
                           f"({p.format_nom}). Raccourcissez le texte ou réduisez la hauteur.")
            break
    return erreurs


def _bitmap(page: Page, rotation: bool, r: ReglagesTSPL, numero: int, total: int) -> PILImage.Image:
    """Image 1 bit à la résolution exacte de la tête (mode '1' : 0 = noir = point imprimé)."""
    dpmm = r.points_par_mm
    l_mm, h_mm = dimensions_tete(page, rotation)
    img = rendre_page(page, dpmm * 25.4, rotation, numero, total).convert("L")
    w, h = max(1, round(l_mm * dpmm)), max(1, round(h_mm * dpmm))
    if img.size != (w, h):
        img = img.resize((w, h), PILImage.LANCZOS)
    if r.tramage:
        return img.convert("1")  # tramage Floyd-Steinberg : rend les aplats de couleur en gris
    return img.point(lambda v: 255 if v >= 128 else 0).convert("1", dither=PILImage.Dither.NONE)


def generer(pages: list[Page], reglages: ReglagesTSPL, copies: int = 1, rotation="auto") -> bytes:
    """Flux TSPL complet pour toutes les pages (à envoyer tel quel à l'imprimante)."""
    r = reglages.valider()
    erreurs = verifier(pages, rotation, r)
    if erreurs:
        raise ValueError(erreurs[0])
    copies = max(1, int(copies))
    dpmm = r.points_par_mm
    crlf = b"\r\n"

    def cmd(texte: str) -> bytes:
        return texte.encode("ascii") + crlf

    sortie = bytearray()
    sortie += cmd(f"DENSITY {r.densite}") + cmd(f"SPEED {r.vitesse}") + cmd(f"DIRECTION {r.direction},0")
    sortie += cmd("REFERENCE 0,0")
    sortie += cmd({"chaque": "SET CUTTER 1", "fin": "SET CUTTER BATCH", "aucune": "SET CUTTER OFF"}[r.decoupe])
    format_courant = None
    for i, (page, rot) in enumerate(zip(pages, rotations(pages, rotation, r.largeur_tete_mm)), 1):
        l_mm, h_mm = dimensions_tete(page, rot)
        largeur = max(l_mm, r.largeur_support_mm or 0)
        fmt = (round(largeur, 1), round(h_mm, 1))
        if fmt != format_courant:  # SIZE/GAP seulement quand le format change
            sortie += cmd(f"SIZE {fmt[0]:g} mm,{fmt[1]:g} mm")
            if r.support == "continu":
                sortie += cmd("GAP 0,0")
            elif r.support == "gap":
                sortie += cmd(f"GAP {r.espace_mm:g} mm,0 mm")
            else:
                sortie += cmd(f"BLINE {r.espace_mm:g} mm,0 mm")
            format_courant = fmt
        bmp = _bitmap(page, rot, r, i, len(pages))
        w, h = bmp.size
        octets = (w + 7) // 8
        if w % 8:  # complète la ligne avec du blanc (bit 1)
            large = PILImage.new("1", (octets * 8, h), 1)
            large.paste(bmp, (0, 0))
            bmp = large
        x = round((largeur - l_mm) / 2 * dpmm)  # centrage sur un support plus large
        sortie += cmd("CLS")
        sortie += f"BITMAP {x},0,{octets},{h},0,".encode("ascii") + bmp.tobytes() + crlf
        sortie += cmd(f"PRINT 1,{copies}")
    if r.decoupe == "fin":
        sortie += cmd("CUT")
    return bytes(sortie)


def decoder(flux: bytes) -> tuple[list[str], list[PILImage.Image]]:
    """Relit un flux TSPL : (commandes texte, images BITMAP). Sert aux tests et au diagnostic."""
    commandes, images = [], []
    i = 0
    while i < len(flux):
        if flux.startswith(b"BITMAP ", i):
            entete_fin = i
            virgules = 0
            while virgules < 5:
                if flux[entete_fin:entete_fin + 1] == b",":
                    virgules += 1
                entete_fin += 1
            x, y, octets, h, mode = (int(v) for v in flux[i + 7:entete_fin - 1].split(b","))
            n = octets * h
            img = PILImage.frombytes("1", (octets * 8, h), flux[entete_fin:entete_fin + n])
            images.append(img)
            commandes.append(f"BITMAP {x},{y},{octets},{h},{mode}")
            i = entete_fin + n + 2
        else:
            fin = flux.index(b"\r\n", i)
            commandes.append(flux[i:fin].decode("ascii"))
            i = fin + 2
    return commandes, images
