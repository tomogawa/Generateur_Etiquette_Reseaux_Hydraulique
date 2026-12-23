"""Moteur de mise en page : calcule la géométrie d'une étiquette en millimètres.

Le résultat est une liste de primitives (polygones, textes, images) indépendante
du support. Les modules ``rendu_pdf`` et ``rendu_image`` les dessinent : l'aperçu
à l'écran est donc rigoureusement identique au PDF imprimé.

Repère : origine en bas à gauche, x vers la droite, y vers le haut, unité = mm.

Disposition (sens « droite ») ::

    ┌──────────────┬───────────────────────────────┐
    │ zone sécurité│  zone d'identification         ╲
    │  (pictos)    │  NOM DU FLUIDE                  >  pointe = sens d'écoulement
    │              │  Formule — complément          ╱
    └──────────────┴───────────────────────────────┘

Les pictogrammes sont placés du côté opposé au sens d'écoulement (ISO 20560-1).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from .modele import (
    FONT_BOLD,
    FONT_BOLD_ITALIC,
    FONT_ITALIC,
    FONT_REGULAR,
    PICTOS_INCENDIE,
    Etiquette,
    charger_referentiels,
    couleur_groupe,
)

POLICE_GRAS = "EtqBold"
POLICE_NORMALE = "EtqRegular"
POLICE_ITALIQUE = "EtqItalic"
POLICE_GRAS_ITALIQUE = "EtqBoldItalic"
INTERLIGNE = 1.2  # avance d'une ligne de texte libre / corps (lignes de même taille)
DESCENTE = 0.27   # part du corps sous la ligne de base (jambages, soulignement)
MONTEE = INTERLIGNE - DESCENTE  # part du corps au-dessus, interlignage compris
HAUTEUR_CAPITALES = 0.69  # hauteur des capitales / corps (Liberation Sans)
QR_MARGE_MODULES = 4      # zone de silence exigée par ISO/IEC 18004
QR_MODULE_MIN_MM = 0.35   # en dessous, lecture difficile avec un smartphone à distance


@lru_cache(maxsize=256)
def matrice_qr(donnees: str) -> tuple[tuple[bool, ...], ...]:
    """Matrice du QR code, correction d'erreur niveau Q (25 %) : résiste aux salissures en atelier.

    ``segno`` (encodeur de référence) est utilisé en priorité : ses codes sont lus par tous les
    lecteurs testés. Repli sur l'encodeur intégré à ReportLab s'il n'est pas installé.
    """
    try:
        import segno
        q = segno.make_qr(donnees, error="q", boost_error=False)
        return tuple(tuple(bool(v) for v in ligne) for ligne in q.matrix)
    except ImportError:
        pass
    from reportlab.graphics.barcode.qrencoder import QRCode, QRErrorCorrectLevel
    q = QRCode(None, QRErrorCorrectLevel.Q)
    q.addData(donnees)
    q.make()
    n = q.getModuleCount()
    return tuple(tuple(bool(q.isDark(r, c)) for c in range(n)) for r in range(n))


def _couper(texte: str, police: str, corps: float, largeur_max: float) -> list[str]:
    """Coupe un texte en lignes de largeur maximale ; « | » force un retour à la ligne."""
    lignes: list[str] = []
    for para in texte.split("|"):
        mots, courante = para.split(), ""
        for mot in mots:
            essai = f"{courante} {mot}".strip()
            if courante and _largeur(essai, police, corps) > largeur_max:
                lignes.append(courante)
                courante = mot
            else:
                courante = essai
        if courante:
            lignes.append(courante)
    return lignes


@lru_cache(maxsize=1)
def enregistrer_polices() -> None:
    pdfmetrics.registerFont(TTFont(POLICE_GRAS, str(FONT_BOLD)))
    pdfmetrics.registerFont(TTFont(POLICE_NORMALE, str(FONT_REGULAR)))
    pdfmetrics.registerFont(TTFont(POLICE_ITALIQUE, str(FONT_ITALIC)))
    pdfmetrics.registerFont(TTFont(POLICE_GRAS_ITALIQUE, str(FONT_BOLD_ITALIC)))


def police_pour(gras: bool, italique: bool) -> str:
    return {(False, False): POLICE_NORMALE, (True, False): POLICE_GRAS,
            (False, True): POLICE_ITALIQUE, (True, True): POLICE_GRAS_ITALIQUE}[(bool(gras), bool(italique))]


# ---------------------------------------------------------------------------
# Primitives
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Polygone:
    points: tuple[tuple[float, float], ...]
    remplissage: str | None
    contour: str | None = None
    epaisseur: float = 0.0
    tirets: bool = False
    ferme: bool = False


@dataclass(frozen=True)
class Texte:
    x: float
    y: float  # ligne de base
    texte: str
    police: str
    corps: float  # taille du corps en mm
    couleur: str


@dataclass(frozen=True)
class Image:
    picto: str
    x: float
    y: float
    cote: float


@dataclass(frozen=True)
class CodeQR:
    """QR code carré, zone de silence (4 modules) comprise dans ``cote``."""
    x: float
    y: float
    cote: float
    matrice: tuple[tuple[bool, ...], ...]

    @property
    def module(self) -> float:
        return self.cote / (len(self.matrice) + 2 * QR_MARGE_MODULES)


@dataclass
class Rendu:
    largeur: float
    hauteur: float
    primitives: list
    avertissements: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Formules chimiques : H2SO4 -> H + ₂ + SO + ₄ (indices dessinés, pas de glyphes Unicode)
# ---------------------------------------------------------------------------
_INDICES_UNICODE = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_EXPOSANTS_UNICODE = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")


def decouper_formule(formule: str) -> list[tuple[str, str]]:
    """Découpe une formule en segments (texte, 'n'|'ind'|'exp').

    - chiffres après une lettre ou ``)``/``]`` -> indice (H2O, Al2(SO4)3)
    - chiffres en début de mot ou après ``·`` -> coefficient normal (2H2O, CuSO4·5H2O)
    - ``^`` introduit un exposant jusqu'à l'espace suivant (SO4^2-)
    - indices/exposants Unicode (H₂O, Fe³⁺) acceptés
    """
    segs: list[tuple[str, str]] = []

    def ajouter(t: str, k: str) -> None:
        if segs and segs[-1][1] == k:
            segs[-1] = (segs[-1][0] + t, k)
        else:
            segs.append((t, k))

    i, prec = 0, " "
    while i < len(formule):
        c = formule[i]
        if c == "^":
            m = re.match(r"\^\{?([^\s}]+)\}?", formule[i:])
            if m:
                ajouter(m.group(1), "exp")
                i += m.end()
                prec = "x"
                continue
        if c in "₀₁₂₃₄₅₆₇₈₉":
            ajouter(c.translate(_INDICES_UNICODE), "ind")
        elif c in "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻":
            ajouter(c.translate(_EXPOSANTS_UNICODE), "exp")
        elif c.isdigit() and (prec.isalpha() or prec in ")]" or (segs and segs[-1][1] == "ind" and prec.isdigit())):
            ajouter(c, "ind")
        else:
            ajouter(c, "n")
        prec = c
        i += 1
    return segs


def _largeur(texte: str, police: str, corps: float) -> float:
    return pdfmetrics.stringWidth(texte, police, corps)


def _runs_ligne2(etq: Etiquette, corps: float) -> list[tuple[str, str, float, float]]:
    """Retourne [(texte, police, corps, décalage_y)] pour la 2e ligne."""
    runs: list[tuple[str, str, float, float]] = []
    for t, k in decouper_formule(etq.formule.strip()):
        if k == "n":
            runs.append((t, POLICE_GRAS, corps, 0.0))
        elif k == "ind":
            runs.append((t, POLICE_GRAS, corps * 0.66, -corps * 0.18))
        else:
            runs.append((t, POLICE_GRAS, corps * 0.66, corps * 0.40))
    comp = etq.complement.strip()
    if comp:
        if runs:
            runs.append(("  —  ", POLICE_NORMALE, corps, 0.0))
        runs.append((comp, POLICE_NORMALE, corps, 0.0))
    return runs


def _luminance(hexa: str) -> float:
    r, g, b = (int(hexa.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def couleur_texte(fond: str) -> str:
    """Noir ou blanc selon le meilleur contraste (WCAG 2.x)."""
    l = _luminance(fond)
    return "#000000" if (l + 0.05) / 0.05 >= 1.05 / (l + 0.05) else "#FFFFFF"


# ---------------------------------------------------------------------------
# Mise en page
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _glyphes_disponibles() -> frozenset:
    enregistrer_polices()
    jeux = [set(pdfmetrics.getFont(p).face.charToGlyph)
            for p in (POLICE_GRAS, POLICE_NORMALE, POLICE_ITALIQUE, POLICE_GRAS_ITALIQUE)]
    return frozenset(set.intersection(*jeux) | {ord("\n")})


def remplacer_introuvables(texte: str) -> tuple[str, set[str]]:
    """Remplace par « ? » les caractères absents de la police (emoji, idéogrammes, ✓…)."""
    ok = _glyphes_disponibles()
    manquants = {c for c in texte if ord(c) not in ok and c not in "₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻"}
    if not manquants:
        return texte, set()
    return "".join("?" if c in manquants else c for c in texte), manquants


def mettre_en_page(etq: Etiquette) -> Rendu:
    enregistrer_polices()
    manquants: set[str] = set()
    champs = {}
    for champ in ("nom", "formule", "complement", "legende", "identifiant", "texte_libre"):
        t, m = remplacer_introuvables(getattr(etq, champ))
        manquants |= m
        champs[champ] = t
    if manquants:
        # copie : l'étiquette d'origine (et donc le contenu du QR) n'est pas modifiée
        import dataclasses
        imprimable = dataclasses.replace(etq, **champs)
        imprimable.donnees_qr = etq.donnees_qr  # le QR encode le texte original, il n'a pas de police
    else:
        imprimable = etq
    rendu = _page_qr(imprimable) if etq.type == "qr" else _page_tuyauterie(imprimable)
    if manquants:
        rendu.avertissements.insert(0, "Caractères non imprimables avec la police, remplacés par « ? » : "
                                    + " ".join(sorted(manquants)))
    return rendu


# ---------------------------------------------------------------------------
# Texte libre enrichi
# ---------------------------------------------------------------------------
class BlocRiche:
    """Mise en page d'un texte libre (plusieurs lignes, tailles et styles mélangés).

    ``corps_max`` : corps automatique maximal (mm) ; ``hauteur_dispo`` : hauteur utilisable (mm).
    Les tailles automatiques se répartissent la hauteur ; si des tailles imposées ne tiennent pas,
    tout le bloc est réduit proportionnellement (avertissement) pour ne jamais déborder.
    """

    def __init__(self, balisage: str, H: float, corps_max: float, hauteur_dispo: float, avert: list) -> None:
        from .texte_riche import PT_EN_MM, analyser
        self.lignes = analyser(balisage)
        n = max(1, len(self.lignes))
        auto = min(corps_max, hauteur_dispo / (HAUTEUR_CAPITALES + DESCENTE + (n - 1) * INTERLIGNE))
        self._corps = [[(s.taille_pt * PT_EN_MM) if s.taille_pt else auto for s in l] for l in self.lignes]
        self._corps_ligne = [max(c) if c else auto for c in self._corps]
        h = self._hauteur()
        if h > hauteur_dispo:
            f = hauteur_dispo / h
            self._corps = [[c * f for c in l] for l in self._corps]
            self._corps_ligne = [c * f for c in self._corps_ligne]
            avert.append(f"Texte libre réduit à {f * 100:.0f} % pour tenir dans la hauteur de l'étiquette "
                         f"(augmentez la hauteur pour garder les tailles demandées).")
        self.hauteur = self._hauteur()
        self._larg = [sum(_largeur(s.texte, police_pour(s.gras, s.italique), c) for s, c in zip(l, cs))
                      for l, cs in zip(self.lignes, self._corps)]
        self.largeur = max(self._larg, default=0.0)

    def _avance(self, i: int) -> float:
        """Distance entre les lignes de base i-1 et i : bas de la ligne précédente + haut de la suivante
        (une petite ligne après une grande ne la chevauche pas)."""
        cl = self._corps_ligne
        return DESCENTE * cl[i - 1] + MONTEE * cl[i]

    def _hauteur(self) -> float:
        cl = self._corps_ligne
        return HAUTEUR_CAPITALES * cl[0] + sum(self._avance(i) for i in range(1, len(cl))) + DESCENTE * cl[-1]

    def dessiner(self, x0: float, largeur_zone: float, y_centre: float, couleur: str, alignement: str) -> list:
        prims: list = []
        y = y_centre + self.hauteur / 2 - HAUTEUR_CAPITALES * self._corps_ligne[0]
        for i, (ligne, corps, larg) in enumerate(zip(self.lignes, self._corps, self._larg)):
            if i:
                y -= self._avance(i)
            if alignement == "gauche":
                x = x0
            elif alignement == "droite":
                x = x0 + largeur_zone - larg
            else:
                x = x0 + (largeur_zone - larg) / 2
            for s, c in zip(ligne, corps):
                police = police_pour(s.gras, s.italique)
                w = _largeur(s.texte, police, c)
                prims.append(Texte(x, y, s.texte, police, c, couleur))
                ep = max(0.12, 0.07 * c)
                if s.souligne:
                    yy = y - 0.13 * c
                    prims.append(Polygone(((x, yy), (x + w, yy)), None, couleur, ep))
                if s.barre:
                    yy = y + 0.30 * c
                    prims.append(Polygone(((x, yy), (x + w, yy)), None, couleur, ep))
                x += w
        return prims


def _verifier_qr(qr: CodeQR, avert: list) -> None:
    if qr.module < QR_MODULE_MIN_MM:
        avert.append(f"QR dense : modules de {qr.module:.2f} mm (< {QR_MODULE_MIN_MM} mm). Augmentez la hauteur "
                     "ou raccourcissez le contenu du QR pour garantir la lecture.")


def _bloc_texte_qr(etq: Etiquette, H: float) -> tuple[float, list[tuple[str, str, float]]]:
    """Colonne identifiant + légende à côté d'un QR sur une étiquette de tuyauterie."""
    lignes: list[tuple[str, str, float]] = []
    if etq.identifiant and etq.afficher_id:
        lignes.append((etq.identifiant, POLICE_GRAS, 0.16 * H))
    if etq.legende:  # rien n'est ajouté si aucun texte n'a été saisi : QR seul
        c = 0.12 * H
        larg_max = max(1.5 * H, _largeur(etq.identifiant, POLICE_GRAS, 0.16 * H) if etq.afficher_id else 0)
        for l in _couper(etq.legende, POLICE_NORMALE, c, larg_max)[:4]:
            lignes.append((l, POLICE_NORMALE, c))
    largeur = max((_largeur(t, p, c) for t, p, c in lignes), default=0.0)
    return largeur, lignes


