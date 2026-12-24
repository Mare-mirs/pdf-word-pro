"""Thème **exact** appliqué à toute l'interface PDF & Word Pro.

- UNE seule police partout : **Times New Roman**
- Tailles (points) selon tableau ; couleurs hex **exactes**
- Mapping des composants (équivalents PySide6 des règles tkinter `mk_btn`, `mk_lbl`, `_page_title`, Treeview…)

Note : la spec source décrit une app Tkinter (login, Super Admin, KPI, reçus, versements, Treeview).
Les éléments inexistants ici ne sont pas créés ; on applique tout ce qui correspond à notre UI.
"""
from __future__ import annotations

TNR = "Times New Roman"  # une seule police partout

# ---- Couleurs EXACTES (tableau) ----------------------------------------
G = "#0f4d2e"      # Vert foncé — en-tête, titres, fond menu
G2 = "#1b6b3f"     # Vert moyen — boutons principaux, accents
G3 = "#27ae60"     # Vert clair — accents secondaires
CL = "#e7f3ea"     # Fond vert très clair — cartes, récap
BG = "#eef2ee"     # Fond général de l'application
BD = "#d5e0d7"     # Bordures des cartes
TXT = "#1d2b22"    # Texte principal
OR = "#e67e22"     # Orange — alertes, versements partiels
OR2 = "#fff4e5"    # Fond orange clair
BL = "#2980b9"     # Bleu — liens, boutons secondaires
BL2 = "#ebf5fb"    # Fond bleu clair
PU = "#8e44ad"     # Violet
PU2 = "#f5eef8"    # Fond violet clair
RD = "#c0392b"     # Rouge — erreurs, reste à verser
YL = "#f39c12"     # Jaune alerte
GR = "#7f8c8d"     # Gris secondaire — boutons annuler
WH = "#ffffff"     # Blanc — fonds de cartes
HDR = "#145a32"    # Vert très foncé — entêtes de tableaux
ROW1 = "#f0f9f4"   # Lignes paires des tableaux
ROW2 = "#ffffff"   # Lignes impaires des tableaux
ON_COLOR = "#ffffff"  # texte blanc sur fond coloré

# Alias rétrocompatibles (ancien thème) -> nouvelle palette exacte.
DARK_BLUE = G
MID_BLUE = G2
LIGHT_BLUE = CL
WHITE = WH
BORDER = BD
TEXT = TXT
MUTED = GR
TEAL = G3; GREEN = G2; ORANGE = OR; PURPLE = PU; RED = RD; PINK = PU; YELLOW = YL; CYAN = BL
ACCENTS = [G2, G3, BL, OR, PU, RD, YL, GR]
SOFT = {G2: CL, G3: CL, BL: BL2, OR: OR2, PU: PU2, RD: OR2, YL: OR2, GR: BG, G: CL}

# ---- Tailles (points) ---------------------------------------------------
SZ_APP_TITLE = 24      # Titre principal application (en-tête), gras
SZ_SUBTITLE = 14       # Sous-titre en-tête, normal
SZ_SLOGAN = 13         # Texte slogan italique
SZ_PAGE_TITLE = 17     # Titres de pages (_page_title), gras
SZ_NAV = 12            # Boutons de navigation menu, normal
SZ_BTN = 13            # Boutons stylés (mk_btn), gras
SZ_LBL = 9             # Labels standards (mk_lbl), normal/gras
SZ_TREE = 11           # Treeview corps (11→13)
SZ_TREE_SEL = 13       # Treeview à 13
SZ_TREE_HEAD = 13      # Entêtes colonnes tableaux, gras
SZ_FIELD = 11          # Combobox / Entry, normal
SZ_MENU_TITLE = 12     # Menu latéral « MENU PRINCIPAL », gras
SZ_ROW = 28            # Hauteur ligne Treeview global (px)
SZ_ROW_RD = 22         # Hauteur ligne RD.Treeview (px)
# Écran connexion (non présent ici, conservé pour compat) :
SZ_LOGIN_LBL = 17; SZ_LOGIN_TITLE = 28; SZ_LOGIN_FIELD = 19; SZ_LOGIN_BTN = 20; SZ_LOGIN_FOOT = 11
SZ_ADMIN_TITLE = 19; SZ_KPI_NUM = 16; SZ_KPI_LBL = 12

