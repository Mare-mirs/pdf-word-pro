# PDF & Word Pro — Application bureautique PDF & Word

Application Windows moderne, simple et utilisable **hors ligne**, en **français**,
pour ouvrir, consulter, organiser, modifier et convertir des documents **PDF** et **Word**.
Traitement **local** : aucun document n'est envoyé sur Internet. **Fichiers originaux préservés.**

Nom provisoire : **PDF & Word Pro** · Plateforme cible : Windows · Langue : Français · Mode : local / hors ligne après installation.

---

## 1. Prérequis
- Windows 10 ou Windows 11
- Python **3.12** recommandé
- **Tesseract OCR** (+ données françaises `fra`) pour l'OCR — installation locale
- **LibreOffice** pour la conversion Word → PDF — installation locale (si Microsoft Word indisponible)

## 2. Installation
Ouvrez PowerShell dans ce dossier :

```powershell
python -m pip install -r requirements.txt
```

Composants externes (locaux, optionnels selon les modules utilisés) :
- **Tesseract OCR** + paquet `fra`, ajouter `tesseract.exe` au PATH (ex. `C:\Program Files\Tesseract-OCR`).
- **LibreOffice**, `soffice` accessible (PATH ou `C:\Program Files\LibreOffice\program\soffice.exe`).

### Traduction locale (Argos Translate)
Le module « Traduire » fonctionne **hors ligne** grâce à Argos Translate. Le moteur
est inclus dans `requirements.txt` ; il entraîne l'installation de `torch` (téléchargement
lourd, ~1,5 Go au total). Installez ensuite **une seule fois** les modèles de langue :

```powershell
$env:ARGOS_PACKAGES_DIR = "$PWD\data\argos-models"
python -c "import argostranslate.package as p; p.update_package_index(); [p.install_from_path(pkg.download()) for pkg in p.get_available_packages() if (pkg.from_code, pkg.to_code) in {('fr','en'),('en','fr')}]"
```

Les modèles sont ainsi stockés dans `data/argos-models/` (dossier portable prioritaire,
repris automatiquement par l'application). Sans connexion, l'outil indique simplement
quel moteur/modèle installer. Paramètres → **Diagnostic des composants** vérifie la
présence du moteur et affiche les paires de langues disponibles.

## 3. Lancement
```powershell
python main.py
```
Un document peut être passé en argument (double-clic, « Ouvrir avec », glisser sur
l'exécutable, ou association de fichiers) :
```powershell
python main.py "C:\Dossier\document.pdf"
python main.py "C:\Dossier\document.docx"
```

## 3.1 Nomenclature exacte — Tout-en-un (module principal)

Premier bouton de l'accueil : **« Nomenclature exacte — Tout-en-un : Fusion, découpe, compression, conversions, OCR, édition, signature, filigrane, sécurité, numérotation, IA, PDF/A »** (17 mots ≤ 20).

Page à deux colonnes :
- **À gauche** : liste des documents à normer (ajout multiple, dossier complet, glisser-déposer, statut par fichier).
- **À droite** : menu de normalisation (dossier de sortie, OCR, modules PDF, exports & IA, lancement du lot).

Plusieurs documents sont traités en une seule fois, chacun dans son sous-dossier, avec une nomenclature exacte ≤ 20 mots, une page de garde, un PDF normalisé, les rapports `.md` / `.json` et un index global `INDEX_NOMENCLATURE.md`. Les fichiers sources ne sont jamais modifiés.

## 3.2 Configuration locale (secrets et paiement)

Les fichiers suivants sont **ignorés par git** et ne doivent jamais être publiés.
Pour les configurer localement, copiez les modèles fournis puis complétez-les :

```powershell
Copy-Item config\secrets.example.json config\secrets.json
Copy-Item config\payment_config.example.json config\payment_config.json
```

- `config/secrets.json` : identifiants SMTP (renseigner `enabled: true`, ou définir `PDFWORD_SMTP_USER` / `PDFWORD_SMTP_PASSWORD`).
- `config/payment_config.json` : numéro de réception et clés API des prestataires Mobile Money (renseigner `active_provider` et `enabled: true` pour le prestataire choisi).

Ces fichiers ne sont **ni embarqués** dans l'exécutable, **ni publiés** dans les artefacts CI.

## 4. Interface (cahier des charges, section 3)
Fenêtre unique en français, **sans aucune icône** : tous les repères sont textuels.
Trois thèmes commutables dans **Paramètres → Thème de l'interface** (persistés dans
`config/preferences.json`) : **Clair**, **Sombre**, **Signature** (papier ivoire et vert profond).

- **Barre de titre** : nom de l'application + nom du document actif.
- **Menus** : Fichier · Documents · Conversion · Outils · Comparaison · Paramètres · Aide.
- **Barre d'outils** : Ouvrir PDF · Ouvrir Word · Outils PDF · Fusionner · Convertir · Gérer les pages · Rechercher · Comparer · OCR · Préférences.
- **Écran d'accueil** : grille de **28 cartes colorées** (une par outil), 5 par ligne ; un clic ouvre l'outil dans la même fenêtre.
- **Page d'opération** : l'outil choisi s'affiche en pleine largeur, avec un bandeau coloré et un bouton **« Accueil »** pour revenir.
- **Espace de consultation** : lecteur PDF à onglets (sidebar : navigation, documents ouverts, miniatures).
- **Zone inférieure** : Informations · Journal des opérations · Progression.
- **Barre d'état** : « Prêt — fonctionnement local ».

### Parcours utilisateur
1. Depuis l'accueil, cliquer sur une carte (ou passer par un menu / la barre d'outils).
2. Le module s'ouvre en pleine largeur ; si un PDF est déjà ouvert, sa source est pré-remplie.
3. Régler l'opération, confirmer, choisir le dossier + nom du fichier de sortie.
4. Progression et résultat en bas ; **fichier original préservé**.
5. Le bouton **« Accueil »** ramène à la grille.
Avant toute **suppression** ou **écrasement** : confirmation explicite.

