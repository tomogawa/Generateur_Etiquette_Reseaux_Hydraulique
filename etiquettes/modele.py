"""Modèle de données : étiquette, pictogrammes GHS, référentiels couleur, catalogue."""
from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

# ---------------------------------------------------------------------------
# Emplacements (compatibles PyInstaller : les ressources sont dans _MEIPASS)
# ---------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    PKG_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "etiquettes"
else:
    PKG_DIR = Path(__file__).resolve().parent

ASSETS_DIR = PKG_DIR / "assets"
PICTOS_DIR = ASSETS_DIR / "pictos"
FONTS_DIR = ASSETS_DIR / "fonts"
DATA_DIR = PKG_DIR / "data"
FONT_BOLD = FONTS_DIR / "LiberationSans-Bold.ttf"
FONT_REGULAR = FONTS_DIR / "LiberationSans-Regular.ttf"
FONT_ITALIC = FONTS_DIR / "LiberationSans-Italic.ttf"
FONT_BOLD_ITALIC = FONTS_DIR / "LiberationSans-BoldItalic.ttf"

# Dossier utilisateur (réglages, catalogue personnel, référentiels surchargés)
USER_DIR = Path.home() / ".etiquettes_hydrauliques"

# ---------------------------------------------------------------------------
# Pictogrammes SGH / CLP (règlement CE 1272/2008)
# ---------------------------------------------------------------------------
PICTOS: dict[str, tuple[str, str]] = {
    # nom de fichier -> (code, libellé)
    "explosif": ("GHS01", "Explosif"),
    "inflammable": ("GHS02", "Inflammable"),
    "comburant": ("GHS03", "Comburant"),
    "gaz-sous-pression": ("GHS04", "Gaz sous pression"),
    "corrosif": ("GHS05", "Corrosif"),
    "toxique-aigu": ("GHS06", "Toxicité aiguë"),
    "nocif-irritant": ("GHS07", "Nocif / irritant"),
    "danger-grave-pour-la-sante": ("GHS08", "Danger grave pour la santé"),
    "dangereux-pour-environnement": ("GHS09", "Dangereux pour l'environnement"),
    # signaux d'équipements de lutte contre l'incendie (ISO 7010)
    "incendie-extincteur": ("F001", "Extincteur"),
    "incendie-ria": ("F002", "Robinet d'incendie armé (RIA)"),
    "incendie-echelle": ("F003", "Échelle d'incendie"),
    "incendie-materiel": ("F004", "Matériel de lutte contre l'incendie"),
    "incendie-alarme": ("F005", "Déclencheur manuel d'alarme incendie"),
    "incendie-telephone": ("F006", "Téléphone d'urgence incendie"),
}
PICTOS_INCENDIE = tuple(p for p in PICTOS if p.startswith("incendie-"))
_ALIAS_PICTOS = {
    "irritant": "nocif-irritant",
    "nocif": "nocif-irritant",
    "danger-pour-la-sante": "danger-grave-pour-la-sante",
    "sante": "danger-grave-pour-la-sante",
    "environnement": "dangereux-pour-environnement",
    "toxique": "toxique-aigu",
    "gaz": "gaz-sous-pression",
}

SENS = {
    "droite": "→  Vers la droite",
    "gauche": "←  Vers la gauche",
    "double": "↔  Double sens",
    "aucun": "▭  Sans flèche",
}
HAUTEURS_STD = [26, 38, 50, 75, 100]
RUBANS_MM = [26, 50, 100]  # hauteurs des rubans continus utilisés (mm)
TYPES = {
    "tuyauterie": "Repérage de tuyauterie",
    "qr": "Étiquette QR code (équipement, vanne, point de mesure…)",
}
QR_CONTENU_DEFAUT = "{id}"
ALIGNEMENTS = {"centre": "Centré", "gauche": "À gauche", "droite": "À droite"}
STYLES_FLECHE = {
    "separee": "Séparées",
    "integree": "Intégrée",
}


