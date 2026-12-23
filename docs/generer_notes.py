"""Fabrique la note CSV et la fiche express (PDF) à la racine du dépôt.

    python docs/generer_notes.py

Textes à relire à chaque version ; captures annotées : docs/note_liste.png, docs/fiche_*.png.
"""
import re
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
from etiquettes import __version__  # noqa: E402
from etiquettes.modele import FONT_BOLD, FONT_REGULAR  # noqa: E402

V = ".".join(__version__.split(".")[:2])
pdfmetrics.registerFont(TTFont("Sans", str(FONT_REGULAR)))
pdfmetrics.registerFont(TTFont("Sans-Bold", str(FONT_BOLD)))
pdfmetrics.registerFontFamily("Sans", normal="Sans", bold="Sans-Bold", italic="Sans", boldItalic="Sans-Bold")

NUIT, BLEU, ROUGE, GRIS = (colors.HexColor(c) for c in ("#1E293B", "#0B5CAD", "#C81E1E", "#6B7280"))
LARGEUR = A4[0] - 102


def style(nom, taille=10, **k):
    k = {"textColor": colors.HexColor("#1F2937"), "fontName": "Sans", "leading": taille * 1.42, **k}
    return ParagraphStyle(nom, fontSize=taille, **k)


TEXTE = style("texte", leftIndent=6, spaceAfter=4)
PUCE = style("puce", leftIndent=6)
CELL = style("cellule", 9, leading=12)
TETE = style("tete", 9, fontName="Sans-Bold", textColor=colors.white)
H1 = style("h1", 15.5, fontName="Sans-Bold", textColor=BLEU, leftIndent=6, spaceBefore=7, spaceAfter=5)
H2 = style("h2", 11.5, fontName="Sans-Bold", leftIndent=6, spaceBefore=7, spaceAfter=4)


def gras(t):
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)


def p(t, s=TEXTE):
    return Paragraph(gras(t), s)


class Pastille(Flowable):
    def __init__(self, n):
        super().__init__()
        self.n, self.width, self.height = n, 18, 16

    def draw(self):
        c = self.canv
        c.setFillColor(ROUGE)
        c.circle(9, 8, 8.2, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Sans-Bold", 8.5)
        c.drawCentredString(9, 5, str(self.n))


def etapes(lignes, debut=1, pas=3):
    t = Table([[Pastille(n), p(l, PUCE)] for n, l in enumerate(lignes, debut)], colWidths=[22, LARGEUR - 22])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), pas), ("BOTTOMPADDING", (0, 0), (-1, -1), pas)]))
    return t


def bandeau(titre, sous_titre, taille=20):
    t = Table([[p(titre, style("bt", taille, fontName="Sans-Bold", textColor=colors.white))],
               [p(sous_titre, style("bs", 10, textColor=colors.HexColor("#CBD5E1")))]], colWidths=[LARGEUR])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), NUIT), ("LEFTPADDING", (0, 0), (-1, -1), 13),
                           ("TOPPADDING", (0, 0), (-1, 0), 10), ("BOTTOMPADDING", (0, 1), (-1, 1), 12)]))
    return [t, Spacer(1, 8)]


def encadre(titre, texte, attention=True):
    fond, trait = ("#FDF2C4", "#D97706") if attention else ("#E8F0FB", "#0B5CAD")
    t = Table([[p(f"**{titre}**<br/>{texte}", CELL)]], colWidths=[LARGEUR])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(fond)),
                           ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor(trait)),
                           ("LEFTPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    return [Spacer(1, 5), t, Spacer(1, 5)]


def tableau(lignes, largeurs, clair=False):
    tete = style("tc", 9, fontName="Sans-Bold") if clair else TETE
    t = Table([[p(c, tete) for c in lignes[0]]] + [[p(c, CELL) for c in l] for l in lignes[1:]],
              colWidths=[LARGEUR * x / sum(largeurs) for x in largeurs], repeatRows=1)
    st = [("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#9CA3AF" if clair else "#D1D5DB")),
          ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DCFCE7") if clair else BLEU),
          ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
          ("LEFTPADDING", (0, 0), (-1, -1), 4 if clair else 5), ("RIGHTPADDING", (0, 0), (-1, -1), 1 if clair else 3)]
    if not clair:
        st.append(("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F4F6")]))
    t.setStyle(TableStyle(st))
    return t