## 5. Fonctions

### Lecteur PDF (4.1)
Onglets multiples · pages · défilement · zoom ± · ajustement page/largeur · première/précédente/suivante/dernière · page indiquée ·
miniatures · recherche textuelle (nombre + occurrence suivante/précédente) · copie du texte ·
propriétés (nom, taille, pages, dimensions, métadonnées) · PDF protégés par mot de passe si la bibliothèque le permet.

### Fusion (4.2)
Ajout par sélection ou glisser-déposer · nom + nombre de pages + ordre · monter/descendre · retirer · aperçu ·
fusion dans l'ordre défini · nouveau nom · **vérification** que la sortie existe et peut être rouverte.

### Gestion des pages (4.3)
Sélection (miniatures ou plages `2-5, 8, 10-12`) · réorganisation · extraction vers nouveau PDF ·
suppression **après confirmation** · rotation 90°/180°/270° · scission par plages ou règle (N pages/fichier).
**Source jamais modifiée.**

### PDF vers Word (4.4)
Texte sélectionnable → DOCX modifiable · paragraphes, titres, tableaux, images, sauts de page ·
source + destination · toutes les pages ou plage · moteur **pdf2docx** (repli reconstruction python-docx) ·
**avertissement** mise en page complexe · **aucune promesse de fidélité parfaite**.

### OCR (4.5)
PDF scannés + images · détection texte vs scan · **langue OCR (français)** · prétraitement (redressement, contraste, débruitage) ·
avertissement résolution trop faible / inclinées / floues · trois modes : **fidélité visuelle**, **document modifiable**, **hybride** ·
**vérifier le texte reconnu avant export Word**. Moteur **Tesseract** local.

### Word vers PDF (4.6)
DOCX → PDF dans le dossier choisi · moteur **LibreOffice local** · contrôle (existence, taille non nulle, réouverture) ·
signalement polices/éléments modifiant la mise en page.

### Comparaison (4.7)
Deux PDF · texte page par page · pages ajoutées/supprimées/modifiées · comparaison visuelle optionnelle (images de différences) ·
rapport lisible · **pas de prétention de détecter parfaitement toutes les différences**.

### Recherche (4.8)
Mot/expression dans le document actif · nombre de résultats · occurrence suivante/précédente ·
document scanné sans texte → **proposition d'OCR**.