def _dessin_picto(etq: Etiquette, picto: str) -> str:
    return f"{picto}-noir" if picto in PICTOS_INCENDIE and etq.referentiel == "mono" else picto


def _page_tuyauterie(etq: Etiquette) -> Rendu:
    ref = charger_referentiels()["referentiels"][etq.referentiel]
    H = float(etq.hauteur_mm)
    avert: list[str] = []

    fond_id = couleur_groupe(etq.referentiel, etq.groupe)
    # la zone jaune signale un danger : pas pour un simple équipement incendie
    danger = any(p not in PICTOS_INCENDIE for p in etq.pictos)
    fond_secu = ref.get("zone_securite", "#FFFFFF") if danger else "#FFFFFF"
    col_txt = couleur_texte(fond_id)
    col_contour = ref.get("contour", "#000000")
    ep_contour = ref.get("contour_mm") or (ref.get("contour_ratio", 0.01) * H)
    ep_sep = max(0.25, ep_contour if ref.get("separateur") else 0.25)

    # --- Texte ---------------------------------------------------------------
    runs2 = _runs_ligne2(etq, 0.0)  # pour savoir s'il y a une 2e ligne
    deux_lignes = bool(runs2)
    corps1 = (0.34 if deux_lignes else 0.42) * H
    corps2 = 0.24 * H
    runs2 = _runs_ligne2(etq, corps2)
    l1 = _largeur(etq.nom, POLICE_GRAS, corps1)
    l2 = sum(_largeur(t, p, c) for t, p, c, _ in runs2)
    largeur_texte = max(l1, l2)
    riche = BlocRiche(etq.texte_libre, H, 0.42 * H, 0.86 * H, avert) if etq.texte_libre else None
    if riche:
        largeur_texte = riche.largeur

    # --- Zones ----------------------------------------------------------------
    marge_txt = 0.22 * H
    l_id = max(largeur_texte + 2 * marge_txt, float(etq.largeur_min_mm or 0))
    n = len(etq.pictos)
    cote_picto = 0.80 * H
    pas_picto = 0.06 * H
    marge_picto = 0.10 * H
    l_secu = (2 * marge_picto + n * cote_picto + (n - 1) * pas_picto) if n else 0.0

    # Zone QR (blanche) : QR + colonne identifiant / légende
    cote_qr = 0.92 * H
    l_txt_qr, lignes_qr = _bloc_texte_qr(etq, H) if etq.avec_qr else (0.0, [])
    l_qr = (0.04 * H + cote_qr + (l_txt_qr + 0.10 * H if lignes_qr else 0.0)) if etq.avec_qr else 0.0

    separee = etq.style_fleche == "separee"
    if separee:
        # Style « flèches séparées » : triangle accolé au corps ; la ligne commune sert de démarcation
        # de découpe (pas d'espace blanc entre la flèche et la case).
        pointe = 1.30 * H
        ecart = 0.0
    else:
        pointe, ecart = 0.50 * H, 0.0
    if etq.sens == "aucun":
        pointe = ecart = 0.0
    p_gauche = pointe + ecart if etq.sens in ("gauche", "double") else 0.0
    p_droite = pointe + ecart if etq.sens in ("droite", "double") else 0.0
    W = p_gauche + l_qr + l_secu + l_id + p_droite

    # Ordre des zones : pictos (puis QR, à l'extrémité) côté opposé à l'écoulement
    if etq.sens == "gauche":
        x_id = p_gauche
        x_secu = x_id + l_id
        x_qr = x_secu + l_secu
    else:
        x_qr = p_gauche
        x_secu = x_qr + l_qr
        x_id = x_secu + l_secu

    # --- Silhouette -----------------------------------------------------------
    xg, xd = p_gauche, W - p_droite
    triangles: list[tuple] = []
    if separee:
        sil_t = ((xg, 0.0), (xd, 0.0), (xd, H), (xg, H))  # corps rectangulaire
        if p_gauche:
            triangles.append(((0.0, H / 2), (pointe, 0.0), (pointe, H)))
        if p_droite:
            triangles.append(((W, H / 2), (W - pointe, 0.0), (W - pointe, H)))
    else:
        sil: list[tuple[float, float]] = [(xg, 0.0), (xd, 0.0)]
        if p_droite:
            sil.append((W, H / 2))
        sil += [(xd, H), (xg, H)]
        if p_gauche:
            sil.append((0.0, H / 2))
        sil_t = tuple(sil)

    def rect(x0: float, larg: float, fond: str) -> Polygone:
        return Polygone(((x0, 0), (x0 + larg, 0), (x0 + larg, H), (x0, H)), fond)

    def separateur(x: float) -> Polygone:
        return Polygone(((x, 0), (x, H)), None, col_contour, ep_sep)

    prims: list = [Polygone(sil_t, fond_id)]
    for tri in triangles:
        prims.append(Polygone(tri, fond_id))
        prims.append(Polygone(tri, None, col_contour, ep_contour, ferme=True))
    if n:
        prims.append(rect(x_secu, l_secu, fond_secu))
        if ref.get("separateur"):
            prims.append(separateur(x_secu + l_secu if x_secu < x_id else x_secu))
        y_p = (H - cote_picto) / 2
        for i, picto in enumerate(etq.pictos):
            prims.append(Image(_dessin_picto(etq, picto), x_secu + marge_picto + i * (cote_picto + pas_picto), y_p, cote_picto))

    if etq.avec_qr:
        prims.append(rect(x_qr, l_qr, "#FFFFFF"))
        prims.append(separateur(x_qr + l_qr if etq.sens != "gauche" else x_qr))
        qr = CodeQR(x_qr + 0.04 * H, (H - cote_qr) / 2, cote_qr, matrice_qr(etq.donnees_qr()))
        prims.append(qr)
        _verifier_qr(qr, avert)
        if lignes_qr:
            x_t = qr.x + cote_qr + 0.02 * H
            h_bloc = sum(HAUTEUR_CAPITALES * c for _, _, c in lignes_qr) + 0.07 * H * (len(lignes_qr) - 1)
            y = H / 2 + h_bloc / 2
            for t, p, c in lignes_qr:
                y -= HAUTEUR_CAPITALES * c
                prims.append(Texte(x_t, y, t, p, c, "#000000"))
                y -= 0.07 * H

    # --- Texte centré dans la zone d'identification ---------------------------
    if riche:
        prims += riche.dessiner(x_id + marge_txt, l_id - 2 * marge_txt, H / 2, col_txt, etq.alignement)
        prims.append(Polygone(sil_t, None, col_contour, ep_contour, ferme=True))
        return Rendu(W, H, prims, avert)
    cx = x_id + l_id / 2
    cap1 = HAUTEUR_CAPITALES * corps1
    if deux_lignes:
        cap2 = HAUTEUR_CAPITALES * corps2
        ecart = 0.12 * H
        bloc = cap1 + ecart + cap2
        y1 = H / 2 + bloc / 2 - cap1
        y2 = H / 2 - bloc / 2
    else:
        y1 = H / 2 - cap1 / 2
    prims.append(Texte(cx - l1 / 2, y1, etq.nom, POLICE_GRAS, corps1, col_txt))
    if deux_lignes:
        x = cx - l2 / 2
        for t, p, c, dy in runs2:
            prims.append(Texte(x, y2 + dy, t, p, c, col_txt))
            x += _largeur(t, p, c)

    # Contour en dernier (par-dessus les zones)
    prims.append(Polygone(sil_t, None, col_contour, ep_contour, ferme=True))
    return Rendu(W, H, prims, avert)


