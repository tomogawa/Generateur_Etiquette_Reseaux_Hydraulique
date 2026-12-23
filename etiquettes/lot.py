"""Import / export CSV pour la génération par lot.

Colonnes reconnues (en-tête obligatoire, ordre libre, séparateur ; ou , détecté) :

    nom ; formule ; complement ; groupe ; pictos ; sens ; hauteur ; quantite ; referentiel
    type ; qr ; identifiant ; qr_contenu ; legende          (colonnes QR, facultatives)

- ``ruban`` : hauteur du ruban continu, 26, 50 ou 100 (mm). La ``hauteur`` vide est alors celle qui remplit
  ce ruban. ``couleur`` : couleur de ce ruban ; vide = couleur
  habituelle de la famille (``couleurs_ruban_groupes``). Un même fichier peut mélanger les rubans : l'impression les
  regroupe en lots (voir ``lots.py``).
- ``produit`` peut remplacer ``nom`` : les champs vides sont alors complétés
  depuis le catalogue (formule, groupe, pictos).
- ``pictos`` : codes ou noms séparés par | , ou espace (ex. ``GHS05|GHS07``).
- ``type`` : ``tuyauterie`` (défaut) ou ``qr`` ; ``qr`` : oui/non pour ajouter un QR à une tuyauterie.
- ``identifiant`` vide sur une ligne avec QR : un identifiant unique est attribué automatiquement.
- ``texte_libre`` : texte enrichi remplaçant nom/formule ([gras] [italique] [souligne] [barre] [taille=N]) ;
  sauts de ligne par Alt+Entrée dans Excel ou « \\n ». ``alignement`` : centre, gauche ou droite.
- ``fleche`` : ``separee`` (triangles détachés, défaut) ou ``integree`` (pointe intégrée).
- ``afficher_id`` : oui = identifiant écrit en clair à côté du QR (sinon seuls les textes saisis apparaissent).
- ``qr_contenu`` : modèle du texte encodé, ex. ``https://gmao.site.fr/eq/{id}`` (défaut : ``{id}``).
- Encodage UTF-8 (avec ou sans BOM) ou Windows-1252 (Excel français).
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from .modele import (
    PICTOS,
    Etiquette,
    cellule_lue,
    cellule_sure,
    charger_referentiels,
    chercher_produit,
    couleur_ruban_habituelle,
    lire_ruban,
    nombre,
)

ID_PROVISOIRE = "__a_attribuer__"

COLONNES = ["nom", "formule", "complement", "groupe", "pictos", "sens", "hauteur", "quantite", "referentiel",
            "type", "qr", "identifiant", "qr_contenu", "legende", "afficher_id", "fleche", "texte_libre", "alignement", "ruban",
            "couleur"]
_ALIAS = {"produit": "produit", "fluide": "nom", "complément": "complement", "quantité": "quantite",
          "hauteur_mm": "hauteur", "ruban_mm": "ruban", "hauteur_ruban": "ruban", "hauteur du ruban": "ruban",
          "couleur_ruban": "couleur", "couleur du ruban": "couleur",
          "référentiel": "referentiel", "direction": "sens", "qte": "quantite",
          "texte": "texte_libre", "texte libre": "texte_libre", "id": "identifiant", "légende": "legende", "contenu_qr": "qr_contenu", "url": "qr_contenu"}


def _lire_texte(chemin: Path) -> str:
    brut = chemin.read_bytes()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return brut.decode(enc)
        except UnicodeDecodeError:
            continue
    return brut.decode("latin-1")


def detecter_separateur(texte: str) -> str:
    """Séparateur d'après la ligne d'en-tête (; , ou tabulation), « ; » par défaut (Excel français).

    Plus fiable que ``csv.Sniffer``, qui se trompe sur les valeurs commençant par une apostrophe.
    """
    entete = texte.lstrip("\ufeff").splitlines()[0] if texte.strip() else ""
    comptes = {sep: entete.count(sep) for sep in (";", "\t", ",")}
    meilleur = max(comptes, key=comptes.get)
    return meilleur if comptes[meilleur] else ";"


def _lignes(chemin: str | Path) -> list[tuple[int, dict]]:
    """Lignes non vides du fichier : (numéro, valeurs par nom de colonne normalisé)."""
    texte = _lire_texte(Path(chemin))
    lignes = []
    for num, ligne in enumerate(csv.DictReader(io.StringIO(texte), delimiter=detecter_separateur(texte)), start=2):
        row = {}
        for k, v in ligne.items():
            if k is None:
                continue
            cle = k.strip().lower()
            row[_ALIAS.get(cle, cle)] = cellule_lue((v or "").strip())
        if any(v for k, v in row.items() if k not in ("ruban", "couleur")):  # un ruban recopié seul ne fait pas une étiquette
            lignes.append((num, row))
    return lignes


def _compter_rubans(lignes: list[tuple[int, dict]]) -> dict[int, int]:
    comptes: dict[int, int] = {}
    for _, row in lignes:
        try:
            r = lire_ruban(row.get("ruban"))
        except ValueError:
            continue  # signalé ligne par ligne à la lecture
        if r:
            comptes[r] = comptes.get(r, 0) + 1
    return dict(sorted(comptes.items()))


def rubans_du_csv(chemin: str | Path) -> dict[int, int]:
    """Rubans demandés par le fichier -> nombre de lignes. Vide si la colonne ``ruban`` est absente ou vide."""
    return _compter_rubans(_lignes(chemin))


def lire_csv(chemin: str | Path, defauts: dict | None = None,
             prefixe_auto: str | None = "RH-", ruban: int | None = None) -> tuple[list[Etiquette], list[str]]:
    """Retourne (étiquettes valides, erreurs « ligne N : message »).

    ``prefixe_auto`` : préfixe des identifiants attribués aux lignes QR sans identifiant
    (``None`` = pas d'attribution, ces lignes sont alors en erreur).
    ``ruban`` : ne garder que les lignes de ce ruban ; il vaut pour toutes si le fichier n'en indique aucun.
    ``defauts["ruban"]`` : ruban des lignes d'un fichier qui n'en indique aucun.
    ``defauts["marge_hb"]`` : marge haut/bas (mm) déduite du ruban pour calculer la hauteur.
    """
    from .rendu_pdf import MARGE_HB_DEFAUT, hauteur_pour_ruban
    defauts = defauts or {}
    lignes = _lignes(chemin)
    rubans = _compter_rubans(lignes)
    commun = next(iter(rubans)) if len(rubans) == 1 else 0 if rubans else (ruban or int(defauts.get("ruban") or 0))
    hauteurs: dict[tuple, float] = {}
    etiquettes, erreurs, sans_id = [], [], []
    for num, row in lignes:
        try:
            r = lire_ruban(row.get("ruban")) or commun
            if not r and rubans:
                raise ValueError("Ruban manquant : le fichier mélange plusieurs rubans, indiquez 26, 50 ou 100.")
            if ruban and r != ruban:
                continue
            referentiel = row.get("referentiel") or defauts.get("referentiel", "iso20560")
            hauteur = row.get("hauteur")
            if r and not hauteur and referentiel in charger_referentiels()["referentiels"]:
                if (r, referentiel) not in hauteurs:
                    hauteurs[r, referentiel] = hauteur_pour_ruban(r, defauts.get("marge_hb", MARGE_HB_DEFAUT), referentiel)
                hauteur = hauteurs[r, referentiel]
            produit = chercher_produit(row.get("produit") or row.get("nom", "")) or {}
            groupe = row.get("groupe") or produit.get("groupe") or defauts.get("groupe", "autre_liquide")
            pictos_txt = row.get("pictos", "")
            pictos = [p for p in re.split(r"[|,\s]+", pictos_txt) if p] if pictos_txt else produit.get("pictos", [])
            e = Etiquette(
                nom=row.get("nom") or produit.get("nom") or row.get("produit") or "",
                formule=row.get("formule") or produit.get("formule", ""),
                complement=row.get("complement", ""),
                groupe=groupe,
                pictos=pictos,
                sens=(row.get("sens") or produit.get("sens") or defauts.get("sens", "droite")).lower(),
                hauteur_mm=nombre(hauteur or defauts.get("hauteur_mm", 50), "hauteur"),
                referentiel=referentiel,
                quantite=int(nombre(row.get("quantite") or 1, "quantité")),
                type=(row.get("type") or "tuyauterie").lower(),
                qr=row.get("qr", ""),
                identifiant=row.get("identifiant", ""),
                qr_contenu=row.get("qr_contenu") or defauts.get("qr_contenu", "{id}"),
                legende=row.get("legende", ""),
                afficher_id=row.get("afficher_id", ""),
                style_fleche=(row.get("fleche") or defauts.get("style_fleche", "separee")).lower(),
                texte_libre=row.get("texte_libre", "").replace("\\n", "\n"),
                alignement=(row.get("alignement") or "centre").lower().replace("é", "e"),
                ruban_mm=r,
                couleur=row.get("couleur") or (couleur_ruban_habituelle(groupe, produit) if r else ""),
            )
            if isinstance(e.qr, str):
                e.qr = e.qr.strip().lower() in ("1", "oui", "o", "x", "true", "vrai", "yes")
            a_numeroter = e.avec_qr and not e.identifiant.strip() and prefixe_auto is not None
            if a_numeroter:
                e.identifiant = ID_PROVISOIRE  # validation complète avant de consommer un identifiant
            e.valider()
            etiquettes.append(e)
            if a_numeroter:
                sans_id.append(e)
        except (ValueError, TypeError) as exc:
            erreurs.append(f"ligne {num} : {exc}")
    if sans_id:  # une seule réservation verrouillée pour tout le fichier
        from .registre import reserver
        for e, ident in zip(sans_id, reserver(len(sans_id), prefixe_auto, [e.libelle for e in sans_id])):
            e.identifiant = ident
    return etiquettes, erreurs


def ecrire_csv(etiquettes: list[Etiquette], chemin: str | Path) -> Path:
    chemin = Path(chemin)
    with chemin.open("w", encoding="utf-8-sig", newline="") as f:  # BOM : s'ouvre bien dans Excel
        w = csv.writer(f, delimiter=";")
        w.writerow(COLONNES)
        for e in etiquettes:
            w.writerow([cellule_sure(v) for v in [e.nom, e.formule, e.complement, e.groupe,
                        "|".join(PICTOS[p][0] for p in e.pictos), e.sens,
                        f"{e.hauteur_mm:g}", e.quantite, e.referentiel,
                        e.type, "oui" if e.qr else "", e.identifiant, e.qr_contenu, e.legende,
                        "oui" if e.afficher_id else "", e.style_fleche, e.texte_libre, e.alignement,
                        e.ruban_mm or "", e.couleur]])
    return chemin
