"""Tests automatiques : ``python -m pytest``"""
from pathlib import Path

import pytest

from etiquettes.lot import ecrire_csv, lire_csv
from etiquettes.mise_en_page import Image, Texte, couleur_texte, decouper_formule, mettre_en_page
from etiquettes.modele import PICTOS, Etiquette, charger_catalogue, charger_referentiels, normaliser_picto
from etiquettes.rendu_image import exporter_png
from etiquettes.rendu_pdf import generer_pdf_unitaire, generer_planche


# --- Formules ---------------------------------------------------------------
@pytest.mark.parametrize("formule, attendu", [
    ("H2SO4", [("H", "n"), ("2", "ind"), ("SO", "n"), ("4", "ind")]),
    ("Al2(SO4)3", [("Al", "n"), ("2", "ind"), ("(SO", "n"), ("4", "ind"), (")", "n"), ("3", "ind")]),
    ("2H2O", [("2H", "n"), ("2", "ind"), ("O", "n")]),
    ("CuSO4·5H2O", [("CuSO", "n"), ("4", "ind"), ("·5H", "n"), ("2", "ind"), ("O", "n")]),
    ("H₂O", [("H", "n"), ("2", "ind"), ("O", "n")]),
    ("SO4^2-", [("SO", "n"), ("4", "ind"), ("2-", "exp")]),
    ("C12H22O11", [("C", "n"), ("12", "ind"), ("H", "n"), ("22", "ind"), ("O", "n"), ("11", "ind")]),
])
def test_formules(formule, attendu):
    assert decouper_formule(formule) == attendu


# --- Pictogrammes -----------------------------------------------------------
@pytest.mark.parametrize("entree, nom", [
    ("GHS05", "corrosif"), ("ghs5", "corrosif"), ("SGH07", "nocif-irritant"),
    ("irritant", "nocif-irritant"), ("Danger pour la santé", "danger-grave-pour-la-sante"), ("aucun", ""),
])
def test_normaliser_picto(entree, nom):
    assert normaliser_picto(entree) == nom


def test_picto_inconnu():
    with pytest.raises(ValueError):
        normaliser_picto("GHS99")


def test_fichiers_pictos_presents():
    from etiquettes.modele import PICTOS_DIR
    for nom in PICTOS:
        assert (PICTOS_DIR / f"{nom}.png").exists(), nom


# --- Données ----------------------------------------------------------------
def test_catalogue_coherent():
    refs = charger_referentiels()
    for p in charger_catalogue():
        assert p["groupe"] in refs["groupes"], p
        for picto in p["pictos"]:
            assert picto in PICTOS, p


def test_referentiels_couvrent_tous_les_groupes():
    refs = charger_referentiels()
    for cle, ref in refs["referentiels"].items():
        if ref["couleurs"]:
            assert set(ref["couleurs"]) == set(refs["groupes"]), cle


# --- Mise en page -------------------------------------------------------------
def test_contraste():
    assert couleur_texte("#237F52") == "#FFFFFF"  # vert -> texte blanc
    assert couleur_texte("#F9A800") == "#000000"  # jaune -> texte noir


@pytest.mark.parametrize("sens", ["droite", "gauche", "double", "aucun"])
def test_pictos_cote_oppose_au_sens(sens):
    e = Etiquette("Acide sulfurique", "H2SO4", pictos=["corrosif"], groupe="acide", sens=sens).valider()
    r = mettre_en_page(e)
    img = next(p for p in r.primitives if isinstance(p, Image))
    txt = next(p for p in r.primitives if isinstance(p, Texte))
    if sens == "gauche":
        assert img.x > txt.x
    else:
        assert img.x < txt.x
    assert all(0 <= x <= r.largeur + 1e-6 for p in r.primitives if hasattr(p, "points") for x, _ in p.points)


def test_largeur_min_respectee():
    court = mettre_en_page(Etiquette("Eau", groupe="eau", sens="aucun").valider())
    long_ = mettre_en_page(Etiquette("Eau", groupe="eau", sens="aucun", largeur_min_mm=200).valider())
    assert long_.largeur == pytest.approx(200)
    assert court.largeur < 200


def test_validation():
    with pytest.raises(ValueError):
        Etiquette("").valider()
    with pytest.raises(ValueError):
        Etiquette("X", hauteur_mm=5).valider()
    e = Etiquette("X", pictos=["GHS05", "corrosif", "GHS07"]).valider()
    assert e.pictos == ["corrosif", "nocif-irritant"]  # doublons supprimés


def test_nom_fichier_sur():
    assert Etiquette("Acide/fluor: \"HF\" 50%").nom_fichier() == "Acide_fluor_HF_50"
    assert Etiquette("Éthanol").nom_fichier() == "Ethanol"


# --- Rendus -----------------------------------------------------------------
def _exemples():
    return [
        Etiquette("Acide sulfurique", "H2SO4", "96 %", "acide", ["corrosif"], "droite", 26).valider(),
        Etiquette("Eau déminéralisée", "H2O", "", "eau", [], "double", 26, quantite=5).valider(),
        Etiquette("Méthanol", "CH3OH", "", "liquide_inflammable", ["GHS02", "GHS06", "GHS08"], "gauche", 26,
                  referentiel="mono").valider(),
    ]


def test_pdf_unitaire(tmp_path: Path):
    f = generer_pdf_unitaire(_exemples(), tmp_path / "u.pdf")
    data = f.read_bytes()
    assert data.startswith(b"%PDF") and data.count(b"/Type /Page\n") + data.count(b"/Type /Page ") >= 1


def test_planche_et_optimisation(tmp_path: Path):
    _, n1 = generer_planche(_exemples() * 4, tmp_path / "a.pdf")
    _, n2 = generer_planche(_exemples() * 4, tmp_path / "b.pdf", optimiser=True)
    assert 1 <= n2 <= n1


def test_planche_trop_grande(tmp_path: Path):
    e = Etiquette("Nom extrêmement long pour une planche", pictos=["GHS05", "GHS06", "GHS08"], hauteur_mm=100).valider()
    with pytest.raises(ValueError, match="ne tient pas"):
        generer_planche([e], tmp_path / "x.pdf")


def test_png(tmp_path: Path):
    from PIL import Image as PILImage
    f = exporter_png(mettre_en_page(_exemples()[0]), tmp_path / "e.png", dpi=150)
    with PILImage.open(f) as im:
        assert im.width > im.height > 100


# --- CSV --------------------------------------------------------------------
def test_csv_aller_retour(tmp_path: Path):
    f = ecrire_csv(_exemples(), tmp_path / "l.csv")
    relu, erreurs = lire_csv(f)
    assert not erreurs
    assert [e.to_dict() for e in relu] == [e.to_dict() for e in _exemples()]


def test_csv_produit_catalogue_et_erreurs(tmp_path: Path):
    f = tmp_path / "in.csv"
    f.write_text("produit;complement;pictos;hauteur\nSoude;30 %;;38mm\nInconnu;;GHS99;\n;;;\n", encoding="cp1252")
    etqs, erreurs = lire_csv(f)
    assert len(etqs) == 1 and etqs[0].formule == "NaOH" and etqs[0].pictos == ["corrosif"]
    assert etqs[0].hauteur_mm == 38
    assert len(erreurs) == 1 and erreurs[0].startswith("ligne 3")


def test_exemple_fourni(registre_temp):
    etqs, erreurs = lire_csv(Path(__file__).parent.parent / "exemples" / "lot_exemple.csv")
    assert not erreurs and len(etqs) == 12


# --- QR codes ---------------------------------------------------------------
@pytest.fixture
def registre_temp(tmp_path, monkeypatch):
    monkeypatch.setenv("ETIQUETTES_REGISTRE", str(tmp_path / "registre.json"))
    from etiquettes import registre
    return registre


def test_contenu_qr_modele():
    e = Etiquette("Vanne V-1", formule="H2O", qr=True, identifiant="RH-00007",
                  qr_contenu="https://gmao.fr/eq/{id}?n={nom}").valider()
    assert e.donnees_qr() == "https://gmao.fr/eq/RH-00007?n=Vanne V-1"


def test_qr_sans_identifiant_refuse():
    with pytest.raises(ValueError, match="Identifiant"):
        Etiquette("X", type="qr").valider()
    # contenu fixe sans {id} : identifiant facultatif
    Etiquette("X", type="qr", qr_contenu="https://site.fr/fds/acide").valider()


def test_registre_identifiants_uniques(registre_temp):
    a = registre_temp.reserver(3, "RH-", "A")
    b = registre_temp.reserver(2, "RH-", "B")
    assert a == ["RH-00001", "RH-00002", "RH-00003"] and b == ["RH-00004", "RH-00005"]
    assert registre_temp.reserver(1, "vn-")[0] == "VN-00001"  # préfixe normalisé, compteur séparé
    assert registre_temp.reserver(1, "RH-", exclus={"RH-00006"})[0] == "RH-00007"


