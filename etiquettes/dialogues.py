"""Fenêtres secondaires : impression directe, confirmation d'enregistrement, icônes."""
from __future__ import annotations

import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image as PILImage
from PIL import ImageDraw, ImageTk

from . import impression, registre, tspl
from .lots import Lot, organiser
from .modele import RUBANS_MM, Etiquette, charger_referentiels
from .rendu_image import rendre_page
from .rendu_pdf import (
    adapter_au_rouleau,
    centrer_sur_rouleau,
    ecrire_pdf,
    pages_planche,
    pages_unitaires,
    resume_pages,
    rotations,
)
from .ui_commun import CadreDefilant, InfoBulle, ouvrir, signal_sonore

C_OK = "#15803D"
C_ERREUR = "#B91C1C"
C_DISCRET = "#6B7280"


# ---------------------------------------------------------------------------
# Icônes (dessinées : rendu identique sous Windows, Linux et macOS)
# ---------------------------------------------------------------------------
def _icone(nom: str, clair: bool = False, taille: int = 18) -> ImageTk.PhotoImage:
    S = taille * 4
    im = PILImage.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    trait = (255, 255, 255, 255) if clair else (31, 41, 55, 255)
    fond = (255, 255, 255, 60) if clair else (219, 234, 254, 255)
    u = S / 18
    if nom == "disque":
        d.rounded_rectangle((2 * u, 2 * u, 16 * u, 16 * u), radius=2 * u, fill=fond, outline=trait, width=int(1.4 * u))
        d.rectangle((5 * u, 2 * u, 12 * u, 7 * u), outline=trait, width=int(1.4 * u))
        d.rectangle((10 * u, 3 * u, 11.5 * u, 6 * u), fill=trait)
        d.rectangle((5 * u, 10 * u, 13 * u, 16 * u), outline=trait, width=int(1.4 * u))
    elif nom == "imprimante":
        d.rectangle((5 * u, 2 * u, 13 * u, 7 * u), fill=(255, 255, 255, 255), outline=trait, width=int(1.4 * u))
        d.rounded_rectangle((2 * u, 6 * u, 16 * u, 13 * u), radius=2 * u, fill=fond, outline=trait, width=int(1.4 * u))
        d.rectangle((5 * u, 10 * u, 13 * u, 16 * u), fill=(255, 255, 255, 255), outline=trait, width=int(1.4 * u))
        d.line((7 * u, 12.5 * u, 11 * u, 12.5 * u), fill=trait, width=int(u))
        d.ellipse((13 * u, 7.8 * u, 14.6 * u, 9.4 * u), fill=(22, 163, 74, 255))
    elif nom == "image":
        d.rounded_rectangle((2 * u, 3 * u, 16 * u, 15 * u), radius=1.5 * u, fill=fond, outline=trait, width=int(1.4 * u))
        d.polygon([(3.5 * u, 13.5 * u), (8 * u, 8 * u), (11 * u, 11 * u), (12.5 * u, 9.5 * u), (14.5 * u, 13.5 * u)],
                  fill=trait)
        d.ellipse((11 * u, 5 * u, 13.4 * u, 7.4 * u), fill=trait)
    elif nom == "dossier":
        d.polygon([(2 * u, 4 * u), (7 * u, 4 * u), (8.5 * u, 6 * u), (16 * u, 6 * u), (16 * u, 15 * u), (2 * u, 15 * u)],
                  fill=(253, 224, 71, 255), outline=trait)
        d.line([(2 * u, 8 * u), (16 * u, 8 * u)], fill=trait, width=int(u))
    elif nom == "ok":
        d.ellipse((1 * u, 1 * u, 17 * u, 17 * u), fill=(22, 163, 74, 255))
        d.line([(5 * u, 9.5 * u), (8 * u, 12.5 * u), (13.5 * u, 6 * u)], fill=(255, 255, 255, 255), width=int(2 * u),
               joint="curve")
    return ImageTk.PhotoImage(im.resize((taille, taille), PILImage.LANCZOS))


class Icones:
    def __init__(self, taille: int = 18) -> None:
        self.disque = _icone("disque", taille=taille)
        self.disque_clair = _icone("disque", clair=True, taille=taille)
        self.imprimante = _icone("imprimante", taille=taille)
        self.image = _icone("image", taille=taille)
        self.dossier = _icone("dossier", taille=taille)
        self.ok = _icone("ok", taille=round(taille * 40 / 18))


def ouvrir_dossier(chemin: Path) -> None:
    """Ouvre l'explorateur sur le dossier du fichier (fichier sélectionné quand c'est possible)."""
    if sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", str(chemin)])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(chemin)])
    else:
        subprocess.Popen(["xdg-open", str(chemin.parent)])


def _centrer(fen: tk.Toplevel, parent: tk.Misc, limiter: bool = False) -> None:
    """Centre la fenêtre sur la fenêtre principale, sans jamais dépasser de l'écran.

    ``limiter`` : la taille est réduite à celle de l'écran (le contenu défile alors).
    """
    fen.update_idletasks()
    ecran_l, ecran_h = fen.winfo_screenwidth(), fen.winfo_screenheight()
    l, h = fen.winfo_reqwidth(), fen.winfo_reqheight()
    if limiter:
        l, h = min(l, ecran_l - 20), min(h, ecran_h - 80)
    x = parent.winfo_rootx() + (parent.winfo_width() - l) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - h) // 3
    x = max(0, min(x, ecran_l - l))
    y = max(0, min(y, ecran_h - h - 40))
    fen.geometry(f"{l}x{h}+{x}+{y}" if limiter else f"+{x}+{y}")