def _page_qr(etq: Etiquette) -> Rendu:
    """Étiquette QR autonome.

    Seuls les textes saisis sont imprimés (désignation, formule/complément, légende,
    identifiant si « afficher l'identifiant » est coché). Sans aucun texte : QR seul, étiquette carrée.
    """
    ref = charger_referentiels()["referentiels"][etq.referentiel]
    H = float(etq.hauteur_mm)
    avert: list[str] = []
    noir = "#000000"
    ep = ref.get("contour_mm") or 0.3

    c_nom, c_l2, c_leg, c_id = 0.15 * H, 0.11 * H, 0.10 * H, 0.13 * H
    ecart = 0.06 * H
    runs2 = _runs_ligne2(etq, c_l2)
    afficher_id = bool(etq.identifiant and etq.afficher_id)
    a_du_texte = bool(etq.nom or runs2 or etq.legende or afficher_id or etq.texte_libre)

    cote_qr = 0.92 * H
    if not a_du_texte:  # QR seul
        W = max(H, float(etq.largeur_min_mm or 0))
        cadre = ((0.0, 0.0), (W, 0.0), (W, H), (0.0, H))
        qr = CodeQR((W - cote_qr) / 2, (H - cote_qr) / 2, cote_qr, matrice_qr(etq.donnees_qr()))
        _verifier_qr(qr, avert)
        return Rendu(W, H, [Polygone(cadre, "#FFFFFF"), qr, Polygone(cadre, None, noir, ep, ferme=True)], avert)

    bande = 0.07 * H
    couleur_bande = couleur_groupe(etq.referentiel, etq.groupe) if ref.get("couleurs") else noir
    x_qr = bande + 0.02 * H
    x_t = x_qr + cote_qr + 0.02 * H  # la zone de silence du QR sert déjà d'espacement

    if etq.texte_libre:
        # Texte libre : il remplace désignation / complément / légende dans la colonne de texte
        riche = BlocRiche(etq.texte_libre, H, c_nom, H - 0.16 * H, avert)
        n = len(etq.pictos)
        s_p, g_p = 0.42 * H, 0.04 * H
        cols = (n + 1) // 2
        l_pict = (0.06 * H + cols * s_p + (cols - 1) * g_p) if n else 0.0
        W = max(x_t + riche.largeur + 0.08 * H + l_pict, float(etq.largeur_min_mm or 0))
        cadre = ((0.0, 0.0), (W, 0.0), (W, H), (0.0, H))
        prims = [Polygone(cadre, "#FFFFFF"), Polygone(((0, 0), (bande, 0), (bande, H), (0, H)), couleur_bande)]
        qr = CodeQR(x_qr, (H - cote_qr) / 2, cote_qr, matrice_qr(etq.donnees_qr()))
        prims.append(qr)
        _verifier_qr(qr, avert)
        zone = W - x_t - 0.08 * H - l_pict
        prims += riche.dessiner(x_t, zone, H / 2, noir, etq.alignement if etq.alignement != "centre" else "gauche")
        if n:
            x0 = W - 0.06 * H - (cols * s_p + (cols - 1) * g_p)
            rangees = 2 if n > 1 else 1
            y_haut = H / 2 + (rangees * s_p + (rangees - 1) * g_p) / 2
            for i, picto in enumerate(etq.pictos):
                col, rg = i // 2, i % 2
                prims.append(Image(_dessin_picto(etq, picto), x0 + col * (s_p + g_p), y_haut - (rg + 1) * s_p - rg * g_p, s_p))
        prims.append(Polygone(cadre, None, noir, ep, ferme=True))
        return Rendu(W, H, prims, avert)

    l_nom = _largeur(etq.nom, POLICE_GRAS, c_nom) if etq.nom else 0.0
    l_l2 = sum(_largeur(t, p, c) for t, p, c, _ in runs2)
    l_id = _largeur(etq.identifiant, POLICE_GRAS, c_id) if afficher_id else 0.0
    larg_leg = max(1.8 * H, l_nom, l_l2, l_id)
    leg = _couper(etq.legende, POLICE_NORMALE, c_leg, larg_leg) if etq.legende else []

    # Lignes de texte (hauteur de capitale, contenu), centrées verticalement
    def blocs(leg_lignes):
        b = []
        if etq.nom:
            b.append(("nom", c_nom))
        if runs2:
            b.append(("l2", c_l2))
        b += [("leg", c_leg, l) for l in leg_lignes]
        if afficher_id:
            b.append(("id", c_id))
        return b

    def hauteur(b):
        return sum(HAUTEUR_CAPITALES * x[1] for x in b) + ecart * (len(b) - 1)

    dispo = H - 0.16 * H
    while leg and hauteur(blocs(leg)) > dispo:
        leg = leg[:-1]
        if not leg or hauteur(blocs(leg)) <= dispo:
            avert.append(f"Légende tronquée à {len(leg)} ligne(s) : augmentez la hauteur ou raccourcissez le texte.")
            if leg:
                leg[-1] = leg[-1].rstrip(" .") + "…"
    lignes = blocs(leg)

    larg_txt = max([l_nom, l_l2, l_id] + [_largeur(l, POLICE_NORMALE, c_leg) for l in leg])
    n = len(etq.pictos)
    s_p, g_p = 0.42 * H, 0.04 * H
    cols = (n + 1) // 2
    l_pict = (0.06 * H + cols * s_p + (cols - 1) * g_p) if n else 0.0
    W = max(x_t + larg_txt + 0.08 * H + l_pict, float(etq.largeur_min_mm or 0))

    cadre = ((0.0, 0.0), (W, 0.0), (W, H), (0.0, H))
    prims: list = [Polygone(cadre, "#FFFFFF"),
                   Polygone(((0, 0), (bande, 0), (bande, H), (0, H)), couleur_bande)]
    qr = CodeQR(x_qr, (H - cote_qr) / 2, cote_qr, matrice_qr(etq.donnees_qr()))
    prims.append(qr)
    _verifier_qr(qr, avert)

    y = H / 2 + hauteur(lignes) / 2
    for bloc in lignes:
        y -= HAUTEUR_CAPITALES * bloc[1]
        if bloc[0] == "nom":
            prims.append(Texte(x_t, y, etq.nom, POLICE_GRAS, c_nom, noir))
        elif bloc[0] == "l2":
            x = x_t
            for t, p, c, dy in runs2:
                prims.append(Texte(x, y + dy, t, p, c, noir))
                x += _largeur(t, p, c)
        elif bloc[0] == "leg":
            prims.append(Texte(x_t, y, bloc[2], POLICE_NORMALE, c_leg, "#333333"))
        else:
            prims.append(Texte(x_t, y, etq.identifiant, POLICE_GRAS, c_id, noir))
        y -= ecart

    if n:
        x0 = W - 0.06 * H - (cols * s_p + (cols - 1) * g_p)
        rangees = 2 if n > 1 else 1
        y_haut = H / 2 + (rangees * s_p + (rangees - 1) * g_p) / 2
        for i, picto in enumerate(etq.pictos):
            col, rg = i // 2, i % 2
            prims.append(Image(_dessin_picto(etq, picto), x0 + col * (s_p + g_p), y_haut - (rg + 1) * s_p - rg * g_p, s_p))

    prims.append(Polygone(cadre, None, noir, ep, ferme=True))
    return Rendu(W, H, prims, avert)