def test_registre_conflits_et_doublons(registre_temp):
    e1 = Etiquette("Vanne A", type="qr", identifiant="RH-00001").valider()
    e2 = Etiquette("Vanne B", type="qr", identifiant="RH-00001").valider()
    assert registre_temp.doublons([e1, e2]) == ["RH-00001"]
    assert registre_temp.doublons([e1, Etiquette.from_dict(e1.to_dict())]) == []  # même étiquette en 2 ex.
    registre_temp.enregistrer([e1])
    assert registre_temp.conflit(e2) and not registre_temp.conflit(e1)


@pytest.mark.parametrize("typ", ["tuyauterie", "qr"])
@pytest.mark.parametrize("sens", ["droite", "gauche"])
def test_mise_en_page_qr(typ, sens):
    from etiquettes.mise_en_page import CodeQR
    e = Etiquette("Acide sulfurique", "H2SO4", groupe="acide", pictos=["corrosif"], sens=sens, type=typ, qr=True,
                  identifiant="RH-00001", legende="Scanner|pour la fiche", hauteur_mm=38).valider()
    r = mettre_en_page(e)
    qr = next(p for p in r.primitives if isinstance(p, CodeQR))
    assert qr.module >= 0.35 and not r.avertissements
    if typ == "tuyauterie":
        img = next(p for p in r.primitives if isinstance(p, Image))
        # QR à l'extrémité opposée au sens d'écoulement, au-delà des pictos
        assert (qr.x < img.x) if sens == "droite" else (qr.x > img.x)


def test_qr_dense_signale():
    e = Etiquette("X", type="qr", hauteur_mm=12, qr_contenu="https://exemple.fr/" + "a" * 150).valider()
    assert any("dense" in a for a in mettre_en_page(e).avertissements)


def test_qr_lisible(tmp_path):
    """Décodage réel du PNG produit (si le lecteur zxing-cpp est installé)."""
    zxingcpp = pytest.importorskip("zxingcpp")
    from PIL import Image as PILImage
    for typ in ("tuyauterie", "qr"):
        e = Etiquette("Soude", "NaOH", groupe="base", type=typ, qr=True, identifiant="RH-00042",
                      qr_contenu="https://gmao.exemple.fr/eq/{id}", hauteur_mm=26).valider()
        f = exporter_png(mettre_en_page(e), tmp_path / f"{typ}.png", dpi=300)
        assert [b.text for b in zxingcpp.read_barcodes(PILImage.open(f))] == ["https://gmao.exemple.fr/eq/RH-00042"]


def test_csv_qr_attribution_auto(tmp_path, registre_temp):
    f = tmp_path / "qr.csv"
    f.write_text("nom;type;qr;identifiant;legende\nVanne V-1;qr;;;Purge\nVanne V-2;qr;;VN-777;\n"
                 "Soude;;oui;;\nEau;;non;;\n", encoding="utf-8")
    etqs, erreurs = lire_csv(f, prefixe_auto="RH-")
    assert not erreurs
    assert [e.identifiant for e in etqs] == ["RH-00001", "VN-777", "RH-00002", ""]
    assert [e.avec_qr for e in etqs] == [True, True, True, False]
    relu, err = lire_csv(ecrire_csv(etqs, tmp_path / "out.csv"))
    assert not err and [e.to_dict() for e in relu] == [e.to_dict() for e in etqs]


# --- Impression directe -------------------------------------------------------
def _pages_test():
    from etiquettes.rendu_pdf import pages_planche, pages_unitaires
    e1 = Etiquette("Acide sulfurique", "H2SO4", groupe="acide", pictos=["corrosif"], hauteur_mm=38).valider()
    e2 = Etiquette("Vanne V-1", type="qr", identifiant="RH-00001", hauteur_mm=40, quantite=2).valider()
    return e1, e2, pages_unitaires([e1, e2]), pages_planche([e1, e2] * 2, "A4")


def test_pages_calculees_et_regroupement():
    from etiquettes.impression import _grouper
    e1, e2, pu, pp = _pages_test()
    assert len(pu) == 3 and pu[1].largeur == pu[2].largeur        # quantité 2 -> 2 pages
    assert [len(g) for g, _ in _grouper(pu)] == [1, 2]            # 1 travail par format
    assert pp[0].format_papier == "A4" and len(_grouper(pp)) == 1


def test_commande_cups():
    from etiquettes.impression import commande_cups
    _, _, pu, pp = _pages_test()
    c = commande_cups(Path("x.pdf"), "Zebra", pu[0], 3, False, "t")
    assert f"media=Custom.{pu[0].largeur:g}x{pu[0].hauteur:g}mm" in c and "fit-to-page=false" in c
    assert c[c.index("-n") + 1] == "3"
    c = commande_cups(Path("x.pdf"), "Zebra", pu[0], 1, True, "t")       # rotation : largeur/hauteur inversées
    assert f"media=Custom.{pu[0].hauteur:g}x{pu[0].largeur:g}mm" in c
    assert "media=A4" in commande_cups(Path("x.pdf"), "Bureau", pp[0], 1, False, "t")


class _FauxDevMode:
    def __init__(self):
        self.PaperSize, self.PaperWidth, self.PaperLength, self.Orientation, self.Fields = 9, 2100, 2970, 1, 0


def _faux_windows(monkeypatch, journal, papier_force=None):
    """Simule pywin32 : imprimante 300 dpi avec marges non imprimables de 2 mm."""
    import types
    import PIL.ImageWin
    dpi, off = 300, round(2 / 25.4 * 300)
    etat = {}
    wp = types.ModuleType("win32print")
    wp.OpenPrinter = lambda nom: "h"
    wp.ClosePrinter = lambda h: None
    wp.GetPrinter = lambda h, n: {"pDevMode": _FauxDevMode()}
    wp.DocumentProperties = lambda *a: journal.append(("devmode", a[3].PaperSize, a[3].PaperWidth, a[3].PaperLength,
                                                       a[3].Orientation)) or etat.update(dm=a[3])

    def caps(hdc, i):
        dm = etat["dm"]
        if dm.PaperSize == 256:
            l, h = (papier_force or (dm.PaperWidth / 10, dm.PaperLength / 10))
        else:
            l, h = {9: (210, 297), 8: (297, 420)}[dm.PaperSize]
            if dm.Orientation == 2:
                l, h = h, l
        return {88: dpi, 90: dpi, 112: off, 113: off, 110: round(l / 25.4 * dpi), 111: round(h / 25.4 * dpi)}[i]
    wp.GetDeviceCaps = caps
    wp.StartDoc = lambda hdc, info: journal.append(("doc", info[0]))
    wp.StartPage = lambda hdc: journal.append(("page",))
    wp.EndPage = lambda hdc: None
    wp.EndDoc = lambda hdc: journal.append(("fin",))
    wg = types.ModuleType("win32gui")
    wg.CreateDC = lambda *a: 1234
    wg.DeleteDC = lambda h: None
    monkeypatch.setitem(sys.modules, "win32print", wp)
    monkeypatch.setitem(sys.modules, "win32gui", wg)

    class FauxDib:
        def __init__(self, img):
            self.img = img

        def draw(self, hdc, rect):
            journal.append(("dessin", self.img.size, rect))
    monkeypatch.setattr(PIL.ImageWin, "Dib", FauxDib)
    return dpi, off


import sys  # noqa: E402


def test_impression_windows_format_calcule(monkeypatch):
    from etiquettes.impression import _imprimer_windows
    journal: list = []
    dpi, off = _faux_windows(monkeypatch, journal)
    _, _, pu, _ = _pages_test()
    avert = _imprimer_windows(pu, "Zebra", 2, False, "t")
    assert not avert
    dms = [j for j in journal if j[0] == "devmode"]
    assert dms[0][1:4] == (256, round(pu[0].largeur * 10), round(pu[0].hauteur * 10))   # format personnalisé
    assert dms[1][2:4] == (round(pu[1].largeur * 10), round(pu[1].hauteur * 10))
    assert len([j for j in journal if j[0] == "page"]) == 3 * 2                            # pages × copies
    _, taille, rect = next(j for j in journal if j[0] == "dessin")
    # 100 % : la page couvre exactement sa taille physique, décalée de la marge non imprimable
    assert rect[0] == -off and rect[1] == -off
    assert rect[2] - rect[0] == round(pu[0].largeur / 25.4 * dpi)
    assert rect[3] - rect[1] == round(pu[0].hauteur / 25.4 * dpi)


