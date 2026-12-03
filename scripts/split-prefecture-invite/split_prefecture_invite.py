#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["requests==2.34.2"]
# ///
"""Invite the users of each prefecture into its document. Grist emails them. See README.md."""

import argparse
import logging
import os
import re
import sys
import unicodedata

import requests

from config import (
    COL_DEPARTMENT,
    COL_DEPT_NAME,
    COL_DEPT_NUMBER,
    COL_EMAIL,
    COL_PROFILE,
    DEPARTMENTS_TABLE,
    DOC_PREFIX,
    ORG,
    PREFECTURE_PROFILE,
    ROLE,
    SERVER,
    TARGET_FOLDER,
    TIMEOUT,
    USERS_TABLE,
)

log = logging.getLogger("split_prefecture_invite")


# --- Shared helpers (same block in the 4 split-prefecture scripts) ----------------


def norm(text):
    """Compare names regardless of case, spaces and Unicode composition."""
    return " ".join(unicodedata.normalize("NFC", text or "").split()).casefold()


def ascii_only(text):
    return unicodedata.normalize("NFD", text or "").encode("ascii", "ignore").decode()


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


def code_of(prefecture):
    """Department number of a prefecture label: '01 - Ain' -> '01'."""
    return prefecture.split(" - ", 1)[0].strip()


def sort_key(prefecture):
    """Natural order: 01, 02, …, 2A, 2B, …, 95, 99, 971, … (2A/2B where 20 would be)."""
    code = code_of(prefecture).upper()
    match = re.match(r"(\d+)(.*)", code)
    if not match:
        return (9999, code)
    number, rest = int(match.group(1)), match.group(2)
    if number == 2 and rest in ("A", "B"):
        return (20, rest)
    return (number, rest)


def doc_name(prefecture):
    """'971 - Guadeloupe' -> Resultats_Elections_FPT_PREF_971_Guadeloupe (no accents, '_' as separator)."""
    words = re.split(r"[^A-Za-z0-9]+", ascii_only(re.sub(r"[\s\-'’/]+", " ", prefecture)))
    return DOC_PREFIX + "_".join(w for w in words if w)


def doc_link(doc):
    return f"{SERVER}/o/{ORG}/{doc.get('urlId') or doc['id']}"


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


