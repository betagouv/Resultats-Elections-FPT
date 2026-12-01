#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["requests==2.34.2", "openpyxl==3.1.5"]
# ///
"""PCA: re-import into its prefecture document the results validated by the DGCL in one PCA workbook.
See README.md."""

import argparse
import csv
import json
import logging
import os
import re
import sys
import time
from datetime import datetime

import requests
from openpyxl import load_workbook

from config import (
    BATCH_SIZE,
    COL_DEPARTMENT,
    COL_DEPT_NUMBER,
    COL_SCRUTIN,
    COL_UUID,
    COL_VALIDATE_DGCL,
    DEPARTMENTS_TABLE,
    FILE_PREFIX,
    HEADER_COMMENT,
    HEADER_SCRUTIN,
    HEADER_UUID,
    HEADER_VALIDATION,
    NUMBER_HEADERS,
    ORG,
    OUTPUT_DIR,
    PV_COLUMNS,
    RECAP_FILE,
    SCRUTIN_TABLES,
    SERVER,
    TABLE_PAUSE_SECONDS,
    TIMEOUT,
    YES_NO_HEADERS,
)

log = logging.getLogger("pca_reimport")

FILE_PATTERN = re.compile(rf"{FILE_PREFIX}_([0-9AB][0-9AB-]*)_", re.I)
FIELDS = list(YES_NO_HEADERS.values()) + list(NUMBER_HEADERS.values())


# --- Grist -----------------------------------------------------------------------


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
    api_key = os.environ.get("GRIST_API_KEY")
    if not api_key:
        log.error("GRIST_API_KEY environment variable is not set (see README.md)")
        return None
    session = requests.Session()
    session.headers["Authorization"] = f"Bearer {api_key}"
    return session