def test_impression_windows_planche_et_rotation(monkeypatch):
    from etiquettes.impression import _imprimer_windows
    journal: list = []
    _faux_windows(monkeypatch, journal)
    _, _, pu, pp = _pages_test()
    _imprimer_windows(pp, "Bureau", 1, False, "t")
    assert journal[0][0] == "devmode" and journal[0][1] == 9 and journal[0][4] == (2 if pp[0].paysage else 1)
    journal.clear()
    _imprimer_windows(pu[:1], "Zebra", 1, True, "t")
    assert journal[0][2:4] == (round(pu[0].hauteur * 10), round(pu[0].largeur * 10))     # pivoté
    _, taille, _ = next(j for j in journal if j[0] == "dessin")
    assert taille[1] > taille[0]                                                           # image pivotée


def test_impression_windows_format_refuse(monkeypatch):
    from etiquettes.impression import _imprimer_windows
    journal: list = []
    _faux_windows(monkeypatch, journal, papier_force=(100, 150))   # le pilote impose son papier
    _, _, pu, _ = _pages_test()
    avert = _imprimer_windows(pu[:1], "Zebra", 1, False, "t")
    assert avert and "100 × 150" in avert[0]


# --- QR seul, marges, TSC / TSPL ---------------------------------------------
def test_qr_sans_texte_affiche_qr_seul():
    from etiquettes.mise_en_page import CodeQR
    e = Etiquette("", type="qr", identifiant="RH-00001", hauteur_mm=30).valider()
    r = mettre_en_page(e)
    assert r.largeur == pytest.approx(30) and not [p for p in r.primitives if isinstance(p, Texte)]
    assert any(isinstance(p, CodeQR) for p in r.primitives)
    # tuyauterie + QR sans légende : aucun texte dans la zone QR (l'identifiant n'est pas écrit)
    t = Etiquette("Soude", groupe="base", qr=True, identifiant="RH-00002").valider()
    assert all("RH-" not in p.texte for p in mettre_en_page(t).primitives if isinstance(p, Texte))
    # identifiant écrit seulement si demandé
    t.afficher_id = True
    assert any(p.texte == "RH-00002" for p in mettre_en_page(t).primitives if isinstance(p, Texte))
    # légende seule
    l = Etiquette("", type="qr", identifiant="RH-00003", legende="Vanne de purge").valider()
    assert [p.texte for p in mettre_en_page(l).primitives if isinstance(p, Texte)] == ["Vanne de purge"]


def test_marges_unitaires():
    from etiquettes.rendu_pdf import pages_unitaires
    e = Etiquette("Soude", groupe="base", hauteur_mm=38).valider()
    r = mettre_en_page(e)
    p = pages_unitaires([e])[0]                      # défaut : 5 mm haut/bas, 0 gauche/droite
    assert p.hauteur == pytest.approx(r.hauteur + 0.3 + 10, abs=0.06)
    assert p.largeur == pytest.approx(r.largeur + 0.3, abs=0.06)
    p = pages_unitaires([e], 5, 2)[0]
    assert p.hauteur == pytest.approx(r.hauteur + 0.3 + 10, abs=0.06)
    assert p.largeur == pytest.approx(r.largeur + 0.3 + 4, abs=0.06)


def test_rotation_auto():
    from etiquettes.rendu_pdf import pages_planche, pages_unitaires, rotations
    longue = Etiquette("Acide sulfurique", groupe="acide", hauteur_mm=38).valider()
    qr = Etiquette("", type="qr", identifiant="RH-1", hauteur_mm=30).valider()
    assert rotations(pages_unitaires([longue, qr]), "auto", 108) == [True, False]
    assert rotations(pages_planche([qr], "A4"), "auto", 108) == [False]       # jamais une planche


def test_flux_tspl_decoupe_et_qr(tmp_path):
    from etiquettes import tspl
    from etiquettes.rendu_pdf import pages_unitaires
    longue = Etiquette("Acide sulfurique", "H2SO4", groupe="acide", hauteur_mm=38, referentiel="mono", qr=True,
                       identifiant="RH-00010", qr_contenu="https://gmao.exemple.fr/eq/{id}").valider()
    qr = Etiquette("", type="qr", identifiant="RH-00011", hauteur_mm=30, quantite=2).valider()
    pages = pages_unitaires([longue, qr])
    for decoupe, attendu in (("chaque", "SET CUTTER 1"), ("fin", "SET CUTTER BATCH"), ("aucune", "SET CUTTER OFF")):
        cmds, imgs = tspl.decoder(tspl.generer(pages, tspl.ReglagesTSPL(decoupe=decoupe), 1, "auto"))
        assert attendu in cmds
    assert cmds.count("PRINT 1,1") == 3 and len(imgs) == 3
    sizes = [c for c in cmds if c.startswith("SIZE")]
    assert sizes[0].startswith(f"SIZE {pages[0].hauteur:g} mm,{pages[0].largeur:g} mm")  # pivotée : 108 mm max
    assert imgs[0].size[0] <= 108 * 8 and imgs[0].size[1] == round(pages[0].largeur * 8)
    zxingcpp = pytest.importorskip("zxingcpp")
    lus = [[b.text for b in zxingcpp.read_barcodes(i.convert("L"))] for i in imgs]
    assert lus == [["https://gmao.exemple.fr/eq/RH-00010"], ["RH-00011"], ["RH-00011"]]


def test_tspl_trop_large_refuse():
    from etiquettes import tspl
    from etiquettes.rendu_pdf import pages_unitaires
    e = Etiquette("Acide sulfurique", groupe="acide", hauteur_mm=38).valider()
    with pytest.raises(ValueError, match="108"):
        tspl.generer(pages_unitaires([e]), tspl.ReglagesTSPL(), rotation=False)


def test_tspl_polarite_bit0_noir():
    """TSPL BITMAP : bit 0 = point imprimé. Une page blanche ne doit contenir que des bits à 1."""
    from etiquettes import tspl
    from etiquettes.rendu_pdf import Page
    flux = tspl.generer([Page(20, 10, format_nom="20 × 10 mm")], tspl.ReglagesTSPL(), rotation=False)
    _, imgs = tspl.decoder(flux)
    assert imgs[0].convert("L").getextrema() == (255, 255)


def test_envoi_brut_cups(monkeypatch):
    from etiquettes import impression
    appels = []
    monkeypatch.setattr(impression.sys, "platform", "linux")
    monkeypatch.setattr(impression, "disponible", lambda: (True, ""))
    monkeypatch.setattr(impression.subprocess, "run",
                        lambda cmd, **k: appels.append(cmd) or type("R", (), {"returncode": 0})())
    impression.envoyer_brut("TSC_TC210", b"SIZE 50 mm,30 mm\r\n", "t")
    assert appels[0][:4] == ["lp", "-d", "TSC_TC210", "-o"] and "raw" in appels[0]


def test_envoi_brut_windows(monkeypatch):
    import types
    from etiquettes import impression
    journal = []
    wp = types.ModuleType("win32print")
    wp.OpenPrinter = lambda n: "h"
    wp.ClosePrinter = lambda h: journal.append("close")
    wp.StartDocPrinter = lambda h, lvl, info: journal.append(("doc", info[2]))
    wp.StartPagePrinter = lambda h: None
    wp.WritePrinter = lambda h, d: journal.append(("data", len(d)))
    wp.EndPagePrinter = lambda h: None
    wp.EndDocPrinter = lambda h: journal.append("fin")
    monkeypatch.setitem(sys.modules, "win32print", wp)
    monkeypatch.setattr(impression.sys, "platform", "win32")
    monkeypatch.setattr(impression, "disponible", lambda: (True, ""))
    impression.envoyer_brut("TSC TC210", b"x" * 10, "t")
    assert journal == [("doc", "RAW"), ("data", 10), "fin", "close"]


def test_csv_afficher_id(tmp_path):
    f = tmp_path / "a.csv"
    f.write_text("nom;type;identifiant;afficher_id\n;qr;RH-9;oui\n;qr;RH-8;\n", encoding="utf-8")
    etqs, err = lire_csv(f, prefixe_auto=None)
    assert not err and [e.afficher_id for e in etqs] == [True, False] and etqs[0].nom == ""


# --- Style de flèche ------------------------------------------------------------
@pytest.mark.parametrize("sens, n_tri", [("droite", 1), ("gauche", 1), ("double", 2), ("aucun", 0)])
def test_fleches_separees(sens, n_tri):
    e = Etiquette("Eau", groupe="eau", sens=sens, hauteur_mm=50).valider()  # style par défaut : séparées
    r = mettre_en_page(e)
    tri = [p for p in r.primitives if hasattr(p, "points") and len(p.points) == 3 and p.remplissage]
    assert len(tri) == n_tri
    for t in tri:  # pointe de 1,3 × H, accolée au corps (ligne commune = démarcation de découpe)
        xs = [x for x, _ in t.points]
        assert max(xs) - min(xs) == pytest.approx(65)
    corps = r.primitives[0]
    xs_corps = [x for x, _ in corps.points]
    if sens in ("gauche", "double"):
        assert min(xs_corps) == pytest.approx(65)             # base du triangle = bord du corps
    if sens in ("droite", "double"):
        assert max(xs_corps) == pytest.approx(r.largeur - 65)


