"""Interface graphique (Tkinter/ttk) avec aperçu en direct et liste d'impression."""
from __future__ import annotations

import json
import os
import sys
import tkinter as tk
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import ImageTk

from . import __version__, registre
from .dialogues import DialogueEnregistre, DialogueImpression, Icones, ouvrir_dossier
from .lot import ecrire_csv, lire_csv
from .lots import organiser, titre_ruban
from .mise_en_page import couleur_texte, mettre_en_page
from .modele import (
    ALIGNEMENTS,
    ASSETS_DIR,
    HAUTEURS_STD,
    PICTOS,
    PICTOS_INCENDIE,
    RUBANS_MM,
    SENS,
    STYLES_FLECHE,
    USER_DIR,
    Etiquette,
    ajouter_au_catalogue_perso,
    charger_catalogue,
    charger_referentiels,
    couleur_groupe,
)
from .modele import couleur_ruban_habituelle, lire_couleur
from .modele import nombre as lire_nombre
from .pictos import picto
from .rendu_image import exporter_png, rendre_image
from .rendu_pdf import (
    MARGE_HB_DEFAUT,
    ecrire_pdf,
    hauteur_pour_ruban,
    pages_planche,
    pages_unitaires,
    resume_pages,
)
from .editeur_riche import EditeurRiche
from .ui_commun import CadreDefilant, InfoBulle, ouvrir

# Palette de l'interface
C_FOND = "#F3F4F6"
C_PANNEAU = "#FFFFFF"
C_ENTETE = "#1E293B"
C_ACCENT = "#0B5CAD"
C_ACCENT_ACTIF = "#094A8C"
C_TEXTE = "#111827"
C_DISCRET = "#6B7280"
C_OK = "#15803D"
C_ERREUR = "#B91C1C"

FICHIER_SESSION = USER_DIR / "session.json"
RUBAN_LIBRE = "Aucun (hauteur libre)"


def _version(texte) -> tuple:
    """« 2.10.0 » -> (2, 10, 0) : comparées comme du texte, 2.10 passerait avant 2.6."""
    return tuple(int(n) for n in str(texte or "0").split(".") if n.isdigit())


def _dossier_documents() -> Path:
    for d in (Path.home() / "Documents", Path.home() / "Mes documents", Path.home()):
        if d.exists():
            return d / "Etiquettes"
    return Path.home() / "Etiquettes"