# ---------------------------------------------------------------------------
# Confirmation après enregistrement
# ---------------------------------------------------------------------------
class DialogueEnregistre(tk.Toplevel):
    def __init__(self, app, chemin: Path, details: str = "", imprimer=None) -> None:
        super().__init__(app)
        self.app, self.chemin = app, Path(chemin)
        self.title("Fichier enregistré")
        self.configure(bg="white", padx=18, pady=16)
        self.resizable(False, False)
        self.transient(app)
        haut = tk.Frame(self, bg="white")
        haut.pack(fill="x")
        tk.Label(haut, image=app.icones.ok, bg="white").pack(side="left", padx=(0, 12))
        txt = tk.Frame(haut, bg="white")
        txt.pack(side="left", fill="x")
        tk.Label(txt, text="Fichier enregistré", bg="white", fg=C_OK, font=("Segoe UI", 13, "bold"),
                 anchor="w").pack(fill="x")
        tk.Label(txt, text=self.chemin.name, bg="white", font=("Segoe UI", 10, "bold"), anchor="w").pack(fill="x")
        if details:
            tk.Label(txt, text=details, bg="white", fg=C_DISCRET, anchor="w").pack(fill="x")
        champ = ttk.Entry(self, width=70)
        champ.insert(0, str(self.chemin))
        champ.configure(state="readonly")
        champ.pack(fill="x", pady=(12, 12))
        b = tk.Frame(self, bg="white")
        b.pack(fill="x")
        ttk.Button(b, text=" Ouvrir le fichier", image=app.icones.image, compound="left",
                   command=self._ouvrir).pack(side="left")
        ttk.Button(b, text=" Ouvrir le dossier", image=app.icones.dossier, compound="left",
                   command=lambda: self._action(ouvrir_dossier)).pack(side="left", padx=6)
        if imprimer:
            ttk.Button(b, text=" Imprimer…", image=app.icones.imprimante, compound="left",
                       command=lambda: (self.destroy(), imprimer())).pack(side="left")
        ttk.Button(b, text="Fermer", command=self.destroy).pack(side="right")
        self.bind("<Escape>", lambda _: self.destroy())
        self.bind("<Return>", lambda _: self._ouvrir())
        _centrer(self, app)
        self.focus_set()

    def _action(self, f) -> None:
        try:
            f(self.chemin)
        except OSError as exc:
            messagebox.showerror("Erreur", str(exc), parent=self)
        self.destroy()

    def _ouvrir(self) -> None:
        self._action(ouvrir)


# ---------------------------------------------------------------------------
# Impression directe
# ---------------------------------------------------------------------------
ROTATIONS = {"auto": "Auto (si plus large que la tête)", "non": "Aucune", "oui": "90° (toutes les pages)"}


def _est_tsc(nom: str) -> bool:
    n = (nom or "").upper()
    return "TSC" in n or any(m in n for m in ("TC200", "TC210", "TC300", "TC310", "TE210", "TX210", "DA210"))


