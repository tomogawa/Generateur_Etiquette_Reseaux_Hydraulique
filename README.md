# Générateur d'étiquettes — Réseaux hydrauliques (v2.13)

> 📘 **Débutant ? Suivez la procédure pas à pas illustrée : [Procedure_utilisation_v2.13.pdf](Procedure_utilisation_v2.13.pdf).**
>
> Rapport d'audit de conception et corrections : voir [AUDIT.md](AUDIT.md).

Outil de création d'étiquettes de **repérage des tuyauteries** pour sites industriels :
code couleur par famille de fluide, **sens d'écoulement**, nom + formule chimique,
**pictogrammes SGH/CLP**, **QR codes à identifiant unique**, export **PDF vectoriel** ou
**PNG 300 dpi**, et génération **par lot** sur planches A4/A3 avec traits de coupe.

![Interface](docs/capture_interface.png)

## Nouveautés de la v2.13.2

- **Solvants inflammables** (acétone, éthanol, méthanol, isopropanol) : ruban **marron** par défaut au lieu de violet, par
  rapprochement avec les liquides inflammables de la NF X08-100 (fond marron clair).

## Nouveautés de la v2.13

- **Eaux** : Eau brute, Eau industrielle et Eau de ville au catalogue ; ruban **vert** par défaut pour toutes les eaux.
- **Fluides caloporteurs**, distincts des eaux : Eau chaude et Eau mitigée (`caloporteur_chaud`, ruban **orange**), Eau
  froide et Eau glacée (`caloporteur_froid`, ruban **bleu**). La NF X08-100 classe ces
  fluides dans l'eau (fond vert-jaune), avec un anneau orangé-gris (chaud) ou violet (froid), et réserve le fond
  rouge-orangé à l'incendie : le ruban rouge ne sert donc qu'à l'incendie. Les référentiels en couleur gardent donc le vert.

## Nouveautés de la v2.12

- **Production d'eau ultrapure** : Eau déionisée (« EDI » sous le nom), Eau ultrapure (« EUP »), Concentrat et Diluat au
  catalogue. « EDI » et « EUP » sont aussi reconnus dans le CSV. Les eaux et la vapeur n'affichent plus H2O.
- **Couleur de ruban habituelle** quand elle n'est pas précisée : violet pour la chimie, rouge pour l'incendie. « Rose »
  devient « violet ».
- **Sécurité incendie** : réseaux (incendie, sprinkler, RIA, colonnes, émulseur, extinction CO2 ou gaz inerte) et
  équipements (extincteur, RIA, alarme, téléphone, vanne, poteau) au catalogue, avec les signaux ISO 7010 `F001` à `F006`,
  dessinés au trait en monochrome. Ces étiquettes complètent la signalisation réglementaire, elles ne la remplacent pas.

## Nouveautés de la v2.11.1

- **Couleurs de ruban du catalogue fournisseur** (26, 50 et 100 mm) : blanc, jaune, jaune orangé, orange, rouge, violet,
  bleu, bleu ciel, vert, marron, ocre, gris, noir, transparent. Une autre couleur est signalée à l'import.
- Ruban noir : rappel, avant le lot, qu'une encre noire y serait illisible.

## Nouveautés de la v2.11

- **Une seule liste pour tous les rubans** : chaque étiquette porte la hauteur (`ruban`) et la **couleur** (`couleur`)
  de son ruban, dans le CSV comme dans le formulaire. La liste est rangée par hauteur puis par couleur.
- **Impression guidée, un lot par ruban** : le logiciel demande de vérifier la taille et la couleur du ruban chargé,
  imprime le lot, **émet un son**, demande de changer le ruban et attend la validation avant le lot suivant. Le ruban
  déjà en place passe en premier.
- « Appliquer le ruban » change le ruban et la couleur des lignes sélectionnées.
- Fichiers `.prn` : un par ruban (`liste_26mm_vert.prn`), depuis le logiciel comme en ligne de commande.

## Nouveautés de la v2.10

