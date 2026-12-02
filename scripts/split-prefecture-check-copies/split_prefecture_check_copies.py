#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["requests==2.34.2"]
# ///
"""Check that each prefecture document is a complete copy of the source document. Read-only. See README.md.

Reads the recap CSV of split-prefecture-recap, counts the rows of every table in the source
document and in each prefecture document (one SQL call per document), and reports the differences.
"""

import argparse
import csv
import logging
import os
import re
import sys
import time

import requests

from config import (
    COL_DOC_ID,
    COL_NUMBER,
    COL_PREFECTURE,
    CSV_DELIMITER,
    ORG,
    PAUSE_SECONDS,
    RECAP_CSV,
    REPORT_CSV,
    SERVER,
    TIMEOUT,
)

log = logging.getLogger("split_prefecture_check_copies")

TABLE_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
RETRY_STATUSES = (429, 503)
RETRY_SECONDS = 10

# Status of a prefecture document in the report
OK = "OK"
MISMATCH = "MISMATCH"  # different row counts, or tables missing
MISSING_DOC = "MISSING_DOC"  # no doc_id in the recap CSV
DUPLICATE_DOC = "DUPLICATE_DOC"  # same doc_id for several prefectures, or the source document itself
ERROR = "ERROR"  # the document could not be read


# --- Grist ---------------------------------------------------------------------


def parse_doc_id(value):
    """Accept a Grist link (https://…/o/dgcl/<id>/<name>) or the doc id itself."""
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


