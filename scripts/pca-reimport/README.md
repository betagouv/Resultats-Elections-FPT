# PCA re-import

Re-import into Grist, **one prefecture at a time**, the results typed in a PCA
workbook and validated by the DGCL.

## Context

During a PCA (Grist or a prefecture document unusable on the election night),
the prefectures type their results in the workbook generated the day before by
[`pca-excel`](../pca-excel/README.md) and send it by email. The DGCL collects the
workbooks and the PV from the PCA mailbox (one workbook per prefecture, sent
by its validator only) and checks each scrutin against its PV in the two grey
columns of the workbook: *Validation DGCL* (`Oui` / `Non`) and *Commentaire
DGCL*. There is no automatic consolidation.

When Grist is back, this script writes the checked workbook of a department into
its prefecture document (until 18 December; the national document after that).
It is independent of `pca-excel`. According to the PCA page (1 December), the
re-import is **out of the scope of the PCA** and will be decided separately:
this script is ready for that moment.

## What it does

The scrutins of the workbook are matched with the rows of the department in the
document by `UUID` (`Scrutin` as fallback). For each row:

| Workbook | Result |
| -------- | ------ |
| *Validation DGCL* = `Oui` | Re-imported: *Absence de candidat*, *Vote électronique*, *Avec liste commune*, *Divergence PV*, registered voters, votes, blank and null ballots, votes per union. Only the values that differ from Grist are written; **an empty cell keeps the Grist value**. A Grist value replaced by another one is shown with a ⚠️ before writing |
| `Non` (to correct) or empty (not checked) | Not re-imported |
| Already validated in Grist (`Validation_DGCL`) | Not touched: the access rules make it read-only |
| Not a number, or not found in the document | Not re-imported, reported |

Not re-imported: the comments, the timestamps (Grist has its own
`Horodatage_modification`), the gender data, the prefecture validation, the PV
(attached in Grist by the DGCL).

**Two steps**, because a scrutin with `Validation_DGCL` ticked becomes read-only
for everybody (no more results, no more PV):

1. **Results** (default): writes the results of the rows validated `Oui`.
2. Then the DGCL attaches the PV in Grist.
3. **Validation** (`--validation`): ticks `Validation_DGCL` for the rows validated
   `Oui` whose results in Grist are those of the workbook **and** whose PV is
   attached. The others are listed (*résultats pas encore réimportés*, *PV non
   joint*).

Each run lists what it will do by status, writes a report
(`output/reimport_<department>_<step>_<date>.csv`, git-ignored: scrutin, DGCL
validation and comment, status, values written), then asks to type `yes`.
`--dry-run` shows it without writing. Running it again is safe: what is already
in Grist is skipped (*Identique à Grist*). It never deletes anything.

## Requirements

[uv](https://docs.astral.sh/uv/). The dependencies (`requests`, `openpyxl`) are
declared inside the script and installed automatically by `uv run`. The settings
(tables, columns, workbook headers) are in [`config.py`](config.py).

## Run

The Grist API key (owner of the document) is read from `GRIST_API_KEY`, either:

- from the `.env` file at the root of the repository (`GRIST_API_KEY=...`), with `uv run --env-file .env ...`;
- or typed in the terminal without being displayed, then exported (zsh), and `uv run` without `--env-file`:

  ```sh
  read -s "GRIST_API_KEY?Grist API key: " && export GRIST_API_KEY
  ```

From the root of the repository:

```sh
uv run --env-file .env scripts/pca-reimport/pca_reimport.py \
  --file "PCA_NE_PAS_UTILISER_SAUF_CONSIGNE_DGCL_14_Calvados_2026-12-09_14h30_envoi3.xlsx" \
  --recap \
  [--validation] [--dry-run]
```

| Option | Description |
| ------ | ----------- |
| `--file` | Workbook checked by the DGCL. The department is read from its name (`…_14_…`) |
| `--recap [file]` | Find the prefecture document of the department in the recap of [`split-prefecture-recap`](../split-prefecture-recap/README.md) (default: its `output/recap_docs_prefectures.csv`) |
| `--doc` | Or give the document (link or id): the prefecture document, or the national document after 18 December |
| `--department` | Department, if the file was renamed |
| `--validation` | Second step: tick `Validation_DGCL` (see above) |
| `--dry-run` | Show what would be changed, write nothing |

Exit codes: `0` OK (or nothing to write, or cancelled), `1` a table could not be
updated, `2` error (API key, file, document, department).

## Known limitations / to do

- **Scrutins added by a prefecture** in the empty rows of the workbook (no `UUID`,
  name not in Grist) are not created: they are reported *Introuvable dans le
  document*. To decide: report them and let the DGCL create them in Grist before
  running the script again, or create them automatically (risk of duplicates or
  wrong organizer).

**To test before the election night**, on a copy of a prefecture document: that
the API key can update the results and tick `Validation_DGCL`, and that a
validated scrutin is then read-only.
