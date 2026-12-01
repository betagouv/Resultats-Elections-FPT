"""Settings of pca_reimport.py. See README.md."""

import os

HERE = os.path.dirname(os.path.abspath(__file__))

# --- Grist ---------------------------------------------------------------

SERVER = "https://grist.numerique.gouv.fr"
ORG = "dgcl"
TIMEOUT = 60  # seconds, for each Grist API call
TABLE_PAUSE_SECONDS = 1  # pause between two Grist calls, to avoid overloading the Grist server
BATCH_SIZE = 100  # records sent per update call

DEPARTMENTS_TABLE = "Referentiel_departements"
COL_DEPT_NUMBER = "Numero"  # "01", "2A", "971"…
SCRUTIN_TABLES = {"CST": "Table_scrutins_CST", "CCP": "Table_scrutins_CCP", "CAP": "Table_scrutins_CAP"}
COL_DEPARTMENT = "Collectivite_organisatrice__Prefecture"  # Ref:Referentiel_departements, filters the rows
COL_UUID = "UUID"  # row UUID, unique across documents: matching key
COL_SCRUTIN = "Scrutin"  # name of the scrutin, unique: fallback key when UUID is empty
COL_VALIDATE_DGCL = "Validation_DGCL"  # Bool: a validated scrutin is read-only in Grist (access rules)
PV_COLUMNS = ["Le_PV_du_scrutin_est_importe", "Proces_Verbal"]  # Bool, or Attachments (["L", id, …])

# --- Workbook (written by pca-excel, in French) --------------------------

FILE_PREFIX = "PCA_NE_PAS_UTILISER_SAUF_CONSIGNE_DGCL"  # <FILE_PREFIX>_<number>_<name>_<stamp>….xlsx
UNIONS = ["CFDT", "CFTC", "CGC", "CGT", "FAFPT", "FGAF", "FO", "FSU", "SUD_SOLIDAIRES", "UNSA", "SAFPT",
          "SNSPP_PATS", "DIVERS"]
UNION_LABELS = {"FAFPT": "FA-FPT", "SUD_SOLIDAIRES": "SUD SOLIDAIRES", "SNSPP_PATS": "SNSPP-PATS"}
# Excel header -> Grist column, for the results re-imported
YES_NO_HEADERS = {"Absence de candidat (carence)": "Absence_de_candidat", "Vote électronique": "Vote_electronique",
                  "Avec liste commune": "Avec_liste_commune", "Divergence PV": "Avec_divergence_PV"}
NUMBER_HEADERS = {"Inscrits": "Inscrits", "Votants": "Votants", "Blancs": "Blancs", "Nuls": "Nuls",
                  "Exprimés": "Exprimes", **{f"Voix {UNION_LABELS.get(u, u)}": u for u in UNIONS}}
HEADER_SCRUTIN = "Scrutin"
HEADER_UUID = "UUID (ne pas modifier)"
HEADER_VALIDATION = "Validation DGCL (réservé DGCL)"
HEADER_COMMENT = "Commentaire DGCL (réservé DGCL)"

# --- Files ---------------------------------------------------------------

OUTPUT_DIR = os.path.join(HERE, "output")  # git-ignored: one report per run
# Recap of the prefecture documents, written by split-prefecture-recap (default of --recap)
RECAP_FILE = os.path.join(HERE, "..", "split-prefecture-recap", "output", "recap_docs_prefectures.csv")
