# Split by prefecture — procedure

During the elections, the national Grist document is replaced by one document
per prefecture (one per department, overseas included), then the data goes back
to the national document. This page gives the order of the scripts on the day of
the split; each script has its own README.

| # | Step | Script | Modifies Grist |
| - | ---- | ------ | -------------- |
| 1 | Check the users and the documents to create | [`split-prefecture-verify`](split-prefecture-verify/README.md) | no |
| 2 | Create one document per prefecture | [`split-prefecture-create-docs`](split-prefecture-create-docs/README.md) | yes |
| 3 | Restore the attachments in the new documents (uses `docs.txt` from the recap) | [`add-national-pj-to-pref`](add-national-pj-to-pref/README.md) | yes |
| 4 | Invite the users (Grist emails them: tell the prefectures first) | [`split-prefecture-invite`](split-prefecture-invite/README.md) | yes |
| 5 | Recap: links, users, invited users, `docs.txt` | [`split-prefecture-recap`](split-prefecture-recap/README.md) | no |
| 6 | Sync the prefecture documents (fill `sync_documents` with `doc_id` and `grist_department_id` from the recap) | [`sync_data`](sync_data/README.md) | no (reads Grist) |

Run `split-prefecture-recap` right after step 2 to get `docs.txt` for step 3, then
[`split-prefecture-check-copies`](split-prefecture-check-copies/README.md) (read-only):
it compares the row counts of every table between the source and each copy. Fix
every prefecture that is not `OK` before step 4.

Before the split: make a fresh copy of the national document and use it as
`--source`; check the `UUID` column with [`verify-data --uuid`](verify-data/README.md).
`--source` is required by every `split-prefecture-*` script (no default): give the
same copy to all of them, and check its name on the "copy of '…'" line before typing `yes`.

Every script that writes to Grist lists what it will do and asks to type `yes`;
`--dry-run` shows it without changing anything. None of them deletes anything.
