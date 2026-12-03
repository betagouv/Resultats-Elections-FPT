#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["requests==2.34.2", "openpyxl==3.1.5"]
# ///
"""PCA: generate the backup workbooks (one per department) before the election night. See README.md."""

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime

import requests
from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from config import EXTRA_ROWS, FILE_STAMP_FORMAT, ORG, OUTPUT_DIR, PAUSE_SECONDS, RECAP_FILE, SERVER, TEMPLATE_ROWS
from pca_common import (
    AMBER, BLUE, GREEN, HEADER, RED, TYPES,
    build_workbook, describe_error, file_name, open_session, parse_departments, parse_doc_id,
    read_department_rows, read_grist_file, read_recap, sort_key, download_document,
)

log = logging.getLogger("pca_generate_kits")

STATE_FILE = ".kits.json"  # in <output>/kits/: departments already generated (resume, tracking workbook)
STAMP_FILE = ".stamp"  # in <output>/kits/: generation stamp of the folder, reused when a run is resumed


# --- Output folder -----------------------------------------------------------------


def load_state(output_dir):
    try:
        with open(os.path.join(output_dir, "kits", STATE_FILE), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_state(output_dir, state):
    with open(os.path.join(output_dir, "kits", STATE_FILE), "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=1)


def folder_stamp(output_dir):
    """Generation stamp of an output folder: the one of a previous (interrupted) run, or now for a new folder."""
    try:
        with open(os.path.join(output_dir, "kits", STAMP_FILE), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return f"{datetime.now():{FILE_STAMP_FORMAT}}"


def prepare_output(output_dir):
    """Create the folder, write the blank template. Return (state, stamp)."""
    stamp = folder_stamp(output_dir)
    os.makedirs(os.path.join(output_dir, "kits"), exist_ok=True)
    with open(os.path.join(output_dir, "kits", STAMP_FILE), "w", encoding="utf-8") as fh:
        fh.write(stamp)
    # Blank template (presentation, training)
    build_workbook("[n° et nom du département]", {}, TEMPLATE_ROWS).save(
        os.path.join(output_dir, "Modele-PCA-resultats.xlsx"))
    return load_state(output_dir), stamp


def write_kits(departments, scrutins, output_dir, state, stamp, link=""):
    """One workbook per department that has at least one scrutin. Update state. Return the number written."""
    written = 0
    for department in departments:
        by_type = {t: [s for s in scrutins[t] if s["dep_id"] == department["id"]] for t in TYPES}
        if not any(by_type.values()):
            if len(departments) <= 5:
                log.warning("No scrutin for department %s: no workbook", department["Numero"])
            continue
        name = file_name(department, stamp)
        if not department.get("Email"):
            log.warning("Department %s: no group mailbox (column email_groupe) — « à compléter » in the workbook",
                        department["Numero"])
        build_workbook(f"{department['Numero']} – {department['Nom']}", by_type, extra_rows=EXTRA_ROWS,
                       group_email=department.get("Email")).save(
            os.path.join(output_dir, "kits", name))
        state[str(department["Numero"]).upper()] = {
            "Numero": department["Numero"], "Nom": department["Nom"], "file": name, "link": link,
            **{t: len(by_type[t]) for t in TYPES},
            "generated_at": f"{datetime.now():%d/%m/%Y %H:%M}",
        }
        written += 1
    return written


def finish_output(output_dir, state, written):
    """Save the list of departments and rebuild the tracking workbook with all the departments of the folder."""
    save_state(output_dir, state)
    if not state:
        log.warning("No department workbook: no tracking workbook")
        return
    rows = [state[k] for k in sorted(state, key=sort_key)]
    write_tracking(rows, os.path.join(output_dir, "Suivi-retours-PCA.xlsx"))
    log.info("%d workbook(s) written in %s (%d in this folder) + Modele-PCA-resultats.xlsx + Suivi-retours-PCA.xlsx",
             written, os.path.join(output_dir, "kits"), len(state))


# --- Tracking workbook (product team / DGCL, in French) ---------------------------------


def write_tracking(rows, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Suivi départements"
    # A N° · B Département · C Fichier · D CST attendus · E CCP attendus · F CAP attendus · G Fichier J-1 envoyé
    # H Statut · I CST saisis · J CST complets (formule) · K CCP saisis · L CAP saisis · M Dernier fichier reçu
    # N Anomalies · O PV reçus · P Noms de PV à corriger · Q Relance(s) · R Contact
    # S Commentaire · T Lien du document local · U Mode
    headers = ["N°", "Département", "Fichier envoyé à J-1", "CST attendus", "CCP attendus", "CAP attendus",
               "Fichier J-1 envoyé (Oui/Non)", "Statut", "CST saisis", "CST complets", "CCP saisis", "CAP saisis",
               "Dernier fichier reçu (heure)", "Anomalies", "PV reçus", "Noms de PV à corriger",
               "Relance(s)", "Contact préfecture",
               "Commentaire", "Lien du document local", "Mode (Grist / PCA local / PCA global)"]
    for i, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=i, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    status = DataValidation(type="list", allow_blank=True,
                            formula1='"Non reçu,Reçu,Contrôlé OK,Contrôlé – anomalies"')
    yes_no = DataValidation(type="list", formula1='"Oui,Non"', allow_blank=True)
    mode = DataValidation(type="list", allow_blank=True, formula1='"Grist,PCA local,PCA global"')
    for validation in (status, yes_no, mode):
        ws.add_data_validation(validation)
    for r, row in enumerate(rows, start=2):
        values = [row["Numero"], row["Nom"], row["file"], row["CST"], row["CCP"], row["CAP"],
                  "Non", "Non reçu", 0, f'=IF(I{r}>=D{r},"Oui","Non")', 0, 0]
        for i, value in enumerate(values, start=1):
            ws.cell(row=r, column=i, value=value)
        ws.cell(row=r, column=20, value=row.get("link") or None)
        ws.cell(row=r, column=21, value="Grist")
        yes_no.add(ws.cell(row=r, column=7))
        status.add(ws.cell(row=r, column=8))
        mode.add(ws.cell(row=r, column=21))
    last = len(rows) + 1
    ws.conditional_formatting.add(f"H2:H{last}", FormulaRule(formula=['H2="Non reçu"'], fill=RED))
    ws.conditional_formatting.add(f"H2:H{last}", FormulaRule(formula=['H2="Contrôlé OK"'],
                                                             fill=GREEN))
    ws.conditional_formatting.add(f"H2:H{last}", FormulaRule(formula=['OR(H2="Reçu",H2="Contrôlé – anomalies")'],
                                                             fill=AMBER))
    ws.conditional_formatting.add(f"J2:J{last}", FormulaRule(formula=['J2="Oui"'], fill=GREEN))
    ws.conditional_formatting.add(f"J2:J{last}", FormulaRule(formula=['J2="Non"'], fill=RED))
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{last}"
    for i, width in enumerate([6, 26, 30, 9, 9, 9, 12, 20, 9, 10, 9, 9, 14, 10, 9, 14, 12, 30, 40, 45, 16],
                              start=1):
        ws.column_dimensions[get_column_letter(i)].width = width

    board = wb.create_sheet("Tableau de bord", 0)
    board.column_dimensions["A"].width = 45
    board.column_dimensions["B"].width = 14
    board["A1"] = "PCA — suivi des retours"
    board["A1"].font = Font(bold=True, size=14, color=BLUE)
    sd = "'Suivi départements'!"
    indicators = [
        ("Départements concernés", f"=COUNTA({sd}A2:A{last})"),
        ("Départements avec CST complets", f'=COUNTIF({sd}J2:J{last},"Oui")'),
        ("CST saisis / attendus (national)", f'=SUM({sd}I2:I{last})&" / "&SUM({sd}D2:D{last})'),
        ("Non reçus", f'=COUNTIF({sd}H2:H{last},"Non reçu")'),
        ("Reçus, à contrôler", f'=COUNTIF({sd}H2:H{last},"Reçu")'),
        ("Contrôlés OK", f'=COUNTIF({sd}H2:H{last},"Contrôlé OK")'),
        ("Contrôlés avec anomalies", f'=COUNTIF({sd}H2:H{last},"Contrôlé – anomalies")'),
        ("PV reçus (total)", f"=SUM({sd}O2:O{last})"),
        ("Taux de retour (au moins un fichier reçu)", "=IF(B3=0,0,1-B6/B3)"),
        ("Départements en PCA (local ou global)", f'=COUNTIF({sd}U2:U{last},"PCA*")'),
    ]
    for i, (label, formula) in enumerate(indicators, start=3):
        board.cell(row=i, column=1, value=label)
        board.cell(row=i, column=2, value=formula).font = Font(bold=True)
    board["A4"].font = Font(bold=True, color=BLUE)
    board["B11"].number_format = "0%"
    board["A15"] = ("Tenir à jour à la main les colonnes H à Q de « Suivi départements » au fil des fichiers et des PV "
                    "reçus et des contrôles DGCL.")
    board["A15"].font = Font(italic=True, color="666666")

    log_sheet = wb.create_sheet("Journal de crise")
    for i, header in enumerate(["Date", "Heure", "Qui", "Événement / constat", "Décision / action",
                                "Message envoyé (M0…M6)", "Prochaine étape"], start=1):
        cell = log_sheet.cell(row=1, column=i, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER
    for i, width in enumerate([12, 8, 18, 50, 50, 18, 30], start=1):
        log_sheet.column_dimensions[get_column_letter(i)].width = width
    log_sheet.freeze_panes = "A2"
    wb.save(path)


# --- Sources ---------------------------------------------------------------------


def from_grist_file(path, output_dir, departments_wanted, link=""):
    """National document (downloaded) or .grist file: everything is read in the file."""
    state, stamp = prepare_output(output_dir)
    departments, scrutins = read_grist_file(path)
    if departments_wanted:
        known = {str(d["Numero"]).upper() for d in departments}
        unknown = [d for d in departments_wanted if d not in known]
        if unknown:
            log.error("Department(s) %s not found. Known numbers: %s", ", ".join(unknown),
                      ", ".join(str(d["Numero"]) for d in departments))
            return 2
        departments = [d for d in departments if str(d["Numero"]).upper() in departments_wanted]
    else:
        log.info("All the departments of the document are generated. If this is a copy of a PREFECTURE document, "
                 "only its own department is up to date there: use --departments <number>.")
    written = write_kits(departments, scrutins, output_dir, state, stamp, link)
    finish_output(output_dir, state, written)
    return 0


def from_prefecture_docs(session, docs, output_dir, departments_wanted, pause, resume=True):
    """One or several prefecture documents online: only the rows of their department are read.
    Go on after an error; departments already generated in this folder are skipped (resume)."""
    if departments_wanted:
        known = {number for number, _ in docs}
        unknown = [d for d in departments_wanted if d not in known]
        if unknown:
            log.error("Department(s) %s not in the list of documents", ", ".join(unknown))
            return 2
        docs = [(number, doc) for number, doc in docs if number in departments_wanted]
    state, stamp = prepare_output(output_dir)
    done = [number for number, _ in docs if resume and number in state
            and os.path.exists(os.path.join(output_dir, "kits", state[number]["file"]))]
    todo = [(number, doc) for number, doc in docs if number not in done]
    if done:
        log.info("%d department(s) already generated in this folder, skipped: %s", len(done), ", ".join(done))
    start = time.monotonic()
    log.info("%d document(s) to read, pause of %s s between two", len(todo), pause)
    written, failures = 0, []
    for i, (number, doc) in enumerate(todo, start=1):
        if i > 1:
            time.sleep(pause)
        if not doc:
            failures.append((number, "no prefecture document in the recap (document not created?)"))
            log.error("[%d/%d] %s: FAILED — no prefecture document in the recap", i, len(todo), number)
            continue
        try:
            doc_id = parse_doc_id(doc)
            departments, scrutins = read_department_rows(session, doc_id, number)
            link = doc if "://" in doc else f"{SERVER}/o/{ORG}/{doc_id}"
            count = write_kits(departments, scrutins, output_dir, state, stamp, link)
            save_state(output_dir, state)  # saved as we go: an interruption loses nothing
            written += count
            log.info("[%d/%d] %s: %s", i, len(todo), number,
                     " · ".join(f"{len(scrutins[t])} {t}" for t in TYPES) if count else "no scrutin")
        except (requests.RequestException, ValueError, KeyError) as exc:
            failures.append((number, describe_error(exc)))
            log.error("[%d/%d] %s: FAILED — %s", i, len(todo), number, describe_error(exc))
    finish_output(output_dir, state, written)
    log.info("Duration: %d min", (time.monotonic() - start) // 60)
    if failures:
        print(f"\n{len(failures)} document(s) failed:")
        for number, reason in failures:
            print(f"  {number}: {reason}")
        print(f"Run the same command again with --output-dir \"{output_dir}\""
              + (": only the missing departments are read." if resume else "."))
        return 1
    return 0


# --- Main ------------------------------------------------------------------------


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="PCA: generate the backup workbooks, one per department (read-only for Grist).")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--recap", nargs="?", const=RECAP_FILE,
                        help="SEVERAL prefecture documents, listed in the recap CSV of split-prefecture-recap "
                             f"(default: {RECAP_FILE})")
    source.add_argument("--doc", help="ONE prefecture document (link or id), with --departments <number>")
    source.add_argument("--national", help="the NATIONAL document (link or id), downloaded in full")
    source.add_argument("--grist-file", help="a downloaded .grist file (national or prefecture), no network")
    parser.add_argument("--departments", help='Only these departments: "14" or "14,2A,971"')
    parser.add_argument("--output-dir", help="Output folder (default: output/PCA-<date>_<hour> next to the script; give the folder of an interrupted run to resume it)")
    parser.add_argument("--pause", type=float, default=PAUSE_SECONDS,
                        help=f"With --recap: seconds between two documents (default: {PAUSE_SECONDS})")
    args = parser.parse_args(argv)
    if not (args.recap or args.doc or args.national or args.grist_file):
        parser.error("choose a source: --recap, --doc, --national or --grist-file")
    return args


def main(argv=None):
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    departments = parse_departments(args.departments)
    output_dir = args.output_dir or os.path.join(OUTPUT_DIR, f"PCA-{datetime.now():{FILE_STAMP_FORMAT}}")
    os.makedirs(output_dir, exist_ok=True)

    if args.grist_file:
        if not os.path.isfile(args.grist_file):
            log.error("File not found: %s", args.grist_file)
            return 2
        try:
            return from_grist_file(args.grist_file, output_dir, departments)
        except ValueError as exc:
            log.error(str(exc))
            return 2

    session = open_session()
    if session is None:
        return 2
    try:
        if args.national:
            doc_id = parse_doc_id(args.national)
            path = os.path.join(output_dir, f"copie-{doc_id}-{datetime.now():%Y%m%d-%H%M}.grist")
            log.info("Downloading the national document %s…", doc_id)
            download_document(session, doc_id, path)
            log.info("Copy saved (keep it as a backup): %s (%.0f MB)", path, os.path.getsize(path) / 1e6)
            return from_grist_file(path, output_dir, departments, args.national)
        if args.doc:
            if not departments or len(departments) != 1:
                log.error("With --doc, give the department of the document: --departments <number> (only one)")
                return 2
            return from_prefecture_docs(session, [(departments[0], args.doc)], output_dir, None, 0, resume=False)
        return from_prefecture_docs(session, read_recap(args.recap), output_dir, departments, args.pause)
    except (requests.RequestException, ValueError, OSError) as exc:
        log.error(describe_error(exc))
        return 2


if __name__ == "__main__":
    sys.exit(main())
