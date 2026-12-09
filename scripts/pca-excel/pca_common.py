"""Shared code of the PCA scripts: workbook layout, checks, Grist reading. See README.md.

The workbooks are read by the prefectures: their content (sheets, headers, instructions) stays in French.
"""

import csv
import json
import logging
import marshal
import os
import re
import sqlite3
import time
import unicodedata

import requests
from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from config import (
    COL_CAP_TYPE,
    COL_COLLECTIVITE_DEPARTMENT,
    COL_COLLECTIVITE_NAME,
    COL_COLLECTIVITE_TYPE,
    COL_DEPARTMENT,
    COL_DEPT_NAME,
    COL_DEPT_NUMBER,
    COL_GROUP_EMAIL,
    COL_ORGANIZER,
    COL_ORGANIZER_NAME,
    COL_SCRUTIN,
    COL_TYPE_ACRONYM,
    COL_UUID,
    COL_VALIDATE_DGCL,
    COLLECTIVITE_TYPES_TABLE,
    COLLECTIVITES_TABLE,
    DEPARTMENTS_TABLE,
    FILE_PREFIX,
    GROUP_EMAIL_MISSING,
    ORG,
    SCRUTIN_TABLES,
    SERVER,
    SUPPORT_TECH_EMAIL,
    TABLE_PAUSE_SECONDS,
    TIMEOUT,
)

log = logging.getLogger("pca")

TYPES = list(SCRUTIN_TABLES)  # ["CST", "CCP", "CAP"]: one sheet each
GENDER_SHEET = "CST données genrées"

# Trade unions, alphabetical order with DIVERS last, same in every sheet: (Grist column, label as in Grist)
UNIONS = [
    ("CFDT", "CFDT"), ("CGC", "CFE-CGC"), ("CFTC", "CFTC"), ("CGT", "CGT"), ("FAFPT", "FAFPT"),
    ("FGAF", "FGAF"), ("FO", "FO"), ("FSU", "FSU"), ("SAFPT", "SAFPT"), ("SNSPP_PATS", "SNSPP-PATS"),
    ("SUD_SOLIDAIRES", "SUD SOLIDAIRES"), ("UNSA", "UNSA"), ("DIVERS", "DIVERS"),
]
NUMBERS = ["Inscrits", "Votants", "Blancs", "Nuls", "Exprimes"] + [code for code, _ in UNIONS]
YES_NO_FIELDS = ["Absence_de_candidat", "Vote_electronique", "Avec_liste_commune", "Avec_divergence_PV"]  # Grist Bool columns, "Oui" / "Non" in the workbook
GRIST_COLUMN = {"Femmes": "Pourcentage_de_femmes", "Hommes": "Pourcentage_d_hommes"}  # workbook key -> Grist column
PV_COLUMN = "Le_PV_du_scrutin_est_importe"  # Grist Bool: ticked when the PV is attached in Grist


def pv_in_grist(row):
    """True if the PV of the scrutin was already imported in Grist (before the PCA)."""
    return bool(row.get(PV_COLUMN))


def grist_value(row, key):
    """Value already typed in Grist for a yellow cell of the workbook (None if empty)."""
    if key in YES_NO_FIELDS:
        return "Oui" if row.get(key) else "Non"
    if key == "PV_importe_grist":
        return "Oui" if pv_in_grist(row) else "Non"
    value = row.get(GRIST_COLUMN.get(key, key))
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value) if float(value).is_integer() else value


# --- Workbook columns ------------------------------------------------------------
# (key, Excel header, kind) — kind: "id" / "txt" = prefilled and locked, "yes_no" = list, "int" = number typed,
# "pct" = percentage typed (decimals allowed),
# "total" / "check" = formulas, "free" = free text, "grist_flag" = Oui / Non read from Grist, locked,
# "dgcl_yes_no" / "dgcl_free" = grey columns reserved to the DGCL agents (validation and comment),
# "stamp" / "dgcl_stamp" = timestamps set once by a formula (see stamp_formula)
DGCL_COLUMNS = [
    (COL_VALIDATE_DGCL, "Validation DGCL (réservé DGCL)", "dgcl_yes_no"),
    ("Commentaire_DGCL", "Commentaire DGCL (réservé DGCL)", "dgcl_free"),
    ("Horodatage_DGCL", "Horodatage validation DGCL (automatique)", "dgcl_stamp"),
]
STAMP_FORMAT = "DD/MM/YYYY HH:MM"
COL_TYPE = "Type_collectivite"  # acronym of the type of the organizer (read in Grist, see read_grist_file)