def _sans_accents(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


QUANTITE_MAX = 1000
LARGEUR_MAX_MM = 2000
_NOMS_RESERVES_WINDOWS = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                          *(f"LPT{i}" for i in range(1, 10))}


def nombre(valeur, libelle: str = "valeur") -> float:
    """Nombre saisi (« 38 », « 38,5 », « 38 mm ») -> float, avec un message d'erreur en français."""
    if isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
        v = float(valeur)
    else:
        texte = str(valeur).strip().lower().replace("mm", "").replace(",", ".").strip()
        try:
            v = float(texte)
        except ValueError:
            raise ValueError(f"Valeur invalide pour la {libelle} : « {valeur} » (nombre attendu).") from None
    if v != v or v in (float("inf"), float("-inf")):  # NaN / infini
        raise ValueError(f"Valeur invalide pour la {libelle} : « {valeur} ».")
    return v


def lire_ruban(valeur) -> int:
    """Hauteur de ruban saisie (« 50 », « 50 mm », « 50,0 ») -> 26, 50 ou 100 ; 0 si la case est vide."""
    if not str(valeur or "").strip():
        return 0
    v = nombre(valeur, "hauteur du ruban")
    if v not in RUBANS_MM:
        raise ValueError(f"Ruban inconnu : « {valeur} » (attendu : {', '.join(map(str, RUBANS_MM))} mm).")
    return int(v)


_FEMININS = {"blanche": "blanc", "verte": "vert", "bleue": "bleu", "grise": "gris", "noire": "noir", "violette": "violet",
             "claire": "clair", "foncee": "foncé", "fonce": "foncé", "argentee": "argent", "argente": "argent"}


def lire_couleur(valeur) -> str:
    """Couleur du ruban, écrite toujours de la même façon (« Verte », « VERT » -> « vert ») pour grouper les lots.

    Les couleurs connues sont dans ``referentiels.json`` ; une autre couleur est acceptée,
    sans ses accents (« doré » et « DORE » : même ruban).
    """
    mots = nettoyer_texte(valeur).lower().replace("-", " ").replace("_", " ").split()
    texte = " ".join(_FEMININS.get(_sans_accents(m), m) for m in mots)[:40]
    ref = charger_referentiels()
    connues = {_sans_accents(k): v for k, v in ref.get("couleurs_ruban_synonymes", {}).items()}
    connues.update({_sans_accents(c): c for c in ref.get("couleurs_ruban", {})})
    if _sans_accents(texte) in connues:
        return connues[_sans_accents(texte)]
    return " ".join(m if m == "foncé" else _sans_accents(m) for m in texte.split())


def nettoyer_texte(texte) -> str:
    """Supprime les caractères de contrôle (tabulation, retour chariot…) et les espaces superflus."""
    import unicodedata
    t = "" if texte is None else str(texte)
    t = "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") else c for c in t)
    return re.sub(r"[ \u00a0]{2,}", " ", t).strip()


_DEBUT_FORMULE = ("=", "+", "@", "\t", "\r")


def cellule_sure(valeur) -> str:
    """Neutralise l'injection de formules à l'ouverture d'un CSV dans Excel (« =HYPERLINK(...) »…).

    Les valeurs commençant par = + @ (ou - suivi d'autre chose qu'un chiffre/espace) sont préfixées
    d'une apostrophe, que ``cellule_lue`` retire à la relecture.
    """
    v = "" if valeur is None else str(valeur)
    if v.startswith(_DEBUT_FORMULE) or (v.startswith("-") and len(v) > 1 and not (v[1].isdigit() or v[1] in " -.")):
        return "'" + v
    return v


def cellule_lue(valeur: str) -> str:
    v = valeur or ""
    if v.startswith("'") and len(v) > 1 and cellule_sure(v[1:]) == v:
        return v[1:]
    return v


