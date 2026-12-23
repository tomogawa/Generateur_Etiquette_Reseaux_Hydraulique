"""Lots d'impression : étiquettes regroupées par ruban à charger (hauteur + couleur).

L'opérateur ne change de ruban qu'entre deux lots. La couleur est celle du ruban : elle ne modifie
pas l'étiquette imprimée.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .modele import Etiquette, _sans_accents


def titre_ruban(ruban_mm: float, couleur: str) -> str:
    if not ruban_mm:
        return "Support sans ruban défini" + (f" — {couleur.upper()}" if couleur else "")
    return f"Ruban {ruban_mm:g} mm — {couleur.upper() if couleur else 'couleur non précisée'}"


@dataclass
class Lot:
    ruban_mm: int
    couleur: str
    etiquettes: list[Etiquette] = field(default_factory=list)

    @property
    def cle(self) -> tuple[int, str]:
        return self.ruban_mm, self.couleur

    @property
    def titre(self) -> str:
        return titre_ruban(*self.cle)

    @property
    def quantite(self) -> int:
        return sum(e.quantite for e in self.etiquettes)

    @property
    def suffixe(self) -> str:
        """Pour un nom de fichier : « 26mm_vert »."""
        texte = "_".join(x for x in (f"{self.ruban_mm}mm" if self.ruban_mm else "sans_ruban", self.couleur) if x)
        return re.sub(r"[^a-z0-9]+", "_", _sans_accents(texte).lower()).strip("_")


def organiser(etiquettes: list[Etiquette], charge: tuple | None = None) -> list[Lot]:
    """Un lot par ruban, par hauteur puis par couleur ; l'ordre de la liste est gardé dans chaque lot.

    ``charge`` : (hauteur, couleur) du ruban déjà dans l'imprimante. Son lot passe en premier, suivi des
    autres couleurs de même hauteur : un changement de ruban en moins.
    """
    lots: dict[tuple, Lot] = {}
    for e in etiquettes:
        cle = (e.ruban_mm, e.couleur)
        lots.setdefault(cle, Lot(*cle)).etiquettes.append(e)
    charge = tuple(charge) if charge and tuple(charge) in lots else None

    def rang(lot: Lot) -> tuple:
        return (charge is not None and lot.ruban_mm != charge[0], lot.cle != charge,
                not lot.ruban_mm, lot.ruban_mm, _sans_accents(lot.couleur))
    return sorted(lots.values(), key=rang)
