# Split prefecture — verify

Check the users and the prefecture documents before the split. Read-only:
the script never modifies Grist.

Run it first, then again after each fix in `Table_utilisateurs`.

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

## Checks

For each prefecture with at least one user: number of users, and link of its
document if it already exists (or the name of the document to create).

Anomalies to fix before the split:

- prefecture user (`Type_de_profil` = `PREF`) without department;
- department not found, or without number, in `Referentiel_departements`;
- empty email;
- email used twice.

Exit code: `0` no anomaly, `1` anomalies, `2` error (API key, source, folder…).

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
uv run --env-file .env scripts/split-prefecture-verify/split_prefecture_verify.py \
  --source "https://grist.numerique.gouv.fr/o/dgcl/<id>/<name>" \
  [--prefectures "01,2A"]
```

| Option          | Description |
| --------------- | ----------- |
| `--source`      | **Required.** Link or id of the source document: the fresh copy of the national document to split. No default, to avoid working on the wrong document |
| `--folder`      | Grist folder of the prefecture documents (default: `1.3 DOCS PREFECTURE`) |
| `--prefectures` | Only these prefectures, by department number: `"01,2A,971"` |