class DialogueImpression(tk.Toplevel):
    """Choix de l'imprimante, de la mise en page et du mode d'envoi ; aperçu du format calculé."""

    APERCU_L, APERCU_H = 380, 230

    def __init__(self, app, source: str = "courante") -> None:
        super().__init__(app)
        self.app = app
        self.APERCU_L, self.APERCU_H = app.px(380), app.px(230)
        self.title("Imprimer")
        self.configure(padx=14, pady=12, bg="white")
        self.resizable(False, False)
        self.transient(app)
        self.pages: list = []
        self.etiquettes: list = []
        self.travaux: list[tuple[Lot, list, list]] = []  # (lot, pages, rotations), un par ruban à charger
        self.index = 0
        self._job = None
        self._img = None
        self._erreur_tspl = ""
        r = app.reglages_impression or {}

        self.v_source = tk.StringVar(value=source if (source == "courante" or app.liste) else "courante")
        self.v_mode = tk.StringVar(value="Une par page" if self.v_source.get() == "courante" or app.ruban_mm()
                                   or any(e.ruban_mm for e in app.liste)
                                   else app.v_mode.get())
        self.v_format = tk.StringVar(value=app.v_format.get())
        self.v_orientation = tk.StringVar(value=app.v_orientation.get())
        self.v_traits = tk.BooleanVar(value=app.v_traits.get())
        self.v_optimiser = tk.BooleanVar(value=app.v_optimiser.get())
        self.v_rotation = tk.StringVar(value=ROTATIONS.get(r.get("rotation", "auto"), ROTATIONS["auto"]))
        self.v_copies = tk.StringVar(value="1")
        self.v_imprimante = tk.StringVar()
        self.v_methode = tk.StringVar(value=r.get("methode", ""))
        self.v_decoupe = tk.StringVar(value=tspl.DECOUPES[r.get("decoupe", "chaque")])
        self.v_support = tk.StringVar(value=tspl.SUPPORTS[r.get("support", "continu")])
        self.v_espace = tk.StringVar(value=str(r.get("espace_mm", 3)))
        self.v_dpi = tk.StringVar(value=str(r.get("dpi", 203)))
        self.v_densite = tk.StringVar(value=str(r.get("densite", 8)))
        self.v_largeur_support = tk.StringVar(value=str(r.get("largeur_support_mm", 0)))
        self.v_tramage = tk.BooleanVar(value=r.get("tramage", True))
        self.v_adapter = tk.BooleanVar(value=r.get("adapter_rouleau", True))
        self.avert_rouleau: list[str] = []
        self.v_info = tk.StringVar()
        self.v_page = tk.StringVar()

        self._construire()
        self._charger_imprimantes()
        if not self.v_methode.get():
            self.v_methode.set("tspl" if _est_tsc(self.v_imprimante.get()) else "pilote")
        for v in (self.v_source, self.v_mode, self.v_format, self.v_orientation, self.v_traits, self.v_optimiser,
                  self.v_rotation, self.v_methode, self.v_decoupe, self.v_support, self.v_espace, self.v_dpi,
                  self.v_densite, self.v_largeur_support, self.v_tramage, self.v_adapter):
            v.trace_add("write", lambda *_: self._planifier())
        # Variables de la fenêtre principale : abonnements à retirer à la fermeture (sinon fuite + erreurs)
        self._abonnements = [(v, v.trace_add("write", lambda *_: self._planifier()))
                             for v in (app.v_marge_hb, app.v_marge_gd)]
        self.v_methode.trace_add("write", lambda *_: self._methode_changee())
        self._methode_changee()
        self.cb_imp.bind("<<ComboboxSelected>>", lambda _: self._imprimante_changee())
        self.bind("<Escape>", lambda _: self.destroy())
        self._calculer()
        self.resizable(True, True)
        _centrer(self, app, limiter=True)
        self.grab_set()
        self.focus_set()

    # ------------------------------------------------------------------ interface
    def _construire(self) -> None:
        B = "white"
        # Boutons fixés en bas (toujours visibles), options dans un cadre défilant au-dessus
        b = ttk.Frame(self, style="Panneau.TFrame")
        b.pack(side="bottom", fill="x", pady=(10, 0))
        self.defil = CadreDefilant(self, fond="white", style_interieur="Panneau.TFrame")
        self.defil.pack(side="top", fill="both", expand=True)
        P = self.defil.interieur
        g = ttk.Frame(P, style="Panneau.TFrame")
        g.grid(row=0, column=0, sticky="nsw", padx=(0, 16))
        d = ttk.Frame(P, style="Panneau.TFrame")
        d.grid(row=0, column=1, sticky="nsew")

        def titre(parent, texte, ligne):
            ttk.Label(parent, text=texte, font=("Segoe UI", 10, "bold"), background=B
                      ).grid(row=ligne, column=0, columnspan=4, sticky="w", pady=(8 if ligne else 0, 2))

        # ---- colonne gauche
        titre(g, "Imprimante", 0)
        self.cb_imp = ttk.Combobox(g, textvariable=self.v_imprimante, state="readonly", width=36)
        self.cb_imp.grid(row=1, column=0, columnspan=3, sticky="ew")
        ttk.Button(g, text="↻", width=3, command=self._charger_imprimantes).grid(row=1, column=3, padx=(4, 0))
        self.lbl_dispo = ttk.Label(g, foreground=C_ERREUR, wraplength=320, background=B)
        self.lbl_dispo.grid(row=2, column=0, columnspan=4, sticky="w")

        titre(g, "Que faut-il imprimer ?", 3)
        ttk.Radiobutton(g, text="L'étiquette en cours de saisie", value="courante", variable=self.v_source
                        ).grid(row=4, column=0, columnspan=4, sticky="w")
        rb = ttk.Radiobutton(g, text=f"La liste d'impression ({sum(e.quantite for e in self.app.liste)} étiquettes)",
                             value="liste", variable=self.v_source)
        rb.grid(row=5, column=0, columnspan=4, sticky="w")
        if not self.app.liste:
            rb.state(["disabled"])

        titre(g, "Format de page", 6)
        ttk.Radiobutton(g, text="Format calculé : une étiquette par page", value="Une par page",
                        variable=self.v_mode).grid(row=7, column=0, columnspan=4, sticky="w")
        mgc = ttk.Frame(g, style="Panneau.TFrame")
        mgc.grid(row=8, column=0, columnspan=4, sticky="w", padx=(22, 0))
        mg = ttk.Frame(mgc, style="Panneau.TFrame")
        mg.pack(anchor="w")
        rl = ttk.Frame(mgc, style="Panneau.TFrame")
        rl.pack(anchor="w", pady=(4, 0))
        ttk.Label(rl, text="Largeur du rouleau :", background=B).pack(side="left")
        self.sp_rouleau = ttk.Spinbox(rl, textvariable=self.v_largeur_support, from_=0, to=300, increment=1, width=5)
        self.sp_rouleau.pack(side="left", padx=3)
        ttk.Label(rl, text="mm", background=B).pack(side="left")
        self.chk_adapter = ttk.Checkbutton(rl, text="Adapter la hauteur au rouleau", variable=self.v_adapter)
        self.chk_adapter.pack(side="left", padx=(10, 0))
        InfoBulle(self.sp_rouleau, "Largeur réelle du rouleau d'étiquettes (0 = non précisée).\n"
                  "Si l'étiquette + marges est plus large que le rouleau, ses bords — et donc les traits\n"
                  "du contour — tombent hors du support et sont rognés.")
        InfoBulle(self.chk_adapter, "Réduit automatiquement la hauteur des étiquettes trop larges pour le rouleau\n"
                  "(marges comprises) et les centre sur le rouleau.")
        ttk.Label(mg, text="Marges : haut/bas", background=B).pack(side="left")
        self.sp_hb = ttk.Spinbox(mg, textvariable=self.app.v_marge_hb, from_=0, to=20, increment=0.5, width=4)
        self.sp_hb.pack(side="left", padx=3)
        ttk.Label(mg, text="mm   gauche/droite", background=B).pack(side="left")
        self.sp_gd = ttk.Spinbox(mg, textvariable=self.app.v_marge_gd, from_=0, to=20, increment=0.5, width=4)
        self.sp_gd.pack(side="left", padx=3)
        ttk.Label(mg, text="mm", background=B).pack(side="left")
        ttk.Radiobutton(g, text="Planche :", value="Planche", variable=self.v_mode
                        ).grid(row=9, column=0, sticky="w", pady=(4, 0))
        pl = ttk.Frame(g, style="Panneau.TFrame")
        pl.grid(row=9, column=1, columnspan=3, sticky="w", pady=(4, 0))
        self.cb_format = ttk.Combobox(pl, textvariable=self.v_format, values=["A4", "A3"], state="readonly", width=4)
        self.cb_format.pack(side="left")
        self.cb_orient = ttk.Combobox(pl, textvariable=self.v_orientation, values=["Auto", "Portrait", "Paysage"],
                                      state="readonly", width=8)
        self.cb_orient.pack(side="left", padx=4)
        self.chk_traits = ttk.Checkbutton(pl, text="Traits de coupe", variable=self.v_traits)
        self.chk_traits.pack(side="left")
        self.chk_opti = ttk.Checkbutton(pl, text="Optimiser", variable=self.v_optimiser)

        titre(g, "Options", 10)
        ttk.Label(g, text="Rotation :", background=B).grid(row=11, column=0, sticky="w")
        self.cb_rotation = ttk.Combobox(g, textvariable=self.v_rotation, values=list(ROTATIONS.values()), state="readonly", width=30
                     )
        self.cb_rotation.grid(row=11, column=1, columnspan=3, sticky="w")
        ttk.Label(g, text="Copies :", background=B).grid(row=12, column=0, sticky="w", pady=(4, 0))
        ttk.Spinbox(g, textvariable=self.v_copies, from_=1, to=999, width=5).grid(row=12, column=1, sticky="w",
                                                                                   pady=(4, 0))

        # ---- colonne droite : aperçu
        self.canvas = tk.Canvas(d, width=self.APERCU_L, height=self.APERCU_H, bg="#D1D5DB", highlightthickness=0)
        self.canvas.grid(row=0, column=0, columnspan=3)
        ttk.Button(d, text="◀", width=3, command=lambda: self._aller(-1)).grid(row=1, column=0, sticky="w", pady=4)
        ttk.Label(d, textvariable=self.v_page, anchor="center", background=B).grid(row=1, column=1, sticky="ew")
        ttk.Button(d, text="▶", width=3, command=lambda: self._aller(1)).grid(row=1, column=2, sticky="e", pady=4)
        self.lbl_info = ttk.Label(d, textvariable=self.v_info, wraplength=self.APERCU_L, justify="left", background=B)
        self.lbl_info.grid(row=2, column=0, columnspan=3, sticky="w")

        # ---- mode d'envoi
        env = ttk.LabelFrame(P, text=" Envoi à l'imprimante ", padding=(8, 4))
        env.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Radiobutton(env, text="Pilote d'impression (toutes imprimantes)", value="pilote",
                        variable=self.v_methode).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Radiobutton(env, text="TSC direct — langage TSPL (TC210…) : découpe pilotée par le logiciel",
                        value="tspl", variable=self.v_methode).grid(row=0, column=2, columnspan=4, sticky="w", padx=(16, 0))
        self.cadre_tspl = ttk.Frame(env, style="Panneau.TFrame")
        self.cadre_tspl.grid(row=1, column=0, columnspan=6, sticky="w", pady=(4, 0))
        t = self.cadre_tspl

        def lab(txt, c, r=0):
            ttk.Label(t, text=txt, background=B).grid(row=r, column=c, sticky="w", padx=(0 if c == 0 else 10, 3))

        lab("Découpe :", 0)
        self.w_tspl = [ttk.Combobox(t, textvariable=self.v_decoupe, values=list(tspl.DECOUPES.values()),
                                    state="readonly", width=22)]
        self.w_tspl[-1].grid(row=0, column=1, sticky="w")
        lab("Support :", 2)
        self.w_tspl.append(ttk.Combobox(t, textvariable=self.v_support, values=list(tspl.SUPPORTS.values()),
                                        state="readonly", width=30))
        self.w_tspl[-1].grid(row=0, column=3, sticky="w")
        lab("Espace / marque :", 4)
        self.w_tspl.append(ttk.Spinbox(t, textvariable=self.v_espace, from_=0, to=25, increment=0.5, width=5))
        self.w_tspl[-1].grid(row=0, column=5, sticky="w")
        lab("Résolution :", 0, 1)
        self.w_tspl.append(ttk.Combobox(t, textvariable=self.v_dpi, values=["203", "300"], state="readonly", width=5))
        self.w_tspl[-1].grid(row=1, column=1, sticky="w", pady=(4, 0))
        lab("Densité (0-15) :", 2, 1)
        dens = ttk.Frame(t, style="Panneau.TFrame")
        dens.grid(row=1, column=3, sticky="w", pady=(4, 0))
        self.w_tspl.append(ttk.Spinbox(dens, textvariable=self.v_densite, from_=0, to=15, width=4))
        self.w_tspl[-1].pack(side="left")
        self.w_tspl.append(ttk.Checkbutton(dens, text="Tramer les couleurs", variable=self.v_tramage))
        self.w_tspl[-1].pack(side="left", padx=10)
        InfoBulle_ = InfoBulle
        InfoBulle_(self.w_tspl[1], "Rouleau continu : chaque étiquette est coupée à sa longueur exacte.\n"
                   "Espace / marque noire : étiquettes pré-découpées sur support.")

        # ---- boutons
        self.btn_imprimer = ttk.Button(b, text=" Imprimer", image=self.app.icones.imprimante, compound="left",
                                       style="Accent.TButton", command=self._imprimer)
        self.btn_imprimer.pack(side="right")
        ttk.Button(b, text="Annuler", command=self.destroy).pack(side="right", padx=6)
        self.btn_pdf = ttk.Button(b, text=" Enregistrer en PDF…", image=self.app.icones.disque, compound="left",
                                  command=self._enregistrer)
        self.btn_pdf.pack(side="left")
        self.btn_prn = ttk.Button(b, text=" Fichier TSPL (.prn)…", image=self.app.icones.disque, compound="left",
                                  command=self._enregistrer_prn)
        self.btn_prn.pack(side="left", padx=6)
        InfoBulle_(self.btn_prn, "Enregistre les commandes TSC dans un fichier, pour l'envoyer plus tard\n"
                   "(TSC Console, copie directe sur le port de l'imprimante…)")

    def destroy(self) -> None:
        for var, ident in getattr(self, "_abonnements", []):
            try:
                var.trace_remove("write", ident)
            except tk.TclError:
                pass
        self._abonnements = []
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        super().destroy()

    def _imprimante_changee(self) -> None:
        if _est_tsc(self.v_imprimante.get()):
            self.v_methode.set("tspl")

    def _methode_changee(self) -> None:
        # une imprimante d'étiquettes TSC imprime étiquette par étiquette (pas de planche A4)
        if self.v_methode.get() == "tspl" and self.v_mode.get() == "Planche":
            self.v_mode.set("Une par page")

    def _charger_imprimantes(self) -> None:
        ok, raison = impression.disponible()
        noms, defaut = (impression.lister_imprimantes() if ok else ([], None))
        if ok and not noms:
            ok, raison = False, "Aucune imprimante installée. Vous pouvez enregistrer le PDF ou le fichier TSPL."
        self.cb_imp["values"] = noms
        prefere = getattr(self.app, "imprimante_preferee", None)
        self.v_imprimante.set(prefere if prefere in noms else (defaut or ""))
        self.lbl_dispo.configure(text="" if ok else raison)
        self._impression_possible = ok

    # ------------------------------------------------------------------ réglages
    def _cle(self, dico: dict, libelle: str) -> str:
        return next(k for k, v in dico.items() if v == libelle)

    def _rouleau(self) -> float:
        try:
            return max(0.0, float(self.v_largeur_support.get().replace(",", ".")))
        except ValueError:
            return 0.0

    def reglages_tspl(self) -> tspl.ReglagesTSPL:
        def nombre(v, d):
            try:
                return float(v.get().replace(",", "."))
            except ValueError:
                return d
        dpi = int(nombre(self.v_dpi, 203))
        return tspl.ReglagesTSPL(
            dpi=dpi, largeur_tete_mm=108.0 if dpi <= 203 else 105.6,
            decoupe=self._cle(tspl.DECOUPES, self.v_decoupe.get()),
            support=self._cle(tspl.SUPPORTS, self.v_support.get()),
            espace_mm=nombre(self.v_espace, 3), largeur_support_mm=0.0,  # pages déjà centrées sur le rouleau
            densite=int(nombre(self.v_densite, 8)), tramage=self.v_tramage.get()).valider()

    def _rotation(self):
        return {"auto": "auto", "non": False, "oui": True}[self._cle(ROTATIONS, self.v_rotation.get())]

    def _memoriser(self) -> None:
        r = self.reglages_tspl()
        self.app.reglages_impression = {
            "methode": self.v_methode.get(), "rotation": self._cle(ROTATIONS, self.v_rotation.get()),
            "decoupe": r.decoupe, "support": r.support, "espace_mm": r.espace_mm, "dpi": r.dpi,
            "densite": r.densite, "largeur_support_mm": self._rouleau(), "tramage": r.tramage,
            "adapter_rouleau": self.v_adapter.get()}
        self.app.synchroniser_ruban()

    # ------------------------------------------------------------------ calcul
    def _planifier(self) -> None:
        if not self.winfo_exists():
            return
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(120, self._calculer)

    def _calculer(self) -> None:
        self._job = None
        planche = self.v_mode.get() == "Planche"
        tsc = self.v_methode.get() == "tspl"
        for w in (self.cb_format, self.cb_orient):
            w.configure(state="readonly" if planche else "disabled")
        for w in (self.chk_traits, self.sp_hb, self.sp_gd, self.sp_rouleau, self.chk_adapter):
            w.state(["!disabled"] if (planche if w is self.chk_traits else not planche) else ["disabled"])
        reg = self.reglages_tspl()
        rouleau = 0.0 if planche else self._rouleau()
        self.avert_rouleau = []
        self.travaux = []
        self.cb_rotation.state(["!disabled"])
        for w in self.w_tspl:
            w.state(["!disabled"] if tsc else ["disabled"])
        try:
            if self.v_source.get() == "courante":
                self.etiquettes = [self.app.etiquette_pour_sortie(apercu=True)]
            else:
                self.etiquettes = [Etiquette.from_dict(e.to_dict()) for e in self.app.liste]
            if planche:
                paysage = {"Auto": None, "Portrait": False, "Paysage": True}[self.v_orientation.get()]
                self.pages = pages_planche(self.etiquettes, self.v_format.get(), paysage,
                                           traits_coupe=self.v_traits.get(), optimiser=self.v_optimiser.get())
            else:
                if self.v_source.get() == "courante":  # le rouleau choisi dans cette fenêtre fait foi
                    e = self.etiquettes[0]
                    e.ruban_mm = int(rouleau) if rouleau in RUBANS_MM and self._rotation() is True else 0
                self.travaux = [self._pages_du_lot(lot, rouleau, reg.largeur_tete_mm)
                                for lot in organiser(self.etiquettes, self.app.ruban_charge)]
                self.etiquettes = [e for lot, _, _ in self.travaux for e in lot.etiquettes]
                self.pages = [p for _, pages, _ in self.travaux for p in pages]
        except ValueError as exc:
            self._afficher_erreur(str(exc))
            return
        if planche:  # la rotation 90° du ruban ne concerne pas les planches A4/A3
            self.rots = rotations(self.pages, "auto" if self.app.ruban_mm() else self._rotation(), reg.largeur_tete_mm)
        else:
            self.rots = [r for _, _, rots in self.travaux for r in rots]
        sur_ruban = bool(self.travaux) and all(lot.ruban_mm for lot, _, _ in self.travaux)
        if sur_ruban and self.v_source.get() == "liste":  # largeur imposée par le ruban de chaque ligne
            for w in (self.sp_rouleau, self.chk_adapter, self.cb_rotation):
                w.state(["disabled"])
        depasse = [p for lot, pages, rots in self.travaux for p, rot in zip(pages, rots)
                   if (lot.ruban_mm or rouleau) and (p.hauteur if rot else p.largeur) > (lot.ruban_mm or rouleau) + 0.05]
        self._erreur_tspl = ""
        if tsc:
            err = tspl.verifier(self.pages, self.rots, reg)
            self._erreur_tspl = err[0] if err else ""
        self.index = min(self.index, len(self.pages) - 1)
        n_rot = sum(self.rots)
        lignes = [f"Format calculé : {resume_pages(self.pages)}"
                  + (f" — {n_rot} page(s) pivotée(s) de 90°" if n_rot else "") + "."]
        if self.travaux and (len(self.travaux) > 1 or sur_ruban):
            lignes = [f"{len(self.travaux)} lot(s), un par ruban à charger :"]
            lignes += [f"{i}. {lot.titre} : {lot.quantite} étiquette(s)" for i, (lot, _, _) in enumerate(self.travaux[:6], 1)]
            if len(self.travaux) > 6:
                lignes.append(f"… et {len(self.travaux) - 6} autre(s) lot(s).")
            lignes.append("L'impression s'arrête avant chaque lot pour le changement de ruban.")
        if tsc:
            lignes.append(f"TSC {reg.dpi} dpi — découpe : {tspl.DECOUPES[reg.decoupe].lower()} — "
                          f"{tspl.SUPPORTS[reg.support].lower()}.")
            if any(e.referentiel != "mono" for e in self.etiquettes) and reg.tramage:
                lignes.append("Imprimante monochrome : les couleurs sont tramées en gris (aperçu ci-dessus). "
                              "Conseil : référentiel « Monochrome ».")
        else:
            lignes.append("Impression en taille réelle (100 %), sans mise à l'échelle.")
        lignes += [f"↘ {a}" for a in self.avert_rouleau[:3]]
        if len(self.avert_rouleau) > 3:
            lignes.append(f"↘ … et {len(self.avert_rouleau) - 3} autre(s) étiquette(s) réduite(s).")
        if depasse:
            lignes.append(f"⚠ {len(depasse)} page(s) plus large(s) que le rouleau de {rouleau:g} mm : les bords "
                          "(traits du contour) seront rognés. Cochez « Adapter la hauteur au rouleau ».")
        elif not planche and not rouleau and not sur_ruban:
            lignes.append("Conseil : indiquez la largeur du rouleau, sinon une étiquette plus large que le support "
                          "aura ses traits haut/bas rognés.")
        if self._erreur_tspl:
            lignes.append("⚠ " + self._erreur_tspl)
        self.v_info.set("\n".join(lignes))
        self.lbl_info.configure(foreground=C_ERREUR if self._erreur_tspl else "#111827")
        self._etat_boutons()
        self._afficher()

    def _pages_du_lot(self, lot: Lot, rouleau: float, tete_mm: float) -> tuple[Lot, list, list]:
        """Pages prêtes à envoyer ; le ruban du lot l'emporte sur le rouleau et la rotation de la fenêtre."""
        largeur = lot.ruban_mm or rouleau
        rotation = True if lot.ruban_mm else self._rotation()
        etqs = lot.etiquettes
        if largeur and (lot.ruban_mm or self.v_adapter.get()):
            etqs, avert = adapter_au_rouleau(etqs, largeur, *self.app.marges(), rotation, tete_mm)
            self.avert_rouleau += avert
        pages = pages_unitaires(etqs, *self.app.marges())
        rots = rotations(pages, rotation, tete_mm)
        return lot, centrer_sur_rouleau(pages, rots, largeur) if largeur else pages, rots

    def _lot_de_la_page(self) -> str:
        fin = 0
        for lot, pages, _ in self.travaux:
            fin += len(pages)
            if self.index < fin:
                return lot.titre
        return ""

    def _afficher_erreur(self, msg: str) -> None:
        self.pages = []
        self.v_info.set(f"⚠ {msg}")
        self.lbl_info.configure(foreground=C_ERREUR)
        self.v_page.set("")
        self.canvas.delete("all")
        self._etat_boutons()

    def _etat_boutons(self) -> None:
        tsc = self.v_methode.get() == "tspl"
        ok_tsc = not (tsc and self._erreur_tspl)
        self.btn_imprimer.state(["!disabled"] if self.pages and self._impression_possible and ok_tsc
                                else ["disabled"])
        self.btn_pdf.state(["!disabled"] if self.pages else ["disabled"])
        self.btn_prn.state(["!disabled"] if self.pages and tsc and ok_tsc else ["disabled"])

    def _aller(self, d: int) -> None:
        if self.pages:
            self.index = (self.index + d) % len(self.pages)
            self._afficher()

    def _afficher(self) -> None:
        pg, rot = self.pages[self.index], self.rots[self.index]
        l, h = (pg.hauteur, pg.largeur) if rot else (pg.largeur, pg.hauteur)
        boite_l, boite_h = self.APERCU_L - 24, self.APERCU_H - 24
        if self.v_methode.get() == "tspl" and not self._erreur_tspl:
            # aperçu fidèle de la tête thermique : image 1 bit à la résolution réelle
            img = tspl._bitmap(pg, rot, self.reglages_tspl(), self.index + 1, len(self.pages)).convert("L")
            k = min(boite_l / img.width, boite_h / img.height)
            img = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), PILImage.LANCZOS)
        else:
            dpi = min(boite_l / (l / 25.4), boite_h / (h / 25.4))
            img = rendre_page(pg, dpi, rot, self.index + 1, len(self.pages))
        self._img = ImageTk.PhotoImage(img)
        self.canvas.delete("all")
        cx, cy = self.APERCU_L / 2, self.APERCU_H / 2
        self.canvas.create_rectangle(cx - img.width / 2 + 3, cy - img.height / 2 + 3, cx + img.width / 2 + 3,
                                     cy + img.height / 2 + 3, fill="#9CA3AF", outline="")
        self.canvas.create_image(cx, cy, image=self._img)
        self.v_page.set(f"Page {self.index + 1} / {len(self.pages)}  —  {l:g} × {h:g} mm"
                        + ("  (pivotée)" if rot else "")
                        + (f"\n{self._lot_de_la_page()}" if any(t[0].ruban_mm for t in self.travaux) else ""))

    # ------------------------------------------------------------------ actions
    def _preparer(self) -> bool:
        """Identifiants QR définitifs + contrôle des doublons avant une sortie réelle."""
        if self.v_source.get() == "courante":
            try:
                e = self.app.etiquette_pour_sortie()
            except ValueError as exc:
                messagebox.showwarning("Saisie incomplète", str(exc), parent=self)
                return False
            if not self.app._verifier_conflits(e):
                return False
            self.etiquettes = [e]
            self._calculer()
        elif not self.app.confirmer_doublons(self.etiquettes, parent=self):
            return False
        self._memoriser()
        return bool(self.pages)

    def _copies(self) -> int | None:
        try:
            return max(1, int(self.v_copies.get()))
        except ValueError:
            messagebox.showwarning("Copies", "Nombre de copies invalide.", parent=self)
            return None

    def _imprimer(self) -> None:
        if not self.v_imprimante.get():
            messagebox.showwarning("Imprimante", "Choisissez une imprimante.", parent=self)
            return
        if self.v_methode.get() == "tspl" and self._erreur_tspl:
            messagebox.showwarning("Format incompatible", self._erreur_tspl, parent=self)
            return
        copies = self._copies()
        if copies is None or not self._preparer():
            return
        pages, etqs, imp, rots = self.pages, self.etiquettes, self.v_imprimante.get(), self.rots
        titre = etqs[0].libelle if len(etqs) == 1 else f"{len(etqs)} étiquettes"
        tsc = self.v_methode.get() == "tspl"
        reg = self.reglages_tspl()
        self.app.imprimante_preferee = imp
        travaux = self.travaux
        self.destroy()
        if any(lot.ruban_mm or lot.couleur for lot, _, _ in travaux):
            def envoyer(lot_pages, lot_rots, lot_titre) -> list[str]:
                if tsc:
                    impression.envoyer_brut(imp, tspl.generer(lot_pages, reg, copies, lot_rots), lot_titre)
                    return []
                return impression.imprimer(lot_pages, imp, copies, lot_rots, lot_titre)
            DialogueLots(self.app, travaux, imp, copies, envoyer)
            return

        def travail():
            if tsc:
                impression.envoyer_brut(imp, tspl.generer(pages, reg, copies, rots), titre)
                avert = []
            else:
                avert = impression.imprimer(pages, imp, copies, rots, titre)
            registre.enregistrer(etqs)
            return avert

        def apres(avert) -> None:
            mode = f"TSC direct, découpe {tspl.DECOUPES[reg.decoupe].lower()}" if tsc else "pilote"
            self.app._statut(f"✔ Envoyé à « {imp} » ({mode}) : {resume_pages(pages)} × {copies} copie(s).", C_OK)
            if avert:
                messagebox.showwarning("Impression envoyée avec avertissement", "\n\n".join(avert), parent=self.app)

        self.app._en_tache(travail, "Impression", apres=apres)

    def _demander_fichier(self, ext: str, libelle: str) -> str:
        etqs = self.etiquettes
        nom = f"{etqs[0].nom_fichier()}.{ext}" if len(etqs) == 1 else (
            f"planche_etiquettes.{ext}" if self.v_mode.get() == "Planche" else f"etiquettes_unitaires.{ext}")
        return filedialog.asksaveasfilename(parent=self, title=f"Enregistrer {libelle}", defaultextension=f".{ext}",
                                            initialdir=str(self.app._dossier_sortie()), initialfile=nom,
                                            filetypes=[(libelle, f"*.{ext}")])

    def _enregistrer(self) -> None:
        if not self._preparer():
            return
        chemin = self._demander_fichier("pdf", "PDF")
        if not chemin:
            return
        pages, rots, etqs, source = self.pages, self.rots, self.etiquettes, self.v_source.get()
        self.destroy()
        self.app.memoriser_dossier(chemin)
        self.app._en_tache(lambda: (ecrire_pdf(pages, chemin, Path(chemin).stem, rotation=rots),
                                    registre.enregistrer(etqs))[0],
                           "Enregistrement",
                           apres=lambda p: self.app.confirmer_enregistrement(p, resume_pages(pages), source))

    def _enregistrer_prn(self) -> None:
        copies = self._copies()
        if copies is None or not self._preparer():
            return
        chemin = self._demander_fichier("prn", "Fichier TSPL")
        if not chemin:
            return
        etqs, source, reg = self.etiquettes, self.v_source.get(), self.reglages_tspl()
        pages, travaux = self.pages, self.travaux
        base = Path(chemin)
        # un fichier par ruban : l'opérateur change de ruban entre deux envois
        sorties = [(base if len(travaux) == 1 else base.with_name(f"{base.stem}_{lot.suffixe}{base.suffix}"), pg, rots)
                   for lot, pg, rots in travaux]
        existants = [f.name for f, _, _ in sorties if f != base and f.exists()]
        if existants and not messagebox.askyesno("Remplacer", "Ces fichiers existent déjà :\n" + "\n".join(existants)
                                                 + "\n\nLes remplacer ?", parent=self):
            return
        self.destroy()
        self.app.memoriser_dossier(chemin)

        def travail():
            for f, pg, rots in sorties:
                f.write_bytes(tspl.generer(pg, reg, copies, rots))
            registre.enregistrer(etqs)
            return sorties[0][0]

        self.app._en_tache(travail, "Fichier TSPL", apres=lambda p: self.app.confirmer_enregistrement(
            p, (f"{len(sorties)} fichiers, un par ruban — " if len(sorties) > 1 else "") + f"Commandes TSC — {resume_pages(pages)} — découpe {tspl.DECOUPES[reg.decoupe].lower()}", source))


