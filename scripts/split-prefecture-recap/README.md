# Split prefecture — recap

Recap of the prefecture documents. Read-only.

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

## Output

A table (printed, ready to paste) and two files in `output/` (git-ignored):

- `recap_docs_prefectures.csv` (`;` separator), one row per prefecture:

  | Column                    | Content                                                        |
  | ------------------------- | -------------------------------------------------------------- |
  | `Numero`                  | department number of `Referentiel_departements` (`01`, `2A`, `971`): keep it as text when importing |
  | `Préfecture`              | `01 - Ain`                                                     |
  | `Nb utilisateurs (table)` | users of the prefecture in `Table_utilisateurs`                |
  | `Nb invités (doc)`        | editors of the prefecture document                             |
  | `URL_doc_local`           | link of the prefecture document                                |
  | `doc_id`                  | id of the prefecture document (for `sync_documents`)           |
  | `grist_department_id`     | row id in `Referentiel_departements` (for `sync_documents`)    |

- `docs.txt`: one doc id per line, for
  [`add-national-pj-to-pref`](../add-national-pj-to-pref/README.md).

A ⚠️ flags a prefecture where invited users ≠ users of the table.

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
uv run --env-file .env scripts/split-prefecture-recap/split_prefecture_recap.py \
  --source "https://grist.numerique.gouv.fr/o/dgcl/<id>/<name>" \
  [--prefectures "01,2A"]
```

| Option          | Description |
| --------------- | ----------- |
| `--source`      | **Required.** Link or id of the source document: the fresh copy of the national document to split. No default, to avoid working on the wrong document |
| `--folder`      | Grist folder of the prefecture documents (default: `1.3 DOCS PREFECTURE`) |
| `--prefectures` | Only these prefectures, by department number: `"01,2A,971"` |
| `--output-dir`  | Folder of the output files (default: `output/` next to the script) |

Exit code: `0` OK, `1` some documents could not be read, `2` error.