APP_STYLESHEET = f"""
* {{ font-family: "{TNR}"; }}
QMainWindow, QWidget {{ background: {BG}; color: {TXT}; font-family: "{TNR}"; font-size: {SZ_LBL}pt; }}

/* Menus */
QMenuBar {{ background: {G}; color: {ON_COLOR}; padding: 6px; font-family: "{TNR}"; }}
QMenuBar::item {{ padding: 4px 10px; font-size: {SZ_NAV}pt; }}
QMenuBar::item:selected {{ background: {G2}; }}
QMenu {{ background: {WH}; color: {TXT}; border: 1px solid {BD}; font-family: "{TNR}"; }}
QMenu::item {{ padding: 5px 24px; font-size: {SZ_NAV}pt; }}
QMenu::item:selected {{ background: {CL}; color: {G}; }}

QToolBar {{ background: {WH}; border: none; border-bottom: 1px solid {BD}; spacing: 6px; padding: 7px; }}

/* Boutons stylés (équivalent mk_btn) : Times New Roman 13 gras */
QPushButton {{
    background: {WH}; color: {TXT}; border: 1px solid {BD}; border-radius: 6px;
    padding: 8px 10px; font-family: "{TNR}"; font-size: {SZ_BTN}pt; font-weight: bold;
}}
QPushButton:hover {{ background: {CL}; border-color: {G2}; }}
QPushButton:pressed {{ background: {CL}; }}
QPushButton:disabled {{ color: {GR}; background: {BG}; }}
/* Bouton principal (G2) */
QPushButton#primaryButton {{ background: {G2}; color: {ON_COLOR}; border: none; padding: 12px; }}
QPushButton#primaryButton:hover {{ background: {G}; }}
/* Bouton secondaire bleu */
QPushButton#secondaryButton {{ background: {BL}; color: {ON_COLOR}; border: none; }}
/* Bouton annuler gris */
QPushButton#cancelButton {{ background: {GR}; color: {ON_COLOR}; border: none; }}
/* Bouton navigation menu : 12 normal */
QToolBar QPushButton {{ font-size: {SZ_NAV}pt; font-weight: normal; }}

/* Labels (mk_lbl) : 9 par défaut */
QLabel {{ font-family: "{TNR}"; font-size: {SZ_LBL}pt; color: {TXT}; }}
QLabel#appTitle {{ color: {G}; font-size: {SZ_APP_TITLE}pt; font-weight: bold; }}
QLabel#subtitle {{ color: {TXT}; font-size: {SZ_SUBTITLE}pt; }}
QLabel#slogan {{ color: {G2}; font-size: {SZ_SLOGAN}pt; font-style: italic; }}
QLabel#panelTitle {{ color: {G}; font-size: {SZ_PAGE_TITLE}pt; font-weight: bold; }}
QLabel#sectionTitle {{ color: {G}; font-size: {SZ_PAGE_TITLE}pt; font-weight: bold; padding: 5px; }}
QLabel#page_title {{ color: {G}; font-size: {SZ_PAGE_TITLE}pt; font-weight: bold; }}
QLabel#mutedTitle {{ color: {G2}; font-size: {SZ_MENU_TITLE}pt; font-weight: bold; padding-top: 8px; }}
QLabel#muted {{ color: {GR}; font-size: {SZ_LBL}pt; }}
QLabel#welcome {{ background: {WH}; border: 1px dashed {G3}; border-radius: 10px; color: {G}; font-size: {SZ_PAGE_TITLE}pt; }}

/* Champs (Entry/Combobox) : 11 normal */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {WH}; border: 1px solid {BD}; border-radius: 5px; padding: 5px;
    font-family: "{TNR}"; font-size: {SZ_FIELD}pt;
}}
QLineEdit:focus, QComboBox:hover {{ border-color: {G2}; }}
QPlainTextEdit, QTextEdit {{ background: {WH}; border: 1px solid {BD}; border-radius: 5px; padding: 5px; font-family: "{TNR}"; font-size: {SZ_TREE}pt; }}

/* Listes / tableaux (équivalent Treeview) : corps 11, en-tête 13 gras, ligne 28px, paires/impaires */
QListWidget {{ background: {WH}; border: 1px solid {BD}; border-radius: 5px; font-family: "{TNR}"; font-size: {SZ_TREE}pt; }}
QListWidget::item {{ padding: 7px; }}
QListWidget::item:selected {{ background: {CL}; color: {G}; }}
QHeaderView::section {{
    background: {HDR}; color: {ON_COLOR}; padding: 6px; border: none;
    font-family: "{TNR}"; font-size: {SZ_TREE_HEAD}pt; font-weight: bold;
}}

/* Cartes / panneaux */
QFrame#sidePanel {{ background: {WH}; border: 1px solid {BD}; border-radius: 8px; }}
QGroupBox {{ background: {WH}; border: 1px solid {BD}; border-radius: 6px; margin-top: 10px; padding-top: 8px; font-weight: bold; font-family: "{TNR}"; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; color: {G}; }}

/* Onglets */
QTabWidget::pane {{ background: {WH}; border: 1px solid {BD}; }}
QTabBar::tab {{ background: {CL}; padding: 8px 14px; border: 1px solid {BD}; border-bottom: none; font-family: "{TNR}"; }}
QTabBar::tab:selected {{ background: {WH}; color: {G2}; font-weight: bold; }}
QTabBar::tab:hover {{ background: {BL2}; }}

QStatusBar {{ background: {WH}; border-top: 1px solid {BD}; font-family: "{TNR}"; }}
QProgressBar {{ border: 1px solid {BD}; border-radius: 5px; text-align: center; background: {WH}; font-family: "{TNR}"; }}
QProgressBar::chunk {{ background: {G2}; border-radius: 4px; }}

QCheckBox {{ font-family: "{TNR}"; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {BD}; border-radius: 3px; background: {WH}; }}
QCheckBox::indicator:checked {{ background: {G2}; border-color: {G2}; }}
QSplitter::handle {{ background: {BD}; }}

QScrollBar:vertical {{ background: {CL}; width: 12px; }}
QScrollBar::handle:vertical {{ background: {G2}; border-radius: 5px; min-height: 24px; }}
QScrollBar::handle:horizontal {{ background: {G2}; border-radius: 5px; min-width: 24px; }}
QScrollBar:horizontal {{ background: {CL}; height: 12px; }}

/* Couleurs exactes — alertes, accents, cartes, tableaux (tableau de couleurs) */
QLabel#alert, QLabel#warning {{ color: {OR}; }}            /* Orange — alertes, versements partiels */
QLabel#alertBg {{ background: {OR2}; color: {OR}; }}       /* Fond orange clair */
QLabel#error {{ color: {RD}; }}                            /* Rouge — erreurs, reste à verser */
QLabel#success {{ color: {G3}; }}                          /* Vert clair — accents secondaires */
QLabel#info {{ color: {BL}; }}                             /* Bleu — liens, boutons secondaires */
QLabel#purple {{ color: {PU}; }}                           /* Violet */
QLabel#yellow {{ color: {YL}; }}                           /* Jaune alerte */
QPushButton#dangerButton {{ background: {RD}; color: {ON_COLOR}; border: none; }}   /* Rouge */
QPushButton#alertButton {{ background: {OR}; color: {ON_COLOR}; border: none; }}    /* Orange */
QPushButton#purpleButton {{ background: {PU}; color: {ON_COLOR}; border: none; }}   /* Violet */
QPushButton#yellowButton {{ background: {YL}; color: {ON_COLOR}; border: none; }}   /* Jaune */
QFrame#card {{ background: {CL}; border: 1px solid {BD}; border-radius: 8px; }}     /* Fond vert très clair */
QFrame#cardOrange {{ background: {OR2}; border: 1px solid {BD}; border-radius: 8px; }}
QFrame#cardBlue {{ background: {BL2}; border: 1px solid {BD}; border-radius: 8px; }}
QFrame#cardPurple {{ background: {PU2}; border: 1px solid {BD}; border-radius: 8px; }}
QListWidget {{ alternate-background-color: {ROW1}; }}       /* lignes paires ; impaires ROW2 */
QListWidget::item {{ background: {ROW2}; }}
"""

