#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["requests==2.34.2"]
# ///
"""Download the attachments of a list of Grist documents, as .tar and .zip. See README.md."""

import argparse
import logging
import os
import sys
import time

import requests

log = logging.getLogger("download_attachments")

SERVER = "https://grist.numerique.gouv.fr"
CHECK_TIMEOUT = 30
DOWNLOAD_TIMEOUT = 120  # seconds without receiving any data before a download is given up
DOWNLOAD_COOLDOWN_SECONDS = 10  # pause between the .tar and the .zip download of a doc
DOC_COOLDOWN_SECONDS = 15  # pause between two docs
DEFAULT_OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")

FORMATS = ("tar", "zip")


def read_doc_ids(path):
    """Read one doc id per line, skipping blank lines and duplicates."""
    with open(path, encoding="utf-8") as f:
        return list(dict.fromkeys(line.strip() for line in f if line.strip()))


def check_doc(session, doc_id):
    """Check the doc exists and is accessible. Return its name, raise on failure."""
    response = session.get(f"{SERVER}/api/docs/{doc_id}", timeout=CHECK_TIMEOUT)
    response.raise_for_status()
    return response.json().get("name", "?")


def download_archive(session, doc_id, doc_name, fmt, out_dir):
    """Download the attachments archive of the doc as <doc name>-Attachments.<fmt>. Return its path."""
    url = f"{SERVER}/api/docs/{doc_id}/attachments/archive"
    response = session.get(url, params={"format": fmt}, timeout=DOWNLOAD_TIMEOUT)
    response.raise_for_status()
    path = os.path.join(out_dir, f"{doc_name}-pj.{fmt}")
    with open(path, "wb") as fh:
        fh.write(response.content)
    return path


def describe_error(exc):
    if isinstance(exc, requests.HTTPError):
        return f"HTTP {exc.response.status_code}: {exc.response.text[:200]}"
    return str(exc)


def print_script_results(doc_ids, failures):
    """Print how many docs are OK, then each failure (doc_id, format or None, reason)."""
    # A doc can fail for both formats: count each doc only once.
    failed_docs = {doc_id for doc_id, _, _ in failures}
    total_docs = len(doc_ids)
    print()
    print(f"{total_docs - len(failed_docs)}/{total_docs} document(s) OK")
    if failures:
        print("\nFailed documents:")
        for doc_id, fmt, reason in failures:
            print(f"  {doc_id}{f' (.{fmt})' if fmt else ''}: {reason}")


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Download the attachments of a list of Grist documents, as .tar and .zip."
    )
    parser.add_argument("--docs", required=True, help="Text file with one docId per line")
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="Output folder (default: output/ next to the script)")
    parser.add_argument("--dry-run", action="store_true", help="Only check access to each doc, download nothing")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    api_key = os.environ.get("GRIST_API_KEY")
    if not api_key:
        log.error("GRIST_API_KEY environment variable is not set")
        return 2

    if not os.path.isfile(args.docs):
        log.error("File not found: %s", args.docs)
        return 2
    doc_ids = read_doc_ids(args.docs)
    if not doc_ids:
        log.error("No docId found in %s", args.docs)
        return 2

    if not args.dry_run:
        os.makedirs(args.out_dir, exist_ok=True)
        log.info("Output folder: %s", args.out_dir)

    session = requests.Session()
    session.headers["Authorization"] = f"Bearer {api_key}"

    failures = []  # (doc_id, format or None, reason)
    for index, doc_id in enumerate(doc_ids, start=1):
        if index > 1 and not args.dry_run:
            log.info("cooldown %ds before the next doc", DOC_COOLDOWN_SECONDS)
            time.sleep(DOC_COOLDOWN_SECONDS)

        log.info("[%d/%d] %s", index, len(doc_ids), doc_id)
        try:
            doc_name = check_doc(session, doc_id)
            log.info("  doc: %s", doc_name)
        except (requests.RequestException, ValueError) as exc:
            log.error("  failed: %s", describe_error(exc))
            failures.append((doc_id, None, describe_error(exc)))
            continue
        if args.dry_run:
            continue

        for format_index, fmt in enumerate(FORMATS):
            if format_index > 0:
                log.info("  cooldown %ds", DOWNLOAD_COOLDOWN_SECONDS)
                time.sleep(DOWNLOAD_COOLDOWN_SECONDS)
            try:
                path = download_archive(session, doc_id, doc_name, fmt, args.out_dir)
            except (requests.RequestException, ValueError, OSError) as exc:
                log.error("  .%s failed: %s", fmt, describe_error(exc))
                failures.append((doc_id, fmt, describe_error(exc)))
                continue
            log.info("  .%s: %s", fmt, os.path.basename(path))

    print_script_results(doc_ids, failures)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
