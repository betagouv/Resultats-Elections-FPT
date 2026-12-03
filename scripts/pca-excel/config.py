"""Settings of pca_generate_kits.py. See README.md."""

import os

# --- Grist ---------------------------------------------------------------

SERVER = "https://grist.numerique.gouv.fr"
ORG = "dgcl"
TIMEOUT = 120  # seconds, for each Grist API call (the national document download can be long)
PAUSE_SECONDS = 5  # pause between two prefecture documents, to avoid overloading the Grist server
TABLE_PAUSE_SECONDS = 1  # pause between two tables of the same document

# Grist tables and columns read by the scripts
DEPARTMENTS_TABLE = "Referentiel_departements"
COL_DEPT_NUMBER = "Numero"  # "01", "2A", "971"…
COL_DEPT_NAME = "Nom"
COL_GROUP_EMAIL = "email_groupe"  # mailbox of the DGCL group of the department (support métier); optional
COLLECTIVITES_TABLE = "Table_collectivites"
COL_COLLECTIVITE_NAME = "Nom_de_collectivite"
COL_COLLECTIVITE_DEPARTMENT = "Prefecture"  # Ref:Referentiel_departements
COL_COLLECTIVITE_TYPE = "Type_de_collectivite"  # Ref:Referentiel_types_collectivites; optional
COLLECTIVITE_TYPES_TABLE = "Referentiel_types_collectivites"
COL_TYPE_ACRONYM = "Sigle"  # CC, CA, CDG, SDIS…
SCRUTIN_TABLES = {  # scrutin type -> Grist table (also the order of the sheets)
    "CST": "Table_scrutins_CST",
    "CCP": "Table_scrutins_CCP",
    "CAP": "Table_scrutins_CAP",
}
COL_SCRUTIN = "Scrutin"  # name of the scrutin, unique: fallback key when UUID is empty
COL_UUID = "UUID"  # row UUID (trigger formula), unique across documents
COL_ORGANIZER = "Collectivite_organisatrice"  # Ref:Table_collectivites
COL_DEPARTMENT = "Collectivite_organisatrice__Prefecture"  # Ref:Referentiel_departements, filters the rows
COL_ORGANIZER_NAME = "Collectivite_organisatrice__Nom_de_collectivite"  # fallback for the organizer name
COL_CAP_TYPE = "Type_de_CAP"
COL_VALIDATE_PREF = "Validation_prefecture"
COL_VALIDATE_DGCL = "Validation_DGCL"  # Bool: prefilled in the workbooks

# --- Instructions sheet ----------------------------------------------------

SUPPORT_TECH_EMAIL = "dgcl-support-epfpt@dgcl.gouv.fr"  # same for every department
GROUP_EMAIL_MISSING = "[boîte mail de votre groupe DGCL — à compléter]"  # template, or email_groupe empty

# --- Files ---------------------------------------------------------------

# Name of each workbook: <FILE_PREFIX>_<number>_<name>_<generation stamp>.xlsx (the stamp, same for every
# workbook of one run, tells the versions apart)
FILE_PREFIX = "PCA_NE_PAS_UTILISER_SAUF_CONSIGNE_DGCL"
FILE_STAMP_FORMAT = "%Y-%m-%d_%Hh%M"  # e.g. 2026-12-09_14h30, also the name of the output folder
TEMPLATE_ROWS = 30  # empty rows of the blank template
EXTRA_ROWS = 20  # empty rows added after the scrutins of each sheet, to type a scrutin missing from Grist
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")  # git-ignored
# Recap of the prefecture documents, written by split-prefecture-recap (default of --recap)
RECAP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "split-prefecture-recap", "output",
                          "recap_docs_prefectures.csv")