def fetch_workspaces(session):
    response = session.get(f"{SERVER}/api/orgs/{ORG}/workspaces", timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def fetch_doc(session, doc_id):
    response = session.get(f"{SERVER}/api/docs/{doc_id}", timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def fetch_records(session, doc_id, table):
    response = session.get(f"{SERVER}/api/docs/{doc_id}/tables/{table}/records", timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()["records"]


def find_target_folder(workspaces, folder):
    """Return the workspace whose name is `folder` (accents and case ignored), raise otherwise."""
    found = [w for w in workspaces if norm(ascii_only(w["name"])) == norm(ascii_only(folder))]
    if len(found) != 1:
        names = ", ".join(sorted(w["name"] for w in workspaces))
        raise ValueError(f"target folder '{folder}' not found or ambiguous ({len(found)} found). "
                         f"Use --folder. Available folders: {names}")
    return found[0]


def find_source_doc(session, workspaces, source):
    doc_id = parse_doc_id(source)
    found = [d for w in workspaces for d in w.get("docs", []) if doc_id in (d["id"], d.get("urlId"))]
    return found[0] if found else fetch_doc(session, doc_id)


def load_departments(session, doc_id):
    """Return {row id: '<number> - <name>'} from the departments table."""
    departments = {}
    for record in fetch_records(session, doc_id, DEPARTMENTS_TABLE):
        number = str(record["fields"].get(COL_DEPT_NUMBER) or "").strip()
        name = " ".join(str(record["fields"].get(COL_DEPT_NAME) or "").split())
        if number:
            departments[record["id"]] = f"{number} - {name}" if name else number
    return departments


def group_users(records, departments):
    """Group the users by prefecture.

    Return (prefectures, anomalies) where prefectures is
    {'01 - Ain': {'grist_department_id': 2, 'emails': [...]}}.
    Users without department (DGCL national, DGCL-Valideur) are skipped: they are not invited.
    """
    if records and COL_DEPARTMENT not in records[0]["fields"]:
        raise ValueError(f"column '{COL_DEPARTMENT}' not found in {USERS_TABLE} (see config.py)")
    prefectures, anomalies, seen = {}, [], {}
    for record in records:
        fields = record["fields"]
        email = (fields.get(COL_EMAIL) or "").strip().lower()
        ref = fields.get(COL_DEPARTMENT) or 0
        label = departments.get(ref, "")
        if ref and not label:
            anomalies.append(f"Department not found or without number in {DEPARTMENTS_TABLE}: "
                             f"row {record['id']} ({email or 'empty email'})")
            continue
        if not label:
            if fields.get(COL_PROFILE) == PREFECTURE_PROFILE:
                anomalies.append(f"Prefecture user without department: row {record['id']} ({email or 'empty email'})")
            continue
        if not email:
            anomalies.append(f"Empty email: row {record['id']} ({label})")
            continue
        if email in seen:
            anomalies.append(f"Duplicate email: {email} (rows {seen[email]} and {record['id']})")
            continue
        seen[email] = record["id"]
        entry = prefectures.setdefault(label, {"grist_department_id": ref, "emails": []})
        entry["emails"].append(email)
    return prefectures, anomalies


def select_prefectures(prefectures, wanted):
    """Sorted prefecture labels, limited to the department numbers of `wanted` ('01,2A,971') if given."""
    labels = sorted(prefectures, key=sort_key)
    if not wanted:
        return labels
    codes = {norm(code_of(label)): label for label in labels}
    asked = [x.strip() for x in wanted.split(",") if x.strip()]
    unknown = [x for x in asked if norm(x) not in codes]
    if unknown:
        raise ValueError(f"unknown prefecture(s): {', '.join(unknown)}. "
                         f"Possible numbers: {', '.join(code_of(label) for label in labels)}")
    keep = {codes[norm(x)] for x in asked}
    return [label for label in labels if label in keep]


def load_context(session, source, folder, wanted):
    """Read the target folder, the source doc and its users. Raise on error."""
    workspaces = fetch_workspaces(session)
    target = find_target_folder(workspaces, folder)
    source_doc = find_source_doc(session, workspaces, source)
    departments = load_departments(session, source_doc["id"])
    users = fetch_records(session, source_doc["id"], USERS_TABLE)
    prefectures, anomalies = group_users(users, departments)
    return {
        "target": target,
        "source": source_doc,
        "prefectures": prefectures,
        "selected": select_prefectures(prefectures, wanted),
        "anomalies": anomalies,
        "existing": {norm(d["name"]): d for d in target.get("docs", [])},
    }


def existing_doc(context, prefecture):
    return context["existing"].get(norm(doc_name(prefecture)))


def add_common_args(parser):
    parser.add_argument("--source", required=True,
                        help="Link or id of the source document: the fresh copy of the national document to split (required, no default)")
    parser.add_argument("--folder", default=TARGET_FOLDER,
                        help=f"Grist folder of the prefecture documents (default: {TARGET_FOLDER})")
    parser.add_argument("--prefectures",
                        help="Only these prefectures, by department number, comma-separated (e.g. \"01,2A,971\")")


def confirm(message):
    """Ask the user to type 'yes' (or 'oui'). Return True if confirmed."""
    print()
    answer = input(f"{message} Type 'yes' to continue: ").strip().lower()
    return answer in ("yes", "oui")


# --- Invite the users --------------------------------------------------------------


def fetch_access_emails(session, doc_id):
    """Emails of the users who already have access to the document."""
    response = session.get(f"{SERVER}/api/docs/{doc_id}/access", timeout=TIMEOUT)
    response.raise_for_status()
    return {u["email"].lower() for u in response.json()["users"] if u.get("access")}


def add_users(session, doc_id, emails):
    response = session.patch(
        f"{SERVER}/api/docs/{doc_id}/access",
        json={"delta": {"users": {email: ROLE for email in emails}}},
        timeout=TIMEOUT,
    )
    response.raise_for_status()


def print_script_results(done, failures):
    print()
    print(f"{len(done)} document(s) updated")
    if failures:
        print("\nFailed documents (run the script again: users already invited are skipped):")
        for prefecture, reason in failures:
            print(f"  {prefecture}: {reason}")


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Invite the users of each prefecture into its document (editors). Grist sends an email."
    )
    add_common_args(parser)
    parser.add_argument("--emails-test",
                        help="Only invite these emails, comma-separated (test, one prefecture only)")
    parser.add_argument("--dry-run", action="store_true", help="Only list the invitations, invite nobody")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    session = open_session()
    if session is None:
        return 2
    try:
        context = load_context(session, args.source, args.folder, args.prefectures)
    except (requests.RequestException, ValueError, KeyError) as exc:
        log.error(describe_error(exc))
        return 2
    if context["anomalies"]:
        log.error("%d anomaly(ies) in %s: fix them first (see split-prefecture-verify)",
                  len(context["anomalies"]), USERS_TABLE)
        return 1

    test_emails = [e.strip().lower() for e in (args.emails_test or "").split(",") if e.strip()]
    if test_emails and len(context["selected"]) != 1:
        log.error("--emails-test needs exactly one prefecture (--prefectures)")
        return 2

    plan, failures = [], []
    for prefecture in context["selected"]:
        doc = existing_doc(context, prefecture)
        if not doc:
            log.warning("No document, skipped: %s (run split-prefecture-create-docs first)", doc_name(prefecture))
            continue
        emails = test_emails or context["prefectures"][prefecture]["emails"]
        try:
            current = fetch_access_emails(session, doc["id"])
        except (requests.RequestException, ValueError, KeyError) as exc:
            failures.append((prefecture, describe_error(exc)))
            continue
        new = [e for e in emails if e not in current]
        plan.append((prefecture, doc, new, len(emails) - len(new)))

    print("\nPlanned invitations (editor role, users are only added):")
    for prefecture, _, new, present in plan:
        print(f"  - {prefecture:<42} {len(new):>4} to add, {present:>4} already there")
    to_add = sum(len(new) for _, _, new, _ in plan)
    if args.dry_run:
        print(f"\nDry run: {to_add} user(s) would be invited. Nobody invited.")
        print_script_results([], failures)
        return 1 if failures else 0
    if not to_add:
        print("Nothing to add.")
        print_script_results([], failures)
        return 1 if failures else 0
    if not confirm(f"{to_add} user(s) will be added to the documents and Grist will email them."):
        print("Cancelled, nothing was changed.")
        return 0

    done = []
    for prefecture, doc, new, _ in plan:
        if not new:
            continue
        try:
            add_users(session, doc["id"], new)
            done.append(prefecture)
            log.info("OK  %s: %d added", prefecture, len(new))
        except (requests.RequestException, ValueError) as exc:
            failures.append((prefecture, describe_error(exc)))
            log.error("%s: %s", prefecture, describe_error(exc))

    print_script_results(done, failures)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