class Application(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"Générateur d'étiquettes — Réseaux hydrauliques  v{__version__}")
        self._dimensionner_fenetre()
        self.configure(bg=C_FOND)
        self._icone()

        self.refs = charger_referentiels()
        self.catalogue = charger_catalogue()
        self.groupes = self.refs["groupes"]
        self.referentiels = self.refs["referentiels"]
        self.liste: list[Etiquette] = []
        self.index_edition: int | None = None
        self._en_edition: Etiquette | None = None  # la ligne modifiée, retrouvée si la liste est réorganisée
        self.dernier_fichier: Path | None = None
        self._apercu_job: str | None = None
        self._img_apercu = None
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._miniatures: dict[str, ImageTk.PhotoImage] = {}

        self.imprimante_preferee: str | None = None
        self._session_chargee = False
        self._styles()
        self.icones = Icones(self.px(18))
        self._variables()
        self._construire()
        self._charger_session()
        self._raccourcis()
        self.protocol("WM_DELETE_WINDOW", self._quitter)
        self.after(50, self._planifier_apercu)

    # ------------------------------------------------------------------ setup
    def _icone(self) -> None:
        ico = ASSETS_DIR / "icone.png"
        if ico.exists():
            try:
                self._ico = tk.PhotoImage(file=str(ico))
                self.iconphoto(True, self._ico)
            except tk.TclError:
                pass

    @property
    def echelle(self) -> float:
        """Facteur d'agrandissement de l'écran (1,0 à 100 % ; 1,25 / 1,5 avec la mise à l'échelle Windows)."""
        if not hasattr(self, "_echelle"):
            try:
                self._echelle = max(1.0, float(self.tk.call("tk", "scaling")) / (96 / 72))
            except (tk.TclError, ValueError):
                self._echelle = 1.0
        return self._echelle

    def px(self, n: float) -> int:
        """Taille en pixels « 100 % » convertie à l'échelle de l'écran."""
        return int(round(n * self.echelle))

    def _styles(self) -> None:
        s = ttk.Style(self)
        s.theme_use("clam")
        police = ("Segoe UI", 10) if sys.platform == "win32" else ("DejaVu Sans", 9)
        self.police_base = police
        self.option_add("*Font", police)
        s.configure(".", background=C_FOND, foreground=C_TEXTE, font=police, bordercolor="#D1D5DB")
        s.configure("TFrame", background=C_FOND)
        s.configure("Panneau.TFrame", background=C_PANNEAU)
        s.configure("TLabelframe", background=C_PANNEAU, bordercolor="#E5E7EB", relief="solid", borderwidth=1)
        s.configure("TLabelframe.Label", background=C_PANNEAU, foreground=C_ACCENT, font=(police[0], police[1] + 1, "bold"))
        s.configure("TLabel", background=C_PANNEAU)
        s.configure("Discret.TLabel", foreground=C_DISCRET, background=C_PANNEAU, font=(police[0], police[1] - 1))
        s.configure("Statut.TLabel", background="#E5E7EB", foreground=C_TEXTE, padding=(10, 4))
        s.configure("TCheckbutton", background=C_PANNEAU)
        s.configure("TRadiobutton", background=C_PANNEAU)
        s.configure("TButton", padding=(10, 5))
        s.configure("Outil.TButton", padding=(6, 3))
        s.configure("Accent.TButton", background=C_ACCENT, foreground="white", bordercolor=C_ACCENT,
                    font=(police[0], police[1], "bold"), padding=(14, 6))
        s.map("Accent.TButton", background=[("active", C_ACCENT_ACTIF), ("disabled", "#9CA3AF")])
        s.configure("Sens.Toolbutton", padding=(10, 4), background="#F9FAFB", font=(police[0], police[1] + 1))
        s.map("Sens.Toolbutton", background=[("selected", C_ACCENT), ("active", "#DBEAFE")],
              foreground=[("selected", "white")])
        s.configure("Picto.Toolbutton", padding=4, background=C_PANNEAU, font=(police[0], police[1] - 1))
        s.map("Picto.Toolbutton", background=[("selected", "#DBEAFE"), ("active", "#EFF6FF")],
              relief=[("selected", "solid")])
        s.configure("TNotebook", background=C_PANNEAU, borderwidth=0)
        s.configure("TNotebook.Tab", padding=(12, 4), background="#E5E7EB")
        s.map("TNotebook.Tab", background=[("selected", C_PANNEAU)], foreground=[("selected", C_ACCENT)])
        # Hauteur des lignes calculée depuis la police réelle : avec la mise à l'échelle Windows
        # (125 / 150 %), une hauteur fixe en pixels fait se chevaucher les lignes de la liste.
        import tkinter.font as tkfont
        interligne = tkfont.Font(self, font=police).metrics("linespace")
        s.configure("Treeview", rowheight=int(interligne * 1.5) + 2, background="white", fieldbackground="white",
                    foreground=C_TEXTE)
        s.configure("Treeview.Heading", foreground=C_TEXTE, padding=(4, self.px(3)))
        s.configure("Treeview.Heading", font=(police[0], police[1], "bold"), background="#E5E7EB")
        s.map("Treeview", background=[("selected", C_ACCENT)], foreground=[("selected", "white")])

    def _variables(self) -> None:
        self.v_catalogue = tk.StringVar()
        self.v_nom = tk.StringVar()
        self.v_formule = tk.StringVar()
        self.v_complement = tk.StringVar()
        self.v_groupe = tk.StringVar(value=self.groupes["autre_liquide"])
        self.v_ref = tk.StringVar(value=self.referentiels["iso20560"]["nom"])
        self.v_sens = tk.StringVar(value="droite")
        self.v_fleche = tk.StringVar(value=STYLES_FLECHE["separee"])
        self.v_hauteur = tk.StringVar(value="50")
        self.v_ruban = tk.StringVar(value=RUBAN_LIBRE)
        self.v_couleur = tk.StringVar()
        self._sens_avant = ""  # sens réglé avant un produit qui impose le sien
        self._couleur_auto = ""  # couleur posée par le dernier produit choisi, à remplacer au suivant
        self.ruban_charge: tuple | None = None  # (hauteur, couleur) du dernier lot imprimé
        self.v_largeur_min = tk.StringVar(value="0")
        self.v_quantite = tk.StringVar(value="1")
        self.v_pictos = {p: tk.BooleanVar(value=False) for p in PICTOS}
        self.v_type = tk.StringVar(value="tuyauterie")
        self.v_type.trace_add("write", lambda *_: self._maj_type())
        self.v_qr = tk.BooleanVar(value=False)
        self.v_id = tk.StringVar()
        self.v_qr_contenu = tk.StringVar(value="{id}")
        self.v_legende = tk.StringVar()
        self.v_afficher_id = tk.BooleanVar(value=False)
        self.v_texte_libre = tk.StringVar(value="")
        self.v_alignement = tk.StringVar(value=ALIGNEMENTS["centre"])
        # marges des étiquettes seules (PDF et impression) + réglages TSC
        self.v_marge_hb = tk.StringVar(value=f"{MARGE_HB_DEFAUT:g}")
        self.v_marge_gd = tk.StringVar(value="0")
        self.reglages_impression: dict = {}
        self.v_prefixe = tk.StringVar(value=registre.PREFIXE_DEFAUT)
        self.v_format = tk.StringVar(value="A4")
        self.v_orientation = tk.StringVar(value="Auto")
        self.v_mode = tk.StringVar(value="Planche")
        self.v_traits = tk.BooleanVar(value=True)
        self.v_optimiser = tk.BooleanVar(value=False)
        self.v_dossier = tk.StringVar(value=str(_dossier_documents()))
        self.v_statut = tk.StringVar(value="Prêt.")
        self.v_info = tk.StringVar()

        for v in (self.v_nom, self.v_formule, self.v_complement, self.v_groupe, self.v_ref, self.v_sens,
                  self.v_hauteur, self.v_largeur_min, self.v_fleche, *self.v_pictos.values(), self.v_type, self.v_qr, self.v_id,
                  self.v_qr_contenu, self.v_legende, self.v_afficher_id, self.v_texte_libre, self.v_alignement):
            v.trace_add("write", lambda *_: self._planifier_apercu())

    # ---------------------------------------------------------------- layout
    def _construire(self) -> None:
        entete = tk.Frame(self, bg=C_ENTETE, height=56)
        entete.pack(fill="x")
        self._titre = tk.Label(entete, text="Étiquettes de repérage des tuyauteries", bg=C_ENTETE, fg="white",
                               font=("Segoe UI", 15, "bold"))
        self._titre.pack(side="left", padx=18, pady=10)
        self._sous_titre = tk.Label(entete, text="ISO 20560-1  ·  NF X08-100  ·  Pictogrammes CLP", bg=C_ENTETE,
                                    fg="#94A3B8", font=("Segoe UI", 10))
        self._sous_titre.pack(side="left", pady=10)
        self._sous_titre_visible = True
        entete.bind("<Configure>", self._entete_adaptative)
        for cle, lib in (("qr", "▦  Étiquette QR code"), ("tuyauterie", "▶  Étiquette de tuyauterie")):
            ttk.Radiobutton(entete, text=lib, value=cle, variable=self.v_type, style="Sens.Toolbutton"
                            ).pack(side="right", padx=(0, 8) if cle == "tuyauterie" else (0, 16), pady=10)
        tk.Label(entete, text="Type :", bg=C_ENTETE, fg="white").pack(side="right", padx=(0, 8))

        statut = ttk.Frame(self, style="TFrame")
        statut.pack(fill="x", side="bottom")
        self.lbl_statut = ttk.Label(statut, textvariable=self.v_statut, style="Statut.TLabel", anchor="w")
        self.lbl_statut.pack(side="left", fill="x", expand=True)
        self.btn_ouvrir = ttk.Button(statut, text="Ouvrir le dernier fichier", command=self._ouvrir_dernier,
                                     state="disabled")
        self.btn_ouvrir.pack(side="right", padx=4, pady=2)
        self.btn_dossier = ttk.Button(statut, text="Ouvrir le dossier", command=self._ouvrir_dossier_dernier,
                                      state="disabled")
        self.btn_dossier.pack(side="right", pady=2)
        ttk.Button(statut, text="Dossier de sortie…", command=self._choisir_dossier).pack(side="right", padx=4, pady=2)

        pan = ttk.PanedWindow(self, orient="vertical")
        pan.pack(fill="both", expand=True, padx=10, pady=10)
        haut = ttk.Frame(pan)
        bas = ttk.Frame(pan)
        pan.add(haut, weight=3)
        pan.add(bas, weight=2)
        self._pan = pan

        haut.columnconfigure(1, weight=1)
        haut.rowconfigure(0, weight=1)
        # Formulaire dans un cadre défilant : toutes les options restent accessibles sur petit écran
        self.defil_form = CadreDefilant(haut, fond=C_FOND)
        self.defil_form.grid(row=0, column=0, sticky="nsw", padx=(0, 10))
        form = self.defil_form.interieur
        self._construire_formulaire(form)
        # la navigation au clavier (Tab) fait défiler jusqu'au champ actif
        self.bind_all("<FocusIn>", self._suivre_focus, add="+")
        self._construire_apercu(haut)
        self._construire_liste(bas)
        self._form = form
        self.after(80, self._ajuster_separateur)
        pan.bind("<Configure>", lambda _: self.after_idle(self._proteger_liste))

    def _dimensionner_fenetre(self) -> None:
        """Taille initiale adaptée à l'écran (portable 1366×768, mise à l'échelle Windows 125/150 %…)."""
        self.update_idletasks()
        ecran_l, ecran_h = self.winfo_screenwidth(), self.winfo_screenheight()
        l, h = min(self.px(1260), ecran_l - 40), min(self.px(940), ecran_h - 90)  # 90 px : barre des tâches
        self.geometry(f"{l}x{h}+{max(0, (ecran_l - l) // 2)}+{max(0, (ecran_h - h - 60) // 2)}")
        self.minsize(min(860, l), min(520, h))
        if ecran_h < 900 and sys.platform == "win32":
            try:
                self.state("zoomed")  # petit écran : plein écran (fenêtre agrandie)
            except tk.TclError:
                pass

    def _ajuster_separateur(self) -> None:
        """Répartit la hauteur : formulaire entier si possible, mais la liste garde toujours de la place.

        Au-delà, le formulaire défile (barre de défilement à droite du formulaire).
        """
        self.update_idletasks()
        total = self._pan.winfo_height()
        if total < 50:
            self.after(100, self._ajuster_separateur)
            return
        liste_min = self.px(190)  # barre d'outils de la liste + quelques lignes
        voulu = self._form.winfo_reqheight() + 4
        try:
            self._pan.sashpos(0, max(self.px(220), min(voulu, total - liste_min)))
        except tk.TclError:
            pass

    def _proteger_liste(self) -> None:
        """Après un redimensionnement, la liste d'impression ne doit jamais disparaître."""
        try:
            total, pos = self._pan.winfo_height(), self._pan.sashpos(0)
            mini = self.px(190)
            if total > self.px(300) and total - pos < mini:
                self._pan.sashpos(0, max(self.px(220), total - mini))
        except tk.TclError:
            pass

    def _suivre_focus(self, ev) -> None:
        w = ev.widget
        if isinstance(w, tk.Widget) and str(w).startswith(str(self.defil_form.interieur)):
            self.defil_form.voir(w)

    def _entete_adaptative(self, ev) -> None:
        # écran étroit : le sous-titre normatif est masqué pour laisser la place aux boutons de type
        # place nécessaire = titre + sous-titre + boutons de type (dépend de la police et de l'échelle)
        besoin = sum(w.winfo_reqwidth() + 24 for w in ev.widget.winfo_children())
        if not self._sous_titre_visible:
            besoin += self._sous_titre.winfo_reqwidth() + 24
        large = ev.width >= besoin
        if large != self._sous_titre_visible:
            if large:
                self._sous_titre.pack(side="left", pady=10, after=self._titre)
            else:
                self._sous_titre.pack_forget()
            self._sous_titre_visible = large

    def _champ(self, parent, ligne: int, libelle: str, widget: tk.Widget, aide: str | None = None) -> ttk.Label:
        lbl = ttk.Label(parent, text=libelle)
        lbl.grid(row=ligne, column=0, sticky="w", padx=(10, 6), pady=3)
        widget.grid(row=ligne, column=1, sticky="ew", padx=(0, 10), pady=3)
        if aide:
            InfoBulle(widget, aide)
        return lbl

    def _construire_formulaire(self, parent) -> None:
        # --- Contenu ---
        f = ttk.LabelFrame(parent, text=" Contenu ", padding=(4, 6))
        f.pack(fill="x")
        f.columnconfigure(1, weight=1)
        self.cb_catalogue = ttk.Combobox(f, textvariable=self.v_catalogue, width=34,
                                         values=[p["nom"] for p in self.catalogue])
        self.cb_catalogue.bind("<<ComboboxSelected>>", lambda _: self._appliquer_produit())
        self.cb_catalogue.bind("<KeyRelease>", self._filtrer_catalogue)
        self.cb_catalogue.bind("<Return>", lambda _: self._appliquer_produit(premier=True))
        self._champ(f, 0, "Catalogue", self.cb_catalogue, "Tapez pour filtrer, Entrée pour appliquer.\n"
                    "Remplit nom, formule, groupe et pictogrammes.")
        self.e_nom = ttk.Entry(f, textvariable=self.v_nom)
        self.lbl_nom = self._champ(f, 1, "Nom du fluide *", self.e_nom)
        self._champ(f, 2, "Formule", ttk.Entry(f, textvariable=self.v_formule),
                    "Indices automatiques : H2SO4 → H₂SO₄, Al2(SO4)3\nExposant : SO4^2-")
        self._champ(f, 3, "Complément", ttk.Entry(f, textvariable=self.v_complement),
                    "Concentration, repère de ligne, pression, température…\nex. 96 % — L-101 — PN10")
        cadre_g = ttk.Frame(f, style="Panneau.TFrame")
        cadre_g.columnconfigure(0, weight=1)
        ttk.Combobox(cadre_g, textvariable=self.v_groupe, state="readonly",
                     values=list(self.groupes.values())).grid(row=0, column=0, sticky="ew")
        self.pastille = tk.Canvas(cadre_g, width=self.px(22), height=self.px(22), highlightthickness=0, bg=C_PANNEAU)
        self.pastille.grid(row=0, column=1, padx=(6, 0))
        self._champ(f, 4, "Groupe de fluide", cadre_g, "Détermine la couleur de fond selon le référentiel choisi.")

        # --- Présentation ---
        p = ttk.LabelFrame(parent, text=" Présentation ", padding=(4, 6))
        p.pack(fill="x", pady=(8, 0))
        p.columnconfigure(1, weight=1)
        self._champ(p, 0, "Référentiel", ttk.Combobox(p, textvariable=self.v_ref, state="readonly",
                                                      values=[r["nom"] for r in self.referentiels.values()]))
        sens = ttk.Frame(p, style="Panneau.TFrame")
        self.btns_sens = []
        for i, (cle, lib) in enumerate(SENS.items()):
            b = ttk.Radiobutton(sens, text=lib.split()[0], value=cle, variable=self.v_sens, style="Sens.Toolbutton", width=3)
            self.btns_sens.append(b)
            b.grid(row=0, column=i, padx=(0, 4))
            InfoBulle(b, lib.split(maxsplit=1)[1])
        self.cb_fleche = ttk.Combobox(sens, textvariable=self.v_fleche, state="readonly", width=12,
                                      values=list(STYLES_FLECHE.values()))
        self.cb_fleche.grid(row=0, column=len(SENS), padx=(6, 0))
        InfoBulle(self.cb_fleche, "Style de flèche :\n• Flèches séparées : triangles détachés du corps\n"
                                  "• Pointe intégrée : la pointe prolonge le corps")
        self._champ(p, 1, "Sens d'écoulement", sens)
        dims = ttk.Frame(p, style="Panneau.TFrame")
        cb_h = ttk.Combobox(dims, textvariable=self.v_hauteur, values=[str(h) for h in HAUTEURS_STD], width=6)
        cb_h.pack(side="left")
        ttk.Label(dims, text=" mm    larg. min").pack(side="left")
        ttk.Spinbox(dims, textvariable=self.v_largeur_min, from_=0, to=1000, increment=5, width=6).pack(side="left", padx=4)
        ttk.Label(dims, text="mm    Qté").pack(side="left")
        ttk.Spinbox(dims, textvariable=self.v_quantite, from_=1, to=500, width=4).pack(side="left", padx=4)
        self._champ(p, 2, "Hauteur", dims, "Hauteur de l'étiquette (10 à 300 mm).\n"
                    "Largeur min. : impose une zone d'identification minimale (0 = automatique).")

        rub = ttk.Frame(p, style="Panneau.TFrame")
        cb_r = ttk.Combobox(rub, textvariable=self.v_ruban, state="readonly", width=20,
                            values=[RUBAN_LIBRE, *(f"{r} mm" for r in RUBANS_MM)])
        cb_r.bind("<<ComboboxSelected>>", lambda _: self._choisir_ruban())
        cb_r.pack(side="left")
        ttk.Label(rub, text="  couleur").pack(side="left")
        ttk.Combobox(rub, textvariable=self.v_couleur, width=11,
                     values=["", *charger_referentiels().get("couleurs_ruban", {})]).pack(side="left", padx=4)
        self._champ(p, 3, "Hauteur du ruban", rub, "Ruban continu à charger pour cette étiquette : hauteur et couleur.\n"
                    "La hauteur règle la taille de l'étiquette ; la longueur est calculée automatiquement.\n"
                    "La liste est regroupée par ruban : l'impression s'arrête à chaque changement.")
        for v in (self.v_ref, self.v_marge_hb):  # le contour et les marges changent la place disponible
            v.trace_add("write", lambda *_: self._hauteur_du_ruban())

        # --- Pictogrammes ---
        self.onglets = ttk.Notebook(parent)
        self.onglets.pack(fill="x", pady=(8, 0))
        g = ttk.Frame(self.onglets, style="Panneau.TFrame", padding=(6, 6))
        self.onglets.add(g, text="Pictogrammes")
        q = ttk.Frame(self.onglets, style="Panneau.TFrame", padding=(4, 6))
        self.onglets.add(q, text="QR code")
        self._construire_onglet_qr(q)
        tl = ttk.Frame(self.onglets, style="Panneau.TFrame", padding=(6, 6))
        self.onglets.add(tl, text="Texte libre")
        self._construire_onglet_texte(tl)
        g_inc = ttk.LabelFrame(g, text=" Équipements incendie (ISO 7010) ", padding=2)
        g_inc.grid(row=3, column=0, columnspan=5, sticky="w", pady=(6, 0))
        for i, (nom, (code, lib)) in enumerate(PICTOS.items()):
            self._miniatures[nom] = ImageTk.PhotoImage(picto(nom, self.px(34)))
            incendie = nom in PICTOS_INCENDIE
            b = ttk.Checkbutton(g_inc if incendie else g, image=self._miniatures[nom], text=code, compound="top",
                                variable=self.v_pictos[nom], style="Picto.Toolbutton")
            k = PICTOS_INCENDIE.index(nom) if incendie else i
            b.grid(row=k // 5, column=k % 5, padx=2, pady=2)
            InfoBulle(b, f"{code} — {lib}")
        ttk.Label(g, text="Vérifiez toujours la section 2 de la FDS du produit.", style="Discret.TLabel"
                  ).grid(row=2, column=0, columnspan=5, sticky="w", pady=(4, 0))

        # --- Actions ---
        a = ttk.Frame(parent)
        a.pack(fill="x", pady=(10, 0))
        b = ttk.Button(a, text=" Enregistrer en PDF…", image=self.icones.disque_clair, compound="left",
                       style="Accent.TButton", command=lambda: self._exporter_unique("pdf"))
        b.pack(side="left")
        InfoBulle(b, "Enregistre cette étiquette dans un fichier PDF vectoriel\n(format de page = étiquette + marges, 5 mm en haut et en bas par défaut)  —  Ctrl+S")
        b = ttk.Button(a, text=" PNG…", image=self.icones.image, compound="left",
                       command=lambda: self._exporter_unique("png"))
        b.pack(side="left", padx=4)
        InfoBulle(b, "Enregistre cette étiquette en image PNG 300 dpi")
        b = ttk.Button(a, text=" Imprimer…", image=self.icones.imprimante, compound="left",
                       command=lambda: self.ouvrir_impression("courante"))
        b.pack(side="left")
        InfoBulle(b, "Envoie directement à l'imprimante, au format de page calculé, en taille réelle  —  Ctrl+P")
        a = ttk.Frame(parent)
        a.pack(fill="x", pady=(6, 0))
        self.btn_ajouter = ttk.Button(a, text="Ajouter à la liste  ⤓", command=self._ajouter_ou_maj)
        self.btn_ajouter.pack(side="left")
        self.btn_annuler = ttk.Button(a, text="Annuler", command=self._annuler_edition)
        b = ttk.Button(a, text="☆", width=3, command=self._enregistrer_catalogue)
        b.pack(side="right")
        InfoBulle(b, "Enregistrer ce produit dans mon catalogue personnel")

    def _construire_onglet_qr(self, q) -> None:
        q.columnconfigure(1, weight=1)
        haut = ttk.Frame(q, style="Panneau.TFrame")
        haut.grid(row=0, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 4))
        self.chk_qr = ttk.Checkbutton(haut, text="Ajouter à la tuyauterie", variable=self.v_qr)
        self.chk_qr.pack(side="left")
        InfoBulle(self.chk_qr, "Ajoute un QR code à l'étiquette de tuyauterie\n(pour une étiquette QR seule : Type → Étiquette QR code)")
        cadre_id = ttk.Frame(q, style="Panneau.TFrame")
        cadre_id.columnconfigure(0, weight=1)
        ttk.Entry(cadre_id, textvariable=self.v_id).grid(row=0, column=0, sticky="ew")
        b = ttk.Button(cadre_id, text="Nouvel ID", style="Outil.TButton", command=self._nouvel_id)
        b.grid(row=0, column=1, padx=(4, 0))
        InfoBulle(b, "Réserve le prochain identifiant libre dans le registre")
        ttk.Entry(cadre_id, textvariable=self.v_prefixe, width=6).grid(row=0, column=2, padx=(4, 0))
        self._champ(q, 1, "Identifiant", cadre_id, "Identifiant unique. Laissez vide : il sera attribué\n"
                    "automatiquement (préfixe à droite, ex. RH- → RH-00001).")
        self._champ(q, 2, "Contenu du QR", ttk.Entry(q, textvariable=self.v_qr_contenu),
                    "Texte encodé dans le QR. Variables : {id} {nom} {formule} {complement}\n"
                    "ex. https://gmao.monsite.fr/equipement/{id}")
        self._champ(q, 3, "Légende", ttk.Entry(q, textvariable=self.v_legende),
                    "Texte affiché à côté du QR (facultatif). « | » force un retour à la ligne.\n"
                    "Vide : rien n'est imprimé à côté du QR (QR seul).")
        b = ttk.Checkbutton(q, text="Imprimer l'identifiant en clair à côté du QR", variable=self.v_afficher_id)
        b.grid(row=4, column=1, sticky="w", pady=(2, 0))
        InfoBulle(b, "Décoché : l'identifiant est seulement encodé dans le QR, pas écrit.")
        bas = haut
        b = ttk.Button(bas, text="Registre…", style="Outil.TButton", command=self._exporter_registre)
        b.pack(side="right")
        InfoBulle(b, "Exporter la liste de tous les identifiants attribués (CSV), pour import en GMAO")
        b = ttk.Button(bas, text="Créer une série…", style="Outil.TButton", command=self._serie_qr)
        b.pack(side="right", padx=4)
        InfoBulle(b, "Ajoute N étiquettes identiques à la liste,\nchacune avec son propre identifiant unique")

    def _construire_onglet_texte(self, parent) -> None:
        self.editeur = EditeurRiche(parent, police_base=self.police_base, infobulle=InfoBulle,
                                    au_changement=self._texte_libre_change)
        self.editeur.pack(fill="both", expand=True)
        bas = ttk.Frame(parent, style="Panneau.TFrame")
        bas.pack(fill="x", pady=(4, 0))
        ttk.Label(bas, text="Alignement :").pack(side="left")
        ttk.Combobox(bas, textvariable=self.v_alignement, values=list(ALIGNEMENTS.values()), state="readonly",
                     width=10).pack(side="left", padx=4)
        b = ttk.Button(bas, text="Vider", style="Outil.TButton", command=lambda: (self.editeur.charger(""),
                                                                                self.v_texte_libre.set("")))
        b.pack(side="right")
        ttk.Label(parent, text="Remplace le nom, la formule et le complément sur l'étiquette. "
                               "Entrée = nouvelle ligne.", style="Discret.TLabel", wraplength=self.px(420)
                  ).pack(anchor="w", pady=(4, 0))

    def _texte_libre_change(self, balisage: str) -> None:
        if balisage != self.v_texte_libre.get():
            self.v_texte_libre.set(balisage)
        try:
            self.onglets.tab(2, text="Texte libre ●" if balisage.strip() else "Texte libre")
        except tk.TclError:
            pass

    def _maj_type(self) -> None:
        qr_seul = self.v_type.get() == "qr"
        self.lbl_nom.configure(text="Désignation" if qr_seul else "Nom du fluide *")
        for b in self.btns_sens:
            b.state(["disabled"] if qr_seul else ["!disabled"])
        self.cb_fleche.configure(state="disabled" if qr_seul else "readonly")
        self.chk_qr.state(["disabled"] if qr_seul else ["!disabled"])
        if qr_seul:
            self.onglets.select(1)

    def _nouvel_id(self) -> None:
        exclus = {e.identifiant for e in self.liste}
        ident = registre.reserver(1, self.v_prefixe.get(), self.v_nom.get().strip(), exclus)[0]
        self.v_id.set(ident)
        self._statut(f"Identifiant {ident} réservé dans le registre.", C_OK)

    def _assurer_identifiant(self) -> None:
        avec_qr = self.v_type.get() == "qr" or self.v_qr.get()
        if avec_qr and not self.v_id.get().strip() and "{id}" in (self.v_qr_contenu.get() or "{id}"):
            self._nouvel_id()

    def _verifier_conflits(self, e: Etiquette, index_ignore: int | None = None) -> bool:
        """True si on peut continuer (pas de conflit, ou l'utilisateur confirme)."""
        if not e.avec_qr or not e.identifiant:
            return True
        msgs = []
        for i, autre in enumerate(self.liste):
            if i != index_ignore and autre.avec_qr and autre.identifiant == e.identifiant and autre.nom != e.nom:
                msgs.append(f"La ligne {i + 1} (« {autre.nom} ») utilise déjà {e.identifiant}.")
                break
        c = registre.conflit(e)
        if c:
            msgs.append(c)
        if not msgs:
            return True
        return messagebox.askyesno("Identifiant déjà utilisé", "\n".join(msgs) + "\n\nContinuer quand même ?",
                                   icon="warning", parent=self)

    def _serie_qr(self) -> None:
        if not (self.v_type.get() == "qr" or self.v_qr.get()):
            self.v_type.set("qr")
        n = simpledialog.askinteger("Série d'étiquettes QR", "Nombre d'étiquettes à créer\n"
                                    "(chacune reçoit un identifiant unique) :", parent=self, minvalue=1, maxvalue=1000)
        if not n:
            return
        try:
            self.v_id.set("PROVISOIRE")
            modele = self._lire_formulaire()
        except ValueError as exc:
            messagebox.showwarning("Saisie incomplète", str(exc), parent=self)
            return
        finally:
            self.v_id.set("")
        ids = registre.reserver(n, self.v_prefixe.get(), modele.nom, {e.identifiant for e in self.liste})
        debut = len(self.liste)
        for ident in ids:
            e = Etiquette.from_dict(modele.to_dict())
            e.identifiant, e.quantite = ident, 1
            self.liste.append(e)
        self._rafraichir_liste(len(self.liste) - 1)
        self._statut(f"{n} étiquette(s) ajoutée(s) : {ids[0]} → {ids[-1]} (lignes {debut + 1} à {len(self.liste)}).", C_OK)

    def _exporter_registre(self) -> None:
        chemin = filedialog.asksaveasfilename(parent=self, defaultextension=".csv", initialdir=self.v_dossier.get(),
                                              initialfile="registre_qr.csv", filetypes=[("CSV", "*.csv")])
        if chemin:
            registre.exporter_csv(chemin)
            self._statut(f"Registre exporté : {chemin}", C_OK)

    def _construire_apercu(self, parent) -> None:
        f = ttk.LabelFrame(parent, text=" Aperçu (identique au PDF) ", padding=6)
        f.grid(row=0, column=1, sticky="nsew")
        f.rowconfigure(0, weight=1)
        f.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(f, bg="#E5E7EB", highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.canvas.bind("<Configure>", lambda _: self._planifier_apercu())
        self.lbl_info = ttk.Label(f, textvariable=self.v_info, style="Discret.TLabel", anchor="w", justify="left",
                                  wraplength=600)
        self.lbl_info.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        f.bind("<Configure>", lambda ev: self.lbl_info.configure(wraplength=max(200, ev.width - 20)))

    def _construire_liste(self, parent) -> None:
        f = ttk.LabelFrame(parent, text=" Liste d'impression ", padding=6)
        f.pack(fill="both", expand=True)
        barre = ttk.Frame(f, style="Panneau.TFrame")
        barre.pack(fill="x", pady=(0, 6))
        for txt, cmd, bulle in [
            ("Importer CSV…", self._importer_csv, "Colonnes : nom ou produit ; formule ; complement ; groupe ;\n"
                                                   "pictos ; sens ; hauteur ; quantite ; referentiel ; ruban ; couleur\n"
                                                   "ruban (26, 50 ou 100) et couleur : le ruban à charger."),
            ("Exporter CSV…", self._exporter_csv, "Enregistre la liste (ouvrable dans Excel)"),
            ("Dupliquer", self._dupliquer, None), ("Supprimer", self._supprimer, "Touche Suppr"),
            ("▲", lambda: self._deplacer(-1), "Monter"), ("▼", lambda: self._deplacer(1), "Descendre"),
            ("Vider", self._vider, None),
            ("Appliquer le ruban", self._appliquer_ruban, "Donne aux lignes sélectionnées la hauteur et la couleur de ruban\n"
                                                          "choisies dans le formulaire"),
        ]:
            b = ttk.Button(barre, text=txt, command=cmd, style="Outil.TButton", width=2 if len(txt) == 1 else len(txt))
            b.pack(side="left", padx=(0, 4))
            if bulle:
                InfoBulle(b, bulle)

        barre2 = ttk.Frame(f, style="Panneau.TFrame")
        barre2.pack(fill="x", pady=(0, 6))
        self.btn_generer = ttk.Button(barre2, text=" Enregistrer la liste en PDF…", image=self.icones.disque_clair,
                                      compound="left", style="Accent.TButton", command=self._generer_lot)
        self.btn_generer.pack(side="right")
        InfoBulle(self.btn_generer, "Enregistre toute la liste dans un PDF avec la mise en page choisie  —  Ctrl+Maj+S")
        b = ttk.Button(barre2, text=" Imprimer la liste…", image=self.icones.imprimante, compound="left",
                       command=lambda: self.ouvrir_impression("liste"))
        b.pack(side="right", padx=6)
        InfoBulle(b, "Envoie toute la liste à l'imprimante  —  Ctrl+Maj+P")
        ttk.Label(barre2, text="Mise en page :").pack(side="left", padx=(2, 6))
        opts = ttk.Frame(barre2, style="Panneau.TFrame")
        opts.pack(side="left")
        ttk.Combobox(opts, textvariable=self.v_mode, values=["Planche", "Une par page"], state="readonly", width=12
                     ).pack(side="left", padx=2)
        ttk.Combobox(opts, textvariable=self.v_format, values=["A4", "A3"], state="readonly", width=4).pack(side="left", padx=2)
        ttk.Combobox(opts, textvariable=self.v_orientation, values=["Auto", "Portrait", "Paysage"], state="readonly",
                     width=8).pack(side="left", padx=2)
        ttk.Checkbutton(opts, text="Traits de coupe", variable=self.v_traits).pack(side="left", padx=4)
        b = ttk.Checkbutton(opts, text="Optimiser", variable=self.v_optimiser)
        b.pack(side="left")
        InfoBulle(b, "Réordonne les étiquettes pour économiser du papier")

        colonnes = [("nom", "Fluide / désignation", 200), ("formule", "Formule", 90), ("complement", "Complément", 160),
                    ("groupe", "Groupe", 140), ("pictos", "Pictos", 140), ("sens", "Sens", 50),
                    ("hauteur", "H (mm)", 60), ("quantite", "Qté", 45), ("ruban", "Ruban", 60), ("couleur", "Couleur", 80),
                    ("ident", "ID QR", 95), ("ref", "Référentiel", 90)]
        cadre = ttk.Frame(f, style="Panneau.TFrame")
        cadre.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(cadre, columns=[c[0] for c in colonnes], show="headings", selectmode="extended")
        for cle, titre, larg in colonnes:
            self.tree.heading(cle, text=titre)
            self.tree.column(cle, width=self.px(larg), anchor="center" if larg < 70 else "w",
                             stretch=cle in ("nom", "complement"))
        sb = ttk.Scrollbar(cadre, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.tag_configure("lot_pair", background="#EAF2FD")  # un lot sur deux : on voit où le ruban change
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda _: self._editer_selection())
        self.tree.bind("<Delete>", lambda _: self._supprimer())
        self.v_compteur = tk.StringVar()
        ttk.Label(f, textvariable=self.v_compteur, style="Discret.TLabel").pack(anchor="w", pady=(4, 0))

    def _raccourcis(self) -> None:
        self.bind("<Control-s>", lambda _: self._exporter_unique("pdf"))
        self.bind("<Control-S>", lambda _: self._generer_lot())          # Ctrl+Maj+S
        self.bind("<Control-Return>", lambda _: self._ajouter_ou_maj())
        self.bind("<Control-p>", lambda _: self.ouvrir_impression("courante"))
        self.bind("<Control-P>", lambda _: self.ouvrir_impression("liste"))  # Ctrl+Maj+P
        self.bind("<Escape>", lambda _: self._annuler_edition())

    # ------------------------------------------------------------------- ruban continu
    def ruban_mm(self) -> float:
        """Hauteur du ruban continu choisi (0 = aucun)."""
        try:
            return float(self.v_ruban.get().replace("mm", "").strip())
        except ValueError:
            return 0.0

    def _hauteur_du_ruban(self, referentiel: str | None = None) -> float | None:
        """Hauteur d'étiquette remplissant le ruban ; sans ``referentiel``, l'applique au formulaire."""
        if not self.ruban_mm():
            return None
        try:
            h = hauteur_pour_ruban(self.ruban_mm(), self.marges()[0], referentiel or self._cle_ref())
        except ValueError as exc:  # marges trop grandes pour ce ruban
            self._statut(f"⚠ {exc}", C_ERREUR)
            return None
        if referentiel is None:
            self.v_hauteur.set(f"{h:g}")
        return h

    def _regler_impression_ruban(self) -> None:
        """Largeur du rouleau et rotation de la fenêtre Imprimer, selon le ruban choisi."""
        ruban = self.ruban_mm()
        r = dict(self.reglages_impression)
        r.update({"largeur_support_mm": ruban, "rotation": "oui" if ruban else "auto"})
        if ruban:
            r.update({"adapter_rouleau": True, "support": "continu"})
        self.reglages_impression = r

    def _choisir_ruban(self) -> None:
        self._regler_impression_ruban()
        ruban = self.ruban_mm()
        if ruban:
            h = self._hauteur_du_ruban()
            if h:
                self._statut(f"Ruban de {ruban:g} mm : hauteur d'étiquette {h:g} mm, longueur calculée.", C_OK)
                sans = [e for e in self.liste if not e.ruban_mm] if self.index_edition is None else []
                if sans and messagebox.askyesno(
                        "Hauteur du ruban", f"{len(sans)} ligne(s) de la liste n'ont pas de ruban défini.\n\n"
                        f"Les préparer pour ce ruban de {ruban:g} mm ?", parent=self):
                    self._mettre_sur_ruban(sans)
        self._sauver_session()

    def _mettre_sur_ruban(self, etiquettes: list[Etiquette]) -> bool:
        """Donne à ces lignes le ruban et la couleur du formulaire, et la hauteur qui remplit ce ruban."""
        hauteurs = {ref: self._hauteur_du_ruban(ref) for ref in {e.referentiel for e in etiquettes}}
        if self.ruban_mm() and not all(hauteurs.values()):
            return False  # marges trop grandes : message déjà affiché, aucune ligne changée
        for e in etiquettes:
            e.ruban_mm, e.couleur = int(self.ruban_mm()), lire_couleur(self.v_couleur.get())
            e.hauteur_mm = hauteurs[e.referentiel] or e.hauteur_mm
        self._rafraichir_liste()
        return True

    def _appliquer_ruban(self) -> None:
        sel = [self.liste[i] for i in self._selection()]
        if not sel:
            messagebox.showinfo("Appliquer le ruban", "Sélectionnez une ou plusieurs lignes de la liste, puis choisissez la "
                                "hauteur et la couleur du ruban dans le formulaire.", parent=self)
            return
        if self._mettre_sur_ruban(sel):
            self._statut(f"{len(sel)} ligne(s) : {titre_ruban(self.ruban_mm(), lire_couleur(self.v_couleur.get()))}.", C_OK)

    def synchroniser_ruban(self) -> None:
        """Après la fenêtre Imprimer : le choix du ruban suit la largeur de rouleau et la rotation utilisées."""
        r = self.reglages_impression
        larg = float(r.get("largeur_support_mm") or 0)
        ruban = larg if larg in RUBANS_MM and r.get("rotation") == "oui" else 0
        if ruban != self.ruban_mm():
            self.v_ruban.set(f"{ruban:g} mm" if ruban else RUBAN_LIBRE)
            self._hauteur_du_ruban()

    # --------------------------------------------------------------- form <-> model
    def _cle_groupe(self) -> str:
        return next((k for k, v in self.groupes.items() if v == self.v_groupe.get()), "autre_liquide")

    def _cle_ref(self) -> str:
        return next((k for k, v in self.referentiels.items() if v["nom"] == self.v_ref.get()), "iso20560")

    def _lire_formulaire(self, brouillon: bool = False) -> Etiquette:
        libelles = {str(self.v_hauteur): "hauteur", str(self.v_largeur_min): "largeur minimale",
                    str(self.v_quantite): "quantité"}

        def nombre(v: tk.StringVar, defaut: float) -> float:
            try:
                return lire_nombre(v.get(), libelles.get(str(v), "valeur"))
            except ValueError:
                if brouillon:
                    return defaut
                raise

        e = Etiquette(
            nom=self.v_nom.get().strip() or ("Nom du fluide" if brouillon and self.v_type.get() != "qr"
                                             and not self.v_texte_libre.get().strip() else ""),
            formule=self.v_formule.get(),
            complement=self.v_complement.get(),
            groupe=self._cle_groupe(),
            pictos=[p for p, v in self.v_pictos.items() if v.get()],
            sens=self.v_sens.get(),
            hauteur_mm=nombre(self.v_hauteur, 50),
            referentiel=self._cle_ref(),
            largeur_min_mm=nombre(self.v_largeur_min, 0),
            quantite=int(nombre(self.v_quantite, 1)),
            type=self.v_type.get(),
            qr=self.v_qr.get(),
            identifiant=self.v_id.get().strip(),
            qr_contenu=self.v_qr_contenu.get().strip() or "{id}",
            legende=self.v_legende.get(),
            afficher_id=self.v_afficher_id.get(),
            style_fleche=next((k for k, v in STYLES_FLECHE.items() if v == self.v_fleche.get()), "separee"),
            texte_libre=self.v_texte_libre.get(),
            alignement=next((k for k, v in ALIGNEMENTS.items() if v == self.v_alignement.get()), "centre"),
            ruban_mm=int(self.ruban_mm()),
            couleur=self.v_couleur.get(),
        )
        if brouillon:
            e.hauteur_mm = min(300.0, max(10.0, e.hauteur_mm))
            if e.avec_qr and not e.identifiant:
                e.identifiant = f"{registre.nettoyer_prefixe(self.v_prefixe.get())}?????"
            if self.v_type.get() == "qr" and not self.v_nom.get().strip():
                e.nom = ""  # QR seul : rien d'autre n'est affiché
        return e.valider()

    def _remplir_formulaire(self, e: Etiquette) -> None:
        self.v_nom.set(e.nom)
        self.v_formule.set(e.formule)
        self.v_complement.set(e.complement)
        self.v_groupe.set(self.groupes.get(e.groupe, self.groupes["autre_liquide"]))
        if e.ruban_mm != self.ruban_mm():  # sinon, garder une largeur de rouleau réglée à la main
            self.v_ruban.set(f"{e.ruban_mm} mm" if e.ruban_mm else RUBAN_LIBRE)
            self._regler_impression_ruban()
        self.v_couleur.set(e.couleur)
        self.v_ref.set(self.referentiels[e.referentiel]["nom"])
        self.v_sens.set(e.sens)
        self.v_hauteur.set(f"{e.hauteur_mm:g}")
        self.v_largeur_min.set(f"{e.largeur_min_mm:g}")
        self.v_quantite.set(str(e.quantite))
        for p, v in self.v_pictos.items():
            v.set(p in e.pictos)
        self.v_type.set(e.type)
        self.v_qr.set(bool(e.qr))
        self.v_id.set(e.identifiant)
        self.v_qr_contenu.set(e.qr_contenu or "{id}")
        self.v_legende.set(e.legende)
        self.v_afficher_id.set(bool(e.afficher_id))
        self.v_fleche.set(STYLES_FLECHE.get(e.style_fleche, STYLES_FLECHE["separee"]))
        self.v_alignement.set(ALIGNEMENTS.get(e.alignement, ALIGNEMENTS["centre"]))
        self.editeur.charger(e.texte_libre)
        self.v_texte_libre.set(e.texte_libre)

    def _filtrer_catalogue(self, ev) -> None:
        if ev.keysym in ("Return", "Up", "Down", "Escape"):
            return
        t = self.v_catalogue.get().lower()
        self.cb_catalogue["values"] = [p["nom"] for p in self.catalogue if t in p["nom"].lower()
                                       or t in p.get("formule", "").lower()
                                       or any(t in a.lower() for a in p.get("alias", []))]

    def _appliquer_produit(self, premier: bool = False) -> None:
        nom = self.v_catalogue.get()
        prod = next((p for p in self.catalogue if p["nom"] == nom), None)
        if prod is None and premier and self.cb_catalogue["values"]:
            prod = next(p for p in self.catalogue if p["nom"] == self.cb_catalogue["values"][0])
            self.v_catalogue.set(prod["nom"])
        if not prod:
            return
        self.v_nom.set(prod["nom"])
        self.v_formule.set(prod.get("formule", ""))
        self.v_complement.set("")
        self.v_id.set("")  # nouveau produit = nouvelle étiquette = nouvel identifiant
        if self.v_texte_libre.get():  # le texte libre remplacerait le nom du produit choisi
            self.editeur.charger("")
            self.v_texte_libre.set("")
        self.v_groupe.set(self.groupes.get(prod.get("groupe", "autre_liquide"), self.groupes["autre_liquide"]))
        for p, v in self.v_pictos.items():
            v.set(p in prod.get("pictos", []))
        if prod.get("sens"):  # équipement (extincteur…) : pas de flèche ; le sens revient au produit suivant
            self._sens_avant = self._sens_avant or self.v_sens.get()
            self.v_sens.set(prod["sens"])
        elif self._sens_avant:
            if self.v_sens.get() == "aucun":  # pas changé à la main entre-temps
                self.v_sens.set(self._sens_avant)
            self._sens_avant = ""
        couleur = couleur_ruban_habituelle(prod.get("groupe", "autre_liquide"), prod)
        if couleur or self.v_couleur.get() == self._couleur_auto:
            self.v_couleur.set(couleur)
            self._couleur_auto = couleur
        self.cb_catalogue["values"] = [p["nom"] for p in self.catalogue]
        self._statut(f"Produit « {prod['nom']} » appliqué. Vérifiez les pictogrammes avec la FDS.")
        self.e_nom.focus_set()

    # ------------------------------------------------------------------- aperçu
    def _planifier_apercu(self) -> None:
        if self._apercu_job:
            self.after_cancel(self._apercu_job)
        self._apercu_job = self.after(120, self._maj_apercu)

    def _maj_apercu(self) -> None:
        self._apercu_job = None
        try:
            e = self._lire_formulaire(brouillon=True)
        except ValueError as exc:
            self.v_info.set(f"⚠ {exc}")
            return
        fond = couleur_groupe(e.referentiel, e.groupe)
        self.pastille.delete("all")
        self.pastille.create_rectangle(2, 2, self.px(22) - 2, self.px(22) - 2, fill=fond, outline="#374151")

        r = mettre_en_page(e)
        cw, ch = max(50, self.canvas.winfo_width()), max(50, self.canvas.winfo_height())
        k = min((cw - 40) / (r.largeur + 4), (ch - 40) / (r.hauteur + 4), 10.0)
        img = rendre_image(r, k, marge_mm=2, fond=None)
        self._img_apercu = ImageTk.PhotoImage(img)
        self.canvas.delete("all")
        self.canvas.create_image(cw / 2, ch / 2, image=self._img_apercu)
        if not self.v_nom.get().strip() and self.v_type.get() != "qr" and not self.v_texte_libre.get():
            self.canvas.create_text(cw / 2, ch - 14, text="Saisissez un nom de fluide ou choisissez un produit du catalogue",
                                    fill=C_DISCRET)

        ref = self.referentiels[e.referentiel]
        c = ref.get("couleurs", {}).get(e.groupe)
        coul = f"fond {c['ref']}" if c else "fond blanc"
        txt = "texte noir" if couleur_texte(fond) == "#000000" else "texte blanc"
        info = (f"Dimensions : {r.largeur:.0f} × {r.hauteur:.0f} mm   ·   {coul}, {txt}   ·   "
                f"{len(e.pictos)} pictogramme(s)   ·   {ref['nom']}")
        if e.texte_libre:
            info += "\nTexte libre utilisé à la place du nom, de la formule et du complément."
        for a in r.avertissements:
            info += f"\n⚠ {a}"
        if e.avec_qr:
            info += f"\nQR : « {e.donnees_qr()} »" + ("" if self.v_id.get().strip() else
                                                       "   (identifiant attribué automatiquement à l'ajout/export)")
        if r.largeur > 277:
            info += ("\n⚠ Trop longue pour une planche A4 — " +
                     ("utilisez A3." if r.largeur <= 400 else "réduisez la hauteur ou imprimez « une par page »."))
        self.v_info.set(info)

    # -------------------------------------------------------------------- liste
    def _rafraichir_liste(self, selection: int | None = None) -> None:
        """Range la liste par ruban puis l'affiche ; ``selection`` suit sa ligne si elle change de place."""
        choisie = self.liste[selection] if selection is not None and 0 <= selection < len(self.liste) else None
        lots = organiser(self.liste)
        self.liste[:] = [e for lot in lots for e in lot.etiquettes]
        selection = next((i for i, e in enumerate(self.liste) if e is choisie), None)
        if self.index_edition is not None:
            self.index_edition = next((i for i, e in enumerate(self.liste) if e is self._en_edition), None)
            if self.index_edition is None:  # ligne supprimée entre-temps
                self._annuler_edition()
            else:
                self.btn_ajouter.configure(text=f"Mettre à jour la ligne {self.index_edition + 1}")
        rang_lot = {lot.cle: i for i, lot in enumerate(lots)}
        self.tree.delete(*self.tree.get_children())
        for i, e in enumerate(self.liste):
            self.tree.insert("", "end", iid=str(i), values=(
                e.libelle if (e.nom or e.texte_libre) else f"(QR seul) {e.legende.replace('|', ' ')}".strip(), e.formule, e.complement, self.groupes.get(e.groupe, e.groupe),
                " ".join(PICTOS[p][0] for p in e.pictos), ("▦ QR" if e.type == "qr" else {"droite": "→", "gauche": "←", "double": "↔", "aucun": "—"}[e.sens]),
                f"{e.hauteur_mm:g}", e.quantite, f"{e.ruban_mm} mm" if e.ruban_mm else "—", e.couleur or "—",
                e.identifiant if e.avec_qr else "", e.referentiel),
                tags=("lot_pair",) if rang_lot[e.ruban_mm, e.couleur] % 2 else ())
        if selection is not None and 0 <= selection < len(self.liste):
            self.tree.selection_set(str(selection))
            self.tree.see(str(selection))
        if self._session_chargee:
            self._sauver_session()  # sauvegarde automatique à chaque modification de la liste
        n = sum(e.quantite for e in self.liste)
        self.v_compteur.set(f"{len(self.liste)} ligne(s) — {n} étiquette(s) à imprimer"
                            + (f" en {len(lots)} lots (un par ruban)" if len(lots) > 1 else "") +
                            "   ·   double-clic pour modifier une ligne")

    def _ajouter_ou_maj(self) -> None:
        self._assurer_identifiant()
        try:
            e = self._lire_formulaire()
        except ValueError as exc:
            messagebox.showwarning("Saisie incomplète", str(exc), parent=self)
            return
        if not self._verifier_conflits(e, self.index_edition):
            return
        if self.index_edition is not None:
            self.liste[self.index_edition] = self._en_edition = e
            idx = self.index_edition
            self._annuler_edition()
            self._statut(f"« {e.libelle} » mis à jour.", C_OK)
        else:
            self.liste.append(e)
            idx = len(self.liste) - 1
            msg = f"« {e.libelle} » ajouté à la liste."
            if e.avec_qr:
                msg += f" QR {e.identifiant} — l'identifiant suivant sera attribué automatiquement."
                self.v_id.set("")  # évite de réutiliser par erreur le même identifiant
            self._statut(msg, C_OK)
        self._rafraichir_liste(idx)

    def _selection(self) -> list[int]:
        return sorted(int(i) for i in self.tree.selection())

    def _editer_selection(self) -> None:
        sel = self._selection()
        if not sel:
            return
        self.index_edition = sel[0]
        self._en_edition = self.liste[sel[0]]
        self._remplir_formulaire(self.liste[sel[0]])
        self.btn_ajouter.configure(text=f"Mettre à jour la ligne {sel[0] + 1}")
        self.btn_annuler.pack(side="left", padx=4)
        self._statut("Mode modification : Échap pour annuler.")

    def _annuler_edition(self) -> None:
        self.index_edition = self._en_edition = None
        self.btn_ajouter.configure(text="Ajouter à la liste  ⤓")
        self.btn_annuler.pack_forget()

    def _dupliquer(self) -> None:
        for i in reversed(self._selection()):
            self.liste.insert(i + 1, Etiquette.from_dict(self.liste[i].to_dict()))
        self._rafraichir_liste()

    def _supprimer(self) -> None:
        sel = self._selection()
        for i in reversed(sel):
            del self.liste[i]
        self._annuler_edition()
        self._rafraichir_liste(min(sel[0], len(self.liste) - 1) if sel and self.liste else None)

    def _deplacer(self, d: int) -> None:
        sel = self._selection()
        if len(sel) != 1:
            return
        i, j = sel[0], sel[0] + d
        if 0 <= j < len(self.liste):
            if (self.liste[i].ruban_mm, self.liste[i].couleur) != (self.liste[j].ruban_mm, self.liste[j].couleur):
                self._statut("La liste est rangée par ruban : une ligne se déplace seulement parmi celles du même ruban.")
                return
            self.liste[i], self.liste[j] = self.liste[j], self.liste[i]
            self._rafraichir_liste(j)

    def _vider(self) -> None:
        if self.liste and messagebox.askyesno("Vider la liste", "Supprimer toutes les lignes ?", parent=self):
            self.liste.clear()
            self._annuler_edition()
            self._rafraichir_liste()

    def _importer_csv(self) -> None:
        chemin = filedialog.askopenfilename(parent=self, title="Importer un CSV",
                                            filetypes=[("CSV", "*.csv"), ("Tous", "*.*")])
        if not chemin:
            return
        defauts = {"referentiel": self._cle_ref(), "sens": self.v_sens.get(), "hauteur_mm": self.v_hauteur.get() or 50,
                    "ruban": self.ruban_mm()}
        defauts["qr_contenu"] = self.v_qr_contenu.get().strip() or "{id}"
        try:
            defauts["marge_hb"] = self.marges()[0]
            etqs, erreurs = lire_csv(chemin, defauts, prefixe_auto=self.v_prefixe.get())
        except (OSError, ValueError) as exc:
            messagebox.showerror("Import impossible", str(exc), parent=self)
            return
        self.liste.extend(etqs)
        self._rafraichir_liste()
        if erreurs:
            messagebox.showwarning("Import partiel", f"{len(etqs)} ligne(s) importée(s), {len(erreurs)} ignorée(s) :\n\n"
                                   + "\n".join(erreurs[:15]) + ("\n…" if len(erreurs) > 15 else ""), parent=self)
        n = len(organiser(etqs))
        connues = charger_referentiels().get("couleurs_ruban", {})
        inconnues = sorted({e.couleur for e in etqs if e.couleur and e.couleur not in connues})
        self._statut(f"{len(etqs)} ligne(s) importée(s) depuis {Path(chemin).name}."
                     + (f" {n} rubans différents : l'impression se fera en lots." if n > 1 else "")
                     + (f" ⚠ Couleur de ruban hors catalogue : {', '.join(inconnues)}." if inconnues else ""),
                     C_ERREUR if erreurs or inconnues else C_OK)

    def _exporter_csv(self) -> None:
        if not self.liste:
            return
        chemin = filedialog.asksaveasfilename(parent=self, defaultextension=".csv", initialdir=self.v_dossier.get(),
                                              initialfile="liste_etiquettes.csv", filetypes=[("CSV", "*.csv")])
        if chemin:
            ecrire_csv(self.liste, chemin)
            self._statut(f"Liste enregistrée : {chemin}", C_OK)

    def _enregistrer_catalogue(self) -> None:
        try:
            e = self._lire_formulaire()
        except ValueError as exc:
            messagebox.showwarning("Saisie incomplète", str(exc), parent=self)
            return
        chemin = ajouter_au_catalogue_perso({"nom": e.nom, "formule": e.formule, "groupe": e.groupe, "pictos": e.pictos})
        self.catalogue = charger_catalogue()
        self.cb_catalogue["values"] = [p["nom"] for p in self.catalogue]
        self._statut(f"« {e.nom} » enregistré dans le catalogue personnel ({chemin}).", C_OK)

    # ------------------------------------------------------------------ exports
    def _dossier_sortie(self) -> Path:
        d = Path(self.v_dossier.get())
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _choisir_dossier(self) -> None:
        d = filedialog.askdirectory(parent=self, initialdir=self.v_dossier.get(), title="Dossier de sortie")
        if d:
            self.v_dossier.set(d)
            self._statut(f"Dossier de sortie : {d}")

    def _exporter_unique(self, fmt: str) -> None:
        self._assurer_identifiant()
        try:
            e = self._lire_formulaire()
        except ValueError as exc:
            messagebox.showwarning("Saisie incomplète", str(exc), parent=self)
            return
        if not self._verifier_conflits(e):
            return
        chemin = filedialog.asksaveasfilename(
            parent=self, initialdir=str(self._dossier_sortie()), initialfile=f"{e.nom_fichier()}.{fmt}",
            defaultextension=f".{fmt}", filetypes=[(fmt.upper(), f"*.{fmt}")])
        if not chemin:
            return
        e.quantite = 1
        self.memoriser_dossier(chemin)
        r = mettre_en_page(e)
        if fmt == "png":
            details = f"Image PNG 300 dpi — étiquette {r.largeur:.0f} × {r.hauteur:.0f} mm"
            self._en_tache(lambda: (exporter_png(r, chemin, dpi=300), registre.enregistrer([e]))[0],
                           "Enregistrement PNG", apres=lambda p: self.confirmer_enregistrement(p, details, "courante"))
        else:
            pages = pages_unitaires([e], *self.marges())
            self._en_tache(lambda: (ecrire_pdf(pages, chemin, e.nom), registre.enregistrer([e]))[0],
                           "Enregistrement PDF",
                           apres=lambda p: self.confirmer_enregistrement(p, f"PDF vectoriel — {resume_pages(pages)}",
                                                                         "courante"))

    def _generer_lot(self) -> None:
        if not self.liste:
            messagebox.showinfo("Liste vide", "Ajoutez des étiquettes à la liste (Ctrl+Entrée) ou importez un CSV.",
                                parent=self)
            return
        if not self.confirmer_doublons(self.liste):
            return
        unitaire = self.v_mode.get() == "Une par page"
        chemin = filedialog.asksaveasfilename(
            parent=self, initialdir=str(self._dossier_sortie()), defaultextension=".pdf",
            initialfile="etiquettes_unitaires.pdf" if unitaire else "planche_etiquettes.pdf", filetypes=[("PDF", "*.pdf")])
        if not chemin:
            return
        liste = [Etiquette.from_dict(e.to_dict()) for e in self.liste]  # copie isolée du thread
        try:
            if unitaire:
                pages = pages_unitaires(liste, *self.marges())
            else:
                paysage = {"Auto": None, "Portrait": False, "Paysage": True}[self.v_orientation.get()]
                pages = pages_planche(liste, self.v_format.get(), paysage, traits_coupe=self.v_traits.get(),
                                      optimiser=self.v_optimiser.get())
        except ValueError as exc:
            messagebox.showerror("Mise en page impossible", str(exc), parent=self)
            return
        self.memoriser_dossier(chemin)
        titre = f"{sum(e.quantite for e in liste)} étiquettes"
        self._en_tache(lambda: (ecrire_pdf(pages, chemin, titre), registre.enregistrer(liste))[0],
                       "Enregistrement de la liste",
                       apres=lambda p: self.confirmer_enregistrement(p, f"PDF vectoriel — {resume_pages(pages)}", "liste"))

    def _en_tache(self, travail, libelle: str, apres=None) -> None:
        """Exécute ``travail`` hors du thread graphique, puis met à jour l'interface (sans appel Tk dans le thread)."""
        self.btn_generer.state(["disabled"])
        self._statut(f"{libelle} en cours…")
        self.configure(cursor="watch")
        fut: Future = self._executor.submit(travail)

        def verifier() -> None:
            if not fut.done():
                self.after(40, verifier)
                return
            self.configure(cursor="")
            self.btn_generer.state(["!disabled"])
            exc = fut.exception()
            if exc:
                self._statut(f"Échec : {exc}", C_ERREUR)
                messagebox.showerror("Erreur", str(exc), parent=self)
                return
            if apres:
                apres(fut.result())
                return
            self.dernier_fichier = Path(fut.result())
            self.btn_ouvrir.configure(state="normal")
            self.btn_dossier.configure(state="normal")
            self._statut(f"✔ {libelle} terminée : {self.dernier_fichier}", C_OK)

        self.after(40, verifier)

    # ------------------------------------------------------- sorties (fichier / imprimante)
    def etiquette_pour_sortie(self, apercu: bool = False) -> Etiquette:
        """Étiquette du formulaire ; hors aperçu, l'identifiant QR définitif est attribué."""
        if apercu:
            return self._lire_formulaire(brouillon=True)
        self._assurer_identifiant()
        return self._lire_formulaire()

    def confirmer_doublons(self, etiquettes: list[Etiquette], parent=None) -> bool:
        dbl = registre.doublons(etiquettes)
        return not dbl or messagebox.askyesno(
            "Identifiants QR en double", "Ces identifiants sont utilisés par plusieurs étiquettes différentes :\n"
            + ", ".join(dbl[:20]) + "\n\nContinuer quand même ?", icon="warning", parent=parent or self)

    def marges(self) -> tuple[float, float]:
        """(haut/bas, gauche/droite) en mm pour les étiquettes seules."""
        def lire(v, d):
            try:
                return max(0.0, float(v.get().replace(",", ".")))
            except ValueError:
                return d
        return lire(self.v_marge_hb, MARGE_HB_DEFAUT), lire(self.v_marge_gd, 0.0)

    def memoriser_dossier(self, chemin: str | Path) -> None:
        self.v_dossier.set(str(Path(chemin).parent))

    def ouvrir_impression(self, source: str = "courante") -> None:
        if source == "liste" and not self.liste:
            messagebox.showinfo("Liste vide", "La liste d'impression est vide : ajoutez des étiquettes "
                                "(Ctrl+Entrée) ou imprimez l'étiquette en cours.", parent=self)
            return
        DialogueImpression(self, source)

    def confirmer_enregistrement(self, chemin, details: str, source: str) -> None:
        self.dernier_fichier = Path(chemin)
        self.btn_ouvrir.configure(state="normal")
        self.btn_dossier.configure(state="normal")
        self._statut(f"✔ Enregistré : {self.dernier_fichier}", C_OK)
        DialogueEnregistre(self, self.dernier_fichier, details, imprimer=lambda: self.ouvrir_impression(source))

    def _ouvrir_dossier_dernier(self) -> None:
        if self.dernier_fichier:
            try:
                ouvrir_dossier(self.dernier_fichier)
            except OSError as exc:
                messagebox.showerror("Erreur", str(exc), parent=self)

    def _ouvrir_dernier(self) -> None:
        if self.dernier_fichier and self.dernier_fichier.exists():
            try:
                ouvrir(self.dernier_fichier)
            except OSError as exc:
                messagebox.showerror("Erreur", f"Impossible d'ouvrir le fichier :\n{exc}", parent=self)

    def _statut(self, texte: str, couleur: str = C_TEXTE) -> None:
        self.v_statut.set(texte)
        self.lbl_statut.configure(foreground=couleur)

    # ------------------------------------------------------------------ session
    def _charger_session(self) -> None:
        try:
            s = json.loads(FICHIER_SESSION.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            self._session_chargee = True
            self._rafraichir_liste()
            return
        reglages = s.get("reglages", {})
        for cle, var in (("format", self.v_format), ("orientation", self.v_orientation), ("mode", self.v_mode),
                         ("dossier", self.v_dossier), ("hauteur", self.v_hauteur), ("sens", self.v_sens),
                         ("prefixe", self.v_prefixe), ("qr_contenu", self.v_qr_contenu),
                         ("marge_hb", self.v_marge_hb), ("marge_gd", self.v_marge_gd), ("fleche", self.v_fleche),
                         ("couleur", self.v_couleur)):
            if reglages.get(cle):
                var.set(reglages[cle])
        if str(reglages.get("marge_hb", "")).strip() in ("3", "3.0") and _version(s.get("version")) < (2, 6):
            self.v_marge_hb.set(f"{MARGE_HB_DEFAUT:g}")  # ancien défaut (3 mm, traits rognés) -> nouveau défaut
        if reglages.get("referentiel") in self.referentiels:
            self.v_ref.set(self.referentiels[reglages["referentiel"]]["nom"])
        self.v_traits.set(reglages.get("traits", True))
        self.imprimante_preferee = reglages.get("imprimante")
        self.ruban_charge = tuple(reglages.get("ruban_charge") or ()) or None
        self.reglages_impression = reglages.get("impression") or {}
        self.synchroniser_ruban()
        self.v_optimiser.set(reglages.get("optimiser", False))
        ignorees = 0
        for d in s.get("liste", []):
            try:
                self.liste.append(Etiquette.from_dict(d).valider())
            except (ValueError, TypeError):
                ignorees += 1
        self._session_chargee = True
        self._rafraichir_liste()
        if self.liste or ignorees:
            msg = f"Session restaurée : {len(self.liste)} ligne(s) dans la liste."
            if ignorees:
                msg += f" {ignorees} ligne(s) invalide(s) ignorée(s)."
            self._statut(msg, C_ERREUR if ignorees else C_TEXTE)

    def _sauver_session(self) -> None:
        """Écriture atomique de la session (liste + réglages) : rien n'est perdu en cas de plantage."""
        try:
            USER_DIR.mkdir(parents=True, exist_ok=True)
            tmp = FICHIER_SESSION.with_suffix(".tmp")
            tmp.write_text(json.dumps({
                "version": __version__,
                "reglages": {"format": self.v_format.get(), "orientation": self.v_orientation.get(),
                             "mode": self.v_mode.get(), "dossier": self.v_dossier.get(), "hauteur": self.v_hauteur.get(),
                             "sens": self.v_sens.get(), "referentiel": self._cle_ref(), "traits": self.v_traits.get(),
                             "optimiser": self.v_optimiser.get(), "prefixe": self.v_prefixe.get(),
                             "qr_contenu": self.v_qr_contenu.get(), "imprimante": self.imprimante_preferee,
                             "marge_hb": self.v_marge_hb.get(), "marge_gd": self.v_marge_gd.get(),
                             "fleche": self.v_fleche.get(), "couleur": self.v_couleur.get(),
                             "ruban_charge": self.ruban_charge,
                             "impression": self.reglages_impression},
                "liste": [e.to_dict() for e in self.liste],
            }, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, FICHIER_SESSION)
        except OSError:
            pass

    def _quitter(self) -> None:
        self._sauver_session()
        self._executor.shutdown(wait=False)
        self.destroy()

def main() -> None:
    if sys.platform == "win32":  # rendu net sur écrans haute résolution
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    Application().mainloop()


if __name__ == "__main__":
    main()