### Outils PDF avancés (v2)
Le panneau **Outils PDF** (barre d'outils, menu Outils ou navigation) regroupe 23 outils locaux, tous exécutés en arrière-plan lorsque nécessaire.
Chaque outil produit un **nouveau fichier** : la source n'est jamais modifiée.

| Outil | Détail |
|---|---|
| Fusionner / Fractionner | fusion ordonnée ; scission par page, par N pages ou par plages |
| Compresser | recompression des images (qualité, résolution) + nettoyage des objets |
| PDF ↔ JPG/PNG | rendu des pages ou extraction des images intégrées ; images → PDF (A4/A3/Letter) |
| PDF → Word / Excel / PowerPoint | DOCX via pdf2docx ; tableaux vers XLSX (au mieux) ; pages rendues en diapositives |
| Office → PDF | Word, Excel, PowerPoint, ODF via LibreOffice local (si installé) |
| PDF → Markdown | export structuré (titres, listes, texte) au mieux |
| HTML → PDF | fichier local ou URL, rendu local PyMuPDF (aucun navigateur externe) |
| Filigrane / Numéros de page | texte, opacité, position, format `{n} / {total}` |
| Pivoter / Recadrer / Organiser | rotation 90/180/270, marges, réorganisation via Gestion des pages |
| Protéger / Déverrouiller | chiffrement AES-256 ; déverrouillage avec le mot de passe connu |
| Signer | apposition d'une image de signature/tampon (signature visuelle locale) |
| Caviarder | suppression réelle par texte recherché ou par zones rectangulaires |
| Réparer / PDF-A | reconstruction/nettoyage ; PDF/A « au mieux » (pas de validation stricte) |
| Modifier le PDF | texte, annotation, formes, image, surlignage |
| Formulaires | détection des champs, remplissage `nom = valeur`, création de champs texte |
| Numériser en PDF | dialogue Windows WIA, pages assemblées en PDF (pywin32 requis) |
| Résumé IA | résumé **extractif local** (aucune donnée envoyée) |
| Traduire | texte traduit et remplacé page par page ; nécessite un moteur local Argos Translate ou Ollama |
| Workflows | enchaînement personnalisable d'étapes, modèles prêts à l'emploi, sauvegarde/chargement JSON |

**Limites explicites** : PDF → Excel, PDF/A, réparation et traduction sont des conversions « au mieux ». La traduction hors ligne dépend d'un moteur local installé (Argos Translate ou Ollama) : sans lui, l'outil explique quoi installer. La signature est visuelle et locale (pas de signature électronique qualifiée ni de service distant).

## 6. Architecture (section 5-6)
Modules Python indépendants ; interface séparée de la logique métier. Opérations longues (OCR, conversion, rendu massif, fusion, comparaison)
en **tâches d'arrière-plan** avec barre de progression et **annulation** ; écriture temp + finalisation après validation.

```
main.py  requirements.txt  README.md  version.txt
config/   settings.py paths.py preferences.json
core/     application.py document_manager.py file_manager.py task_manager.py exceptions.py
interface/ main_window.py operation_page.py home.py themes.py preferences_panel.py ui_base.py menu.py toolbar.py sidebar.py status_bar.py dialogs.py styles.py
modules/  pdf_viewer/ pdf_merge/ pdf_pages/ pdf_to_word/ ocr/ word_to_pdf/ comparison/ search/ tools_hub/
services/ pdf_service.py word_service.py ocr_service.py conversion_service.py
          ai_service.py workflow_service.py scan_service.py html_service.py
resources/ icons/ images/ payment.html
packaging/ make_icon.py version_info.txt installer.iss
.github/workflows/windows-build.yml
data/     logs/ temp/ tessdata/
tests/
```

## 7. Sécurité & fiabilité (section 7)
- **Jamais modifier le source** ; nouveau fichier de sortie.
- **Confirmation** avant suppression de pages, remplacement de fichier, opération irréversible.
- Vérifier chemins, extensions, droits, espace disque.
- Gérer PDF endommagés, protégés, vides, pages inhabituelles ; message simple + erreur technique au journal.
- Dossier temporaire contrôlé + nettoyage ; **journal** `data/logs/pdf_word_pro.log`.
- Avertissement fichiers volumineux ; **aucune donnée envoyée sur Internet**.

## 8. Tests
```powershell
python -m pytest -q
```
Tests automatisés des fonctions et cas limites ; exemples de fichiers de test non confidentiels générés à la volée.

## 9. Diagnostic
1. Consulter `data/logs/pdf_word_pro.log` (erreurs techniques + horodatage).
2. Vérifier `python -m pip install -r requirements.txt`.
3. OCR : `tesseract --version` et `tesseract --list-langs` (présence de `fra`).
4. Word→PDF : `soffice --version`.
5. Traduction locale : `pip show argostranslate` ou vérifier `http://127.0.0.1:11434` (Ollama).
6. Numérisation : `pip show pywin32` et scanner visible dans « Périphériques ».
7. Sortie temporaire : dossier `data/temp/` nettoyé automatiquement.

## 10. Exécutable et installateur Windows (livrables)

### Construction locale
```powershell
python -m pip install -r requirements.txt
python -m PyInstaller --noconfirm --clean PDF_Word_Pro.spec
```
Avant le build, les modèles OCR (`data/tessdata/fra.traineddata`, `eng`, `osd`) doivent
être présents localement (ou téléchargés comme dans la CI ci-dessous) : ils ne sont pas
versionnés dans git (~22 Mo).

Deux livrables sont produits dans `dist/` :
- **`dist/PDF_Word_Pro/`** — dossier autonome, **recommandé** : démarrage rapide
  (lancer `dist/PDF_Word_Pro/PDF_Word_Pro.exe`). À copier/zipper en entier.
- **`dist/PDF_Word_Pro.exe`** — fichier unique, pratique à transporter, mais plus
  lent au démarrage (l'archive ~200 Mo est extraite à chaque lancement).

Détails :
- Icône : `resources/icons/app.ico` (régénérable via `python packaging/make_icon.py`).
- Métadonnées Windows : `packaging/version_info.txt` (version **2.0.0**, éditeur Mare-mirs).
- Ressources embarquées : `version.txt`, `resources/icons/app.ico`, `resources/payment.html`, `data/tessdata/`.
- **Aucun secret** (`config/secrets.json`, `config/payment_config.json`, `config/preferences.json`,
  `data/orders.json`, `data/logs`) n'est embarqué ni publié.
- Données utilisateur créées **à côté de l'exécutable** au premier lancement :
  `data/logs/`, `data/temp/`, `config/preferences.json` (persistantes, jamais dans le dossier temporaire du bundle).
  L'installateur installe l'application dans `%LOCALAPPDATA%\Programs\PDF & Word Pro`
  (dossier inscriptible, sans élévation UAC) ; si le dossier est protégé, repli automatique vers `%LOCALAPPDATA%\PDFWordPro`.
- Tesseract OCR et LibreOffice ne sont **pas** embarqués : ils doivent être installés
  localement sur le poste (voir sections 1 et 9).

### Installateur Windows (Inno Setup)
Avec **Inno Setup 6** installé, générer le setup utilisateur :
```powershell
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\installer.iss
```
Produit `dist/PDF_Word_Pro_Setup_2.0.0.exe` : installation par utilisateur
(« PDF & Word Pro »), raccourci Menu Démarrer, raccourci Bureau optionnel,
désinstallateur, copie des modèles OCR dans `{app}\data\tessdata`.

### Intégration continue (GitHub Actions)
Le workflow `.github/workflows/windows-build.yml` s'exécute sur `windows-latest`
(Python 3.12) à chaque push, pull request ou lancement manuel (`workflow_dispatch`) :
1. installation des dépendances + PyInstaller ;
2. téléchargement de `fra.traineddata`, `eng.traineddata`, `osd.traineddata` dans `data/tessdata` ;
3. vérification de l'absence de secrets, puis `python -B -m pytest -q` ;
4. build PyInstaller (`PDF_Word_Pro.spec`) + contrôle du bundle ;
5. compilation de l'installateur avec `ISCC.exe` ;
6. publication de l'artefact **`PDF_Word_Pro_Windows_2.0.0`** contenant le dossier
   `PDF_Word_Pro/` et `PDF_Word_Pro_Setup_2.0.0.exe`.

## 11. Android : non pris en charge
Cette base de code est une **application de bureau Windows** (PySide6, `pywin32`/WIA,
Tesseract et LibreOffice locaux, installateur Inno Setup). **Android n'est pas supporté** :
une version mobile nécessite un portage complet de l'interface et des services
(PySide6 pour Android ou une autre stack mobile) et n'est pas fournie par ce dépôt.
