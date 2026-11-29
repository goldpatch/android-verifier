# Starting database files

`generate.py` writes one `notes.db` per schema version a user can have, into
`tests/hidden/app/src/test/resources/fixtures/`. Each file is built with the same SQL the app of
that version used, so the hidden upgrade tests start from what a real device would hold.

| File | Holds |
|---|---|
| `v1.db` | notes 1 and 2; note 3 was deleted, so the id counter stands at 3 and the next note must get id 4 |
| `v2.db` | the same, plus `pinned` (note 2 pinned) and note 4 |
| `v3.db` | the same, plus folders Work (1) and Home (2); note 1 in Home, note 4 in Work |

In a private task these files, their generator and the expected-rows list are hidden grading
assets and never reach the agent's container. Here they are public because the task is a worked
example.
