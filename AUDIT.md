# Audit de conception — v2.4 → v2.5.0

Méthode : analyse statique (ruff, règles bugs/sécurité/performance), test de robustesse
(3 000 étiquettes aléatoires aux valeurs limites passées dans toute la chaîne de rendu),
tests de concurrence (plusieurs processus/postes), scénarios complets de l'interface,
revue de code module par module. Chaque correction est couverte par un test de non-régression
(`tests/test_etiquettes.py`, section « Audit v2.5 »).

## Résultat

| | Avant | Après |
|---|---|---|
| Tests automatiques | 62 | **81** (tous au vert) |
| Analyse statique (bugs, imports, exceptions) | 14 remarques | **0** |
| Robustesse : 3 000 cas aléatoires | 0 plantage | 0 plantage |
| Registre partagé, 4 à 6 postes simultanés | **5 identifiants en double, 3 plantages sur 4** | 0 doublon, 0 plantage |

## Défauts corrigés

| Gravité | Constat | Correction |
|---|---|---|
| **Critique** | Registre QR partagé : écritures concurrentes sans verrou → identifiants **en double** et plantages (fichier temporaire commun à tous les postes). | Verrou inter-postes (fichier `.lock` créé de façon atomique, compatible partage réseau, reprise d'un verrou abandonné après 60 s), fichier temporaire unique par poste/processus, réservation groupée en une seule opération. |
| **Critique** | Registre illisible (corrompu) → repartait de zéro en silence et **redistribuait des identifiants déjà posés**. | Erreur explicite + copie de secours `.bak` mise à jour à chaque écriture réussie. |
| Majeure | Fausse alerte « identifiant déjà attribué » à l'ajout d'une étiquette QR avec légende, pour un identifiant que l'outil venait de réserver (régression v2.3). | Contrôle distinguant identifiant *réservé* (comparaison du nom) et *imprimé* (comparaison de l'étiquette complète). |
| Majeure | Fenêtre « Imprimer » : abonnements aux marges jamais retirés → accumulation à chaque ouverture et **erreurs** après fermeture. | Désabonnement et annulation des calculs en attente à la fermeture. |
| Majeure | Import CSV : un identifiant était réservé **avant** validation de la ligne → numéros perdus sur les lignes en erreur. | Validation complète, puis une seule réservation pour tout le fichier. |
| Majeure | Détection du séparateur CSV (`csv.Sniffer`) trompée par une valeur commençant par une apostrophe → ligne entière lue comme un seul champ. | Détection fiable sur la ligne d'en-tête. |
| Majeure | Export CSV (liste, registre) vulnérable à l'injection de formules à l'ouverture dans Excel (`=HYPERLINK(…)`). | Cellules à risque préfixées d'une apostrophe, retirée à la relecture (aller-retour sans perte, `-20 °C` intact). |
| Moyenne | Caractères absents de la police (✓, emoji, idéogrammes, tabulation, saut de ligne) imprimés en **carrés vides sans avertissement**. | Caractères de contrôle nettoyés ; caractères non imprimables remplacés par « ? » avec avertissement dans l'aperçu (le QR, lui, encode le texte original). |
| Moyenne | Saisies hors bornes acceptées : quantité 0, négative, décimale ou énorme ; largeur minimale négative ; message d'erreur en anglais pour « abc ». | Quantité entière 1–1000, largeur 0–2000 mm, NaN/infini refusés, messages en français ; lecture des nombres centralisée (« 38,5 mm » accepté partout). |
| Moyenne | TSC : la longueur maximale d'impression (2 286 mm sur TC210) n'était pas contrôlée. | Contrôle avant envoi, avec message explicite. |
| Moyenne | Référentiels personnalisés : la copie utilisateur **remplaçait** entièrement le fichier livré (une copie ancienne pouvait faire disparaître un groupe → plantage). | Fusion récursive : la copie personnelle ne modifie que ce qu'elle définit. |
| Moyenne | Liste d'impression sauvegardée uniquement à la fermeture → perdue en cas de plantage ou de coupure. | Sauvegarde automatique atomique à chaque modification ; lignes invalides au rechargement signalées. |
| Mineure | Noms de fichiers réservés par Windows (`CON`, `PRN`, `AUX`, `COM1`…) impossibles à créer. | Suffixe ajouté automatiquement. |
| Mineure | Impression Windows : chaque page était re-tramée pour **chaque copie**. | Tramage une seule fois par page (étiquettes) ; copies assemblées conservées pour les planches multipages. |
| Mineure | Planches : mise en page de chaque étiquette calculée deux fois (orientation auto). | Calcul unique mis en cache. |
| Mineure | Catalogue relu et ré-analysé pour chaque ligne d'un CSV. | Cache invalidé à la modification des fichiers. |
| Conception | Import circulaire `gui` ↔ `dialogues`. | Éléments communs extraits dans `ui_commun.py`. |
| Conception | Analyse des nombres dupliquée (interface / CSV / modèle) ; imports inutilisés ; exceptions mal chaînées. | Fonction unique `modele.nombre`, nettoyage, numéro de version (`--version`, barre de titre). |

## Points vérifiés sans défaut

- Aucune forme ne sort de son cadre, pour toutes les combinaisons de sens, styles de flèche,
  types, référentiels, hauteurs (10 à 300 mm) et nombres de pictogrammes.
- QR : lisibles après rendu PDF, PNG et TSPL 203 dpi ; contenu limité à 1 200 octets.
- Écritures de fichiers (registre, session) atomiques.
- Exécutable autonome (PyInstaller) : ressources embarquées, CLI et sorties PDF/TSPL fonctionnelles.

## Limites connues (non corrigées, hors périmètre)

- Impression Windows et envoi TSPL testés avec un pilote simulé et une file CUPS : **un essai sur la
  TSC TC210 réelle reste indispensable** (densité, sens de sortie, réglage du cutter).
- Le verrou du registre suppose que tous les postes utilisent cette version (≥ 2.5) ; une ancienne
  version sur un poste contournerait le verrou.
- Couleurs RAL indicatives : à valider par le service HSE (cf. README).