def normaliser_picto(valeur: str) -> str:
    """Accepte 'GHS05', 'ghs5', 'corrosif', 'Danger pour la santé'... -> nom canonique."""
    v = _sans_accents(valeur.strip().lower()).replace(" ", "-").replace("_", "-")
    if not v or v == "aucun":
        return ""
    m = re.fullmatch(r"(?:ghs|sgh)-?0?(\d)", v)
    if m:
        code = f"GHS0{m.group(1)}"
        for nom, (c, _) in PICTOS.items():
            if c == code:
                return nom
    m = re.fullmatch(r"f-?0{0,2}(\d)", v)
    if m:
        for nom, (c, _) in PICTOS.items():
            if c == f"F00{m.group(1)}":
                return nom
    if v in PICTOS:
        return v
    if v in _ALIAS_PICTOS:
        return _ALIAS_PICTOS[v]
    raise ValueError(f"Pictogramme inconnu : « {valeur} » (attendu : GHS01…GHS09, F001…F006 ou {', '.join(PICTOS)})")


# ---------------------------------------------------------------------------
# Étiquette
# ---------------------------------------------------------------------------
@dataclass
class Etiquette:
    nom: str
    formule: str = ""
    complement: str = ""
    groupe: str = "autre_liquide"
    pictos: list[str] = field(default_factory=list)
    sens: str = "droite"
    hauteur_mm: float = 50.0
    referentiel: str = "iso20560"
    largeur_min_mm: float = 0.0
    quantite: int = 1
    # --- QR code ---
    type: str = "tuyauterie"
    qr: bool = False              # ajoute un QR code à une étiquette de tuyauterie
    identifiant: str = ""         # identifiant unique (ex. RH-00012)
    qr_contenu: str = QR_CONTENU_DEFAUT  # modèle : {id} {nom} {formule} {complement}
    legende: str = ""             # texte affiché à côté du QR ( | = retour à la ligne)
    afficher_id: bool = False     # imprime l'identifiant en clair à côté du QR
    style_fleche: str = "separee"  # "separee" (triangles détachés) ou "integree"
    # --- Texte libre enrichi (remplace nom/formule/complément sur l'étiquette s'il est saisi) ---
    texte_libre: str = ""         # balisage : voir texte_riche.py ([gras] [italique] [souligne] [barre] [taille=N])
    alignement: str = "centre"    # "centre", "gauche" ou "droite"
    # --- Ruban continu à charger pour cette étiquette (sans effet sur le dessin) ---
    ruban_mm: int = 0             # 26, 50 ou 100 ; 0 = pas de ruban défini
    couleur: str = ""             # couleur du ruban

    @property
    def avec_qr(self) -> bool:
        return self.type == "qr" or bool(self.qr)

    def donnees_qr(self) -> str:
        """Texte encodé dans le QR (modèle résolu)."""
        modele = (self.qr_contenu or QR_CONTENU_DEFAUT).strip()
        valeurs = {"id": self.identifiant, "nom": self.nom, "formule": self.formule,
                   "complement": self.complement, "legende": self.legende.replace("|", " ")}
        for cle, val in valeurs.items():
            modele = modele.replace("{" + cle + "}", val)
        return modele

    def valider(self) -> "Etiquette":
        for champ in ("nom", "formule", "complement", "legende", "identifiant", "qr_contenu"):
            setattr(self, champ, nettoyer_texte(getattr(self, champ)))
        from .texte_riche import nettoyer as nettoyer_riche
        self.texte_libre = nettoyer_riche(self.texte_libre)
        self.ruban_mm = lire_ruban(self.ruban_mm)
        self.couleur = lire_couleur(self.couleur)
        if self.alignement not in ALIGNEMENTS:
            raise ValueError(f"Alignement inconnu : {self.alignement} (attendu : {', '.join(ALIGNEMENTS)})")
        if not self.nom and not self.texte_libre and self.type != "qr":  # une étiquette QR peut n'avoir aucun texte (QR seul)
            raise ValueError("Saisissez le nom du fluide ou un texte libre.")
        if self.sens not in SENS:
            raise ValueError(f"Sens inconnu : {self.sens} (attendu : {', '.join(SENS)})")
        self.hauteur_mm = nombre(self.hauteur_mm, "hauteur")
        if not 10 <= self.hauteur_mm <= 300:
            raise ValueError("La hauteur doit être comprise entre 10 et 300 mm.")
        self.largeur_min_mm = nombre(self.largeur_min_mm or 0, "largeur minimale")
        if not 0 <= self.largeur_min_mm <= LARGEUR_MAX_MM:
            raise ValueError(f"La largeur minimale doit être comprise entre 0 et {LARGEUR_MAX_MM} mm.")
        q = nombre(self.quantite, "quantité")
        if q != int(q) or not 1 <= q <= QUANTITE_MAX:
            raise ValueError(f"La quantité doit être un nombre entier de 1 à {QUANTITE_MAX}.")
        self.quantite = int(q)
        refs = charger_referentiels()
        if self.referentiel not in refs["referentiels"]:
            raise ValueError(f"Référentiel inconnu : {self.referentiel}")
        if self.groupe not in refs["groupes"]:
            raise ValueError(f"Groupe de fluide inconnu : {self.groupe}")
        vus = []
        for p in self.pictos:
            n = normaliser_picto(p)
            if n and n not in vus:
                vus.append(n)
        self.pictos = vus
        if self.style_fleche not in STYLES_FLECHE:
            raise ValueError(f"Style de flèche inconnu : {self.style_fleche} (attendu : {', '.join(STYLES_FLECHE)})")
        if self.type not in TYPES:
            raise ValueError(f"Type d'étiquette inconnu : {self.type} (attendu : {', '.join(TYPES)})")
        if isinstance(self.qr, str):
            self.qr = self.qr.strip().lower() in ("1", "oui", "o", "x", "true", "vrai", "yes")
        if isinstance(self.afficher_id, str):
            self.afficher_id = self.afficher_id.strip().lower() in ("1", "oui", "o", "x", "true", "vrai", "yes")
        if self.avec_qr:
            if not self.identifiant and "{id}" in (self.qr_contenu or QR_CONTENU_DEFAUT):
                raise ValueError("Identifiant QR manquant (cliquez sur « Nouvel ID » ou laissez l'attribution automatique).")
            if not self.donnees_qr():
                raise ValueError("Le contenu du QR code est vide.")
            if len(self.donnees_qr().encode("utf-8")) > 1200:
                raise ValueError("Contenu du QR trop long (1 200 octets max.) : utilisez une URL courte ou l'identifiant.")
        return self

    @property
    def texte_libre_brut(self) -> str:
        from .texte_riche import texte_brut
        return texte_brut(self.texte_libre) if self.texte_libre else ""

    @property
    def signature(self) -> str:
        """Ce qui distingue deux étiquettes portant le même identifiant (contrôle des doublons)."""
        libre = self.texte_libre_brut.replace("\n", " ")
        return " | ".join(x for x in (self.nom, libre, self.complement, self.legende) if x) or "(QR seul)"

    @property
    def libelle(self) -> str:
        premiere = next((l.strip() for l in self.texte_libre_brut.split("\n") if l.strip()), "")
        return self.nom or premiere or self.legende.replace("|", " ") or f"QR {self.identifiant}".strip()

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Etiquette":
        champs = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**champs)

    def nom_fichier(self) -> str:
        """Nom de fichier sûr (Windows/Linux) dérivé du nom du fluide."""
        base = _sans_accents(self.libelle or "QR")
        base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._") or "etiquette"
        base = base[:80].rstrip("._")
        if base.split(".")[0].upper() in _NOMS_RESERVES_WINDOWS:  # CON.pdf, PRN.pdf… sont refusés par Windows
            base += "_"
        return base


