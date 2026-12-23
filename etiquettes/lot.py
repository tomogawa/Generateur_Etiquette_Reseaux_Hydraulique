"""Import / export CSV pour la génération par lot.

Colonnes reconnues (en-tête obligatoire, ordre libre, séparateur ; ou , détecté) :

    nom ; formule ; complement ; groupe ; pictos ; sens ; hauteur ; quantite ; referentiel
    type ; qr ; identifiant ; qr_contenu ; legende          (colonnes QR, facultatives)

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
    chercher_produit,
    nombre,
)

ID_PROVISOIRE = "__a_attribuer__"

COLONNES = ["nom", "formule", "complement", "groupe", "pictos", "sens", "hauteur", "quantite", "referentiel",
            "type", "qr", "identifiant", "qr_contenu", "legende", "afficher_id", "fleche", "texte_libre", "alignement"]
_ALIAS = {"produit": "produit", "fluide": "nom", "complément": "complement", "quantité": "quantite",
          "hauteur_mm": "hauteur", "référentiel": "referentiel", "direction": "sens", "qte": "quantite",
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


def lire_csv(chemin: str | Path, defauts: dict | None = None,
             prefixe_auto: str | None = "RH-") -> tuple[list[Etiquette], list[str]]:
    """Retourne (étiquettes valides, erreurs « ligne N : message »).

    ``prefixe_auto`` : préfixe des identifiants attribués aux lignes QR sans identifiant
    (``None`` = pas d'attribution, ces lignes sont alors en erreur).
    """
    defauts = defauts or {}
    texte = _lire_texte(Path(chemin))
    lecteur = csv.DictReader(io.StringIO(texte), delimiter=detecter_separateur(texte))
    etiquettes, erreurs, sans_id = [], [], []
    for num, ligne in enumerate(lecteur, start=2):
        row = {}
        for k, v in ligne.items():
            if k is None:
                continue
            cle = k.strip().lower()
            row[_ALIAS.get(cle, cle)] = cellule_lue((v or "").strip())
        if not any(row.values()):
            continue
        try:
            produit = chercher_produit(row.get("produit") or row.get("nom", "")) or {}
            pictos_txt = row.get("pictos", "")
            pictos = [p for p in re.split(r"[|,\s]+", pictos_txt) if p] if pictos_txt else produit.get("pictos", [])
            e = Etiquette(
                nom=row.get("nom") or row.get("produit") or "",
                formule=row.get("formule") or produit.get("formule", ""),
                complement=row.get("complement", ""),
                groupe=row.get("groupe") or produit.get("groupe") or defauts.get("groupe", "autre_liquide"),
                pictos=pictos,
                sens=(row.get("sens") or defauts.get("sens", "droite")).lower(),
                hauteur_mm=nombre(row.get("hauteur") or defauts.get("hauteur_mm", 50), "hauteur"),
                referentiel=row.get("referentiel") or defauts.get("referentiel", "iso20560"),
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
                        "oui" if e.afficher_id else "", e.style_fleche, e.texte_libre, e.alignement]])
    return chemin
