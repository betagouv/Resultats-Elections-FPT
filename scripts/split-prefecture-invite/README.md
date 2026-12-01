# Split prefecture — invite the users

Invite the users of each prefecture into its document, as editors.

**Grist emails each invited user**: run it only when the prefectures have been
told (send our own message just before).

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

For each prefecture document:

1. read the emails of the prefecture users in `Table_utilisateurs`;
2. read the users who already have access to the document;
3. list `X to add, Y already there`;
4. after `yes`, add the new emails as editors (users are only added, never
   removed; `Table_utilisateurs` is not modified).

It runs the checks of [`split-prefecture-verify`](../split-prefecture-verify/README.md)
first and stops if there is an anomaly. Users without department (DGCL national
users, DGCL-Valideur) are not invited.

### Test without inviting real users

Use a test account attached to department `99 - Etranger` in the source
document (no real user there), then `--prefectures "99"`, or
`--emails-test` on one prefecture.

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
uv run --env-file .env scripts/split-prefecture-invite/split_prefecture_invite.py \
  --source "https://grist.numerique.gouv.fr/o/dgcl/<id>/<name>" \
  [--prefectures "01,2A"] [--dry-run]
```

| Option          | Description |
| --------------- | ----------- |
| `--source`      | **Required.** Link or id of the source document: the fresh copy of the national document to split. No default, to avoid working on the wrong document |
| `--folder`      | Grist folder of the prefecture documents (default: `1.3 DOCS PREFECTURE`) |
| `--prefectures` | Only these prefectures, by department number: `"01,2A,971"` |
| `--emails-test` | Only invite these emails, comma-separated (test, one prefecture only) |
| `--dry-run`     | Only list the invitations, invite nobody |

## Errors

A failed document does not stop the others: it is listed at the end. Run the
script again: users already invited are skipped.

Exit code: `0` OK, `1` anomalies or failed documents, `2` error.
