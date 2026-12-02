"""Settings of split_prefecture_check_copies.py. See README.md."""

import os

# --- Grist ---------------------------------------------------------------

SERVER = "https://grist.numerique.gouv.fr"
ORG = "dgcl"
TIMEOUT = 120  # seconds, for each Grist API call (counting a copy of about 100 MB can take a while)
PAUSE_SECONDS = 1  # between two documents, to stay well below the Grist limits

# Source document: no default, it must be given with --source each time
# (the fresh copy of the national document given to split-prefecture-create-docs).

# --- Recap CSV (written by split-prefecture-recap) -----------------------

RECAP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "split-prefecture-recap", "output")
RECAP_CSV = os.path.normpath(os.path.join(RECAP_DIR, "recap_docs_prefectures.csv"))
CSV_DELIMITER = ";"
COL_NUMBER = "Numero"
COL_PREFECTURE = "Préfecture"
COL_DOC_ID = "doc_id"

# --- Report --------------------------------------------------------------

# Written next to the recap CSV (folder already git-ignored)
REPORT_CSV = os.path.normpath(os.path.join(RECAP_DIR, "verif_copies.csv"))