- **CSV : colonne `ruban`** (26, 50 ou 100 mm). À l'import, le logiciel règle seul la hauteur du ruban, la largeur
  du rouleau, la rotation et la hauteur des étiquettes. L'export l'écrit aussi.
- Changement de ruban : le logiciel propose de vider la liste précédente. Fichier mélangeant plusieurs rubans : il
  demande lequel importer.
- Ligne de commande : `lot --ruban 26` ; les fichiers `.prn` remplissent le ruban.
- Corrigé : erreur possible quand deux postes réservent un identifiant QR au même instant (Windows).

## Nouveautés de la v2.9

- **Hauteur du ruban** (26, 50 ou 100 mm) dans le formulaire : règle la hauteur de l'étiquette, la largeur du
  rouleau et la rotation ; la longueur est calculée. Propose d'ajuster les lignes déjà dans la liste.
- CSV : une case `hauteur` vide prend la hauteur adaptée au ruban choisi.

## Nouveautés de la v2.8

- **Texte libre enrichi** : gras, italique, souligné, barré, tailles et alignement (interface, CSV et
  ligne de commande).
- **Largeur du rouleau** : réduction automatique de la hauteur et centrage, pour ne plus rogner les
  traits du contour.
- **Mise à l'échelle Windows** (125–150 %) : lignes de la liste, icônes et vignettes à la bonne taille.
- **Procédure d'utilisation pour débutant** au format PDF.

## Référentiels pris en charge

| Référentiel | Principe |
|---|---|
| **ISO 20560-1:2024** (défaut) | Zone d'identification à la couleur du groupe de fluide + zone de sécurité **jaune** portant les pictogrammes, placée du côté opposé au sens d'écoulement. |
| **NF X08-100** | Couleurs de fond françaises par famille de fluide (cf. fiche INRS ED 88). |
| **Monochrome** | Style historique de l'outil (noir sur blanc), pour imprimantes N&B. |

Le texte passe automatiquement en noir ou blanc selon le contraste du fond (calcul WCAG).

**Style de flèche** (liste à côté du sens d'écoulement) :
- **Séparées** (défaut) : triangle accolé au corps, la ligne commune servant de démarcation de
  découpe ; contour épais en monochrome, angles arrondis (rien ne dépasse du contour) ;
  pointe = 1,3 × hauteur.
- **Intégrée** : la pointe prolonge le corps de l'étiquette.

> ⚠️ Les couleurs écran et les références RAL du fichier `etiquettes/data/referentiels.json`
> sont **indicatives**. Les nuances officielles sont dans les normes (payantes) : faites-les
> valider par votre service HSE. Pour les adapter sans toucher au code, copiez le fichier dans
> `~/.etiquettes_hydrauliques/referentiels.json` : cette copie est prioritaire.

## Installation

```bash
python -m pip install -r requirements.txt      # reportlab + Pillow
python EtiquetteGenerator.pyw                  # interface graphique
```

Dépendances : `reportlab`, `Pillow`, `segno` (encodeur QR, pur Python) et, sous Windows,
`pywin32` (impression directe) — tout est installé par la commande ci-dessus.
**Plus besoin de LaTeX** (ni pdflatex, ni tectonic) : le PDF est produit directement en Python.

### Exécutable Windows autonome

Double-cliquez sur `build_exe.bat` : il installe les dépendances, lance les tests et produit
`dist\EtiquetteGenerator.exe`. Tout (pictos, police, catalogue) est embarqué dans l'exe.
Distribuez-le via les *Releases* GitHub plutôt que dans le dépôt.

## Interface graphique

- **Catalogue** : tapez pour filtrer (nom ou formule), Entrée pour appliquer → nom, formule,
  groupe et pictogrammes remplis automatiquement.
- **Formule** : `H2SO4`, `Al2(SO4)3`, `CuSO4·5H2O` → indices dessinés automatiquement ;
  `SO4^2-` pour un exposant.
- **Complément** : concentration, repère de ligne, PN, température…
- **Aperçu en direct**, identique au PDF (même moteur de mise en page).
- **Liste d'impression** : ajout (Ctrl+Entrée), modification (double-clic), duplication,
  réordonnancement, import/export CSV, génération en planche ou une étiquette par page.
- ☆ enregistre le produit saisi dans votre **catalogue personnel**.
- La liste et les réglages sont **restaurés** au prochain lancement.

**Petits écrans et mise à l'échelle Windows** (125–150 %) : les tailles (hauteur des lignes de la
liste, icônes, vignettes) suivent l'échelle de l'écran ; la fenêtre s'adapte à
l'écran, le panneau d'options de gauche défile (molette ou barre de défilement, et automatiquement
avec la touche Tab), la liste d'impression reste toujours visible, et la fenêtre Imprimer défile
avec ses boutons toujours affichés.

