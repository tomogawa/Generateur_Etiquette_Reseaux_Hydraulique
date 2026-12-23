"""Point d'entrée : ``python -m etiquettes`` (interface graphique) ou ligne de commande.

Exemples ::

    python -m etiquettes                                   # interface graphique
    python -m etiquettes generer --produit "Acide sulfurique" --sens droite -o H2SO4.pdf
    python -m etiquettes generer --nom "Eau glacée" --groupe eau --complement "Départ" -o eg.png
    python -m etiquettes lot exemples/lot_exemple.csv -o planche.pdf --format A4
    python -m etiquettes catalogue
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .modele import (
    RUBANS_MM,
    SENS,
    Etiquette,
    charger_catalogue,
    charger_referentiels,
    chercher_produit,
    etiquette_depuis_produit,
)


def _cmd_generer(a: argparse.Namespace) -> int:
    from .mise_en_page import mettre_en_page
    from .rendu_image import exporter_png
    from .rendu_pdf import generer_pdf_unitaire

    options = dict(sens=a.sens, hauteur_mm=a.hauteur, referentiel=a.referentiel, complement=a.complement or "",
                   type=a.type, qr=a.qr, identifiant=a.id or "", qr_contenu=a.qr_contenu, legende=a.legende or "",
                   afficher_id=a.afficher_id, style_fleche=a.fleche,
                   texte_libre=(a.texte or "").replace("\\n", "\n"), alignement=a.alignement)
    if a.produit:
        p = chercher_produit(a.produit)
        if not p:
            print(f"Produit absent du catalogue : {a.produit}", file=sys.stderr)
            return 2
        e = etiquette_depuis_produit(p, **options)
    else:
        e = Etiquette(nom=a.nom or "", **options)
    if a.nom:
        e.nom = a.nom
    if a.formule is not None:
        e.formule = a.formule
    if a.groupe:
        e.groupe = a.groupe
    if a.pictos is not None:
        e.pictos = [p for p in a.pictos.replace("|", ",").split(",") if p.strip()]
    if e.avec_qr and not e.identifiant:
        from .registre import reserver
        e.identifiant = reserver(1, a.prefixe, e.nom)[0]
    e.valider()
    sortie = Path(a.sortie or f"{e.nom_fichier()}.pdf")
    if sortie.suffix.lower() == ".png":
        exporter_png(mettre_en_page(e), sortie, dpi=a.dpi)
    elif sortie.suffix.lower() == ".prn":
        _ecrire_tspl([e], sortie, a)
    else:
        generer_pdf_unitaire([e], sortie, a.marge_hb, a.marge_gd)
    from .registre import enregistrer
    enregistrer([e])
    print(sortie.resolve() if not e.avec_qr else f"{sortie.resolve()}  (QR : {e.identifiant})")
    return 0


def _cmd_lot(a: argparse.Namespace) -> int:
    from .lot import lire_csv, rubans_du_csv
    from .lots import organiser
    from .rendu_pdf import generer_pdf_unitaire, generer_planche

    rubans = rubans_du_csv(a.csv)
    if a.ruban and rubans and a.ruban not in rubans:
        raise ValueError(f"Aucune ligne pour un ruban de {a.ruban} mm (fichier : {', '.join(map(str, rubans))} mm).")
    etqs, erreurs = lire_csv(a.csv, {"referentiel": a.referentiel, "hauteur_mm": a.hauteur, "marge_hb": a.marge_hb,
                                     "qr_contenu": a.qr_contenu, "style_fleche": a.fleche},
                             prefixe_auto=a.prefixe, ruban=a.ruban)
    for err in erreurs:
        print("ERREUR", err, file=sys.stderr)
    if not etqs:
        return 2
    sortie = Path(a.sortie)
    from .registre import doublons, enregistrer
    if doublons(etqs):
        print("ATTENTION identifiants QR en double :", ", ".join(doublons(etqs)), file=sys.stderr)
    if sortie.suffix.lower() == ".prn":
        lots = organiser(etqs)  # un fichier par ruban à charger
        for lot in lots:
            f = sortie if len(lots) == 1 else sortie.with_name(f"{sortie.stem}_{lot.suffixe}{sortie.suffix}")
            _ecrire_tspl(lot.etiquettes, f, a, lot.ruban_mm)
            print(f"{f.resolve()} — fichier TSPL, {lot.titre}, {lot.quantite} étiquette(s)")
    elif a.unitaire:
        generer_pdf_unitaire(etqs, sortie, a.marge_hb, a.marge_gd)
        print(f"{sortie.resolve()} — {sum(e.quantite for e in etqs)} page(s)")
    else:
        paysage = {"auto": None, "portrait": False, "paysage": True}[a.orientation]
        _, n = generer_planche(etqs, sortie, a.format, paysage, traits_coupe=not a.sans_traits,
                               optimiser=a.optimiser)
        print(f"{sortie.resolve()} — {sum(e.quantite for e in etqs)} étiquette(s) sur {n} planche(s)")
    enregistrer(etqs)
    return 1 if erreurs else 0


def _ecrire_tspl(etqs, sortie: Path, a: argparse.Namespace, ruban: float = 0) -> None:
    from . import tspl
    from .rendu_pdf import adapter_au_rouleau, centrer_sur_rouleau, pages_unitaires
    r = tspl.ReglagesTSPL(dpi=a.dpi_tsc, largeur_tete_mm=108.0 if a.dpi_tsc <= 203 else 105.6,
                          decoupe=a.decoupe, support=a.support)
    if ruban:  # ruban continu : étiquettes en long, centrées sur sa hauteur
        r.largeur_support_mm = ruban
        etqs, _ = adapter_au_rouleau(etqs, ruban, a.marge_hb, a.marge_gd, True, r.largeur_tete_mm)
        pages = pages_unitaires(etqs, a.marge_hb, a.marge_gd)
        pages = centrer_sur_rouleau(pages, [True] * len(pages), ruban)
        sortie.write_bytes(tspl.generer(pages, r, 1, True))
        return
    sortie.write_bytes(tspl.generer(pages_unitaires(etqs, a.marge_hb, a.marge_gd), r, 1, "auto"))


def _options_sortie(p: argparse.ArgumentParser) -> None:
    p.add_argument("--fleche", choices=["separee", "integree"], default="separee",
                   help="style de flèche : triangles séparés (défaut) ou pointe intégrée")
    p.add_argument("--marge-hb", type=float, default=5.0, help="marge haut/bas d'une étiquette seule (mm)")
    p.add_argument("--marge-gd", type=float, default=0.0, help="marge gauche/droite d'une étiquette seule (mm)")
    p.add_argument("--decoupe", choices=["chaque", "fin", "aucune"], default="chaque",
                   help="fichier .prn (TSC) : découpe après chaque étiquette / en fin de travail / aucune")
    p.add_argument("--support", choices=["continu", "gap", "marque"], default="continu",
                   help="fichier .prn (TSC) : type de support")
    p.add_argument("--dpi-tsc", type=int, choices=[203, 300], default=203, help="résolution de l'imprimante TSC")


def _cmd_registre(a: argparse.Namespace) -> int:
    from .registre import chemin_registre, exporter_csv, reserver
    if a.reserver:
        for ident in reserver(a.reserver, a.prefixe):
            print(ident)
    if a.export:
        print(exporter_csv(a.export).resolve())
    if not a.reserver and not a.export:
        print(chemin_registre())
    return 0


def _cmd_catalogue(_: argparse.Namespace) -> int:
    for p in charger_catalogue():
        print(f"{p['nom']:<35} {p.get('formule', ''):<12} {p.get('groupe', ''):<20} {', '.join(p.get('pictos', []))}")
    return 0


def main(argv: list[str] | None = None) -> int:
    refs = charger_referentiels()
    from . import __version__
    ap = argparse.ArgumentParser(prog="etiquettes", description="Générateur d'étiquettes de repérage des tuyauteries.")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="cmd")

    g = sub.add_parser("generer", help="Générer une étiquette (PDF, PNG ou .prn TSC selon l'extension)")
    g.add_argument("--produit", help="Nom d'un produit du catalogue")
    g.add_argument("--nom")
    g.add_argument("--formule")
    g.add_argument("--complement")
    g.add_argument("--groupe", choices=list(refs["groupes"]))
    g.add_argument("--pictos", help="ex. GHS05,GHS07 (vide = aucun)")
    g.add_argument("--sens", choices=list(SENS), default="droite")
    g.add_argument("--hauteur", type=float, default=50)
    g.add_argument("--referentiel", choices=list(refs["referentiels"]), default="iso20560")
    g.add_argument("--dpi", type=int, default=300)
    g.add_argument("--type", choices=["tuyauterie", "qr"], default="tuyauterie", help="qr = étiquette QR autonome")
    g.add_argument("--qr", action="store_true", help="ajouter un QR code à l'étiquette de tuyauterie")
    g.add_argument("--id", help="identifiant unique (sinon attribué automatiquement)")
    g.add_argument("--prefixe", default="RH-", help="préfixe des identifiants automatiques")
    g.add_argument("--qr-contenu", default="{id}", help="texte encodé, ex. https://gmao/eq/{id}")
    g.add_argument("--legende", help="texte de légende à côté du QR ( | = retour à la ligne)")
    g.add_argument("--afficher-id", action="store_true", help="écrire l'identifiant en clair à côté du QR")
    g.add_argument("--texte", help="texte libre enrichi, ex. \"[gras]Compteur[/gras]\\nAlarme [taille=9]PUS[/taille]\"")
    g.add_argument("--alignement", choices=["centre", "gauche", "droite"], default="centre")
    _options_sortie(g)
    g.add_argument("-o", "--sortie")
    g.set_defaults(func=_cmd_generer)

    l = sub.add_parser("lot", help="Générer depuis un fichier CSV")
    l.add_argument("csv")
    l.add_argument("-o", "--sortie", default="planche.pdf")
    l.add_argument("--format", choices=["A4", "A3"], default="A4")
    l.add_argument("--orientation", choices=["auto", "portrait", "paysage"], default="auto")
    l.add_argument("--unitaire", action="store_true", help="une étiquette par page")
    l.add_argument("--sans-traits", action="store_true", help="sans traits de coupe")
    l.add_argument("--optimiser", action="store_true", help="réordonner pour économiser le papier")
    l.add_argument("--referentiel", choices=list(refs["referentiels"]), default="iso20560")
    l.add_argument("--hauteur", type=float, default=50)
    l.add_argument("--ruban", type=int, choices=RUBANS_MM,
                   help="ruban continu (mm) : hauteur calculée ; si le CSV en mélange plusieurs, ne garder que celui-ci")
    l.add_argument("--prefixe", default="RH-", help="préfixe des identifiants QR automatiques")
    l.add_argument("--qr-contenu", default="{id}", help="modèle de contenu QR par défaut")
    _options_sortie(l)
    l.set_defaults(func=_cmd_lot)

    r = sub.add_parser("registre", help="Registre des identifiants QR")
    r.add_argument("--reserver", type=int, metavar="N", help="réserver N nouveaux identifiants")
    r.add_argument("--prefixe", default="RH-")
    r.add_argument("--export", metavar="CSV", help="exporter le registre en CSV")
    r.set_defaults(func=_cmd_registre)

    c = sub.add_parser("catalogue", help="Lister le catalogue produits")
    c.set_defaults(func=_cmd_catalogue)

    a = ap.parse_args(argv)
    if not a.cmd:
        from .gui import main as gui_main
        gui_main()
        return 0
    try:
        return a.func(a)
    except ValueError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
