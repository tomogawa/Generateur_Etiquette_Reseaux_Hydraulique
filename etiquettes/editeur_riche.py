"""Éditeur de texte libre enrichi (Tkinter) : sauts de ligne, taille, gras, italique, souligné, barré.

Fonctionnement « comme un traitement de texte » :
- sélectionner du texte puis cliquer sur G / I / S / B (ou Ctrl+B, Ctrl+I, Ctrl+U) : le style est
  ajouté, ou retiré s'il est déjà présent sur toute la sélection ;
- sans sélection, le bouton change le style de ce qui va être tapé ensuite ;
- la saisie continue avec le style du caractère qui précède le curseur ;
- taille en points pour la sélection (« Auto » = taille ajustée automatiquement à l'étiquette).

Le contenu est converti en balisage (voir ``texte_riche``) pour le moteur de mise en page.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .texte_riche import Segment, analyser, serialiser

STYLES = ("gras", "italique", "souligne", "barre")
_CTRL = 0x0004


class EditeurRiche(ttk.Frame):
    def __init__(self, parent, police_base: tuple = ("Segoe UI", 10), au_changement=None, infobulle=None,
                 style_cadre: str = "Panneau.TFrame") -> None:
        super().__init__(parent, style=style_cadre)
        self._famille, self._taille_base = police_base[0], int(police_base[1])
        self._au_changement = au_changement
        self._style_saisie: set[str] = set()
        self._taille_saisie: float | None = None
        self._polices: dict[str, tuple] = {}
        self._job = None
        self._en_cours = False
        self.v_taille = tk.StringVar(value="Auto")

        # --- barre d'outils
        barre = ttk.Frame(self, style=style_cadre)
        barre.pack(fill="x", pady=(0, 4))
        st = ttk.Style(self)
        for nom, police in (("Gras", (self._famille, self._taille_base, "bold")),
                            ("Italique", (self._famille, self._taille_base, "italic")),
                            ("Souligne", (self._famille, self._taille_base, "underline")),
                            ("Barre", (self._famille, self._taille_base, "overstrike"))):
            st.configure(f"{nom}.Riche.TButton", font=police, padding=(6, 2))
        self.boutons: dict[str, ttk.Button] = {}
        for cle, txt, aide in (("gras", "G", "Gras (Ctrl+B)"), ("italique", "I", "Italique (Ctrl+I)"),
                               ("souligne", "S", "Souligné (Ctrl+U)"), ("barre", "B", "Barré")):
            b = ttk.Button(barre, text=txt, width=3, style=f"{cle.capitalize()}.Riche.TButton",
                           command=lambda c=cle: self.basculer(c))
            b.pack(side="left", padx=(0, 3))
            self.boutons[cle] = b
            if infobulle:
                infobulle(b, aide)
        ttk.Label(barre, text="  Taille :").pack(side="left")
        cb = ttk.Combobox(barre, textvariable=self.v_taille, width=5,
                          values=["Auto", "6", "8", "9", "10", "12", "14", "16", "18", "20", "24", "28", "32", "36",
                                  "48", "60", "72"])
        cb.pack(side="left", padx=3)
        cb.bind("<<ComboboxSelected>>", lambda _: self.appliquer_taille())
        cb.bind("<Return>", lambda _: (self.appliquer_taille(), "break")[1])
        if infobulle:
            infobulle(cb, "Taille en points de la sélection (ou du texte tapé ensuite).\n"
                          "Auto : taille ajustée automatiquement à la hauteur de l'étiquette.")
        b = ttk.Button(barre, text="Effacer la mise en forme", style="Outil.TButton", command=self.effacer_forme)
        b.pack(side="left", padx=(8, 0))

        # --- zone de texte
        cadre = ttk.Frame(self, style=style_cadre)
        cadre.pack(fill="both", expand=True)
        self.texte = tk.Text(cadre, height=5, width=40, wrap="word", undo=True, maxundo=200,
                             font=(self._famille, self._taille_base), relief="solid", borderwidth=1,
                             padx=6, pady=4, highlightthickness=1, highlightcolor="#0B5CAD")
        sb = ttk.Scrollbar(cadre, orient="vertical", command=self.texte.yview)
        self.texte.configure(yscrollcommand=sb.set)
        self.texte.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.texte.tag_configure("souligne", underline=True)
        self.texte.tag_configure("barre", overstrike=True)

        t = self.texte
        t.bind("<Key>", self._touche)
        t.bind("<<Modified>>", self._modifie)
        for seq, style in (("<Control-b>", "gras"), ("<Control-B>", "gras"), ("<Control-i>", "italique"),
                           ("<Control-I>", "italique"), ("<Control-u>", "souligne"), ("<Control-U>", "souligne")):
            t.bind(seq, lambda _e, s=style: (self.basculer(s), "break")[1])
        for seq in ("<ButtonRelease-1>", "<KeyRelease-Left>", "<KeyRelease-Right>", "<KeyRelease-Up>",
                    "<KeyRelease-Down>", "<KeyRelease-Home>", "<KeyRelease-End>", "<KeyRelease-Return>",
                    "<KeyRelease-BackSpace>", "<KeyRelease-Delete>"):
            t.bind(seq, lambda _e: self._suivre_curseur(), add="+")

    # ------------------------------------------------------------------ styles
    def _styles_a(self, index: str) -> tuple[set[str], float | None]:
        noms = self.texte.tag_names(index)
        taille = next((float(n[7:]) for n in noms if n.startswith("taille_")), None)
        return {n for n in noms if n in STYLES}, taille

    def _suivre_curseur(self) -> None:
        """Le style de saisie est celui du caractère précédant le curseur (comme un traitement de texte)."""
        t = self.texte
        if t.compare("insert", ">", "1.0") and t.get("insert -1c") != "\n":
            self._style_saisie, self._taille_saisie = self._styles_a("insert -1c")
        elif t.get("insert") not in ("\n", ""):
            self._style_saisie, self._taille_saisie = self._styles_a("insert")
        else:
            self._style_saisie, self._taille_saisie = set(), None
        self._maj_boutons()

    def _maj_boutons(self) -> None:
        sel = self.texte.tag_ranges("sel")
        for cle, b in self.boutons.items():
            actif = self._tout_a(cle, *sel) if sel else cle in self._style_saisie
            b.state(["pressed"] if actif else ["!pressed"])
        if not sel:
            self.v_taille.set(f"{self._taille_saisie:g}" if self._taille_saisie else "Auto")

    def _indices(self, debut, fin):
        t = self.texte
        i = t.index(debut)
        while t.compare(i, "<", fin):
            yield i
            i = t.index(f"{i} +1c")

    def _tout_a(self, style: str, debut, fin) -> bool:
        return all(style in self.texte.tag_names(i) for i in self._indices(debut, fin)
                   if self.texte.get(i) != "\n")

    def basculer(self, style: str) -> None:
        sel = self.texte.tag_ranges("sel")
        if sel:
            if self._tout_a(style, *sel):
                self.texte.tag_remove(style, *sel)
            else:
                self.texte.tag_add(style, *sel)
            self._apres_modification()
        else:
            self._style_saisie ^= {style}
        self._maj_boutons()
        self.texte.focus_set()

    def appliquer_taille(self) -> None:
        brut = self.v_taille.get().strip().lower().replace(",", ".").replace("pt", "")
        try:
            taille = None if brut in ("", "auto") else max(4.0, min(200.0, float(brut)))
        except ValueError:
            self.v_taille.set("Auto")
            return
        sel = self.texte.tag_ranges("sel")
        if sel:
            for nom in self.texte.tag_names():
                if nom.startswith("taille_"):
                    self.texte.tag_remove(nom, *sel)
            if taille:
                self.texte.tag_add(f"taille_{taille:g}", *sel)
            self._apres_modification()
        else:
            self._taille_saisie = taille
        self.texte.focus_set()

    def effacer_forme(self) -> None:
        sel = self.texte.tag_ranges("sel") or ("1.0", "end")
        for nom in self.texte.tag_names():
            if nom in STYLES or nom.startswith("taille_"):
                self.texte.tag_remove(nom, *sel)
        self._style_saisie, self._taille_saisie = set(), None
        self._apres_modification()
        self._maj_boutons()

    # ------------------------------------------------------------------ saisie
    def _touche(self, ev):
        if ev.state & _CTRL or len(ev.char) != 1 or not ev.char.isprintable():
            return None  # touches spéciales : comportement normal du widget
        t = self.texte
        if t.tag_ranges("sel"):
            t.delete("sel.first", "sel.last")
        tags = tuple(sorted(self._style_saisie)) + ((f"taille_{self._taille_saisie:g}",) if self._taille_saisie else ())
        t.insert("insert", ev.char, tags)
        t.see("insert")
        self._apres_modification()
        return "break"

    def _modifie(self, _=None) -> None:
        if self._en_cours:
            return
        self._en_cours = True
        try:
            self.texte.edit_modified(False)
        finally:
            self._en_cours = False
        self._apres_modification()

    def _apres_modification(self) -> None:
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(60, self._appliquer)

    def _appliquer(self) -> None:
        self._job = None
        self._rafraichir_affichage()
        if self._au_changement:
            self._au_changement(self.balisage())

    # ------------------------------------------------------------------ affichage
    def _police_affichage(self, gras: bool, italique: bool, taille: float | None) -> str:
        """Tag d'affichage combinant graisse, inclinaison et taille (Tk ne cumule pas les polices)."""
        aff = self._taille_base if not taille else int(min(24, max(7, round(taille * 0.75))))
        nom = f"aff_{int(gras)}{int(italique)}_{aff}"
        if nom not in self._polices:
            self.texte.tag_configure(nom, font=(self._famille, aff, ("bold " if gras else "") + ("italic" if italique else "")))
            self.texte.tag_lower(nom)
            self._polices[nom] = (gras, italique, aff)
        return nom

    def _rafraichir_affichage(self) -> None:
        t = self.texte
        for nom in self._polices:
            t.tag_remove(nom, "1.0", "end")
        debut, cle = None, None
        for i in self._indices("1.0", "end -1c"):
            styles, taille = self._styles_a(i)
            k = ("gras" in styles, "italique" in styles, taille)
            if k != cle:
                if cle is not None and cle != (False, False, None):
                    t.tag_add(self._police_affichage(*cle), debut, i)
                debut, cle = i, k
        if cle is not None and cle != (False, False, None):
            t.tag_add(self._police_affichage(*cle), debut, "end -1c")

    # ------------------------------------------------------------------ conversion
    def balisage(self) -> str:
        t = self.texte
        lignes: list[list[Segment]] = [[]]
        for i in self._indices("1.0", "end -1c"):
            c = t.get(i)
            if c == "\n":
                lignes.append([])
                continue
            styles, taille = self._styles_a(i)
            lignes[-1].append(Segment(c, "gras" in styles, "italique" in styles, "souligne" in styles,
                                      "barre" in styles, taille))
        return serialiser(lignes)

    def charger(self, balisage: str) -> None:
        t = self.texte
        self._en_cours = True
        try:
            t.delete("1.0", "end")
            for n, ligne in enumerate(analyser(balisage or "")):
                if n:
                    t.insert("end", "\n")
                for s in ligne:
                    tags = tuple(st for st, actif in zip(STYLES, (s.gras, s.italique, s.souligne, s.barre)) if actif)
                    if s.taille_pt:
                        tags += (f"taille_{s.taille_pt:g}",)
                    t.insert("end", s.texte, tags)
            t.edit_reset()
            t.edit_modified(False)
        finally:
            self._en_cours = False
        self._rafraichir_affichage()
        self._suivre_curseur()