def get_json(session, url, params=None):
    """GET with one retry when Grist asks to slow down (HTTP 429 or 503)."""
    response = session.get(url, params=params, timeout=TIMEOUT)
    if response.status_code in RETRY_STATUSES:
        log.warning("HTTP %s from Grist, retrying in %ss", response.status_code, RETRY_SECONDS)
        time.sleep(RETRY_SECONDS)
        response = session.get(url, params=params, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def fetch_doc_name(session, doc_id):
    return get_json(session, f"{SERVER}/api/docs/{doc_id}").get("name", "")


def list_tables(session, doc_id):
    """Ids of the user tables of a document (summary tables included)."""
    return [t["id"] for t in get_json(session, f"{SERVER}/api/docs/{doc_id}/tables")["tables"]]


def count_rows(session, doc_id, tables):
    """Row count of each table, in one SQL call. Needs full read access (owner)."""
    if not tables:
        return {}
    for table in tables:
        if not TABLE_ID.fullmatch(table):
            raise ValueError(f"unexpected table id: {table!r}")
    query = " UNION ALL ".join(f"SELECT '{t}' AS table_id, COUNT(*) AS n FROM \"{t}\"" for t in tables)
    records = get_json(session, f"{SERVER}/api/docs/{doc_id}/sql", params={"q": query})["records"]
    return {r["fields"]["table_id"]: r["fields"]["n"] for r in records}


# --- Recap CSV -----------------------------------------------------------------


def read_recap(path):
    """Rows of the recap CSV: [{number, prefecture, doc_id}]. utf-8-sig accepts a file saved by Excel."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh, delimiter=CSV_DELIMITER)
        missing = {COL_NUMBER, COL_PREFECTURE, COL_DOC_ID} - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"column(s) {', '.join(sorted(missing))} not found in {path} "
                             f"(separator '{CSV_DELIMITER}', see config.py)")
        return [{
            "number": (row[COL_NUMBER] or "").strip(),
            "prefecture": (row[COL_PREFECTURE] or "").strip(),
            "doc_id": (row[COL_DOC_ID] or "").strip(),
        } for row in reader]


def select_rows(rows, wanted):
    """Keep the prefectures listed in --prefectures ("01,2A,971"), all if empty."""
    if not wanted:
        return rows
    numbers = {w.strip().upper() for w in wanted.split(",") if w.strip()}
    unknown = numbers - {r["number"].upper() for r in rows}
    if unknown:
        raise ValueError(f"department(s) not in the recap CSV: {', '.join(sorted(unknown))}")
    return [r for r in rows if r["number"].upper() in numbers]


# --- Checks --------------------------------------------------------------------


def compare(source_counts, copy_tables, copy_counts):
    """Return the list of differences between the source and a copy (empty if identical)."""
    differences = []
    for table, expected in source_counts.items():
        if table not in copy_tables:
            differences.append(f"{table}: table missing")
        elif copy_counts.get(table) != expected:
            differences.append(f"{table}: {copy_counts.get(table)} rows instead of {expected}")
    return differences


def check_copy(session, row, source_counts):
    """Return (status, detail) for one prefecture document."""
    doc_id = row["doc_id"]
    try:
        copy_tables = set(list_tables(session, doc_id))
        tables = [t for t in source_counts if t in copy_tables]
        copy_counts = count_rows(session, doc_id, tables)
    except (requests.RequestException, ValueError, KeyError) as exc:
        return ERROR, describe_error(exc)
    differences = compare(source_counts, copy_tables, copy_counts)
    if differences:
        return MISMATCH, " ; ".join(differences)
    total = sum(copy_counts.values())
    return OK, f"{len(copy_counts)} tables, {total} rows"


def precheck(rows, source_id):
    """Statuses that need no Grist call: missing doc_id, doc_id used twice, doc_id of the source."""
    seen = {}
    for row in rows:
        if row["doc_id"]:
            seen.setdefault(row["doc_id"], []).append(row["number"])
    statuses = {}
    for row in rows:
        doc_id = row["doc_id"]
        if not doc_id:
            statuses[row["number"]] = (MISSING_DOC, "no doc_id in the recap CSV (document not created?)")
        elif doc_id == source_id:
            statuses[row["number"]] = (DUPLICATE_DOC, "doc_id of the source document, not of a copy")
        elif len(seen[doc_id]) > 1:
            others = ", ".join(n for n in seen[doc_id] if n != row["number"])
            statuses[row["number"]] = (DUPLICATE_DOC, f"same doc_id as department(s) {others}")
    return statuses


# --- Output --------------------------------------------------------------------


def print_report(results):
    print()
    print("| Numero | Préfecture | Statut | Détail |")
    print("|---|---|---|---|")
    for r in results:
        flag = "" if r["status"] == OK else " ⚠️"
        print(f"| {r['number']} | {r['prefecture']} | {r['status']}{flag} | {r['detail']} |")


def write_report(results, path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, delimiter=CSV_DELIMITER)
        writer.writerow(["Numero", "Préfecture", "doc_id", "Statut", "Détail"])
        for r in results:
            writer.writerow([r["number"], r["prefecture"], r["doc_id"], r["status"], r["detail"]])


# --- Run -----------------------------------------------------------------------


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Check that each prefecture document has the same row counts as the source (read-only)."
    )
    parser.add_argument("--source", required=True,
                        help="Link or id of the source document: the copy of the national document given to "
                             "split-prefecture-create-docs (required, no default)")
    parser.add_argument("--csv", default=RECAP_CSV, help=f"Recap CSV of split-prefecture-recap (default: {RECAP_CSV})")
    parser.add_argument("--prefectures", default="", help='Only these departments, by number: "01,2A,971"')
    parser.add_argument("--report", default=REPORT_CSV, help=f"Report CSV (default: {REPORT_CSV})")
    parser.add_argument("--pause", type=float, default=PAUSE_SECONDS,
                        help=f"Seconds between two documents (default: {PAUSE_SECONDS})")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    session = open_session()
    if session is None:
        return 2
    try:
        source_id = parse_doc_id(args.source)
        rows = select_rows(read_recap(args.csv), args.prefectures)
    except OSError as exc:
        log.error("cannot read the recap CSV: %s (run split-prefecture-recap first)", exc)
        return 2
    except ValueError as exc:
        log.error(exc)
        return 2
    try:
        source_name = fetch_doc_name(session, source_id)
        source_tables = list_tables(session, source_id)
        source_counts = count_rows(session, source_id, source_tables)
    except (requests.RequestException, ValueError, KeyError) as exc:
        log.error("source document: %s", describe_error(exc))
        if isinstance(exc, requests.HTTPError) and exc.response.status_code == 403:
            log.error("the SQL API needs full read access: the API key must belong to an owner")
        return 2

    log.info("Source '%s': %d tables, %d rows", source_name, len(source_counts), sum(source_counts.values()))
    log.info("%d prefecture document(s) to check", len(rows))

    prechecked = precheck(rows, source_id)
    results = []
    to_check = [r for r in rows if r["number"] not in prechecked]
    for row in rows:
        if row["number"] in prechecked:
            status, detail = prechecked[row["number"]]
        else:
            index = to_check.index(row) + 1
            log.info("[%d/%d] %s", index, len(to_check), row["prefecture"])
            status, detail = check_copy(session, row, source_counts)
            if index < len(to_check):
                time.sleep(args.pause)
        results.append({**row, "status": status, "detail": detail})

    print_report(results)
    write_report(results, args.report)
    problems = [r for r in results if r["status"] != OK]
    print(f"\n{len(results) - len(problems)} OK, {len(problems)} to check. Report: {args.report}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