def result_columns(scrutin_type):
    # Collectivité first (frozen column), then its type; scrutin name, ID Grist and UUID at the end
    cols = [("Collectivite", "Collectivité organisatrice", "txt"), (COL_TYPE, "Type de collectivité (sigle)", "txt")]
    if scrutin_type == "CAP":
        cols.append((COL_CAP_TYPE, "Type de CAP", "txt"))
    cols += [
        ("Absence_de_candidat", "Absence de candidat (carence)", "yes_no"),
        ("Vote_electronique", "Vote électronique", "yes_no"),
        ("Avec_liste_commune", "Avec liste commune", "yes_no"),
        ("Inscrits", "Inscrits", "int"),
        ("Votants", "Votants", "int"),
        ("Blancs", "Blancs", "int"),
        ("Nuls", "Nuls", "int"),
        ("Exprimes", "Exprimés", "int"),
    ]
    cols += [(code, f"Voix {label}", "int") for code, label in UNIONS]
    cols += [
        ("TOTAL", "Total des voix (calculé)", "total"),
        ("PV_importe_grist", "PV importé sur Grist (avant le PCA, non modifiable)", "grist_flag"),
        ("PV_envoye_mail", "PV envoyé par mail", "yes_no"),
        ("Avec_divergence_PV", "Divergence PV", "yes_no"),
        ("Controle", "Contrôle (automatique)", "check"),
        ("Commentaire", "Commentaire préfecture", "free"),
        ("Horodatage_prefecture", "Horodatage saisie préfecture (automatique)", "stamp"),
        *DGCL_COLUMNS,
        (COL_SCRUTIN, "Scrutin", "txt"),
        ("id", "ID Grist (ne pas modifier)", "id"),
        (COL_UUID, "UUID (ne pas modifier)", "id"),
    ]
    return cols


def gender_columns():
    cols = [("Collectivite", "Collectivité organisatrice", "txt"), (COL_TYPE, "Type de collectivité (sigle)", "txt"),
            ("Femmes", "Effectifs : % femmes", "pct"), ("Hommes", "Effectifs : % hommes", "pct")]
    for code, label in UNIONS:
        cols += [
            (f"Titulaires_{code}_Femmes", f"{label} titulaires F", "int"),
            (f"Titulaires_{code}_Hommes", f"{label} titulaires H", "int"),
            (f"Suppleants_{code}_Femmes", f"{label} suppléants F", "int"),
            (f"Suppleants_{code}_Hommes", f"{label} suppléants H", "int"),
        ]
    cols.append(("Controle", "Contrôle (automatique)", "check"))
    cols.append(("Commentaire", "Commentaire préfecture", "free"))
    cols.append((COL_SCRUTIN, "Scrutin CST", "txt"))
    cols.append(("id", "ID Grist (ne pas modifier)", "id"))
    cols.append((COL_UUID, "UUID (ne pas modifier)", "id"))
    return cols


# --- Styles ----------------------------------------------------------------------

BLUE = "000091"
GREY = PatternFill("solid", fgColor="EEEEEE")
INPUT = PatternFill("solid", fgColor="FFF9E6")
HEADER = PatternFill("solid", fgColor=BLUE)
DGCL_HEADER = PatternFill("solid", fgColor="3A3A3A")
DGCL_FILL = PatternFill("solid", fgColor="D9D9D9")
RED = PatternFill("solid", fgColor="FFD7D7")
GREEN = PatternFill("solid", fgColor="D8F5DD")
AMBER = PatternFill("solid", fgColor="FFE9A8")
LINE = Side(style="thin", color="BBBBBB")
BORDER = Border(left=LINE, right=LINE, top=LINE, bottom=LINE)
LOCKED = Protection(locked=True)
UNLOCKED = Protection(locked=False)


# --- Workbook ----------------------------------------------------------------------


def gender_check_formula(letters, row):
    """Gender data: % women + % men = 100 (CC_donnees_genrees_total_effectif in Grist)."""
    women, men = f"{letters['Femmes']}{row}", f"{letters['Hommes']}{row}"
    return (f'=IF(COUNT({women},{men})=0,"À saisir",'
            f'IF(ROUND(N({women})+N({men}),2)<>100,"% femmes + % hommes ≠ 100. ","OK"))')


def check_formula(letters, row, scrutin_type):
    """Excel formula showing OK, À saisir or the list of inconsistencies (same rules as the CC_* columns in Grist)."""
    if scrutin_type is None:
        return gender_check_formula(letters, row)
    c = lambda key: f"{letters[key]}{row}"
    unions = ",".join(c(code) for code, _ in UNIONS)
    typed = f"COUNT({c('Inscrits')},{c('Votants')},{c('Blancs')},{c('Nuls')},{c('Exprimes')},{unions})"
    pv_sent = f'OR({c("PV_importe_grist")}="Oui",{c("PV_envoye_mail")}="Oui")'
    errors = (
        f'IF({c("Votants")}>{c("Inscrits")},"Votants > inscrits. ","")'
        f'&IF({c("Blancs")}+{c("Nuls")}+{c("Exprimes")}<>{c("Votants")},"Blancs + nuls + exprimés ≠ votants. ","")'
        f'&IF({c("TOTAL")}<>{c("Exprimes")},"Total des voix ≠ exprimés. ","")'
        f'&IF(COUNT({c("Inscrits")},{c("Votants")},{c("Blancs")},{c("Nuls")},{c("Exprimes")})<5,"Champ obligatoire vide. ","")'
        f'&IF(NOT({pv_sent}),"PV non envoyé. ","")'
    )
    no_candidate = (
        f'IF(AND({c("Inscrits")}>0,COUNT({c("Votants")},{c("Blancs")},{c("Nuls")},{c("Exprimes")},{unions})=0),'
        f'IF({pv_sent},"OK (carence)","PV carence à envoyer. "),"Carence : saisir uniquement les inscrits. ")'
    )
    return (
        f'=IF(AND({typed}=0,{c("Absence_de_candidat")}<>"Oui"),"À saisir",'
        f'IF({c("Absence_de_candidat")}="Oui",{no_candidate},'
        f'IF({errors}="","OK",{errors})))'
    )