def test_fleche_integree():
    e = Etiquette("Eau", groupe="eau", sens="droite", hauteur_mm=50, style_fleche="integree").valider()
    r = mettre_en_page(e)
    assert len(r.primitives[0].points) == 5  # pointe dans la silhouette du corps
    with pytest.raises(ValueError):
        Etiquette("Eau", style_fleche="ronde").valider()


# --- Audit v2.5 : non-régression ------------------------------------------------
def test_registre_concurrence_multi_postes(tmp_path):
    """Plusieurs processus (postes) réservent en même temps : aucun doublon, aucun plantage."""
    import subprocess as sp
    reg = tmp_path / "partage.json"
    racine = str(Path(__file__).resolve().parent.parent)
    code = ("import sys; sys.path.insert(0, %r)\n"
            "from etiquettes import registre\n"
            "print('\\n'.join(registre.reserver(1, 'RH-')[0] for _ in range(25)))") % racine
    env = {**__import__("os").environ, "ETIQUETTES_REGISTRE": str(reg)}
    procs = [sp.Popen([sys.executable, "-c", code], stdout=sp.PIPE, text=True, env=env) for _ in range(4)]
    ids = []
    for p in procs:
        sortie, _ = p.communicate(timeout=120)
        assert p.returncode == 0
        ids += sortie.split()
    assert len(ids) == 100 and len(set(ids)) == 100
    assert not reg.with_suffix(".lock").exists()


