# Download Grist attachments

Download the attachments of a list of Grist documents, as a `.tar` and a
`.zip` archive for each document.

## Context

Grist gives all the attachments of a document as one archive with
`GET /api/docs/{docId}/attachments/archive?format=tar` (or `format=zip`).

- The `.tar` can be uploaded back into a document with
  [`restore_attachments.py`](../add-national-pj-to-pref/README.md), after
  splitting it with [`split-tar`](../split-tar/README.md) if it is too large.
- The `.zip` is easy to open and browse.

## Requirements

[uv](https://docs.astral.sh/uv/). The dependencies are declared inside the
script and installed automatically by `uv run`.

## Run

The Grist API key is read from `GRIST_API_KEY` in the `.env` file at the root
of the repository (`GRIST_API_KEY=...`).

From the root of the repository:

```sh
uv run --env-file .env scripts/download-attachments/download_attachments.py \
  --docs scripts/download-attachments/docs.txt \
  [--out-dir out/] \
  [--dry-run]
```

| Option      | Description                                                    |
| ----------- | -------------------------------------------------------------- |
| `--docs`    | Text file with one docId per line                              |
| `--out-dir` | Output folder (default: `output/` next to the script)          |
| `--dry-run` | Only check access to each doc, download nothing                |

To avoid overloading the Grist server, the script waits (constants at the top
of the script):

- 10 seconds between the `.tar` and the `.zip` of a document
  (`DOWNLOAD_COOLDOWN_SECONDS`),
- 15 seconds between two documents (`DOC_COOLDOWN_SECONDS`).

## Output

Files are named after the Grist document name:
`<DocName>-pj.tar` and `<DocName>-pj.zip`.

A file with the same name is overwritten: two documents with the same name
in one run, or a file from an earlier run.

## Errors

No retry: failed documents are listed at the end of the run, with the format
that failed. The exit code is 1 if any document failed.