def fetch_records(session, doc_id, table, filters=None):
    params = {"filter": json.dumps(filters)} if filters else None
    response = session.get(f"{SERVER}/api/docs/{doc_id}/tables/{table}/records", params=params, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()["records"]


def update_records(session, doc_id, table, records):
    """PATCH by batches: [{"id": row id, "fields": {...}}]."""
    for start in range(0, len(records), BATCH_SIZE):
        time.sleep(TABLE_PAUSE_SECONDS)
        response = session.patch(f"{SERVER}/api/docs/{doc_id}/tables/{table}/records",
                                 json={"records": records[start:start + BATCH_SIZE]}, timeout=TIMEOUT)
        response.raise_for_status()


def fetch_department_rows(session, doc_id, department):
    """{type: [records]} of the department in the prefecture document (rows filtered by department)."""
    departments = fetch_records(session, doc_id, DEPARTMENTS_TABLE)
    matching = [r["id"] for r in departments if str(r["fields"].get(COL_DEPT_NUMBER)).upper() == department]
    if not matching:
        raise ValueError(f"department {department} not found in {DEPARTMENTS_TABLE} of the document")
    rows = {}
    for scrutin_type, table in SCRUTIN_TABLES.items():
        time.sleep(TABLE_PAUSE_SECONDS)
        rows[scrutin_type] = fetch_records(session, doc_id, table, {COL_DEPARTMENT: matching})
    return rows


def pv_attached(fields):
    flag = fields.get(PV_COLUMNS[0])
    if flag is not None:
        return bool(flag)
    attachments = fields.get(PV_COLUMNS[1])
    return isinstance(attachments, list) and len(attachments) > 1


def find_doc_in_recap(path, department):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        text = fh.read()
    delimiter = ";" if text.count(";") >= text.count(",") else ","
    for row in csv.DictReader(text.splitlines(), delimiter=delimiter):
        if (row.get("Numero") or "").strip().upper() == department:
            link = (row.get("URL_doc_local") or "").strip()
            doc = (row.get("doc_id") or "").strip() or (link if "://" in link else "")
            if not doc:
                raise ValueError(f"no prefecture document for department {department} in {path}")
            return doc
    raise ValueError(f"department {department} not found in {path}")


# --- Workbook ----------------------------------------------------------------------


def to_number(value):
    """Number typed in the workbook, None if empty, "ERROR" if not a number."""
    if value is None or str(value).strip() == "":
        return None
    try:
        number = float(str(value).replace(" ", "").replace(" ", "").replace("\xa0", "").replace(",", "."))
    except ValueError:
        return "ERROR"
    return int(number) if number.is_integer() else number


def read_workbook(path):
    """{type: [row]} with row = {Scrutin, UUID, validation, comment, fields: {Grist column: value}}."""
    wb = load_workbook(path, data_only=True)
    out = {}
    for scrutin_type in SCRUTIN_TABLES:
        if scrutin_type not in wb.sheetnames:
            raise ValueError(f"sheet '{scrutin_type}' not found in {os.path.basename(path)}")
        ws = wb[scrutin_type]
        headers = [c.value for c in ws[1]]
        needed = [HEADER_SCRUTIN, HEADER_UUID, HEADER_VALIDATION, *YES_NO_HEADERS, *NUMBER_HEADERS]
        missing = [h for h in needed if h not in headers]
        if missing:
            raise ValueError(f"sheet '{scrutin_type}': column(s) not found: {', '.join(missing)} "
                             "(workbook not generated by pca-excel, or columns changed)")
        col = {h: headers.index(h) for h in headers if h}
        rows = []
        for values in ws.iter_rows(min_row=2, values_only=True):
            scrutin = values[col[HEADER_SCRUTIN]]
            if not scrutin:
                continue
            fields = {}
            for header, column in YES_NO_HEADERS.items():
                value = str(values[col[header]] or "").strip().capitalize()
                fields[column] = {"Oui": True, "Non": False}.get(value)
            for header, column in NUMBER_HEADERS.items():
                fields[column] = to_number(values[col[header]])
            rows.append({
                "Scrutin": scrutin,
                "UUID": (values[col[HEADER_UUID]] or "").strip() if values[col[HEADER_UUID]] else "",
                "validation": str(values[col[HEADER_VALIDATION]] or "").strip().capitalize(),
                "comment": str(values[col[HEADER_COMMENT]] or "").strip() if HEADER_COMMENT in col else "",
                "fields": fields,
            })
        out[scrutin_type] = rows
    return out


# --- Plan ---------------------------------------------------------------------------


def same(grist, excel):
    """Grist value equal to the workbook value (an empty Bool in Grist counts as "Non")."""
    if isinstance(excel, bool):
        return bool(grist) == excel
    return grist is not None and not isinstance(grist, bool) and grist == excel


def plan(workbook, grist_rows, validation_step):
    """Return (updates {type: [{"id", "fields"}]}, report rows)."""
    updates, report = {t: [] for t in SCRUTIN_TABLES}, []
    for scrutin_type, rows in workbook.items():
        by_uuid = {r["fields"].get(COL_UUID): r for r in grist_rows[scrutin_type] if r["fields"].get(COL_UUID)}
        by_name = {r["fields"].get(COL_SCRUTIN): r for r in grist_rows[scrutin_type]}
        for row in rows:
            entry = {"type": scrutin_type, "scrutin": row["Scrutin"], "uuid": row["UUID"],
                     "validation_DGCL": row["validation"], "commentaire_DGCL": row["comment"], "changes": ""}
            report.append(entry)
            if row["validation"] != "Oui":
                typed = any(v not in (None, False) for v in row["fields"].values())
                entry["status"] = ("À corriger (Non) : non réimporté" if row["validation"] == "Non"
                                   else "Non contrôlé par la DGCL : non réimporté" if typed
                                   else "Vide : rien à faire")
                continue
            grist = by_uuid.get(row["UUID"]) or by_name.get(row["Scrutin"])
            if grist is None:
                entry["status"] = "Introuvable dans le document (UUID et nom) : non réimporté"
                continue
            fields = grist["fields"]
            if fields.get(COL_VALIDATE_DGCL):
                entry["status"] = "Déjà validé dans Grist (non modifiable) : rien à faire"
                continue
            errors = [k for k, v in row["fields"].items() if v == "ERROR"]
            if errors:
                entry["status"] = f"Valeur non numérique ({', '.join(errors)}) : non réimporté"
                continue
            excel = {k: v for k, v in row["fields"].items() if v is not None}  # empty cell: Grist value kept
            changed = {k: v for k, v in excel.items() if not same(fields.get(k), v)}
            if not validation_step:
                if not changed:
                    entry["status"] = "Identique à Grist : rien à faire"
                    continue
                replaced = [f"{k} {fields.get(k)}→{v}" for k, v in changed.items()
                            if fields.get(k) is not None and fields.get(k) is not False]
                entry["changes"] = ", ".join(f"{k}={v}" for k, v in changed.items())
                entry["status"] = "À réimporter" + (f" (remplace : {'; '.join(replaced)})" if replaced else "")
                updates[scrutin_type].append({"id": grist["id"], "fields": changed})
            else:
                if changed:
                    entry["status"] = "Résultats pas encore réimportés : validation non cochée"
                elif not pv_attached(fields):
                    entry["status"] = "PV non joint dans Grist : validation non cochée"
                else:
                    entry["status"] = "Validation DGCL à cocher"
                    updates[scrutin_type].append({"id": grist["id"], "fields": {COL_VALIDATE_DGCL: True}})
    return updates, report


def write_report(report, department, validation_step):
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    path = os.path.join(OUTPUT_DIR, f"reimport_{department}_{'validation' if validation_step else 'resultats'}_"
                                    f"{datetime.now():%Y%m%d-%H%M}.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, delimiter=";", fieldnames=["type", "scrutin", "uuid", "validation_DGCL",
                                                                "commentaire_DGCL", "status", "changes"])
        writer.writeheader()
        writer.writerows(report)
    return path