def stamp_formula(letters, row, key):
    """Date and time set once, when the row is typed (prefecture) or validated (DGCL), then kept.

    The formula refers to its own cell: it needs the iterative calculation of the workbook (build_workbook).
    N(cell)=0 and not cell="": Excel reads an empty circular cell as 0 (30/12/1899), LibreOffice as "".
    """
    cell = f"{letters[key]}{row}"
    if key == "Horodatage_DGCL":
        trigger = f'{letters[COL_VALIDATE_DGCL]}{row}<>""'
    else:
        trigger = f'{letters["Controle"]}{row}<>"À saisir"'
    return f'=IF({trigger},IF(N({cell})=0,NOW(),{cell}),"")'


def fill_sheet(ws, columns, rows, scrutin_type=None, empty_rows=0, extra_rows=0):
    """One row per scrutin, then empty rows: empty_rows = minimum number of rows (blank template),
    extra_rows = empty rows added after the scrutins, to type a scrutin missing from Grist."""
    letters = {key: get_column_letter(i + 1) for i, (key, _, _) in enumerate(columns)}
    for i, (_, label, kind) in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=i, value=label)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = DGCL_HEADER if kind.startswith("dgcl") else HEADER
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        cell.border = BORDER
    ws.row_dimensions[1].height = 45
    ws.freeze_panes = "B2"  # header row and Collectivité column only, so as not to type on the wrong row

    yes_no = DataValidation(type="list", formula1='"Oui,Non"', allow_blank=True,
                            error="Choisir Oui ou Non", errorTitle="Valeur non valide")
    whole = DataValidation(type="whole", operator="greaterThanOrEqual", formula1="0", allow_blank=True,
                           error="Saisir un nombre entier positif", errorTitle="Valeur non valide")
    decimal = DataValidation(type="decimal", operator="between", formula1="0", formula2="100", allow_blank=True,
                             error="Saisir un pourcentage entre 0 et 100 (décimales acceptées)",
                             errorTitle="Valeur non valide")
    ws.add_data_validation(yes_no)
    ws.add_data_validation(whole)
    ws.add_data_validation(decimal)

    n = max(len(rows), empty_rows) + extra_rows
    for j in range(n):
        r = j + 2
        source = rows[j] if j < len(rows) else {}
        for i, (key, _, kind) in enumerate(columns, start=1):
            cell = ws.cell(row=r, column=i)
            cell.border = BORDER
            if kind in ("id", "txt"):
                cell.value = source.get(key)
                cell.fill = GREY
                # Empty rows: the prefecture may type a missing scrutin (name, organizer), never an ID or UUID
                cell.protection = LOCKED if source or kind == "id" else UNLOCKED
            elif kind == "grist_flag":
                # PV already imported in Grist before the PCA: shown, never changed by the prefecture
                cell.value = grist_value(source, key) if source else None
                cell.fill = GREY
                cell.protection = LOCKED
                cell.alignment = Alignment(horizontal="center")
            elif kind == "total":
                cell.value = f"=SUM({letters[UNIONS[0][0]]}{r}:{letters[UNIONS[-1][0]]}{r})"
                cell.fill = GREY
            elif kind == "check":
                cell.value = check_formula(letters, r, scrutin_type)
                cell.fill = GREY
            elif kind in ("stamp", "dgcl_stamp"):
                cell.value = stamp_formula(letters, r, key)
                cell.fill = DGCL_FILL if kind == "dgcl_stamp" else GREY
                cell.number_format = STAMP_FORMAT
            elif kind.startswith("dgcl"):
                # Filled by the DGCL agents only; the validation already given in Grist is shown
                cell.fill = DGCL_FILL
                cell.protection = UNLOCKED
                if source and kind == "dgcl_yes_no" and source.get(key):
                    cell.value = "Oui"
            else:
                cell.fill = INPUT
                cell.protection = UNLOCKED
                if source and kind in ("int", "pct", "yes_no"):
                    # Values already typed in Grist are kept: the prefecture only completes or corrects them
                    cell.value = grist_value(source, key)

    if n:
        for key, _, kind in columns:
            if kind in ("yes_no", "dgcl_yes_no"):
                yes_no.add(f"{letters[key]}2:{letters[key]}{n + 1}")
            elif kind == "int":
                whole.add(f"{letters[key]}2:{letters[key]}{n + 1}")
            elif kind == "pct":
                decimal.add(f"{letters[key]}2:{letters[key]}{n + 1}")

    for i, (key, _, kind) in enumerate(columns, start=1):
        ws.column_dimensions[get_column_letter(i)].width = (
            45 if key in (COL_SCRUTIN, "Collectivite") else 40 if kind == "check" else 30 if kind in ("free", "dgcl_free")
            else 18 if kind in ("stamp", "dgcl_stamp", "grist_flag") else 13)
    ws.column_dimensions[letters["id"]].width = 10
    ws.column_dimensions[letters[COL_UUID]].width = 38

    if "Controle" in letters and n:
        area = f"{letters['Controle']}2:{letters['Controle']}{n + 1}"
        ws.conditional_formatting.add(area, FormulaRule(formula=[f'LEFT({letters["Controle"]}2,2)="OK"'], fill=GREEN))
        ws.conditional_formatting.add(area, FormulaRule(
            formula=[f'AND({letters["Controle"]}2<>"À saisir",LEFT({letters["Controle"]}2,2)<>"OK")'], fill=RED))

    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{n + 1}"
    # Protection without password: avoids accidental structure changes
    ws.protection.sheet = True
    ws.protection.autoFilter = False
    ws.protection.sort = False
    ws.protection.formatColumns = False
    ws.protection.formatRows = False