# ---------------------------------------------------------------------------
# Impression guidée, un lot par ruban
# ---------------------------------------------------------------------------
class DialogueLots(tk.Toplevel):
    """Demande de vérifier le ruban, imprime le lot, attend, appelle l'opérateur, puis passe au lot suivant.

    Rien n'est envoyé à l'imprimante sans une validation de l'opérateur pour ce lot.
    """

    INTERVALLE_MS = 700

    def __init__(self, app, travaux: list[tuple[Lot, list, list]], imprimante: str, copies: int, envoyer) -> None:
        super().__init__(app)
        self.app, self.travaux, self.imprimante, self.copies, self.envoyer = app, travaux, imprimante, copies, envoyer
        self.i = 0
        self.faits: list[Lot] = []
        self.passes: list[Lot] = []
        self.avertissements: list[str] = []
        self.etat = "verifier"  # verifier -> envoi -> attente -> verifier… -> fini
        self._job = None
        self.title("Impression par lots")
        self.configure(bg="white", padx=22, pady=18)
        self.resizable(False, False)
        self.transient(app)
        self.v_etape, self.v_titre, self.v_consigne, self.v_detail = (tk.StringVar() for _ in range(4))
        larg = app.px(520)
        tk.Label(self, textvariable=self.v_etape, bg="white", fg=C_DISCRET, anchor="w", font=("Segoe UI", 10)).pack(fill="x")
        bande = tk.Frame(self, bg="white")
        bande.pack(fill="x", pady=(6, 8))
        self.pastille = tk.Canvas(bande, width=app.px(84), height=app.px(56), bg="white", highlightthickness=0)
        self.pastille.pack(side="left", padx=(0, 14))
        tk.Label(bande, textvariable=self.v_titre, bg="white", anchor="w", justify="left", wraplength=larg - app.px(100),
                 font=("Segoe UI", 17, "bold")).pack(side="left", fill="x")
        tk.Label(self, textvariable=self.v_consigne, bg="white", anchor="w", justify="left", wraplength=larg,
                 font=("Segoe UI", 11)).pack(fill="x")
        tk.Label(self, textvariable=self.v_detail, bg="white", fg=C_DISCRET, anchor="w", justify="left", wraplength=larg
                 ).pack(fill="x", pady=(8, 0))
        self.barre = ttk.Progressbar(self, maximum=len(travaux), length=larg)
        self.barre.pack(fill="x", pady=(12, 12))
        b = tk.Frame(self, bg="white")
        b.pack(fill="x")
        self.btn_ok = ttk.Button(b, style="Accent.TButton", command=self._valider)
        self.btn_ok.pack(side="right")
        self.btn_passer = ttk.Button(b, text="Passer ce lot", command=self._passer)
        self.btn_passer.pack(side="right", padx=6)
        self.btn_arreter = ttk.Button(b, text="Arrêter", command=self._arreter)
        self.btn_arreter.pack(side="left")
        self.protocol("WM_DELETE_WINDOW", self._arreter)
        self._demander()
        _centrer(self, app)
        self.grab_set()

    @property
    def lot(self) -> Lot:
        return self.travaux[self.i][0]

    def _titre_travail(self) -> str:
        return f"Étiquettes lot {self.i + 1}/{len(self.travaux)} - {self.lot.titre}"

    def _peindre(self, lot: Lot | None) -> None:
        c, l, h = self.pastille, self.app.px(84), self.app.px(56)
        c.delete("all")
        if lot is None:
            c.create_image(l / 2, h / 2, image=self.app.icones.ok)
            return
        teinte = charger_referentiels().get("couleurs_ruban", {}).get(lot.couleur)
        c.create_rectangle(2, 2, l - 2, h - 2, fill=teinte or "white", outline="#374151", width=2,
                           dash=() if teinte else (4, 3))
        if not teinte:  # transparent, couleur inconnue ou non précisée : pas de teinte inventée
            c.create_text(l / 2, h / 2, text=lot.couleur or "?", width=l - 8, fill="#374151")

    def _demander(self) -> None:
        """Étape de vérification : l'opérateur valide le ruban avant l'envoi du lot."""
        lot, self.etat = self.lot, "verifier"
        self.v_etape.set(f"Lot {self.i + 1} sur {len(self.travaux)}  ·  imprimante « {self.imprimante} »")
        self.v_titre.set(lot.titre)
        change = ("Attendez que la dernière étiquette soit sortie, puis changez le ruban de l'imprimante.\n"
                  if self.faits else "")
        taille = f"{lot.ruban_mm} mm" if lot.ruban_mm else "à vérifier"
        self.v_consigne.set(f"{change}Vérifiez le ruban chargé avant de lancer ce lot :\n"
                            f"   •  taille : {taille}\n   •  couleur : {lot.couleur or 'non précisée dans la liste'}"
                            + ("\n   •  encre : pas de noir, illisible sur ce ruban" if lot.couleur == "noir" else ""))
        noms = [f"{e.quantite} × {e.libelle}" + (f" ({e.complement})" if e.complement else "") for e in lot.etiquettes]
        self.v_detail.set(f"{lot.quantite} étiquette(s)" + (f", {self.copies} copies de chacune" if self.copies > 1 else "")
                          + " : " + ", ".join(noms[:6]) + (f"… et {len(noms) - 6} autre(s) ligne(s)" if len(noms) > 6 else ""))
        self._peindre(lot)
        self.btn_ok.configure(text="Ruban vérifié : imprimer ce lot")
        self.btn_ok.state(["!disabled"])
        self.btn_passer.state(["!disabled"])
        self.btn_arreter.state(["!disabled"])
        self.barre["value"] = self.i
        self._appeler()

    def _appeler(self, fin: bool = False) -> None:
        signal_sonore(self, fin)
        self.deiconify()
        self.lift()
        self.focus_force()  # aucun bouton n'a le focus : Entrée ou Espace ne lancent pas un lot par erreur

    def _valider(self) -> None:
        if self.etat == "verifier":
            self._envoyer()
        elif self.etat == "attente":
            self._lot_termine()
        elif self.etat == "fini":
            self.destroy()

    def _arreter(self) -> None:
        if self.etat != "envoi":  # pendant l'envoi, on ne saurait pas dire si le lot est parti
            self.destroy()

    def _envoyer(self) -> None:
        self.etat = "envoi"
        self.btn_arreter.state(["disabled"])
        lot, pages, rots = self.travaux[self.i]
        titre = self._titre_travail()
        self.btn_ok.state(["disabled"])
        self.btn_passer.state(["disabled"])
        self.v_consigne.set("Envoi du lot à l'imprimante…")

        def travail():
            avert = self.envoyer(pages, rots, titre)
            try:
                registre.enregistrer(lot.etiquettes)
            except Exception as exc:  # noqa: BLE001 — le lot est parti : ne pas proposer de le réimprimer
                avert = [*avert, f"Lot imprimé, mais registre QR non mis à jour : {exc}"]
            return avert
        fut = self.app._executor.submit(travail)

        def suivre() -> None:
            self._job = None
            if not fut.done():
                self._job = self.after(60, suivre)
                return
            exc = fut.exception()
            if exc:
                messagebox.showerror("Échec de l'impression", f"{lot.titre}\n\n{exc}\n\nCorrigez puis relancez ce lot. Si des étiquettes "
                                     "sont déjà sorties, elles seront imprimées de nouveau.", parent=self)
                self._demander()
                return
            self.faits.append(lot)
            self.app.ruban_charge = lot.cle
            self.app._sauver_session()
            self.avertissements += [a for a in fut.result() if a not in self.avertissements]
            self.etat = "attente"
            self.v_consigne.set("Impression en cours. Attendez l'arrêt de l'imprimante : ne changez pas encore le ruban.")
            self.btn_ok.configure(text="L'impression est terminée")
            self.btn_ok.state(["!disabled"])
            self.btn_arreter.state(["!disabled"])
            self._job = self.after(self.INTERVALLE_MS, attendre)

        def attendre() -> None:
            self._job = None
            if self.etat != "attente":
                return
            if impression.travail_en_attente(self.imprimante, titre) is not False:  # None : l'opérateur confirme lui-même
                self._job = self.after(self.INTERVALLE_MS, attendre)
            else:
                self._lot_termine()
        self._job = self.after(60, suivre)

    def _lot_termine(self) -> None:
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        self._suivant()

    def _passer(self) -> None:
        self.passes.append(self.lot)
        self._suivant()

    def _suivant(self) -> None:
        self.i += 1
        if self.i < len(self.travaux):
            self._demander()
            return
        self.etat = "fini"
        self.barre["value"] = len(self.travaux)
        self.v_etape.set("Terminé")
        self.v_titre.set("Tous les lots sont envoyés" if not self.passes else "Impression terminée")
        self.v_consigne.set(self._bilan())
        self.v_detail.set("\n\n".join(self.avertissements))
        self._peindre(None)
        self.btn_ok.configure(text="Fermer")
        self.btn_ok.state(["!disabled"])
        self.btn_passer.pack_forget()
        self.btn_arreter.pack_forget()
        self._appeler(fin=True)

    def _bilan(self) -> str:
        n = sum(lot.quantite for lot in self.faits) * self.copies
        texte = f"{len(self.faits)} lot(s) sur {len(self.travaux)} imprimé(s), {n} étiquette(s)."
        restants = [t[0] for t in self.travaux if t[0] not in self.faits]
        if restants:
            texte += " Non imprimé(s) : " + ", ".join(lot.titre for lot in restants) + "."
        return texte

    def destroy(self) -> None:
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        complet = len(self.faits) == len(self.travaux)
        try:
            self.app._statut(("✔ " if complet else "⚠ ") + self._bilan(), C_OK if complet else C_ERREUR)
        except tk.TclError:
            pass  # l'application se ferme
        super().destroy()