# --- Main ------------------------------------------------------------------------


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="PCA: re-import into its prefecture document the results validated by the DGCL in one workbook.")
    parser.add_argument("--file", required=True, help="PCA workbook checked by the DGCL (one department)")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--doc", help="Prefecture document (link or id) — or the national document after the period")
    target.add_argument("--recap", nargs="?", const=RECAP_FILE,
                        help=f"Find the prefecture document in the recap of split-prefecture-recap (default: {RECAP_FILE})")
    parser.add_argument("--department", help="Department of the workbook (default: read from the file name)")
    parser.add_argument("--validation", action="store_true",
                        help="Second step: tick Validation_DGCL (after the results are re-imported and the PV attached)")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be changed, change nothing")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    match = FILE_PATTERN.search(os.path.basename(args.file))
    department = (args.department or (match.group(1) if match else "")).upper()
    if not department:
        log.error("Department not found in the file name: use --department <number>")
        return 2
    try:
        workbook = read_workbook(args.file)
        doc = args.doc or find_doc_in_recap(args.recap, department)
        doc_id = parse_doc_id(doc)
    except (OSError, ValueError) as exc:
        log.error(str(exc))
        return 2

    session = open_session()
    if session is None:
        return 2
    try:
        grist_rows = fetch_department_rows(session, doc_id, department)
    except (requests.RequestException, ValueError, KeyError) as exc:
        log.error(describe_error(exc))
        return 2

    updates, report = plan(workbook, grist_rows, args.validation)
    report_path = write_report(report, department, args.validation)
    step = "tick Validation_DGCL" if args.validation else "re-import the results"
    print(f"\nDepartment {department} — document {doc_id} — {step}")
    statuses = {}
    for entry in report:
        statuses.setdefault(entry["status"].split(" (remplace")[0], []).append(entry)
    for status, entries in sorted(statuses.items()):
        print(f"  {len(entries):4d}  {status}")
    for entry in report:
        if "remplace" in entry["status"]:
            print(f"        ⚠️  {entry['type']} {entry['scrutin']}: {entry['status'].split('(remplace : ')[1][:-1]}")
    print(f"Report: {report_path}")

    total = sum(len(v) for v in updates.values())
    if not total:
        print("Nothing to write.")
        return 0
    if args.dry_run:
        print(f"--dry-run: {total} scrutin(s) would be updated, nothing written.")
        return 0
    if input(f"Write {total} scrutin(s) into the document? Type 'yes' to confirm: ").strip().lower() not in ("yes", "oui"):
        print("Cancelled, nothing written.")
        return 0
    failures = 0
    for scrutin_type, records in updates.items():
        if not records:
            continue
        try:
            update_records(session, doc_id, SCRUTIN_TABLES[scrutin_type], records)
            log.info("%s: %d scrutin(s) updated", scrutin_type, len(records))
        except requests.RequestException as exc:
            failures += 1
            log.error("%s: FAILED — %s", scrutin_type, describe_error(exc))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
