# PCA Excel

Backup plan (PCA, *plan de continuité d'activité*) for the election night: if a
prefecture document — or Grist as a whole — cannot be used, the prefectures type
their results in an Excel workbook prepared the day before, and send it back by
email. This script prepares the workbooks the day before. The workbooks sent
back are checked and validated by the DGCL in Excel.

| Script | Role | Network |
| ------ | ---- | ------- |
| [`pca_generate_kits.py`](pca_generate_kits.py) | One workbook per department, prefilled with its scrutins (D-1) | reads Grist (except `--grist-file`) |
| [`generate_kits_mac.command`](generate_kits_mac.command) | Double-click launcher (macOS) for `pca_generate_kits.py`, in French | — |

It never writes to Grist.

The workbooks are read by the prefectures: their content (sheets, headers,
instructions) is in French. The settings (tables, columns, pauses, file names)
are in [`config.py`](config.py); the workbook layout and the checks are in
[`pca_common.py`](pca_common.py).

## Context

From 3 to 18 December, each prefecture works in its own document (see
[`split-prefecture.md`](../split-prefecture.md)): the up-to-date data of a
department is in its prefecture document, not in the national document (read
only during that period). The PCA follows the same split: **one department = one
prefecture document = one workbook**.

### The workbooks

`PCA_NE_PAS_UTILISER_SAUF_CONSIGNE_DGCL_<number>_<name>_<date>_<hour>.xlsx`
(e.g. `…_14_Calvados_2026-12-09_14h30.xlsx`), one per department with at least
one scrutin. The date and hour are the start of the run, the same for every
workbook of one generation: they tell the versions apart (3/12, 9/12, 10/12 in
the evening). The prefectures only add `_envoi2`, `_envoi3`… after them.

- **Mode d'emploi**: instructions aligned on the PCA page (deadlines, sending
  rhythm, PV named exactly like the *Scrutin* column), counters
  (`CST contrôlés OK : x / y · z en erreur`: only the rows whose *Contrôle* is `OK`
  count as done), contacts: *support métier* = the mailbox of the DGCL
  group of the department (column `email_groupe` of `Referentiel_departements`,
  « à compléter » and a warning if empty) and *support technique*
  (`SUPPORT_TECH_EMAIL`, same for everyone). The height of each row is set from
  the length of its text (LibreOffice and Excel do not adjust it), and rows and
  columns can be resized although the sheet is protected;
- **CST, CCP, CAP**: one row per scrutin. *Collectivité organisatrice* first
  (frozen with the header row), then *Type de collectivité (sigle)* (read from
  `Type_de_collectivite` → `Referentiel_types_collectivites.Sigle`, locked;
  empty if the column is missing) and the type of CAP; yellow input columns
  (unions in alphabetical order, DIVERS last, labels as in Grist: CFE-CGC for
  the column `CGC`), total and check columns computed by formulas (same rules
  as the `CC_*` columns in Grist); *Scrutin*, *ID Grist* and `UUID` at the end.
  After the scrutins, **20 empty rows** (`EXTRA_ROWS`) where the prefecture can
  type a scrutin missing from Grist (collectivité, type, type of CAP, name; no
  id, no `UUID`);
- **CST données genrées**: same layout, with the same empty rows for a CST
  added by the prefecture; percentages of women and men accept
  decimals and their *Contrôle* checks that they add up to 100.

*Contrôle* shows `OK` or the list of inconsistencies. For a scrutin with no
candidate (*Absence de candidat* = `Oui`): `OK (carence)` when only the
registered voters are typed and the PV is in Grist or sent by email, « PV
carence à envoyer » when the PV is missing, « Carence : saisir uniquement les
inscrits » otherwise. No file is to be sent with an active check: the
prefecture corrects the data, comments and sets *Divergence PV* (instruction
10).

Two **timestamps** are set by formula: *Horodatage saisie préfecture* (when
*Contrôle* leaves *À saisir*) and *Horodatage validation DGCL* (when *Validation
DGCL* is filled; cleared with it). The formula refers to its own cell
(`=IF(trigger,IF(cell="",NOW(),cell),"")`), so the time is kept once set: the
workbook is saved with iterative calculation on. Tested with LibreOffice 7.3;
to check with Microsoft Excel. A row already complete in Grist gets the time of
the first opening of the file.

Two **grey columns reserved to the DGCL** sit before *ID Grist* in the CST, CCP and
CAP sheets: *Validation DGCL* (`Oui` / `Non`, prefilled with `Oui` when
`Validation_DGCL` is already ticked in Grist), *Commentaire DGCL* and
*Horodatage validation DGCL*. The DGCL
agents fill them when they check a workbook against its PV.

**Values already typed in Grist are prefilled** in the yellow cells, so the
prefecture only completes or corrects them: *Absence de candidat*, *Vote
électronique*, *Avec liste commune* (`Avec_liste_commune`) and *Divergence PV*
(`Avec_divergence_PV`) as `Oui` / `Non`, registered voters, votes, blank and null ballots,
votes per union, gender data (`Pourcentage_de_femmes` / `_d_hommes`, elected
members). The comment is not prefilled.