def counter_formulas(scrutin_type, row_count):
    """(ok, typed, expected) formulas for « CST OK : x / y · z en erreur », from the ID and Contrôle columns.

    ok: Contrôle is « OK » or « OK (carence) »; typed: Contrôle is no longer « À saisir » (OK or in error).
    """
    keys = [key for key, _, _ in result_columns(scrutin_type)]
    check = get_column_letter(keys.index("Controle") + 1)
    ident = get_column_letter(keys.index("id") + 1)  # ID Grist: only the scrutins from Grist are counted
    last = max(row_count, 1) + 1
    sheet = f"'{scrutin_type}'!"
    ids = f'{sheet}${ident}$2:${ident}${last},"<>"'
    checks = f"{sheet}${check}$2:${check}${last}"
    ok = f'COUNTIFS({ids},{checks},"OK*")'
    typed = f'COUNTIFS({ids},{checks},"<>À saisir")'
    expected = f"COUNTA({sheet}${ident}$2:${ident}${last})"
    return ok, typed, expected


def instruction_row_height(text, style):
    """Height of a row of the instructions sheet: LibreOffice and Excel do not adjust it to wrapped text."""
    if not text or str(text).startswith("="):
        return None
    per_line = 100 if style in ("title", "bold", "counter") else 115  # characters on one line of column A
    lines = sum(max(1, -(-len(part) // per_line)) for part in str(text).split("\n"))
    return (18 if style in ("title", "bold", "counter") else 15) * lines + 3


def instructions_sheet(ws, department_label, counts, row_counts, group_email=None):
    group_email = group_email or GROUP_EMAIL_MISSING
    ws.sheet_properties.tabColor = "E1000F"
    cst_ok, cst_typed, cst_expected = counter_formulas("CST", row_counts["CST"])
    lines = [
        ("PLAN DE CONTINUITÉ — REMONTÉE DES RÉSULTATS DES ÉLECTIONS PROFESSIONNELLES FPT", "title"),
        ("⚠️ À N'UTILISER QUE SUR CONSIGNE ÉCRITE DE LA DGCL (mail « Déclenchement du PCA »).", "alert"),
        ("Tant que Grist fonctionne, toutes les saisies se font dans Grist.", "alert"),
        ("", None),
        (f"Département : {department_label}", "bold"),
        (f"Scrutins pré-remplis : {counts['CST']} CST · {counts['CCP']} CCP · {counts['CAP']} CAP", None),
        ("", None),
        ("Où en êtes-vous ?", "bold"),
    ]
    for scrutin_type in TYPES:
        # Only the rows whose Contrôle is OK are counted: a row in error is not done yet
        ok, typed, expected = counter_formulas(scrutin_type, row_counts[scrutin_type])
        lines.append((f'="{scrutin_type} contrôlés OK : "&{ok}&" / "&{expected}'
                      f'&IF({typed}-{ok}>0," · "&({typed}-{ok})&" en erreur","")', "counter"))
    lines += [
        (f'=IF(AND({cst_expected}>0,{cst_ok}={cst_expected}),'
         f'"✅ Tous les CST sont saisis et contrôlés OK : continuez avec les CCP et les CAP.",'
         f'IF(AND({cst_expected}>0,{cst_typed}={cst_expected}),'
         f'"⚠️ Tous les CST sont saisis, mais "&({cst_typed}-{cst_ok})&" sont en erreur : corrigez-les '
         f'(colonne « Contrôle ») avant de passer aux CCP et aux CAP.",'
         f'"⏳ Priorité : saisir d\'abord tous les CST (avant le vendredi 11/12 à midi)."))', "alert"),
        ("", None),
        ("À remplir par la préfecture", "bold"),
        ("Nom du valideur qui envoie le fichier :", "field"),
        ("Téléphone joignable ce soir :", "field"),
        ("Date et heure d'envoi :", "field"),
        ("", None),
        ("Calendrier", "bold"),
        ("• CST : avant le vendredi 11/12 à 12 h.", None),
        ("• CCP et CAP : avant le vendredi 11/12 à 18 h.", None),
        ("• Données genrées des CST : en dernier, jusqu'au 18/12.", None),
        ("• La DGCL contrôle et valide ensuite les résultats avec les PV (avant le samedi 12/12 au soir).", None),
        ("• Une fois le PCA déclenché pour votre département, on reste sur ce fichier jusqu'au bout : ne saisissez plus dans Grist, même s'il revient, sauf consigne écrite de la DGCL.", None),
        ("", None),
        ("Contacts", "bold"),
        (f"• Support métier (votre groupe DGCL) : {group_email} — envoi du fichier et des PV, questions sur les résultats et les divergences.", None),
        (f"• Support technique : {SUPPORT_TECH_EMAIL} — problème avec le fichier Excel (ouverture, formules, verrouillage).", None),
        ("", None),
        ("Comment remplir", "bold"),
        ("1. PRIORITÉ AUX CST : saisissez d'abord tous les CST (onglet CST), puis les CCP et les CAP.", None),
        ("2. Un onglet par type de scrutin (CST, CCP, CAP). Chaque ligne est un scrutin de votre département, déjà inscrit : la collectivité organisatrice et son type sont dans les premières colonnes, le nom du scrutin en fin de ligne.", None),
        ("3. Les valeurs déjà saisies dans Grist (inscrits, votants, voix, carence, vote électronique, liste commune, divergence PV) sont reprises dans les cases jaunes : vérifiez-les et complétez, sans les ressaisir. La colonne grise « PV importé sur Grist » indique si le PV était déjà joint dans Grist avant le PCA : elle n'est pas modifiable.", None),
        ("4. Ne remplissez que les cases jaunes. Ne supprimez pas de ligne, ne modifiez pas les scrutins existants, n'ajoutez pas de colonne, ne renommez pas les onglets.", None),
        ("5. Un scrutin manque ? Saisissez-le dans une des lignes vides en bas de l'onglet : collectivité organisatrice (1re colonne), type de collectivité, type de CAP pour les CAP, les résultats, puis le nom du scrutin dans la colonne « Scrutin » en fin de ligne (ex. « CST par Commune de Caen - 14 »). Expliquez l'ajout dans « Commentaire préfecture ».", None),
        ("6. Recopiez les chiffres dans l'ordre du PV : Inscrits → Votants → Blancs → Nuls → Exprimés → voix par organisation syndicale.", None),
        ("7. Carence (aucune liste déposée) : mettez « Oui » dans « Absence de candidat », saisissez uniquement les inscrits et envoyez le PV de carence (« PV envoyé par mail » = Oui). Le contrôle affiche alors « OK (carence) ».", None),
        ("8. « Avec liste commune » : « Oui » si le scrutin comporte au moins une liste de candidature commune.", None),
        ("9. « Divergence PV » : « Oui » en cas de correction ou d'information divergente du PV de résultat transmis. Expliquez-la dans « Commentaire préfecture ».", None),
        ("10. La colonne « Contrôle (automatique) » affiche « OK » ou la liste des incohérences (selon votre tableur, les couleurs peuvent ne pas s'afficher : fiez-vous au texte). Aucun fichier ne doit être envoyé avec un contrôle actif : avant chaque envoi, le valideur vérifie que toutes les lignes saisies affichent « OK » ou « OK (carence) ». Les messages sur le PV disparaissent quand vous mettez « Oui » dans « PV envoyé par mail ». Si un autre contrôle reste actif alors que vous avez bien recopié le PV, corrigez vous-même les données pour lever le contrôle (elles divergeront alors du PV), expliquez la correction dans « Commentaire préfecture » et mettez « Oui » dans « Divergence PV ».", None),
        ("11. Les colonnes « Horodatage » se remplissent toutes seules (date et heure de la saisie de la ligne, puis de la validation DGCL) : n'y touchez pas.", None),
        ("12. Données genrées des CST : onglet « CST données genrées », en dernier (jusqu'au 18/12). % femmes + % hommes doit faire 100 (décimales acceptées, ex. 33,33) : la colonne « Contrôle (automatique) » le vérifie. Pour un CST ajouté dans l'onglet CST (consigne 5), utilisez une des lignes vides en bas de cet onglet : collectivité organisatrice, puis le nom du scrutin recopié à l'identique dans la colonne « Scrutin CST ».", None),
        ("13. Les colonnes grises « réservé DGCL » (Validation DGCL, Commentaire DGCL, Horodatage validation DGCL) sont remplies par la DGCL lors de son contrôle : n'y touchez pas.", None),
        ("", None),
        ("Comment envoyer le fichier", "bold"),
        ("• Seul le valideur de la préfecture envoie le fichier. Son envoi vaut validation de la préfecture ; la DGCL contrôle ensuite chaque scrutin avec son PV.", None),
        (f"• Envoi à : {group_email} — objet : « PCA résultats – <n° département> – envoi <n> ».", None),
        ("• Jeudi 10/12 : un seul envoi, dès que tout est saisi ou au plus tard en fin de journée.", None),
        ("• Vendredi 11/12 : un envoi par heure environ à partir de 9 h, en ajoutant « _envoi2 », « _envoi3 »… à la fin du nom du fichier.", None),
        ("• Le fichier le plus récent fait foi : gardez le même fichier et complétez-le à chaque envoi.", None),
        ("• Ne modifiez jamais le début du nom du fichier. Vous pouvez seulement ajouter à la fin « _envoi2 », « _envoi3 »…", None),
        ("", None),
        ("Les PV", "bold"),
        ("• Un PDF par scrutin, nommé EXACTEMENT comme la colonne « Scrutin » du fichier (en fin de ligne), suivi de .pdf :", None),
        ("   CST par CC LIEUVIN PAYS D'AUGE - 27.pdf   ·   CAP B par CDG 14 - 14.pdf", "code"),
        ("• Deuxième envoi d'un même PV : ajoutez « _envoi2 » à la fin du nom.", None),
        (f"• Envoyez-les à la même boîte que le fichier ({group_email}) — objet : « PCA PV – <nom du scrutin> ». 10 Mo de pièces jointes au maximum par mail.", None),
        ("• L'envoi du PV et du tableau vaut validation de la préfecture. Mettez « Oui » dans la colonne « PV envoyé par mail » pour confirmer que le PV a bien été transmis.", None),
    ]
    for i, (text, style) in enumerate(lines, start=1):
        cell = ws.cell(row=i, column=1, value=text)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        height = instruction_row_height(text, style)
        if height:
            ws.row_dimensions[i].height = height
        if style == "counter":
            cell.font = Font(bold=True, size=12)
        elif style == "title":
            cell.font = Font(bold=True, size=14, color=BLUE)
        elif style == "alert":
            cell.font = Font(bold=True, color="E1000F")
        elif style == "bold":
            cell.font = Font(bold=True, size=12, color=BLUE)
        elif style == "code":
            cell.font = Font(name="Courier New", size=10)
        elif style == "field":
            ws.cell(row=i, column=2).fill = INPUT
            ws.cell(row=i, column=2).border = BORDER
            ws.cell(row=i, column=2).protection = UNLOCKED
    ws.column_dimensions["A"].width = 120
    ws.column_dimensions["B"].width = 40
    ws.protection.sheet = True
    # Rows and columns can still be resized (the text stays protected)
    ws.protection.formatRows = False
    ws.protection.formatColumns = False


def build_workbook(department_label, by_type, empty_rows=0, extra_rows=0, group_email=None):
    wb = Workbook()
    # The timestamp formulas refer to their own cell: iterative calculation, kept in the file (Excel, LibreOffice)
    wb.calculation.iterate = True
    wb.calculation.iterateCount = 100
    wb.calculation.iterateDelta = 0.001
    counts = {t: len(by_type.get(t, [])) for t in TYPES}
    row_counts = {t: max(counts[t], empty_rows) + extra_rows for t in TYPES}
    instructions_sheet(wb.active, department_label, counts, row_counts, group_email)
    wb.active.title = "Mode d'emploi"
    for scrutin_type in TYPES:
        fill_sheet(wb.create_sheet(scrutin_type), result_columns(scrutin_type), by_type.get(scrutin_type, []),
                   scrutin_type, empty_rows, extra_rows)
    fill_sheet(wb.create_sheet(GENDER_SHEET), gender_columns(), by_type.get("CST", []), None, empty_rows, extra_rows)
    return wb


def file_name(department, stamp):
    name = unicodedata.normalize("NFKD", department["Nom"] or "").encode("ascii", "ignore").decode()
    name = re.sub(r"[^A-Za-z0-9-]+", "-", name).strip("-")
    return f"{FILE_PREFIX}_{department['Numero']}_{name}_{stamp}.xlsx"


def sort_key(number):
    """Natural order: 01, …, 19, 2A, 2B, 21, …, 95, 971…"""
    code = str(number).upper()
    match = re.match(r"(\d+)(.*)", code)
    if not match:
        return (9999, code)
    value, rest = int(match.group(1)), match.group(2)
    if value == 2 and rest in ("A", "B"):
        return (20, rest)
    return (value, rest)


def parse_departments(text):
    """'14, 2a,971' -> ['14', '2A', '971'] ; None if empty."""
    if not text:
        return None
    return [d.strip().upper() for d in text.split(",") if d.strip()]


# --- Grist: downloaded .grist file (SQLite) ---------------------------------------------


def decode(value):
    """Grist sometimes stores a serialized value (Python marshal) in a badly typed column: decode it."""
    if isinstance(value, bytes):
        try:
            return marshal.loads(value)
        except Exception:
            return value.decode("utf-8", "ignore")
    if isinstance(value, str) and value[:1] == "u" and len(value) > 5 and any(ord(ch) < 32 for ch in value[1:5]):
        try:
            return marshal.loads(value.encode("latin-1"))
        except Exception:
            return value[5:]
    return value


REQUIRED_COLUMNS = {
    DEPARTMENTS_TABLE: [COL_DEPT_NUMBER, COL_DEPT_NAME],
    COLLECTIVITES_TABLE: [COL_COLLECTIVITE_NAME],
    **{table: [COL_SCRUTIN, COL_ORGANIZER, COL_DEPARTMENT] + ([COL_CAP_TYPE] if t == "CAP" else [])
       for t, table in SCRUTIN_TABLES.items()},
}


def read_grist_file(path):
    """Read a .grist file. Return (departments, scrutins): departments = [{id, Numero, Nom}],
    scrutins = {type: [row dict with id, Collectivite, dep_id, and all the Grist columns]}."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    missing = []
    for table, columns in REQUIRED_COLUMNS.items():
        existing = {r[1] for r in con.execute(f'pragma table_info("{table}")')}
        if not existing:
            missing.append(f"table {table}")
        else:
            missing += [f"{table}.{c}" for c in columns if c not in existing]
    if missing:
        con.close()
        raise ValueError("the Grist document does not have the expected structure, missing: " + ", ".join(missing))
    # Optional columns: mailbox of the group (email_groupe), type of the collectivité (acronym)
    columns_of = lambda table: {r[1] for r in con.execute(f'pragma table_info("{table}")')}
    email = f'"{COL_GROUP_EMAIL}"' if COL_GROUP_EMAIL in columns_of(DEPARTMENTS_TABLE) else "null"
    has_type = (COL_COLLECTIVITE_TYPE in columns_of(COLLECTIVITES_TABLE)
                and COL_TYPE_ACRONYM in columns_of(COLLECTIVITE_TYPES_TABLE))
    type_select = f't."{COL_TYPE_ACRONYM}"' if has_type else "null"
    type_join = (f'left join "{COLLECTIVITE_TYPES_TABLE}" t on t.id = c."{COL_COLLECTIVITE_TYPE}"'
                 if has_type else "")
    con.row_factory = lambda cur, row: {d[0]: decode(x) for d, x in zip(cur.description, row)}
    departments = [dict(r) for r in con.execute(
        f'select id, "{COL_DEPT_NUMBER}" as Numero, "{COL_DEPT_NAME}" as Nom, {email} as Email '
        f'from "{DEPARTMENTS_TABLE}" order by 2')]
    scrutins = {}
    for scrutin_type, table in SCRUTIN_TABLES.items():
        scrutins[scrutin_type] = [dict(r) for r in con.execute(f"""
            select s.*, c."{COL_COLLECTIVITE_NAME}" as Collectivite, {type_select} as {COL_TYPE},
                   s."{COL_DEPARTMENT}" as dep_id
            from "{table}" s left join "{COLLECTIVITES_TABLE}" c on c.id = s."{COL_ORGANIZER}" {type_join}
            order by s."{COL_SCRUTIN}" """)]
    con.close()
    return departments, scrutins


# --- Grist: API ---------------------------------------------------------------------------


def parse_doc_id(value):
    """Accept a Grist link (https://…/o/dgcl/<id>/<name>, …/doc/<id>) or the doc id itself."""
    value = (value or "").strip()
    if "://" in value:
        parts = [p for p in value.split("?")[0].split("/") if p]
        if "doc" in parts and len(parts) > parts.index("doc") + 1:
            return parts[parts.index("doc") + 1]
        if "o" in parts and len(parts) > parts.index("o") + 2:
            return parts[parts.index("o") + 2]
        raise ValueError(f"cannot read the doc id in the link: {value}")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError(f"'{value}' is neither a Grist link nor a doc id: paste the full link "
                         f"copied from the address bar ({SERVER}/o/{ORG}/…)")
    return value


def describe_error(exc):
    if isinstance(exc, requests.HTTPError):
        return f"HTTP {exc.response.status_code}: {exc.response.text[:200]}"
    return str(exc)


def open_session():
    """Return a Grist session, or None if GRIST_API_KEY is not set."""
    api_key = os.environ.get("GRIST_API_KEY")
    if not api_key:
        log.error("GRIST_API_KEY environment variable is not set (see README.md)")
        return None
    session = requests.Session()
    session.headers["Authorization"] = f"Bearer {api_key}"
    return session


def fetch_records(session, doc_id, table, filters=None):
    """Fetch the records of a table, optionally filtered: {column id: [allowed values]}."""
    params = {"filter": json.dumps(filters)} if filters else None
    response = session.get(f"{SERVER}/api/docs/{doc_id}/tables/{table}/records", params=params, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()["records"]


def download_document(session, doc_id, path):
    """Download a .grist copy of the document (without history)."""
    with session.get(f"{SERVER}/api/docs/{doc_id}/download", params={"nohistory": "true"},
                     timeout=TIMEOUT, stream=True) as response:
        response.raise_for_status()
        with open(path, "wb") as fh:
            for chunk in response.iter_content(1 << 20):
                fh.write(chunk)


def read_department_rows(session, doc_id, number):
    """Read in an online document the rows of ONE department only (filter on COL_DEPARTMENT, as sync_data),
    without downloading the document. Same return format as read_grist_file, departments reduced to it."""
    departments = [{"id": r["id"], "Numero": r["fields"].get(COL_DEPT_NUMBER), "Nom": r["fields"].get(COL_DEPT_NAME),
                    "Email": r["fields"].get(COL_GROUP_EMAIL)}
                   for r in fetch_records(session, doc_id, DEPARTMENTS_TABLE)]
    matching = [d for d in departments if str(d["Numero"]).upper() == str(number).upper()]
    if not matching:
        raise ValueError(f"department {number} not found in {DEPARTMENTS_TABLE}")
    department = matching[0]
    # Names of the collectivités of the department (same label as when reading a .grist file)
    time.sleep(TABLE_PAUSE_SECONDS)
    collectivites = fetch_records(session, doc_id, COLLECTIVITES_TABLE,
                                  {COL_COLLECTIVITE_DEPARTMENT: [department["id"]]})
    names = {r["id"]: r["fields"].get(COL_COLLECTIVITE_NAME) for r in collectivites}
    # Type of the collectivité (acronym): optional, left empty if the reference table cannot be read
    acronyms = {}
    if collectivites and COL_COLLECTIVITE_TYPE in collectivites[0]["fields"]:
        time.sleep(TABLE_PAUSE_SECONDS)
        try:
            acronyms = {r["id"]: r["fields"].get(COL_TYPE_ACRONYM)
                        for r in fetch_records(session, doc_id, COLLECTIVITE_TYPES_TABLE)}
        except requests.RequestException as exc:
            log.warning("Types of collectivités not read (%s): column left empty", describe_error(exc))
    types = {r["id"]: acronyms.get(r["fields"].get(COL_COLLECTIVITE_TYPE)) for r in collectivites}
    scrutins = {}
    for scrutin_type, table in SCRUTIN_TABLES.items():
        time.sleep(TABLE_PAUSE_SECONDS)
        records = fetch_records(session, doc_id, table, {COL_DEPARTMENT: [department["id"]]})
        required = [COL_SCRUTIN, COL_ORGANIZER] + ([COL_CAP_TYPE] if scrutin_type == "CAP" else [])
        missing = [c for c in required if records and c not in records[0]["fields"]]
        if missing:
            raise ValueError(f"column(s) {', '.join(missing)} not found in table {table}")
        rows = []
        for record in records:
            row = dict(record["fields"])
            row["id"] = record["id"]
            # Organizer outside the department (rare): name from the display column
            row["Collectivite"] = names.get(row.get(COL_ORGANIZER)) or row.get(COL_ORGANIZER_NAME)
            row[COL_TYPE] = types.get(row.get(COL_ORGANIZER))
            row["dep_id"] = department["id"]
            rows.append(row)
        scrutins[scrutin_type] = sorted(rows, key=lambda r: str(r.get(COL_SCRUTIN) or ""))
    return [department], scrutins


def read_recap(path):
    """Recap of the prefecture documents (split-prefecture-recap, ';' separator) -> [(number, doc id or link)]."""
    with open(path, encoding="utf-8-sig", newline="") as fh:
        text = fh.read()
    delimiter = ";" if text.count(";") >= text.count(",") else ","
    rows = list(csv.DictReader(text.splitlines(), delimiter=delimiter))
    if not rows or "Numero" not in rows[0] or not ({"doc_id", "URL_doc_local"} & set(rows[0])):
        raise ValueError(f"{path}: columns 'Numero' and 'doc_id' (or 'URL_doc_local') expected")
    docs = []
    for row in rows:
        link = (row.get("URL_doc_local") or "").strip()
        docs.append((row["Numero"].strip().upper(),
                     (row.get("doc_id") or "").strip() or (link if "://" in link else "")))
    return docs