def test_registre_threads(registre_temp):
    import threading
    ids, verrou = [], threading.Lock()

    def poste():
        for _ in range(20):
            i = registre_temp.reserver(1, "RH-")[0]
            with verrou:
                ids.append(i)
    ts = [threading.Thread(target=poste) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(set(ids)) == 100


def test_registre_corrompu_ne_repart_pas_de_zero(registre_temp, tmp_path):
    registre_temp.reserver(3, "RH-")
    registre_temp.chemin_registre().write_text("{ corrompu", encoding="utf-8")
    with pytest.raises(RuntimeError, match="illisible"):
        registre_temp.reserver(1, "RH-")
    assert registre_temp.chemin_registre().with_suffix(".bak").exists()  # copie de secours disponible


def test_registre_verrou_perime_repris(registre_temp):
    import os
    import time
    verrou = registre_temp.chemin_registre().with_suffix(".lock")
    verrou.parent.mkdir(parents=True, exist_ok=True)
    verrou.write_text("poste-plante 1")
    ancien = time.time() - registre_temp.VERROU_PERIME_S - 5
    os.utime(verrou, (ancien, ancien))
    assert registre_temp.reserver(1, "RH-") == ["RH-00001"]


def test_csv_lignes_invalides_ne_consomment_pas_d_identifiant(tmp_path, registre_temp):
    f = tmp_path / "x.csv"
    f.write_text("nom;type;hauteur\nV1;qr;30\nV2;qr;abc\nV3;qr;999\nV4;qr;30\n", encoding="utf-8")
    etqs, erreurs = lire_csv(f, prefixe_auto="RH-")
    assert [e.identifiant for e in etqs] == ["RH-00001", "RH-00002"] and len(erreurs) == 2
    assert "hauteur" in erreurs[0] and "« abc »" in erreurs[0]


def test_csv_injection_formules(tmp_path):
    from etiquettes.modele import cellule_lue, cellule_sure
    for v in ["=HYPERLINK(\"http://x\")", "+1+1", "@SUM(A1)", "-cmd"]:
        assert cellule_sure(v).startswith("'") and cellule_lue(cellule_sure(v)) == v
    for v in ["-20 °C", "-5", "Eau", "", "'déjà"]:
        assert cellule_lue(cellule_sure(v)) == v
    e = Etiquette("=CMD()", complement="-20 °C", legende="@x").valider()
    relu, err = lire_csv(ecrire_csv([e], tmp_path / "i.csv"))
    assert not err and (relu[0].nom, relu[0].complement, relu[0].legende) == ("=CMD()", "-20 °C", "@x")
    assert "'=CMD()" in (tmp_path / "i.csv").read_text(encoding="utf-8-sig")


@pytest.mark.parametrize("kw, message", [
    (dict(quantite=0), "quantité"), (dict(quantite=2.5), "quantité"), (dict(quantite=5000), "quantité"),
    (dict(largeur_min_mm=-1), "largeur minimale"), (dict(hauteur_mm="abc"), "hauteur"),
    (dict(hauteur_mm=float("nan")), "hauteur"),
])
def test_validation_bornes(kw, message):
    with pytest.raises(ValueError, match=message):
        Etiquette("x", **kw).valider()


def test_nettoyage_et_noms_reserves():
    e = Etiquette("  Eau\tchaude\n retour ", hauteur_mm="38,5 mm").valider()
    assert e.nom == "Eau chaude retour" and e.hauteur_mm == 38.5
    assert Etiquette("CON").nom_fichier() == "CON_" and Etiquette("lpt1").nom_fichier() == "lpt1_"


def test_caracteres_hors_police_signales():
    from etiquettes.mise_en_page import CodeQR, matrice_qr
    e = Etiquette("Eau ✓", qr=True, identifiant="RH-1", qr_contenu="{nom}").valider()
    r = mettre_en_page(e)
    assert "✓" in r.avertissements[0]
    assert any(p.texte == "Eau ?" for p in r.primitives if isinstance(p, Texte))
    assert next(p for p in r.primitives if isinstance(p, CodeQR)).matrice == matrice_qr("Eau ✓")


def test_referentiels_perso_fusionnes(tmp_path, monkeypatch):
    from etiquettes import modele
    monkeypatch.setattr(modele, "USER_DIR", tmp_path)
    (tmp_path / "referentiels.json").write_text(
        '{"referentiels": {"iso20560": {"couleurs": {"eau": {"couleur": "#00FF00", "ref": "perso"}}}}}', "utf-8")
    modele.charger_referentiels.cache_clear()
    try:
        refs = modele.charger_referentiels()
        assert refs["referentiels"]["iso20560"]["couleurs"]["eau"]["couleur"] == "#00FF00"
        assert refs["referentiels"]["iso20560"]["couleurs"]["acide"]["couleur"] == "#D05D28"  # conservé
        assert "nfx08100" in refs["referentiels"] and "groupes" in refs
    finally:
        modele.charger_referentiels.cache_clear()


def test_tspl_longueur_max():
    from etiquettes import tspl
    from etiquettes.rendu_pdf import Page
    with pytest.raises(ValueError, match="Longueur"):
        tspl.generer([Page(80, 2400, format_nom="80 × 2400 mm")], tspl.ReglagesTSPL(), rotation=False)


def test_impression_windows_trame_une_fois_par_page(monkeypatch):
    from etiquettes import impression
    journal: list = []
    _faux_windows(monkeypatch, journal)
    rendus = []
    import etiquettes.rendu_image as ri
    orig = ri.rendre_page
    monkeypatch.setattr(ri, "rendre_page", lambda *a, **k: rendus.append(1) or orig(*a, **k))
    _, _, pu, _ = _pages_test()
    impression._imprimer_windows(pu[:1], "Zebra", 5, False, "t")
    assert len(rendus) == 1 and len([j for j in journal if j[0] == "page"]) == 5


def test_dialogue_impression_sans_fuite(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    try:
        racine = tk.Tk()
        racine.destroy()
    except tk.TclError:
        pytest.skip("pas d'affichage disponible")
    from etiquettes import dialogues, gui, modele
    monkeypatch.setattr(gui, "USER_DIR", tmp_path)
    monkeypatch.setattr(gui, "FICHIER_SESSION", tmp_path / "session.json")
    monkeypatch.setattr(modele, "USER_DIR", tmp_path)
    app = gui.Application()
    try:
        app.v_nom.set("Eau")
        app.update()
        avant = len(app.v_marge_hb.trace_info())
        for _ in range(3):
            app.ouvrir_impression("courante")
            app.update()
            [w for w in app.winfo_children() if isinstance(w, dialogues.DialogueImpression)][-1].destroy()
        assert len(app.v_marge_hb.trace_info()) == avant
        app.v_marge_hb.set("4")
        app.update()  # ne doit plus provoquer d'erreur Tcl
        app.liste.append(Etiquette("Soude", groupe="base").valider())
        app._rafraichir_liste()
        assert "Soude" in (tmp_path / "session.json").read_text("utf-8")  # sauvegarde automatique
    finally:
        app._quitter()


def test_reservation_puis_ajout_sans_faux_conflit(registre_temp):
    """Régression v2.3 : un identifiant réservé pour une étiquette ne doit pas être signalé en conflit
    quand cette même étiquette (avec légende) est ajoutée ou imprimée."""
    ident = registre_temp.reserver(1, "RH-", "Acide sulfurique")[0]
    e = Etiquette("Acide sulfurique", qr=True, identifiant=ident, legende="Scanner : fiche ligne").valider()
    assert registre_temp.conflit(e) is None
    qr_seul = Etiquette("", type="qr", identifiant=registre_temp.reserver(1, "RH-", "")[0]).valider()
    assert registre_temp.conflit(qr_seul) is None
    autre = Etiquette("Soude", qr=True, identifiant=ident).valider()
    assert "Acide sulfurique" in registre_temp.conflit(autre)          # vrai conflit : autre fluide
    registre_temp.enregistrer([e])
    assert registre_temp.conflit(e) is None
    assert registre_temp.conflit(Etiquette("Acide sulfurique", qr=True, identifiant=ident, legende="Autre").valider())


def test_petit_ecran_formulaire_accessible(tmp_path, monkeypatch):
    """Écran réduit : le formulaire défile, la molette fonctionne, la liste reste visible."""
    tk = pytest.importorskip("tkinter")
    try:
        r = tk.Tk()
        r.destroy()
    except tk.TclError:
        pytest.skip("pas d'affichage disponible")
    from etiquettes import gui, modele
    monkeypatch.setattr(gui, "USER_DIR", tmp_path)
    monkeypatch.setattr(gui, "FICHIER_SESSION", tmp_path / "session.json")
    monkeypatch.setattr(modele, "USER_DIR", tmp_path)
    app = gui.Application()
    try:
        app.geometry("1000x520")
        app.update()
        app._ajuster_separateur()
        app.update()
        f = app.defil_form
        assert f.interieur.winfo_reqheight() > f.canvas.winfo_height()     # le formulaire ne tient pas…
        assert f.barre.winfo_ismapped()                                     # …donc une barre de défilement
        assert app._pan.winfo_height() - app._pan.sashpos(0) >= 180          # la liste reste visible
        avant = f.canvas.yview()[0]
        f._defiler(None, 1)                                                  # molette vers le bas
        app.update()
        assert f.canvas.yview()[0] > avant
        f.canvas.yview_moveto(1.0)
        app.update()
        y = app.btn_ajouter.winfo_rooty() - f.canvas.winfo_rooty()
        assert 0 <= y <= f.canvas.winfo_height() - app.btn_ajouter.winfo_height()  # dernier bouton atteignable
    finally:
        app._quitter()


# --- v2.8 : texte libre enrichi, rouleau, affichage mis à l'échelle ------------------
TEXTE = ("[gras]Compteur EDI[/gras]\nAlarme si [souligne]> 14 °f[/souligne] ou [barre]hors[/barre] échelle\n"
         "[taille=9][italique]Appeler l'astreinte PUS[/italique][/taille]")


def test_texte_riche_aller_retour():
    from etiquettes.texte_riche import analyser, serialiser, texte_brut
    lignes = analyser(TEXTE)
    assert len(lignes) == 3 and lignes[0][0].gras and lignes[2][0].italique and lignes[2][0].taille_pt == 9
    assert analyser(serialiser(lignes)) == lignes
    assert texte_brut(TEXTE).split("\n")[1] == "Alarme si > 14 °f ou hors échelle"
    assert texte_brut("crochet [[x]") == "crochet [x]"
    assert analyser("[b]x[/b][taille=999]y")[0][1].taille_pt == 200      # alias + borne
    assert analyser("[gras]non fermé")[0][0].gras                         # tolérant


def test_texte_libre_rendu():
    from etiquettes.mise_en_page import POLICE_GRAS, POLICE_ITALIQUE
    e = Etiquette("", texte_libre=TEXTE, referentiel="mono", sens="aucun", hauteur_mm=40).valider()
    assert e.libelle == "Compteur EDI" and e.nom_fichier() == "Compteur_EDI"
    r = mettre_en_page(e)
    textes = [p for p in r.primitives if isinstance(p, Texte)]
    assert {p.police for p in textes} >= {POLICE_GRAS, POLICE_ITALIQUE}
    assert all(0 < p.y < r.hauteur and p.x >= 0 for p in textes)          # rien ne déborde
    traits = [p for p in r.primitives if hasattr(p, "points") and len(p.points) == 2 and p.contour
              and abs(p.points[0][1] - p.points[1][1]) < 1e-9]
    assert len(traits) == 2                                                # souligné + barré
    lignes = sorted({round(p.y, 2) for p in textes}, reverse=True)
    assert len(lignes) == 3 and lignes[0] - lignes[1] > 0 and lignes[1] - lignes[2] > 0


def test_texte_libre_trop_grand_reduit():
    e = Etiquette("", texte_libre="[taille=80]ÉNORME[/taille]\nsuite", hauteur_mm=26, referentiel="mono").valider()
    r = mettre_en_page(e)
    assert any("réduit" in a for a in r.avertissements)
    assert all(0 < p.y < r.hauteur for p in r.primitives if isinstance(p, Texte))


@pytest.mark.parametrize("align", ["gauche", "centre", "droite"])
def test_texte_libre_alignement(align):
    e = Etiquette("", texte_libre="court\nune ligne beaucoup plus longue", alignement=align, sens="aucun",
                  referentiel="mono", hauteur_mm=30).valider()
    t = [p for p in mettre_en_page(e).primitives if isinstance(p, Texte)]
    court, long_ = t[0], t[1]
    if align == "gauche":
        assert court.x == pytest.approx(long_.x)
    else:
        assert court.x > long_.x


def test_texte_libre_csv_et_validation(tmp_path):
    e = Etiquette("", texte_libre=TEXTE, alignement="gauche").valider()
    relu, err = lire_csv(ecrire_csv([e], tmp_path / "t.csv"))
    assert not err and relu[0].texte_libre == e.texte_libre and relu[0].alignement == "gauche"
    with pytest.raises(ValueError, match="texte libre"):
        Etiquette("").valider()
    with pytest.raises(ValueError, match="Alignement"):
        Etiquette("x", alignement="justifie").valider()
    assert Etiquette("", texte_libre="\n\n  [gras][/gras]\nA\t B  \n\n").valider().texte_libre == "A  B"


def test_adaptation_au_rouleau():
    from etiquettes.rendu_pdf import adapter_au_rouleau, centrer_sur_rouleau, pages_unitaires, rotations
    e = Etiquette("Compteur EDI", complement="Alarme si > 14 °f ou hors échelle", groupe="eau", hauteur_mm=50,
                  referentiel="mono").valider()
    p = pages_unitaires([e], 5, 0)[0]
    assert p.hauteur > 50                                   # sans rouleau : page plus large que 50 mm -> traits rognés
    ad, av = adapter_au_rouleau([e], 50, 5, 0)
    assert ad[0].hauteur_mm < 50 and av and e.hauteur_mm == 50        # l'original n'est pas modifié
    pages = pages_unitaires(ad, 5, 0)
    rots = rotations(pages, "auto", 108)
    assert (pages[0].hauteur if rots[0] else pages[0].largeur) <= 50.05
    centree = centrer_sur_rouleau(pages, rots, 50)[0]
    assert (centree.hauteur if rots[0] else centree.largeur) == pytest.approx(50)
    r, x, y = centree.elements[0]
    # marge identique des deux côtés du rouleau
    if rots[0]:
        assert y == pytest.approx(50 - y - r.hauteur - 2 * (r.primitives[-1].epaisseur / 2), abs=0.06)
    assert adapter_au_rouleau([e], 0)[0][0] is e            # 0 = rouleau non précisé : inchangé
    with pytest.raises(ValueError):
        adapter_au_rouleau([e], 8, 5, 0)                     # rouleau plus étroit que les marges


def _app_test(tmp_path, monkeypatch, echelle=None):
    tk = pytest.importorskip("tkinter")
    try:
        r = tk.Tk()
        r.destroy()
    except tk.TclError:
        pytest.skip("pas d'affichage disponible")
    from etiquettes import gui, modele
    monkeypatch.setattr(gui, "USER_DIR", tmp_path)
    monkeypatch.setattr(gui, "FICHIER_SESSION", tmp_path / "session.json")
    monkeypatch.setattr(modele, "USER_DIR", tmp_path)
    if echelle:
        init = tk.Tk.__init__

        def init_echelle(self, *a, **k):
            init(self, *a, **k)
            self.tk.call("tk", "scaling", echelle)
        monkeypatch.setattr(tk.Tk, "__init__", init_echelle)
    return gui.Application()


def test_editeur_riche_saisie(tmp_path, monkeypatch):
    app = _app_test(tmp_path, monkeypatch)
    try:
        ed, t = app.editeur, app.editeur.texte

        def taper(txt):
            for c in txt:
                ed._touche(type("E", (), {"state": 0, "char": c})())
        taper("Titre")
        t.tag_add("sel", "1.0", "1.end")
        ed.basculer("gras")
        t.tag_remove("sel", "1.0", "end")
        t.mark_set("insert", "end -1c")
        ed._suivre_curseur()
        assert "gras" in ed._style_saisie                    # la saisie continue en gras
        ed.basculer("gras")
        t.insert("insert", "\n")
        ed.v_taille.set("12")
        ed.appliquer_taille()
        ed.basculer("souligne")
        taper("ligne 2")
        ed._appliquer()
        assert app.v_texte_libre.get() == "[gras]Titre[/gras]\n[taille=12][souligne]ligne 2[/souligne][/taille]"
        app._ajouter_ou_maj()
        assert app.liste[-1].libelle == "Titre"
        ed.charger("")
        app.tree.selection_set(str(len(app.liste) - 1))
        app._editer_selection()
        assert ed.balisage() == app.liste[-1].texte_libre    # rechargement fidèle
    finally:
        app._quitter()


def test_liste_lisible_avec_mise_a_echelle(tmp_path, monkeypatch):
    """Windows 150 % : la hauteur des lignes de la liste suit la police (plus de chevauchement)."""
    import tkinter.font as tkfont
    from tkinter import ttk
    app = _app_test(tmp_path, monkeypatch, echelle=2.0)
    try:
        assert app.echelle == pytest.approx(1.5, abs=0.01)
        hauteur = int(ttk.Style(app).lookup("Treeview", "rowheight"))
        assert hauteur >= tkfont.Font(app, font=app.police_base).metrics("linespace") + 4
        assert app.icones.disque.width() == app.px(18)
    finally:
        app._quitter()


# --- v2.9 : hauteur du ruban continu --------------------------------------------------
@pytest.mark.parametrize("ref", ["mono", "iso20560", "nfx08100"])
@pytest.mark.parametrize("ruban", [26, 50, 100])
def test_hauteur_pour_ruban(ruban, ref):
    """L'étiquette remplit le ruban sans être réduite, même courte, et la tête TSC l'accepte."""
    from etiquettes import tspl
    from etiquettes.rendu_pdf import (
        adapter_au_rouleau,
        centrer_sur_rouleau,
        hauteur_pour_ruban,
        pages_unitaires,
        rotations,
    )
    h = hauteur_pour_ruban(ruban, 5, ref)
    etqs = [Etiquette("Air", hauteur_mm=h, referentiel=ref).valider(),
            Etiquette("Acide sulfurique", "H2SO4", "96 %", "acide", ["corrosif"], hauteur_mm=h, referentiel=ref).valider(),
            Etiquette("Vanne", type="qr", identifiant="X-1", hauteur_mm=h, referentiel=ref).valider()]
    adaptees, avert = adapter_au_rouleau(etqs, ruban, 5, 0, True)
    assert all(a.hauteur_mm == h for a in adaptees[:2]) and not [x for x in avert if "Vanne" not in x]
    pages = pages_unitaires(adaptees, 5, 0)
    rots = rotations(pages, True)
    assert all(ruban - 0.3 <= p.hauteur <= ruban + 0.05 for p in pages[:2])
    pages = centrer_sur_rouleau(pages, rots, ruban)
    assert not tspl.verifier(pages, rots, tspl.ReglagesTSPL())


def test_choix_du_ruban_interface(tmp_path, monkeypatch, registre_temp):
    from etiquettes import dialogues, gui
    app = _app_test(tmp_path, monkeypatch)
    try:
        monkeypatch.setattr(dialogues.impression, "disponible", lambda: (True, ""))
        monkeypatch.setattr(dialogues.impression, "lister_imprimantes", lambda: (["TSC TC210"], "TSC TC210"))
        questions = []
        monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: questions.append(a) or True)
        app.v_nom.set("Air")
        app.v_hauteur.set("38")
        app._ajouter_ou_maj()
        for ruban in (50, 26, 100):
            app.v_ruban.set(f"{ruban} mm")
            app._choisir_ruban()
        assert len(questions) == 1 and app.liste[0].ruban_mm == 50   # demandé une fois : la ligne garde ensuite son ruban
        assert 30 < app.liste[0].hauteur_mm < 50
        app.v_ruban.set("50 mm")
        app._choisir_ruban()
        d = dialogues.DialogueImpression(app, "liste")
        assert d.v_mode.get() == "Une par page" and d.v_largeur_support.get() == "50.0"
        assert d.rots == [True] and d.pages[0].hauteur == pytest.approx(50) and not d.avert_rouleau
        d.v_mode.set("Planche")
        d._calculer()
        assert d.rots == [False]                                # planche A4 : pas de rotation forcée
        d.v_mode.set("Une par page")
        d.v_largeur_support.set("26")
        d._memoriser()                                          # changement fait dans la fenêtre Imprimer
        assert app.ruban_mm() == 26
        d.destroy()
        app._sauver_session()
        app.v_ruban.set(gui.RUBAN_LIBRE)
        app.reglages_impression = {}
        app._charger_session()
        assert app.ruban_mm() == 26                             # retrouvé au prochain lancement
    finally:
        app._quitter()


# --- v2.10 : colonne « ruban » du CSV --------------------------------------------------
ENTETE_RUBAN = "produit;complement;hauteur;quantite;referentiel;type;ruban\n"


def _csv(tmp_path, *lignes, entete=ENTETE_RUBAN):
    f = tmp_path / "r.csv"
    f.write_text(entete + "\n".join(lignes) + "\n", encoding="utf-8")
    return f


@pytest.mark.parametrize("ruban", [26, 50, 100])
@pytest.mark.parametrize("ref", ["mono", "iso20560", "nfx08100"])
def test_csv_ruban_donne_la_hauteur(tmp_path, ruban, ref):
    from etiquettes.lot import rubans_du_csv
    from etiquettes.rendu_pdf import hauteur_pour_ruban
    f = _csv(tmp_path, f"Soude;L-1;;5;{ref};;{ruban} mm", f"Azote;L-2;;1;{ref};;", f"Eau;L-3;20;1;{ref};;{ruban}")
    assert rubans_du_csv(f) == {ruban: 2}
    etqs, err = lire_csv(f, {"hauteur_mm": 77})
    h = hauteur_pour_ruban(ruban, 5, ref)
    assert not err and [e.hauteur_mm for e in etqs] == [h, h, 20]  # case vide : le ruban du fichier
    assert lire_csv(f, {"marge_hb": 2})[0][0].hauteur_mm == hauteur_pour_ruban(ruban, 2, ref) > h


def test_csv_sans_ruban_inchange(tmp_path):
    from etiquettes.lot import rubans_du_csv
    f = _csv(tmp_path, "Soude;;;1;mono;;", "Azote;;30;1;mono;;")
    assert rubans_du_csv(f) == {}
    assert [e.hauteur_mm for e in lire_csv(f, {"hauteur_mm": 44})[0]] == [44, 30]
    assert [e.hauteur_mm for e in lire_csv(f, {"hauteur_mm": 44}, ruban=26)[0]] == [pytest.approx(14.6, abs=2), 30]


def test_csv_plusieurs_rubans(tmp_path, registre_temp):
    from etiquettes.lot import rubans_du_csv
    f = _csv(tmp_path, "Soude;L-1;;5;mono;;26", "V-1;;;1;mono;qr;50", "V-2;;;1;mono;qr;26", "Azote;;;1;mono;;",
             "Eau;;;1;mono;;38", ";;;;;;26")
    assert rubans_du_csv(f) == {26: 2, 50: 1}
    etqs, err = lire_csv(f, ruban=26)
    assert [e.nom for e in etqs] == ["Soude", "V-2"]
    assert etqs[1].identifiant == "RH-00001"  # aucun numéro consommé pour l'autre ruban
    assert len(err) == 2 and "ligne 5 : Ruban manquant" in err[0] and "ligne 6 : Ruban inconnu" in err[1]


def test_csv_ruban_aller_retour(tmp_path):
    from etiquettes.lot import rubans_du_csv
    etqs, _ = lire_csv(_csv(tmp_path, "Soude;L-1;;5;mono;;50"))
    etqs[0].couleur = "vert"
    f = ecrire_csv(etqs, tmp_path / "e.csv")
    assert rubans_du_csv(f) == {50: 1}
    assert [e.to_dict() for e in lire_csv(f)[0]] == [e.to_dict() for e in etqs]


def test_modele_fourni_deux_rubans():
    from pathlib import Path

    from etiquettes.lot import rubans_du_csv
    f = Path(__file__).parents[1] / "exemples" / "modele_liste_impression.csv"
    etqs, err = lire_csv(f)
    assert not err and rubans_du_csv(f) == {26: 3, 50: 2} and {e.couleur for e in etqs} == {"violet", "vert", "gris"} and sum(e.quantite for e in etqs) == 12


def test_ligne_de_commande_ruban(tmp_path, registre_temp, capsys):
    import re

    from etiquettes.__main__ import main
    f = _csv(tmp_path, "Air;;;2;mono;;26", "Acide sulfurique;96 % — L-101;;1;mono;;50")
    prn = tmp_path / "r.prn"
    assert main(["lot", str(f), "-o", str(prn)]) == 0           # plusieurs rubans : un fichier chacun
    assert sorted(p.name for p in tmp_path.glob("*.prn")) == ["r_26mm.prn", "r_50mm_violet.prn"]
    for ruban in (26, 50):
        assert main(["lot", str(f), "-o", str(prn), "--ruban", str(ruban)]) == 0
        tailles = re.findall(rb"SIZE ([\d.]+) mm", prn.read_bytes())
        assert tailles == [str(ruban).encode()]  # l'étiquette remplit le ruban, même courte
    assert main(["lot", str(f), "-o", str(prn), "--ruban", "100"]) == 2


def test_marge_3_mm_choisie_conservee(tmp_path, monkeypatch):
    """« 2.10.0 » < « 2.6 » en texte : la marge de 3 mm ne doit pas être remise à 5 à chaque lancement."""
    app = _app_test(tmp_path, monkeypatch)
    try:
        app.v_marge_hb.set("3")
        app._sauver_session()
        app.v_marge_hb.set("5")
        app._charger_session()
        assert app.v_marge_hb.get() == "3"
    finally:
        app._quitter()


# --- v2.11 : couleur du ruban, lots et impression guidée --------------------------------
ENTETE_LOTS = "produit;complement;quantite;referentiel;ruban;couleur\n"
LISTE_LOTS = ["Soude;L-1;2;mono;50;Verte", "Azote;L-2;1;mono;26;fuchsia", "Eau adoucie;L-3;3;mono;50;vert",
              "Vapeur;L-4;1;mono;26;VERT", "Air comprimé;L-5;4;mono;26;Fuchsia"]


def test_couleur_ecrite_toujours_pareil():
    from etiquettes.modele import lire_couleur
    assert {lire_couleur(c) for c in ("Vert", " VERTE ", "vert")} == {"vert"}
    assert lire_couleur("Bleue-claire") == lire_couleur("bleu_clair") == lire_couleur("Bleu Ciel") == "bleu ciel"
    assert lire_couleur("JAUNE ORANGE") == lire_couleur("Jaune orangé") == "jaune orangé"
    assert lire_couleur("Doré") == lire_couleur("DORE") == "dore"
    assert lire_couleur("bleu fonce") == lire_couleur("Bleue foncée") == "bleu foncé"
    assert lire_couleur("Fuchsia") == "fuchsia" and lire_couleur("") == lire_couleur(None) == ""


def test_lots_regroupes_par_ruban(tmp_path):
    from etiquettes.lots import organiser
    etqs, err = lire_csv(_csv(tmp_path, *LISTE_LOTS, entete=ENTETE_LOTS))
    assert not err

    def resume(charge=None):
        return [(*lot.cle, [e.complement for e in lot.etiquettes], lot.quantite) for lot in organiser(etqs, charge)]
    fuchsia, vert26, vert50 = (26, "fuchsia", ["L-2", "L-5"], 5), (26, "vert", ["L-4"], 1), (50, "vert", ["L-1", "L-3"], 5)
    assert resume() == [fuchsia, vert26, vert50]
    assert resume((26, "vert")) == [vert26, fuchsia, vert50]            # ruban déjà chargé, puis même hauteur
    assert resume((50, "vert")) == [vert50, fuchsia, vert26]
    assert resume((100, "noir")) == resume()
    assert [lot.suffixe for lot in organiser(etqs)] == ["26mm_fuchsia", "26mm_vert", "50mm_vert"]
    assert organiser([Etiquette("X"), *etqs])[-1].cle == (0, "")     # sans ruban : en dernier


def test_import_melange_range_la_liste(tmp_path, monkeypatch, registre_temp):
    from etiquettes import gui
    app = _app_test(tmp_path, monkeypatch)
    try:
        f = _csv(tmp_path, *LISTE_LOTS, entete=ENTETE_LOTS)
        monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **k: str(f))
        app._importer_csv()
        assert [e.complement for e in app.liste] == ["L-2", "L-5", "L-4", "L-1", "L-3"]
        assert "hors catalogue : fuchsia." in app.v_statut.get()
        assert "3 rubans" in app.v_statut.get() and "3 lots" in app.v_compteur.get()
        app.tree.selection_set("1")
        app._deplacer(1)                                              # L-5 (fuchsia) ne passe pas chez les verts
        assert [e.complement for e in app.liste][:3] == ["L-2", "L-5", "L-4"]
        app._editer_selection()
        assert app.ruban_mm() == 26 and app.v_couleur.get() == "fuchsia"
        app.v_couleur.set("Verte")
        app._ajouter_ou_maj()
        assert [e.complement for e in app.liste] == ["L-2", "L-5", "L-4", "L-1", "L-3"]
        assert app.liste[1].couleur == "vert" and app.tree.selection() == ("1",)
        app.v_ruban.set("100 mm")
        app.v_couleur.set("jaune")
        app.tree.selection_set("0", "1")
        app._appliquer_ruban()
        assert [(e.complement, e.ruban_mm, e.couleur) for e in app.liste][-2:] == [("L-2", 100, "jaune"), ("L-5", 100, "jaune")]
        assert app.liste[-1].hauteur_mm > 80
        app._sauver_session()
        avant = [e.to_dict() for e in app.liste]
        app.liste.clear()
        app._charger_session()
        assert [e.to_dict() for e in app.liste] == avant
    finally:
        app._quitter()


