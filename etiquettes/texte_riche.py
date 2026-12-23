"""Texte libre enrichi : sauts de ligne, taille de police, gras, italique, souligné, barré.

Le texte est stocké sous forme d'un balisage simple, lisible et modifiable dans un CSV ou Excel :

    [gras]Compteur EDI[/gras]
    Alarme si [souligne]> 14 °f[/souligne] ou hors échelle
    [taille=9][italique]Appeler l'astreinte PUS[/italique][/taille]

Balises : [gras] [italique] [souligne] [barre] [taille=N] (N en points), chacune fermée par
[/…]. Les retours à la ligne sont de vrais sauts de ligne. « [[ » écrit un crochet « [ ».
Alias acceptés : [b] [i] [u] [s] et [souligné] [barré].

L'éditeur de l'interface produit ce balisage automatiquement : l'utilisateur n'a pas à le taper.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

TAILLE_MIN_PT, TAILLE_MAX_PT = 4.0, 200.0
PT_EN_MM = 25.4 / 72

_ALIAS = {"gras": "gras", "b": "gras", "italique": "italique", "i": "italique",
          "souligne": "souligne", "souligné": "souligne", "u": "souligne",
          "barre": "barre", "barré": "barre", "s": "barre"}
_JETON = re.compile(r"\[\[|\[(/?)(gras|italique|souligne|souligné|barre|barré|b|i|u|s)\]|\[taille=(\d+(?:[.,]\d+)?)\]|"
                    r"\[/taille\]|\n", re.IGNORECASE)


@dataclass(frozen=True)
class Segment:
    texte: str
    gras: bool = False
    italique: bool = False
    souligne: bool = False
    barre: bool = False
    taille_pt: float | None = None  # None = taille automatique (ajustée à l'étiquette)

    def style(self) -> tuple:
        return (self.gras, self.italique, self.souligne, self.barre, self.taille_pt)


Ligne = list  # list[Segment]


def analyser(balisage: str) -> list[Ligne]:
    """Balisage -> lignes de segments. Tolérant : balise non fermée = style jusqu'à la fin."""
    lignes: list[Ligne] = [[]]
    etat = {"gras": 0, "italique": 0, "souligne": 0, "barre": 0}
    tailles: list[float] = []
    tampon: list[str] = []

    def vider() -> None:
        if tampon:
            lignes[-1].append(Segment("".join(tampon), etat["gras"] > 0, etat["italique"] > 0,
                                      etat["souligne"] > 0, etat["barre"] > 0, tailles[-1] if tailles else None))
            tampon.clear()

    pos = 0
    texte = (balisage or "").replace("\r\n", "\n").replace("\r", "\n")
    for m in _JETON.finditer(texte):
        tampon.append(texte[pos:m.start()])
        pos = m.end()
        jeton = m.group(0)
        if jeton == "[[":
            tampon.append("[")
            continue
        vider()
        if jeton == "\n":
            lignes.append([])
        elif m.group(2):
            cle = _ALIAS[m.group(2).lower()]
            etat[cle] = max(0, etat[cle] + (-1 if m.group(1) else 1))
        elif m.group(3):
            t = float(m.group(3).replace(",", "."))
            tailles.append(min(TAILLE_MAX_PT, max(TAILLE_MIN_PT, t)))
        elif tailles:  # [/taille]
            tailles.pop()
    tampon.append(texte[pos:])
    vider()
    return [_fusionner(l) for l in lignes]


def _fusionner(ligne: Ligne) -> Ligne:
    out: Ligne = []
    for s in ligne:
        if not s.texte:
            continue
        if out and out[-1].style() == s.style():
            out[-1] = replace(out[-1], texte=out[-1].texte + s.texte)
        else:
            out.append(s)
    return out


def _echapper(t: str) -> str:
    return t.replace("[", "[[")


def serialiser(lignes: list[Ligne]) -> str:
    """Lignes de segments -> balisage minimal (chaque segment balisé indépendamment)."""
    sorties = []
    for ligne in lignes:
        morceaux = []
        for s in _fusionner(ligne):
            t = _echapper(s.texte)
            if s.barre:
                t = f"[barre]{t}[/barre]"
            if s.souligne:
                t = f"[souligne]{t}[/souligne]"
            if s.italique:
                t = f"[italique]{t}[/italique]"
            if s.gras:
                t = f"[gras]{t}[/gras]"
            if s.taille_pt:
                t = f"[taille={s.taille_pt:g}]{t}[/taille]"
            morceaux.append(t)
        sorties.append("".join(morceaux))
    return "\n".join(sorties)


def texte_brut(balisage: str) -> str:
    """Texte sans mise en forme (lignes séparées par des sauts de ligne)."""
    return "\n".join("".join(s.texte for s in l) for l in analyser(balisage))


def nettoyer(balisage: str) -> str:
    """Normalise : sauts de ligne Unix, pas de caractères de contrôle (sauf saut de ligne),
    espaces de fin de ligne et lignes vides de début/fin supprimés."""
    import unicodedata
    t = (balisage or "").replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    t = "".join(c for c in t if c == "\n" or unicodedata.category(c) not in ("Cc", "Cf", "Zl", "Zp"))
    lignes = [l.rstrip() for l in t.split("\n")]
    while lignes and not texte_brut(lignes[0]).strip():
        lignes.pop(0)
    while lignes and not texte_brut(lignes[-1]).strip():
        lignes.pop()
    return "\n".join(lignes)