MULTICOLOR_STYLESHEET = APP_STYLESHEET  # rétrocompat (nom historique)


def accent(i: int) -> str:
    return ACCENTS[i % len(ACCENTS)]


def apply_pdfwordpro_theme(app_or_root) -> None:
    """Applique police Times New Roman + palette exacte à toute l'appli."""
    try:
        from PySide6.QtGui import QFont
        font = QFont(TNR); font.setPointSize(SZ_LBL)
        if hasattr(app_or_root, "setFont"):
            app_or_root.setFont(font)
    except Exception:  # noqa: BLE001
        pass
    try:
        if hasattr(app_or_root, "setStyleSheet"):
            app_or_root.setStyleSheet(APP_STYLESHEET)
    except Exception:  # noqa: BLE001
        pass


def apply_multicolor(root) -> None:
    """MULTICOLOR à tous + Times New Roman + palette EXACTE.

    Chaque bouton reçoit une couleur d'accent cyclique (palette exacte), fond doux,
    survol plein ; titres colorés ; groupes colorés. Boutons d'action principale conservés.
    """
    from PySide6.QtWidgets import QPushButton, QLabel, QGroupBox

    try:
        buttons = root.findChildren(QPushButton)
    except Exception:  # noqa: BLE001
        buttons = []
    for i, btn in enumerate(buttons):
        if btn.objectName() in ("primaryButton", "dangerButton", "alertButton", "purpleButton", "yellowButton", "secondaryButton", "cancelButton"):
            continue  # styles sémantiques déjà définis
        c = accent(i)
        bg = SOFT.get(c, CL)
        btn.setStyleSheet(
            f'QPushButton {{ font-family: "{TNR}"; font-size: {SZ_BTN}pt; font-weight: bold; '
            f'background: {bg}; color: {TXT}; border: 1px solid {c}; border-radius: 6px; padding: 8px 10px; }}'
            f'QPushButton:hover {{ background: {c}; color: {ON_COLOR}; border-color: {c}; }}'
            f'QPushButton:checked {{ background: {c}; color: {ON_COLOR}; }}'
            f'QPushButton:disabled {{ color: {GR}; background: {BG}; }}'
        )

    # Titres colorés.
    try:
        labels = root.findChildren(QLabel)
    except Exception:  # noqa: BLE001
        labels = []
    n = 0
    for lab in labels:
        if lab.objectName() in ("panelTitle", "sectionTitle", "page_title", "mutedTitle"):
            size = SZ_MENU_TITLE if lab.objectName() == "mutedTitle" else SZ_PAGE_TITLE
            lab.setStyleSheet(f'font-family: "{TNR}"; color: {accent(n)}; font-weight: bold; font-size: {size}pt;')
            n += 1

    # Groupes colorés.
    try:
        groups = root.findChildren(QGroupBox)
    except Exception:  # noqa: BLE001
        groups = []
    for i, g in enumerate(groups):
        c = accent(i + 3)
        g.setStyleSheet(
            f'QGroupBox {{ font-family: "{TNR}"; background: {WH}; border: 1px solid {c}; border-radius: 6px; '
            f'margin-top: 10px; padding-top: 8px; font-weight: bold; }}'
            f'QGroupBox::title {{ subcontrol-origin: margin; left: 8px; color: {c}; }}'
        )