def _attendre(app, condition, delai=8.0):
    import time
    fin = time.monotonic() + delai
    while not condition():
        assert time.monotonic() < fin, "délai dépassé"
        app.update()
        time.sleep(0.01)


@pytest.fixture
def impression_guidee(tmp_path, monkeypatch, registre_temp):
    """Fenêtre d'impression par lots ouverte depuis la vraie fenêtre Imprimer, avec une fausse TSC."""
    from etiquettes import dialogues
    app = _app_test(tmp_path, monkeypatch)
    ctx = {"envois": [], "sons": [], "file": set(), "panne": None}

    def envoyer(imp, donnees, titre):
        if ctx["panne"]:
            raise dialogues.impression.ErreurImpression(ctx["panne"])
        ctx["envois"].append((titre, donnees))
        ctx["file"].add(titre)
    monkeypatch.setattr(dialogues.impression, "disponible", lambda: (True, ""))
    monkeypatch.setattr(dialogues.impression, "lister_imprimantes", lambda: (["TSC TC210"], "TSC TC210"))
    monkeypatch.setattr(dialogues.impression, "envoyer_brut", envoyer)
    monkeypatch.setattr(dialogues.impression, "travail_en_attente", lambda imp, titre: titre in ctx["file"])
    monkeypatch.setattr(dialogues, "signal_sonore", lambda w, fin=False: ctx["sons"].append(fin))
    monkeypatch.setattr(dialogues.DialogueLots, "INTERVALLE_MS", 20)
    app.liste.extend(lire_csv(_csv(tmp_path, *LISTE_LOTS, entete=ENTETE_LOTS))[0])
    app._rafraichir_liste()

    def ouvrir():
        d = dialogues.DialogueImpression(app, "liste")
        assert "3 lot(s)" in d.v_info.get()
        d._imprimer()
        return next(w for w in app.winfo_children() if isinstance(w, dialogues.DialogueLots))
    ctx.update(app=app, ouvrir=ouvrir, dialogues=dialogues)
    yield ctx
    app._quitter()