Two PV columns tell apart the PV attached in Grist before the PCA and the PV
sent by email during the PCA:

- *PV importé sur Grist* (grey, locked): `Oui` / `Non`, read from the Grist
  checkbox `Le_PV_du_scrutin_est_importe`. Empty on the extra rows (scrutin
  missing from Grist).
- *PV envoyé par mail* (yellow, `Oui` / `Non` list, empty at first): set by the
  prefecture when it sends the PV by email.

The *Contrôle* column shows « PV non envoyé » when neither column is `Oui`.

The sheets are protected without password (to avoid accidental changes).

Each row carries the Grist `UUID` of the scrutin, the same in every document
(see [`sync_data`](../sync_data/README.md)), and its Grist row id.

## Requirements

[uv](https://docs.astral.sh/uv/). The dependencies (`requests`, `openpyxl`) are
declared inside the scripts and installed automatically by `uv run`.

## Generate the workbooks (D-1)

The Grist API key is read from `GRIST_API_KEY`, either:

- from the `.env` file at the root of the repository (`GRIST_API_KEY=...`), with `uv run --env-file .env ...`;
- or typed in the terminal without being displayed, then exported (zsh), and `uv run` without `--env-file`:

  ```sh
  read -s "GRIST_API_KEY?Grist API key: " && export GRIST_API_KEY
  ```

From the root of the repository, with one source:

```sh
uv run --env-file .env scripts/pca-excel/pca_generate_kits.py --recap [recap_docs_prefectures.csv]
uv run --env-file .env scripts/pca-excel/pca_generate_kits.py --doc "<link of a prefecture document>" --departments 14
uv run --env-file .env scripts/pca-excel/pca_generate_kits.py --national "<link of the national document>"
uv run scripts/pca-excel/pca_generate_kits.py --grist-file copy.grist --departments 14
```

| Source | When | What is read |
| ------ | ---- | ------------ |
| `--recap [file]` | **D-1 (9 December)**: all the prefecture documents | In each document listed in the recap of [`split-prefecture-recap`](../split-prefecture-recap/README.md) (default: its `output/recap_docs_prefectures.csv`; columns `Numero` and `doc_id`, or `URL_doc_local`), **only the rows of its department** |
| `--doc <link> --departments <number>` | One prefecture document (e.g. to redo one workbook) | Same, for this document only |
| `--national <link>` | Before 3 December or after 18 December | The whole document, downloaded (the `.grist` copy is kept in the output folder as a backup) |
| `--grist-file <file>` | No network (Grist down, offline computer) | The file. **Copy of a prefecture document: `--departments` is required**: only its department is up to date there |

| Option | Description |
| ------ | ----------- |
| `--departments` | Only these departments: `"14"` or `"14,2A,971"` |
| `--output-dir` | Output folder (default: `output/PCA-<date>_<hour>` next to the script, git-ignored; give the folder of an interrupted run to resume it) |
| `--pause` | With `--recap`: seconds between two documents (default `PAUSE_SECONDS` = 5) |

### Prefecture documents (`--recap`, `--doc`)

Like [`sync_data`](../sync_data/README.md), the rows are filtered by department
(Grist API `filter` on `Collectivite_organisatrice__Prefecture`): the documents
are not downloaded. For each document: `Referentiel_departements`, the
collectivités of the department, then the 3 scrutins tables, with
`TABLE_PAUSE_SECONDS` (1 s) before each table and `PAUSE_SECONDS` (5 s) between
two documents: about 15 s per document, i.e. **25 to 30 min for ~103
documents** (to be measured on the first real run). Do not run it during a peak
of typing.

A document that fails (access denied, no document in the recap, Grist not
answering) does not stop the run: the failures are listed at the end (exit code
`1`). **Resume**: run the same command again with `--output-dir` set to the folder
of the interrupted run (the script prints it) — the generation stamp of that
folder is kept (`kits/.stamp`), and the
departments already generated there are skipped (list kept in
`kits/.kits.json`), only the failed ones are read. `--doc` always regenerates
its department.

With these sources no `.grist` copy is downloaded: to keep an offline backup,
download a copy of the sensitive prefecture documents by hand (Grist → Share →
Download), and use `--grist-file … --departments`.

### Output

- `kits/`: one workbook per department;
- `Modele-PCA-resultats.xlsx`: blank template (presentation, training);
- `Suivi-retours-PCA.xlsx`: tracking workbook of the product team (dashboard,
  one row per department with the link of its prefecture document and a *Mode*
  column — Grist / PCA local / PCA global —, crisis log). It lists all the
  departments generated in the output folder;
- `copie-<id>-<date>.grist` (`--national` only).

Open 2 or 3 workbooks and compare the number of scrutins with Grist.

## After the crisis

There is no automatic consolidation: the DGCL collects the workbooks and the PV
from the PCA mailboxes and validates each scrutin against its PV in the DGCL
columns, in one consolidation file per department. Bringing the data back into
Grist is out of the scope of the PCA and of this script.

Exit codes: `0` OK, `1` some documents failed, `2` error (API key, source,
file, structure of the document).