# ---------------------------------------------------------------------------
# Chargement des données (fichier utilisateur prioritaire)
# ---------------------------------------------------------------------------
def _fusionner(base: dict, perso: dict) -> dict:
    """Fusion récursive : la copie personnelle ne remplace que les clés qu'elle définit."""
    out = dict(base)
    for k, v in perso.items():
        out[k] = _fusionner(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


@lru_cache(maxsize=1)
def charger_referentiels() -> dict:
    """Référentiels livrés, surchargés par ``~/.etiquettes_hydrauliques/referentiels.json`` s'il existe.

    La surcharge est fusionnée (et non substituée) : une copie personnelle ancienne ou partielle
    ne peut pas faire disparaître un groupe ou un référentiel ajouté depuis.
    """
    base = json.loads((DATA_DIR / "referentiels.json").read_text(encoding="utf-8"))
    perso = USER_DIR / "referentiels.json"
    if perso.exists():
        try:
            base = _fusionner(base, json.loads(perso.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError) as exc:
            import warnings
            warnings.warn(f"Référentiels personnels ignorés ({perso}) : {exc}", stacklevel=2)
    return base


def couleur_groupe(referentiel: str, groupe: str) -> str:
    ref = charger_referentiels()["referentiels"][referentiel]
    c = ref.get("couleurs", {}).get(groupe)
    return c["couleur"] if c else "#FFFFFF"


def charger_catalogue() -> list[dict]:
    """Catalogue livré + catalogue personnel (relu seulement si un fichier a changé)."""
    fichiers = (DATA_DIR / "catalogue.json", USER_DIR / "catalogue_perso.json")
    cle = tuple(f.stat().st_mtime_ns if f.exists() else 0 for f in fichiers)
    return [dict(p) for p in _catalogue_cache(cle)]


@lru_cache(maxsize=4)
def _catalogue_cache(_cle: tuple) -> tuple:
    produits = {p["nom"].lower(): p for p in json.loads((DATA_DIR / "catalogue.json").read_text("utf-8"))["produits"]}
    perso = USER_DIR / "catalogue_perso.json"
    if perso.exists():
        try:
            for p in json.loads(perso.read_text("utf-8")).get("produits", []):
                produits[p["nom"].lower()] = p
        except (OSError, json.JSONDecodeError, KeyError, TypeError):
            pass
    return tuple(sorted(produits.values(), key=lambda p: _sans_accents(p["nom"]).lower()))


def ajouter_au_catalogue_perso(produit: dict) -> Path:
    USER_DIR.mkdir(parents=True, exist_ok=True)
    perso = USER_DIR / "catalogue_perso.json"
    data = {"produits": []}
    if perso.exists():
        try:
            data = json.loads(perso.read_text("utf-8"))
        except json.JSONDecodeError:
            pass
    data["produits"] = [p for p in data.get("produits", []) if p["nom"].lower() != produit["nom"].lower()]
    data["produits"].append(produit)
    perso.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return perso


def chercher_produit(nom: str) -> dict | None:
    cle = _sans_accents(nom or "").lower().strip()
    if not cle:
        return None
    produits = charger_catalogue()
    for p in produits:
        if _sans_accents(p["nom"]).lower() == cle:
            return p
    return next((p for p in produits if cle in (_sans_accents(a).lower() for a in p.get("alias", []))), None)


def couleur_ruban_habituelle(groupe: str, produit: dict | None = None) -> str:
    """Couleur de ruban d'un produit quand rien n'est précisé : violet pour la chimie, marron pour les
    solvants inflammables, vert pour les eaux,
    orange ou bleu pour les caloporteurs chauds ou froids, rouge pour l'incendie."""
    return lire_couleur((produit or {}).get("couleur")
                        or charger_referentiels().get("couleurs_ruban_groupes", {}).get(groupe, ""))


def etiquette_depuis_produit(produit: dict, **options) -> Etiquette:
    return Etiquette(
        nom=produit["nom"],
        formule=produit.get("formule", ""),
        groupe=produit.get("groupe", "autre_liquide"),
        pictos=list(produit.get("pictos", [])),
        **options,
    )