def test_impression_guidee_lot_par_lot(impression_guidee):
    import re
    c = impression_guidee
    app, d = c["app"], c["ouvrir"]()
    attendus = [("Ruban 26 mm — FUCHSIA", b"26"), ("Ruban 26 mm — VERT", b"26"), ("Ruban 50 mm — VERT", b"50")]
    for i, (titre, largeur) in enumerate(attendus):
        assert d.etat == "verifier" and d.v_titre.get() == titre and len(c["envois"]) == i  # rien sans validation
        assert c["sons"] == [False] * (i + 1)
        d.btn_ok.invoke()
        _attendre(app, lambda: d.etat == "attente")
        nom, donnees = c["envois"][i]
        assert titre in nom and set(re.findall(rb"SIZE ([\d.]+) mm", donnees)) == {largeur}
        for _ in range(8):
            app.after(20)
            app.update()
        assert d.etat == "attente" and len(c["sons"]) == i + 1        # le lot suivant attend la fin du précédent
        c["file"].clear()
        _attendre(app, lambda: d.etat != "attente")
    assert d.etat == "fini" and c["sons"][-1] is True and "3 lot(s) sur 3" in d.v_consigne.get()
    assert donnees.count(b"BITMAP") == 5
    d.btn_ok.invoke()
    assert app.v_statut.get().startswith("✔") and app.ruban_charge == (50, "vert")
    d = c["ouvrir"]()                                                 # le ruban resté en place passe en premier
    assert d.v_titre.get() == "Ruban 50 mm — VERT"
    d.destroy()


