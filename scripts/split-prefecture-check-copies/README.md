# Split prefecture — check the copies

Checks that each prefecture document is a complete copy of the source document,
by comparing the number of rows of every table. Read-only: nothing is written to Grist.

## Context

[`split-prefecture-create-docs`](../split-prefecture-create-docs/README.md) copies the
source document (a fresh copy of the national document) once per prefecture. A
document counts as created as soon as its name exists in the folder: a copy left
over from an earlier test, or a copy whose call timed out, is not detected. Since
each prefecture document is a **full** copy, every table must have exactly the
same number of rows as in the source. See [`split-prefecture.md`](../split-prefecture.md).

## What it checks

From the recap CSV of [`split-prefecture-recap`](../split-prefecture-recap/README.md)
(`output/recap_docs_prefectures.csv`), for each prefecture:

| Status          | Meaning |
| --------------- | ------- |
| `OK`            | every table of the source exists in the copy, with the same number of rows |
| `MISMATCH`      | a table is missing, or has a different number of rows (detail in the report) |
| `MISSING_DOC`   | no `doc_id` in the recap CSV: the document was not created |
| `DUPLICATE_DOC` | the same `doc_id` for several prefectures, or the `doc_id` of the source itself |
| `ERROR`         | the document could not be read (detail in the report) |

Rows are counted with the Grist SQL API: one call for the source and two per
prefecture document (its tables, then one `COUNT(*)` per table in a single query).
Summary tables are counted too. Tables that exist only in the copy are ignored.

**The source must not change between the copies and this check**, otherwise the
counts differ for a good reason. Run it right after the copies (step 2 of the
procedure), before inviting the users: once the prefectures start entering data,
the counts drift apart.

## Output

A table (printed, ready to paste) and `verif_copies.csv` (`;` separator) next to
the recap CSV, in `split-prefecture-recap/output/` (git-ignored): `Numero`,
`Préfecture`, `doc_id`, `Statut`, `Détail`.

## Requirements

[uv](https://docs.astral.sh/uv/). The dependencies are declared inside the
script and installed automatically by `uv run`. The settings are in
[`config.py`](config.py).

## Run

The Grist API key is read from `GRIST_API_KEY`, either:

- from the `.env` file at the root of the repository (`GRIST_API_KEY=...`), with `uv run --env-file .env ...`;
- or typed in the terminal without being displayed, then exported (zsh), and `uv run` without `--env-file`:

  ```sh
  read -s "GRIST_API_KEY?Grist API key: " && export GRIST_API_KEY
  ```

The key must belong to an **owner** of the source and of every prefecture
document: the SQL API needs full read access, which the access rules give only
to owners.

From the root of the repository:

```sh
uv run --env-file .env scripts/split-prefecture-check-copies/split_prefecture_check_copies.py \
  --source "https://grist.numerique.gouv.fr/o/dgcl/<id>/<name>" \
  [--prefectures "01,2A"]
```

| Option          | Description |
| --------------- | ----------- |
| `--source`      | **Required.** Link or id of the source document: the same copy of the national document as for `split-prefecture-create-docs`. No default, to avoid comparing with the wrong document |
| `--csv`         | Recap CSV (default: `split-prefecture-recap/output/recap_docs_prefectures.csv`) |
| `--prefectures` | Only these prefectures, by department number: `"01,2A,971"` |
| `--report`      | Report CSV (default: `split-prefecture-recap/output/verif_copies.csv`) |
| `--pause`       | Seconds between two documents (default: 1) |

Exit code: `0` every copy is complete, `1` some documents must be checked, `2` error
(recap CSV or source document unreadable).

## When a copy is not OK

- `MISMATCH` or `ERROR`: delete the prefecture document in Grist, run
  `split-prefecture-create-docs` again for this prefecture (`--prefectures`), then
  `split-prefecture-recap` and this check.
- `MISSING_DOC`: run `split-prefecture-create-docs` for this prefecture.
- `DUPLICATE_DOC`: two documents have the same name, or the recap CSV was edited by
  hand. Check the folder in Grist and run `split-prefecture-recap` again.
