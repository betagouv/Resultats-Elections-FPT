# Split prefecture — create the documents

Copy the source document (with its data) into one Grist document per
prefecture, in the target folder.

## Context

During the elections, the national Grist document is split into one document per
prefecture (one per department, overseas included), to reduce the number of
simultaneous users per document. Each document is a full copy of the source
document: the existing access rules (filter by department) show each prefecture
its own data only. See [`split-prefecture.md`](../split-prefecture.md) for the
whole procedure.

The prefecture of a user comes from the `Departement` column of
`Table_utilisateurs` (reference to `Referentiel_departements`, which gives the
number and name: `01 - Ain`, `2A - Corse-du-Sud`, `971 - Guadeloupe`…). Users
without department (DGCL national users, DGCL-Valideur) are ignored.

## Behaviour

- One document per department with at least one user, named
  `Resultats_Elections_FPT_PREF_<number>_<name>` (no accents, `_` as
  separator), e.g. `Resultats_Elections_FPT_PREF_971_Guadeloupe`.
- Documents that already exist are skipped: if the run stops (network, sleep…),
  run it again and it resumes where it stopped.
- It runs the checks of [`split-prefecture-verify`](../split-prefecture-verify/README.md)
  first and stops if there is an anomaly.
- It lists the documents to create, then asks to type `yes`.
- The copies are made one after the other, with a pause of 20 seconds
  (`PAUSE_SECONDS`). Measured on 24/11/2026: about 25 seconds per document,
  about 40 minutes for 100 documents.

**Refresh the source document first**: the documents get the data of the
source document at the time of the copy.

## Requirements

[uv](https://docs.astral.sh/uv/). The dependencies are declared inside the
script and installed automatically by `uv run`. The settings (tables, columns,
target folder, document names) are in [`config.py`](config.py).

## Run

The Grist API key is read from `GRIST_API_KEY`, either:

- from the `.env` file at the root of the repository (`GRIST_API_KEY=...`), with `uv run --env-file .env ...`;
- or typed in the terminal without being displayed, then exported (zsh), and `uv run` without `--env-file`:

  ```sh
  read -s "GRIST_API_KEY?Grist API key: " && export GRIST_API_KEY
  ```

The key must belong to an owner of the source document and of the target folder.

From the root of the repository:

```sh
uv run --env-file .env scripts/split-prefecture-create-docs/split_prefecture_create_docs.py \
  --source "https://grist.numerique.gouv.fr/o/dgcl/<id>/<name>" \
  [--prefectures "01,2A"] [--dry-run]
```

| Option          | Description |
| --------------- | ----------- |
| `--source`      | **Required.** Link or id of the source document: the fresh copy of the national document to split. No default, to avoid working on the wrong document |
| `--folder`      | Grist folder of the prefecture documents (default: `1.3 DOCS PREFECTURE`) |
| `--prefectures` | Only these prefectures, by department number: `"01,2A,971"` |
| `--pause`       | Seconds between two copies (default: 20) |
| `--dry-run`     | Only list the documents to create, create nothing |

## Errors

A failed copy does not stop the others: failed documents are listed at the
end. Run the script again: the created documents are skipped.

Exit code: `0` OK, `1` anomalies or failed copies, `2` error.