def test_impression_guidee_panne_passer_arreter(impression_guidee, monkeypatch):
    c = impression_guidee
    app, d = c["app"], c["ouvrir"]()
    erreurs = []
    monkeypatch.setattr(c["dialogues"].messagebox, "showerror", lambda *a, **k: erreurs.append(a))
    c["panne"] = "imprimante éteinte"
    d.btn_ok.invoke()
    _attendre(app, lambda: d.etat == "verifier")
    assert "imprimante éteinte" in erreurs[0][1] and d.i == 0 and not d.faits   # même lot, à relancer
    c["panne"] = None
    d.btn_passer.invoke()
    assert d.v_titre.get() == "Ruban 26 mm — VERT"
    d.btn_ok.invoke()
    d._arreter()                                                      # sans effet pendant l'envoi
    assert d.winfo_exists()
    _attendre(app, lambda: d.etat == "attente")
    d.btn_ok.invoke()                                                 # l'opérateur confirme lui-même la fin
    assert d.etat == "verifier" and d.v_titre.get() == "Ruban 50 mm — VERT"
    d.btn_arreter.invoke()
    statut = app.v_statut.get()
    assert len(c["envois"]) == 1 and "1 lot(s) sur 3" in statut
    assert "26 mm — FUCHSIA" in statut and "50 mm — VERT" in statut      # ce qui reste à imprimer est dit


def test_file_windows_travail_fini(monkeypatch):
    import sys
    import types

    from etiquettes import impression
    faux = types.SimpleNamespace(OpenPrinter=lambda n: 1, ClosePrinter=lambda h: None, EnumJobs=lambda *a: travaux)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "win32print", faux)
    for statut, attendu in ((0, True), (0x10, True), (0x80, False), (0x100, False)):
        travaux = [{"pDocument": "lot 1", "Status": statut}]
        assert impression.travail_en_attente("TSC", "lot 1") is attendu
    assert impression.travail_en_attente("TSC", "autre") is False

    def refus(nom):
        raise OSError("accès refusé")
    faux.OpenPrinter = refus
    assert impression.travail_en_attente("TSC", "lot 1") is None      # inconnu : ne pas conclure que c'est fini


def test_ligne_en_modification_suivie(tmp_path, monkeypatch, registre_temp):
    from etiquettes import gui
    app = _app_test(tmp_path, monkeypatch)
    try:
        app.liste.append(Etiquette("Eau", complement="à modifier", ruban_mm=50, couleur="vert"))
        app._rafraichir_liste()
        app.tree.selection_set("0")
        app._editer_selection()
        f = _csv(tmp_path, *LISTE_LOTS, entete=ENTETE_LOTS)
        monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **k: str(f))
        app._importer_csv()                                           # 3 lignes en 26 mm passent devant
        assert app.index_edition == 3 and "ligne 4" in app.btn_ajouter.cget("text")
        app.v_complement.set("modifié")
        app._ajouter_ou_maj()
        assert sorted(e.complement for e in app.liste) == ["L-1", "L-2", "L-3", "L-4", "L-5", "modifié"]
    finally:
        app._quitter()


def test_ruban_noir_rappelle_l_encre(impression_guidee):
    app = impression_guidee["app"]
    for e in app.liste:
        e.couleur = "noir" if e.ruban_mm == 26 else "jaune orangé"
    d = impression_guidee["dialogues"].DialogueImpression(app, "liste")
    d._imprimer()
    d = next(w for w in app.winfo_children() if isinstance(w, impression_guidee["dialogues"].DialogueLots))
    assert "encre" in d.v_consigne.get()
    d.btn_passer.invoke()
    assert d.v_titre.get() == "Ruban 50 mm — JAUNE ORANGÉ" and "encre" not in d.v_consigne.get()
    d.destroy()


# --- v2.12 : eau ultrapure, couleurs habituelles, incendie ------------------------------
def test_eaux_sans_h2o_et_noms_abreges(tmp_path):
    assert not [p["nom"] for p in charger_catalogue() if p["formule"] == "H2O"]
    etqs, err = lire_csv(_csv(tmp_path, "EDI;1;mono;26", "eup;1;mono;26", "Eau osmosée;1;mono;26", "Concentrat;1;mono;26",
                              "Diluat;1;mono;26", entete="produit;quantite;referentiel;ruban\n"))
    assert not err and [(e.nom, e.formule, e.groupe, e.couleur) for e in etqs] == [
        ("Eau déionisée", "EDI", "eau", "vert"), ("Eau ultrapure", "EUP", "eau", "vert"), ("Eau osmosée", "", "eau", "vert"),
        ("Concentrat", "", "eau", "vert"), ("Diluat", "", "eau", "vert")]


def test_couleur_habituelle_du_ruban(tmp_path):
    lignes = ["Acide chlorhydrique;26;", "Acide chlorhydrique;26;vert", "Soude;26;Rose", "Peroxyde d'hydrogène;26;",
              "Acétone;26;", "Réseau sprinkler;50;", "Azote;26;", "Saumure;26;"]
    etqs, err = lire_csv(_csv(tmp_path, *lignes, entete="produit;ruban;couleur\n"))
    assert not err and [e.couleur for e in etqs] == ["violet", "vert", "violet", "violet", "marron", "rouge", "", "vert"]
    assert not lire_csv(_csv(tmp_path, "Soude;", entete="produit;ruban\n"))[0][0].couleur   # pas de ruban : pas de couleur
    for p in charger_catalogue():  # tout produit dangereux non gazeux est imprimé sur le ruban de la chimie
        if p["pictos"] and p["groupe"] not in ("gaz", "gaz_inflammable", "extinction"):
            from etiquettes.modele import couleur_ruban_habituelle
            assert couleur_ruban_habituelle(p["groupe"], p) == (
                "marron" if p["groupe"] == "liquide_inflammable" else "violet"), p


def test_eaux_vertes_et_caloporteurs(tmp_path):
    noms = ["Eau brute", "Eau industrielle", "Eau de ville", "Eau chaude", "Eau mitigée", "Eau froide", "Eau glacée"]
    etqs, err = lire_csv(_csv(tmp_path, *(f"{n};50;" for n in noms), "Eau glacée;50;eau", "Boucle X;50;caloporteur_froid",
                              entete="produit;ruban;groupe\n"))
    assert not err and [e.couleur for e in etqs] == ["vert"] * 3 + ["orange"] * 2 + ["bleu"] * 4
    assert not any(e.formule for e in etqs)
    assert [e.groupe for e in etqs][3:7] == ["caloporteur_chaud"] * 2 + ["caloporteur_froid"] * 2


def test_signaux_incendie(tmp_path):
    from etiquettes.mise_en_page import Image, mettre_en_page
    from etiquettes.pictos import picto
    assert normaliser_picto("F002") == normaliser_picto("f2") == "incendie-ria"
    etqs, err = lire_csv(_csv(tmp_path, "Extincteur;mono;", "Extincteur;iso20560;", "Réseau RIA;mono;double",
                              entete="produit;referentiel;sens\n"), {"sens": "double"})
    assert not err and [e.sens for e in etqs] == ["aucun", "aucun", "double"]
    dessins = [[p.picto for p in mettre_en_page(e).primitives if isinstance(p, Image)] for e in etqs]
    assert dessins == [["incendie-extincteur-noir"], ["incendie-extincteur"], ["incendie-ria-noir"]]
    trait = picto("incendie-extincteur-noir", 200)
    assert trait.getpixel((190, 30))[3] < 30 and trait.getpixel((60, 150))[3] > 220   # fond libre, symbole noir
    assert {c[:3] for _, c in trait.getcolors(100000)} == {(0, 0, 0)}


def test_choix_du_produit_couleur_et_sens(tmp_path, monkeypatch, registre_temp):
    app = _app_test(tmp_path, monkeypatch)
    try:
        def choisir(nom):
            app.v_catalogue.set(nom)
            app._appliquer_produit()
            return app.v_couleur.get(), app.v_sens.get()
        app.v_sens.set("double")
        assert choisir("Acide chlorhydrique") == ("violet", "double")
        assert choisir("Eau ultrapure") == ("vert", "double")
        assert choisir("Eau glacée") == ("bleu", "double")
        assert choisir("Extincteur") == ("rouge", "aucun")
        assert choisir("Alarme incendie") == ("rouge", "aucun")
        app.v_sens.set("gauche")
        assert choisir("Azote") == ("", "gauche")                     # sens changé à la main : gardé
        app.v_sens.set("double")
        app.v_couleur.set("jaune")
        assert choisir("Azote") == ("jaune", "double")                # pas de couleur habituelle : choix gardé
        assert choisir("Eau déionisée") == ("vert", "double") and app.v_formule.get() == "EDI"
    finally:
        app._quitter()
