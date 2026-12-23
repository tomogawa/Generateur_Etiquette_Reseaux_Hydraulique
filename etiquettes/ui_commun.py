"""Éléments d'interface partagés (fenêtre principale et fenêtres secondaires)."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path


def ouvrir(chemin: Path) -> None:
    if sys.platform == "win32":
        os.startfile(chemin)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(chemin)])
    else:
        subprocess.Popen(["xdg-open", str(chemin)])


def signal_sonore(widget: tk.Misc, fin: bool = False) -> None:
    """Appelle l'opérateur : deux notes montantes (changer de ruban) ou trois (impression terminée)."""
    if sys.platform != "win32":
        widget.bell()
        return

    def jouer() -> None:
        import winsound
        try:
            for f in ((660, 880, 1100) if fin else (880, 1175, 880, 1175)):
                winsound.Beep(f, 220)
        except RuntimeError:  # pas de sortie audio
            pass
    threading.Thread(target=jouer, daemon=True).start()


class InfoBulle:
    """Info-bulle minimaliste au survol."""

    def __init__(self, widget: tk.Widget, texte: str) -> None:
        self.widget, self.texte, self.fen = widget, texte, None
        widget.bind("<Enter>", self._montrer, add="+")
        widget.bind("<Leave>", self._cacher, add="+")

    def _montrer(self, _=None) -> None:
        if self.fen:
            return
        x = self.widget.winfo_rootx() + 10
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.fen = tk.Toplevel(self.widget)
        self.fen.wm_overrideredirect(True)
        self.fen.wm_geometry(f"+{x}+{y}")
        tk.Label(self.fen, text=self.texte, bg="#111827", fg="white", padx=8, pady=4,
                 font=("Segoe UI", 9), justify="left").pack()

    def _cacher(self, _=None) -> None:
        if self.fen:
            self.fen.destroy()
            self.fen = None


class CadreDefilant(tk.Frame):
    """Cadre à défilement vertical : son contenu (``.interieur``) reste accessible sur un petit écran.

    La barre de défilement n'apparaît que si le contenu dépasse ; la molette fonctionne quand
    la souris survole le cadre (Windows, macOS et Linux).
    """

    def __init__(self, parent, fond: str = "#F3F4F6", style_interieur: str | None = None) -> None:
        super().__init__(parent, bg=fond, bd=0, highlightthickness=0)
        from tkinter import ttk
        self.canvas = tk.Canvas(self, bg=fond, bd=0, highlightthickness=0)
        self.barre = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.interieur = ttk.Frame(self.canvas, style=style_interieur) if style_interieur else ttk.Frame(self.canvas)
        self._fenetre = self.canvas.create_window((0, 0), window=self.interieur, anchor="nw")
        self.canvas.configure(yscrollcommand=self.barre.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.barre.grid(row=0, column=1, sticky="ns", padx=(2, 0))
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.interieur.bind("<Configure>", lambda _: self._ajuster())
        self.canvas.bind("<Configure>", lambda _: self._ajuster())
        self.bind("<Enter>", lambda _: self._molette(True))
        self.bind("<Leave>", lambda _: self._molette(False))

    def _ajuster(self) -> None:
        lw, lh = self.interieur.winfo_reqwidth(), self.interieur.winfo_reqheight()
        if int(self.canvas.cget("width")) != lw or int(self.canvas.cget("height")) != lh:
            # taille demandée = contenu (la place réellement accordée peut être plus petite : on défile)
            self.canvas.configure(width=lw, height=lh)
        self.canvas.itemconfigure(self._fenetre, width=max(lw, self.canvas.winfo_width()))
        self.canvas.configure(scrollregion=(0, 0, lw, lh))
        if lh > self.canvas.winfo_height() + 1:
            self.barre.grid()
        else:
            self.barre.grid_remove()
            self.canvas.yview_moveto(0)

    def _molette(self, actif: bool) -> None:
        if actif:
            self.bind_all("<MouseWheel>", self._defiler)          # Windows / macOS
            self.bind_all("<Button-4>", lambda _: self._defiler(None, -1))  # Linux
            self.bind_all("<Button-5>", lambda _: self._defiler(None, 1))
        else:
            for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.unbind_all(seq)

    def _defiler(self, ev, sens: int | None = None) -> None:
        if self.interieur.winfo_reqheight() <= self.canvas.winfo_height() + 1:
            return
        if sens is None:
            d = ev.delta
            sens = -1 if d > 0 else 1
            if sys.platform == "darwin":
                sens = -d if abs(d) < 10 else sens
        self.canvas.yview_scroll(int(sens) * 3, "units")

    def voir(self, widget: tk.Widget) -> None:
        """Fait défiler pour rendre ``widget`` visible (navigation au clavier)."""
        try:
            y = widget.winfo_rooty() - self.interieur.winfo_rooty()
            h = max(1, self.interieur.winfo_reqheight())
            haut, bas = self.canvas.yview()
            if not (haut * h <= y <= bas * h - widget.winfo_height()):
                self.canvas.yview_moveto(max(0.0, (y - 20) / h))
        except tk.TclError:
            pass