def image(nom, largeur):
    i = Image(str(RACINE / "docs" / nom))
    i.drawHeight, i.drawWidth = i.drawHeight * largeur / i.drawWidth, largeur
    i.hAlign = "CENTER"
    return i


def ecrire(nom, titre, pied, contenu, numeros=True, marge=36):
    def bas(c, doc):
        c.setFont("Sans", 7.5)
        c.setFillColor(GRIS)
        c.drawString(51, 22, f"Générateur d'étiquettes v{V} — {pied}")
        if numeros:
            c.drawRightString(A4[0] - 51, 22, f"Page {doc.page}")
    f = RACINE / f"{nom}_v{V}.pdf"
    SimpleDocTemplate(str(f), pagesize=A4, leftMargin=45, rightMargin=45, topMargin=marge, bottomMargin=36,
                      title=titre, author="Générateur d'étiquettes").build(contenu, onFirstPage=bas, onLaterPages=bas)
    print(f)


def note_csv():
    entete = ["produit", "formule", "complement", "groupe", "pictos", "sens", "hauteur", "quantite", "referentiel", "ruban"]
    centre = style("legende", 8.5, textColor=GRIS, alignment=TA_CENTER)
    c = bandeau("Préparer et importer ma liste d'étiquettes (CSV)", f"Note pratique — Générateur d'étiquettes, version {V}")
    c += [
        p("Un fichier CSV est un simple tableau, que l'on remplit dans Excel ou GridCraft : **une ligne = une étiquette**. "
          "On l'importe ensuite d'un seul coup dans la liste d'impression, au lieu de tout saisir à la main."),
        p("L'essentiel", H2),
        etapes(["Ouvrez le modèle **modele_liste_impression.csv** dans Excel.",
                "Remplacez les exemples par vos étiquettes, **sans toucher à la première ligne**. Indiquez votre "
                "**ruban** (26, 50 ou 100) sur chaque ligne.",
                "Enregistrez en gardant le format **CSV**.",
                "Dans le logiciel, cliquez sur **Importer CSV…**, contrôlez la liste, puis imprimez."]),
        p("A. Créer le fichier CSV", H1),
        p("1. Partir d'un fichier existant", H2),
        p("• **Le modèle** : fichier **modele_liste_impression.csv**, fourni avec cette note (dossier **exemples** du projet). "
          "Faites-en une copie et travaillez sur la copie."),
        p("• **Ou votre propre liste** : dans le logiciel, ajoutez une ou deux étiquettes à la liste, puis cliquez sur "
          "**Exporter CSV…** Vous obtenez un fichier avec toutes les colonnes."),
        p("2. Remplir le tableau dans Excel", H2),
        tableau([entete,
                 ["Acide sulfurique", "", "96 % — L-101", "", "", "droite", "", "2", "mono", "50"],
                 ["Eau déminéralisée", "", "Départ", "", "", "droite", "", "4", "mono", "50"],
                 ["Eau glacée", "H2O", "Départ 7 °C", "eau", "", "droite", "", "3", "mono", "50"],
                 ["Acide chlorhydrique", "", "33 %", "", "GHS05|GHS07", "droite", "", "1", "mono", "50"]],
                [15, 10, 15.5, 9, 17, 7.5, 9.8, 10.2, 12.5, 8.5], clair=True),
        Spacer(1, 5),
        p("Avec le **ruban**, laissez la **hauteur** vide : le logiciel la calcule. Pour un produit du **catalogue** (lignes 1, "
          "2 et 4 de l'exemple), laissez vides la formule, le groupe et les pictos : le logiciel les remplit. Pour un **autre "
          "produit** (l'eau glacée), remplissez-les vous-même."),
        *encadre("Attention", "Le tableur transforme certaines saisies : 1/2 ou 12-5 deviennent des dates, 0012 devient 12. "
                 "Pour les garder telles quelles, tapez une **apostrophe** devant : '1/2, '12-5, '0012. Elle ne sera pas imprimée."),
        p("3. Enregistrer", H2),
        p("Dans Excel : **Fichier** > **Enregistrer sous** > type **CSV UTF-8** (ou **CSV**). Si Excel demande s'il faut "
          "conserver ce format, répondez **Oui**. Fermez ensuite le fichier. Un classeur **.xlsx** ne peut pas être importé."),
        PageBreak(),
        p("B. Que mettre dans chaque colonne ?", H1),
        p("Seule la colonne **produit** est indispensable. L'ordre des colonnes est libre, mais leurs titres doivent être "
          "écrits comme ci-dessous."),
        tableau([["Colonne", "Ce qu'il faut écrire", "Si la case est vide"],
                 ["**produit** (ou nom)", "Le nom à imprimer, par exemple Acide sulfurique", "Ligne refusée"],
                 ["**formule**", "H2SO4 : les petits chiffres se placent seuls", "Reprise du catalogue"],
                 ["**complement**", "Concentration, n° de ligne, pression…", "Rien n'est imprimé"],
                 ["**groupe**", "La famille du fluide, qui donne la couleur : voir la liste ci-dessous",
                  "Repris du catalogue, sinon « Autres liquides »"],
                 ["**pictos**", "GHS01 à GHS09, séparés par une barre : GHS05|GHS07. Pour n'en mettre aucun, écrivez **aucun**",
                  "Repris du catalogue"],
                 ["**sens**", "droite, gauche, double ou aucun", "Réglage affiché dans le logiciel"],
                 ["**ruban**", "Hauteur du ruban de l'imprimante : **26, 50 ou 100** (mm)",
                  "Celui des autres lignes, sinon réglage affiché dans le logiciel"],
                 ["**hauteur**", "**Laissez vide pour imprimer sur ruban.** Sinon, un nombre en mm, de 10 à 300",
                  "Hauteur adaptée au ruban"],
                 ["**quantite**", "Nombre d'exemplaires, de 1 à 1000", "1"],
                 ["**referentiel**", "iso20560, nfx08100 ou mono", "Réglage affiché dans le logiciel"]], [15, 41, 28]),
        *encadre("Un fichier par ruban", "Une liste s'imprime sur un seul ruban : faites un fichier par hauteur, par exemple "
                 "**liste_26mm.csv** et **liste_50mm.csv**. Si un fichier en mélange plusieurs, le logiciel demande lequel "
                 "importer ; chaque ligne doit alors avoir son ruban.", False),
        p("Les groupes de fluide", H2),
        p("À recopier exactement, **en minuscules** et sans accent :"),
        tableau([["À écrire", "Fluide", "À écrire", "Fluide"],
                 ["**eau**", "Eau", "**acide**", "Acides"],
                 ["**vapeur**", "Vapeur, condensats chauds", "**base**", "Bases (soude, potasse…)"],
                 ["**air**", "Air comprimé", "**liquide_inflammable**", "Solvants, alcools"],
                 ["**gaz**", "Azote, CO2, argon…", "**huile**", "Huiles, combustibles liquides"],
                 ["**gaz_inflammable**", "Hydrogène, méthane, propane…", "**autre_liquide**", "Autres liquides"],
                 ["**extinction**", "Réseau incendie", "", ""]], [17, 26, 20, 24]),
        *encadre("Attention", "Une case **pictos** vide ne veut pas dire « aucun symbole » : pour un produit du catalogue, ses "
                 "symboles sont ajoutés. Vérifiez-les toujours avec la section 2 de la FDS."),
        PageBreak(),
        p("C. Importer le fichier dans le logiciel", H1),
        image("note_liste.png", LARGEUR - 4),
        p("Bas de la fenêtre après l'import du modèle", centre),
        etapes(["Cliquez sur **Importer CSV…**, choisissez votre fichier, puis **Ouvrir**. La colonne **ruban** règle toute seule "
                "la **Hauteur du ruban**, la largeur du rouleau et la rotation. Si votre fichier n'a pas cette colonne, "
                "choisissez d'abord la **Hauteur du ruban** dans le formulaire.",
                "Les étiquettes apparaissent dans la **liste d'impression**. Contrôlez chaque ligne. Pour corriger : double-cliquez "
                "sur la ligne, modifiez, puis **Mettre à jour la ligne**.",
                "Lisez le message en bas de la fenêtre : le **nombre de lignes importées** doit être celui de votre tableau, et le "
                "**ruban** annoncé doit être celui qui est chargé dans l'imprimante.",
                "Pour garder vos corrections, cliquez sur **Exporter CSV…** : ce fichier pourra être réimporté plus tard, avec "
                "son ruban."]),
        p("Il reste à cliquer sur **Imprimer la liste…** ou **Enregistrer la liste en PDF…**"),
        p("Quand le logiciel pose une question", H2),
        tableau([["Message", "Que répondre"],
                 ["**Changement de ruban** : la liste contient déjà des lignes pour un autre réglage",
                  "**Oui** pour vider la liste et passer au nouveau ruban (cas normal : la première liste est déjà imprimée). "
                  "**Non** pour garder les anciennes lignes. **Annuler** pour ne rien importer."],
                 ["**Plusieurs rubans** : le fichier en mélange plusieurs",
                  "Choisissez le ruban chargé dans l'imprimante. Imprimez, puis réimportez le fichier pour le ruban suivant."],
                 ["**Hauteur du ruban** : des lignes n'ont pas la bonne hauteur",
                  "**Oui** pour les ajuster au ruban."]], [34, 50]),
        *encadre("Astuce", "Testez d'abord avec le modèle, sans rien changer. Vous devez obtenir **5 lignes et 12 étiquettes**, "
                 "comme sur l'image, sur un ruban de 50 mm.", False),
        *encadre("Attention", "L'import **ajoute** les lignes à la suite. N'importez pas deux fois le même fichier : les étiquettes "
                 "seraient en double. Au besoin, cliquez sur **Vider** (repère 5) avant."),
        PageBreak(),
        p("D. Le message « Import partiel » s'affiche", H1),
        p("Les lignes correctes sont importées, les autres sont ignorées et listées avec leur numéro. Ce numéro est celui de la "
          "ligne dans Excel (la ligne 1 contient les titres). S'il y a des lignes vides au milieu du tableau, il peut être décalé."),
        tableau([["Message", "Correction"],
                 ["Ruban inconnu", "Écrivez 26, 50 ou 100."],
                 ["Ruban manquant", "Le fichier mélange plusieurs rubans : indiquez-le sur chaque ligne."],
                 ["Groupe de fluide inconnu", "Recopiez le mot exact du tableau des groupes, en minuscules : **eau**, et non Eau."],
                 ["Sens inconnu", "Écrivez droite, gauche, double ou aucun."],
                 ["Référentiel inconnu", "Écrivez iso20560, nfx08100 ou mono, en minuscules."],
                 ["Pictogramme inconnu", "Utilisez GHS01 à GHS09, séparés par la barre | (touches AltGr+6)."],
                 ["Valeur invalide / La hauteur doit être…", "Mettez un nombre entre 10 et 300."],
                 ["La quantité doit être…", "Mettez un nombre entier entre 1 et 1000."],
                 ["Saisissez le nom du fluide… (sur toutes les lignes)",
                  "La première ligne a été effacée ou modifiée : remettez les titres du modèle."]], [33, 51]),
        *encadre("Astuce", "Le plus simple : corrigez le fichier dans Excel, enregistrez, cliquez sur **Vider**, puis importez-le "
                 "de nouveau. Attention : si le fichier contient des QR codes sans identifiant, chaque import attribue de "
                 "nouveaux numéros.", False),
        p("E. Pour aller plus loin (facultatif)", H1),
        p("Ajoutez ces colonnes à la suite des autres si vous en avez besoin :"),
        tableau([["Colonne", "Ce qu'il faut écrire"],
                 ["**type**", "qr pour une étiquette QR seule (vanne, pompe…). Vide = étiquette de tuyauterie"],
                 ["**qr**", "oui pour ajouter un QR code à une étiquette de tuyauterie"],
                 ["**identifiant**", "Laissez vide : un numéro unique est attribué à l'import"],
                 ["**qr_contenu**", "Contenu du QR, par exemple l'adresse de votre GMAO avec {id}"],
                 ["**legende**", "Texte à côté du QR. La barre | passe à la ligne"],
                 ["**afficher_id**", "oui pour écrire aussi le numéro en clair"],
                 ["**fleche**", "separee ou integree"],
                 ["**texte_libre**", "Texte qui remplace le nom, par exemple [gras]Compteur EDI[/gras]. Alt+Entrée passe à la ligne"],
                 ["**alignement**", "centre, gauche ou droite (pour le texte libre)"]], [17, 67]),
        Spacer(1, 4),
        p("À noter : le réglage « larg. min » n'est pas conservé dans le CSV."),
    ]
    ecrire("Note_CSV_liste_impression", "Préparer et importer une liste d'étiquettes (CSV)", "Note CSV", c)