Raccourcis : `Ctrl+S` enregistrer l'étiquette · `Ctrl+P` l'imprimer · `Ctrl+Maj+S` / `Ctrl+Maj+P` idem pour la liste ·
`Ctrl+Entrée` ajouter à la liste · `Échap` annuler la modification.

## Texte libre enrichi

Onglet **Texte libre** (à côté de « Pictogrammes » et « QR code ») : un petit traitement de texte
dont le contenu **remplace le nom, la formule et le complément** sur l'étiquette (flèches, couleurs,
pictogrammes et QR restent disponibles).

![Texte libre](docs/capture_texte_libre.png)

- **Entrée** = nouvelle ligne.
- **G / I / S / B** : gras, italique, souligné, barré (Ctrl+B, Ctrl+I, Ctrl+U). Sur une sélection, le
  bouton ajoute le style, ou le retire s'il est déjà présent partout ; sans sélection, il s'applique
  au texte tapé ensuite. La saisie reprend le style du caractère précédent.
- **Taille** en points pour la sélection ; **Auto** = taille ajustée automatiquement à la hauteur de
  l'étiquette. Si les tailles choisies ne tiennent pas, le texte est réduit proportionnellement
  (avertissement dans l'aperçu) : il ne déborde jamais.
- **Alignement** : centré, à gauche ou à droite.
- En CSV : colonne `texte_libre` avec les balises `[gras]`, `[italique]`, `[souligne]`, `[barre]`,
  `[taille=N]` (sauts de ligne : Alt+Entrée dans Excel ou `\n`), colonne `alignement`.
  En ligne de commande : `--texte "[gras]Compteur EDI[/gras]\nAlarme si > 14 °f"`.

## Enregistrer et imprimer

| Bouton | Action |
|---|---|
| **Enregistrer en PDF…** (`Ctrl+S`) | L'étiquette en cours, PDF vectoriel, page = étiquette + 5 mm en haut et en bas. |
| **PNG…** | L'étiquette en cours en image 300 dpi. |
| **Imprimer…** (`Ctrl+P`) | Fenêtre d'impression pour l'étiquette en cours. |
| **Enregistrer la liste en PDF…** (`Ctrl+Maj+S`) | Toute la liste, selon la mise en page choisie (planche A4/A3 ou une par page). |
| **Imprimer la liste…** (`Ctrl+Maj+P`) | Fenêtre d'impression pour toute la liste. |

Après chaque enregistrement, une fenêtre confirme le fichier créé et propose **Ouvrir le fichier**,
**Ouvrir le dossier** ou **Imprimer…**. Le dossier choisi est mémorisé.

![Impression](docs/capture_impression.png)

La fenêtre **Imprimer** affiche l'aperçu de chaque page et le **format de page calculé**
(ex. « 155,5 × 44,3 mm » pour une étiquette seule, « A4 paysage » pour une planche), puis
envoie directement à l'imprimante choisie, **en taille réelle (100 %)** :

- **Format calculé, une étiquette par page** : pour imprimantes d'étiquettes / rouleaux.
  Page = étiquette + **5 mm en haut et en bas**, **0 mm à gauche et à droite** (réglable dans la
  fenêtre ; les mêmes marges servent aux PDF). Les étiquettes de tailles différentes partent en
  travaux successifs (un par format), dans l'ordre de la liste.
- **Largeur du rouleau** : indiquez la largeur réelle de vos étiquettes / de votre rouleau.
  Si l'étiquette + marges est plus large que le rouleau, ses bords — donc les **traits haut et bas
  du contour** — tombent hors du support et sont rognés, quelle que soit la marge. Avec
  « Adapter la hauteur au rouleau » (coché par défaut), la hauteur des étiquettes concernées est
  réduite automatiquement (l'aperçu indique de combien) et l'étiquette est centrée sur le rouleau.
- **Planche A4/A3** : pour imprimantes de bureau.
- **Ruban continu (usage courant)** : choisissez « Hauteur du ruban » dans le formulaire ; largeur du rouleau et
  rotation 90° sont alors préréglées. En *Auto*, une étiquette de moins de 108 mm n'est pas pivotée et serait
  réduite pour tenir en travers du ruban.
- **Plusieurs rubans** : la liste est imprimée en lots, un par hauteur et couleur de ruban. Rien ne part à l'imprimante
  sans validation du ruban par l'opérateur ; « Passer ce lot » et « Arrêter » restent possibles, et le bilan rappelle les
  lots non imprimés. La fin d'un lot est déduite de la file d'attente Windows : attendre l'arrêt réel de l'imprimante
  avant de changer le ruban. Les planches A4/A3 et le PDF ne sont pas découpés en lots.
- **Rotation** : *Auto* pivote seulement les étiquettes plus larges que la tête d'impression
  (108 mm sur TSC TC210), *90°* les pivote toutes.
- Nombre de copies ; l'imprimante et les réglages sont mémorisés.

### Imprimante TSC (TC210, TC200, TE210, TX210…) avec découpe

Mode **« TSC direct — langage TSPL »** (choisi automatiquement si le nom de l'imprimante contient
« TSC » ou « TC210 ») : le logiciel envoie lui-même les commandes TSPL à l'imprimante, sans passer
par les réglages du pilote.

| Réglage | Effet (commande TSPL) |
|---|---|
| **Découpe : après chaque étiquette** | chaque étiquette est coupée individuellement (`SET CUTTER 1`) |
| Découpe : en fin de travail | une seule coupe à la fin (`SET CUTTER BATCH`) |
| Découpe : aucune | `SET CUTTER OFF` |
| Support : rouleau continu | coupe à la longueur exacte de chaque étiquette (`GAP 0,0`) |
| Support : étiquettes avec espace / marque noire | `GAP` / `BLINE` avec la valeur « Espace / marque » |
| Résolution | 203 dpi (TC210/TC200) ou 300 dpi (TC300/TC310) |
| Densité | noirceur d'impression 0–15 (`DENSITY`) |
| Largeur rouleau | 0 = largeur de l'étiquette ; sinon l'étiquette est centrée sur le rouleau |

- La TC210 imprime en noir : l'aperçu montre l'image exacte envoyée à la tête (tramage des
  couleurs). Pour un rendu net, utilisez le référentiel **Monochrome** ou des supports pré-colorés.
- Largeur imprimable : 108 mm. Une étiquette plus large est refusée avec un conseil (rotation).
- **Fichier TSPL (.prn)…** enregistre les commandes pour un envoi ultérieur
  (ex. `python -m etiquettes lot liste.csv -o rouleau.prn --decoupe chaque`).
- Le module **coupe-étiquette (cutter)** doit être installé et activé sur l'imprimante.

Sous Windows, l'impression passe par le pilote (API Windows) : chaque page est tramée à la
résolution de l'imprimante (600 dpi max.) et placée au millimètre en compensant les marges non
imprimables. Si le pilote refuse le format personnalisé, un avertissement l'indique : déclarez ce
format dans les préférences du pilote (ex. Zebra, Brady, Dymo) ou utilisez la rotation.
Sous Linux/macOS, l'impression passe par CUPS (`lp -o media=Custom.LxHmm`, mise à l'échelle désactivée).

## QR codes

![Étiquette QR](docs/capture_qr.png)

Deux usages, choisis par le sélecteur **Type d'étiquette** :

| Type | Rendu |
|---|---|
| **Tuyauterie + QR** (case « Ajouter un QR code ») | Zone blanche à l'extrémité opposée au sens d'écoulement : QR + identifiant + légende. |
| **QR code** (étiquette autonome) | Bande à la couleur du fluide, QR, désignation, complément, légende, identifiant, pictogrammes éventuels. Pour vannes, pompes, points de prélèvement, capteurs… |

- **Identifiant unique** : laissez le champ vide, il est attribué automatiquement à l'ajout
  ou à l'export (préfixe réglable, ex. `RH-` → `RH-00001`, `RH-00002`…). « Nouvel ID » le réserve tout de suite.
- **Contenu du QR** : modèle avec variables `{id}` `{nom}` `{formule}` `{complement}`,
  ex. `https://gmao.monsite.fr/equipement/{id}` pour ouvrir directement la fiche GMAO.
- **Légende** : texte affiché à côté du QR ; `|` force un retour à la ligne.
- **Sans texte saisi, rien n'est ajouté : QR seul.** L'identifiant n'est écrit en clair que si
  « Imprimer l'identifiant en clair » est coché. Une étiquette QR sans désignation ni légende
  est un simple carré avec le QR.
- **Créer une série…** : ajoute N étiquettes identiques, chacune avec son propre identifiant.
- **Registre** (`~/.etiquettes_hydrauliques/registre_qr.json`) : chaque identifiant n'est attribué
  qu'une fois ; un avertissement s'affiche si un identifiant est réutilisé pour un autre équipement
  ou en double dans la liste. « Exporter le registre… » produit un CSV importable en GMAO.
  Le registre est protégé par un verrou : plusieurs postes peuvent l'utiliser en même temps sans
  jamais obtenir le même identifiant (une copie de secours `registre_qr.bak` est tenue à jour).
  Pour partager le registre entre plusieurs postes (tous en version ≥ 2.5) : variable d'environnement
  `ETIQUETTES_REGISTRE=\\serveur\partage\registre_qr.json`.
- La **quantité** imprime plusieurs exemplaires du *même* identifiant (ex. une ligne repérée à
  plusieurs endroits) ; pour des identifiants différents, utilisez « Créer une série ».

Qualité de lecture : correction d'erreur niveau Q (25 % du code peut être abîmé), zone de silence
de 4 modules, QR 100 % vectoriel dans le PDF. Un avertissement apparaît si les modules font moins
de 0,35 mm (contenu trop long pour la hauteur choisie). Tous les QR générés ont été vérifiés par
décodage automatique (ZXing et OpenCV) ; un test le contrôle si `zxing-cpp` est installé.

## Ligne de commande

```bash
python -m etiquettes generer --produit "Acide sulfurique" --complement "96 % — L-101" --sens droite -o H2SO4.pdf
python -m etiquettes generer --produit "Eau glacée" --hauteur 26 -o eg.png
python -m etiquettes lot exemples/lot_exemple.csv -o planche.pdf --format A3 --optimiser
python -m etiquettes lot liste.csv -o liste.prn                    # rubans (TSC) : un .prn par hauteur et couleur
python -m etiquettes lot liste.csv -o ruban26.prn --ruban 26       # seulement les lignes de ce ruban
python -m etiquettes lot fichier.csv -o rouleau.pdf --unitaire     # une étiquette par page
python -m etiquettes generer --type qr --nom "Vanne V-204" --legende "Consigner avant intervention" \
       --qr-contenu "https://gmao.monsite.fr/eq/{id}" -o V-204.pdf      # identifiant auto
python -m etiquettes generer --produit Soude --qr --id RH-00150 -o soude.pdf
python -m etiquettes registre --reserver 20 --prefixe VN-                 # réserver 20 identifiants
python -m etiquettes registre --export registre.csv
python -m etiquettes catalogue
```

### Format CSV (lot)

> 📄 Note pratique illustrée : [Note_CSV_liste_impression_v2.13.pdf](Note_CSV_liste_impression_v2.13.pdf) ·
> fiche express d'une page : [Fiche_import_impression_v2.13.pdf](Fiche_import_impression_v2.13.pdf) ·
> modèle à remplir : [exemples/modele_liste_impression.csv](exemples/modele_liste_impression.csv)

En-tête obligatoire, séparateur `;` ou `,` détecté, UTF-8 ou Windows-1252 (Excel) :

```
produit;formule;complement;groupe;pictos;sens;hauteur;quantite;referentiel;ruban;couleur
Acide sulfurique;;96 % — L-101;;;droite;;2;mono;26;violet
Condensats;;Retour;vapeur;;droite;;3;mono;50;gris
Acide chlorhydrique;;33 %;;GHS05|GHS07;droite;;1;mono;26;violet
```

- `produit` (ou `nom`) : si le produit est au catalogue, les colonnes vides sont complétées.
- `ruban` (facultatif) : hauteur du ruban continu, `26`, `50` ou `100`. Laisser alors `hauteur` vide : elle est calculée,
  marges comprises. Un même fichier peut mélanger les rubans ; chaque ligne doit alors indiquer le sien.
- `couleur` (facultatif) : couleur du ruban à charger (`vert`, `bleu ciel`, `jaune orangé`…). Elle sert à former les lots et ne
  change pas le dessin. Les 14 couleurs du catalogue sont dans `referentiels.json` (`couleurs_ruban`) ; une
  autre est acceptée, mais signalée à l'import. Vide, avec un `ruban` : couleur habituelle de
  la famille (`couleurs_ruban_groupes`).
- `hauteur` : en mm, de 10 à 300 ; vide = adaptée au ruban du fichier, sinon à celui choisi dans le logiciel.
- `pictos` : codes `GHS01`…`GHS09`, signaux incendie `F001`…`F006` ou noms, séparés par `|`.
- `sens` : `droite`, `gauche`, `double`, `aucun`. `groupe` : voir `referentiels.json`.
- Colonnes QR facultatives : `type` (`tuyauterie`/`qr`), `qr` (oui/non), `identifiant`
  (vide = attribué automatiquement), `qr_contenu`, `legende`, `afficher_id` (oui/non).
- `pictos` vide : ceux du catalogue sont repris ; écrire `aucun` pour n'en mettre aucun.
- L'import **ajoute** les lignes à la liste en cours (« Vider » avant pour repartir de zéro).
- Les lignes en erreur sont signalées avec leur numéro, les autres sont générées.

## Structure

```
etiquettes/
├── modele.py         données : étiquette, pictos, catalogue, référentiels
├── mise_en_page.py   moteur de mise en page (mm) commun à tous les rendus
├── rendu_pdf.py      PDF vectoriel, une par page ou planches (2 algorithmes de placement)
├── rendu_image.py    aperçu écran + export PNG
├── pictos.py         chargement/cache des pictogrammes
├── lot.py            import/export CSV
├── lots.py           regroupement des étiquettes par ruban (hauteur et couleur)
├── registre.py       registre des identifiants QR uniques
├── impression.py     impression directe (Windows / CUPS) au format calculé
├── texte_riche.py    texte libre enrichi : balisage, analyse, conversion
├── editeur_riche.py  éditeur de texte enrichi de l'interface
├── tspl.py           langage TSC (TSPL) : découpe, support, densité, fichiers .prn
├── dialogues.py      fenêtres Imprimer, Impression par lots et Fichier enregistré
├── ui_commun.py      éléments d'interface partagés (info-bulles, ouverture de fichiers)
├── gui.py            interface Tkinter
├── __main__.py       ligne de commande
├── data/             catalogue.json, referentiels.json
└── assets/           pictogrammes, police Liberation Sans (OFL), icône
Procedure_utilisation_v2.13.pdf  procédure illustrée pour débutant
tests/                tests automatiques (python -m pytest)
archive/legacy_latex/ ancienne version LaTeX (référence)
```

## Données produits

Le catalogue reprend `Tableau_Produits_Chimiques.txt` (noms de pictos harmonisés) plus
air comprimé, azote et vapeur. **La classification CLP dépend de la concentration** :
contrôlez chaque produit avec la section 2 de sa fiche de données de sécurité.
