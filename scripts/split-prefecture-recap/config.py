"""Settings of split_prefecture_recap.py. See README.md."""

import os

# --- Grist ---------------------------------------------------------------

SERVER = "https://grist.numerique.gouv.fr"
ORG = "dgcl"
TIMEOUT = 60  # seconds, for each Grist API call

# Source document (a fresh copy of the national document). Can be replaced with --source.
SOURCE_DOC = "https://grist.numerique.gouv.fr/o/dgcl/aCEQUnsqk9Wb/ResultatsElectionsFPTRG-template-region"
# Grist folder (workspace) of the prefecture documents. Can be replaced with --folder.
TARGET_FOLDER = "1.3 DOCS PREFECTURE"
# Name of each prefecture document: DOC_PREFIX + "<number>_<name>", e.g. Resultats_Elections_FPT_PREF_01_Ain
DOC_PREFIX = "Resultats_Elections_FPT_PREF_"

# Users table of the source document
USERS_TABLE = "Table_utilisateurs"
COL_EMAIL = "Email"
COL_DEPARTMENT = "Departement"  # Ref:Referentiel_departements, gives the prefecture of the user
COL_PROFILE = "Type_de_profil"
PREFECTURE_PROFILE = "PREF"  # a user with this profile and no department is reported as an anomaly

# Departments table of the source document
DEPARTMENTS_TABLE = "Referentiel_departements"
COL_DEPT_NUMBER = "Numero"  # "01", "2A", "971"…
COL_DEPT_NAME = "Nom"

# --- Recap ---------------------------------------------------------------

ROLE = "editors"  # invited users counted in the recap
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")  # git-ignored
RECAP_FILE = "recap_docs_prefectures.csv"
DOCS_FILE = "docs.txt"  # one doc id per line, for add-national-pj-to-pref