def fiche():
    c = bandeau("Importer ma liste et l'imprimer sur ruban", f"Fiche express — Générateur d'étiquettes, version {V}", 17)
    c += [
        p("Il vous faut : le logiciel ouvert et votre fichier **.csv** déjà rempli, un fichier par hauteur de ruban."),
        p("1. J'importe", H1),
        image("fiche_import.png", 262),
        etapes(["**Hauteur du ruban** : si votre fichier a une colonne **ruban**, elle se règle toute seule à l'import. Sinon, "
                "choisissez d'abord **26, 50 ou 100 mm**.",
                "Cliquez sur **Vider** si la liste contient d'anciennes étiquettes.",
                "Cliquez sur **Importer CSV…**, choisissez votre fichier, puis **Ouvrir**.",
                "Vérifiez les lignes (produit, sens, quantité, pictogrammes) et que le **ruban réglé est celui de "
                "l'imprimante**.",
                "Cliquez sur **Imprimer la liste…**"], pas=1),
        p("2. J'imprime", H1),
        image("fiche_impression.png", 190),
        etapes(["Choisissez votre **imprimante à ruban**. Le reste est déjà réglé.",
                "Contrôlez l'**aperçu** : l'étiquette doit remplir le ruban. La longueur est calculée toute seule.",
                "Cliquez sur **Imprimer**."], 6, pas=1),
        *encadre("Attention", "**Vous changez de ruban ?** Changez-le dans l'imprimante, importez le fichier suivant et répondez "
                 "**Oui** pour vider la liste. Si « Import partiel » s'affiche, des lignes ont été refusées : voir la note CSV. "
                 "Avant de coller, comparez les symboles de danger avec la FDS."),
    ]
    ecrire("Fiche_import_impression", f"Importer ma liste et l'imprimer — v{V}", "Fiche import et impression sur ruban continu", c,
           numeros=False, marge=28)


if __name__ == "__main__":
    note_csv()
    fiche()
