#!/usr/bin/env python3
"""Starting database files for the hidden upgrade tests: one per schema version a user can have.

Each file is written the way the app of that version wrote it, with the same SQL as
NotesDbHelper's onCreate/onUpgrade of the time. Row contents are fixed, so the hidden tests
can state what must survive. Run from anywhere:

    python3 tasks/notes-room-flag/fixtures/generate.py

Writes tests/hidden/app/src/test/resources/fixtures/v{1,2,3}.db next to this file's task.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "tests/hidden/app/src/test/resources/fixtures"

V1_NOTES = [  # (title, body, created_at)
    ("Groceries", "milk, eggs, bread", 1700000001000),
    ("Ideas", "a notes app with folders", 1700000002000),
    ("Draft", "deleted before the upgrade", 1700000003000),
]


def v1(db: sqlite3.Connection) -> None:
    db.execute(
        "CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, title TEXT NOT NULL, "
        "body TEXT NOT NULL, created_at INTEGER NOT NULL)"
    )
    db.executemany("INSERT INTO notes (title, body, created_at) VALUES (?, ?, ?)", V1_NOTES)
    # A hard delete leaves a gap: id 3 must never be handed out again.
    db.execute("DELETE FROM notes WHERE id = 3")
    db.execute("PRAGMA user_version = 1")


def v2(db: sqlite3.Connection) -> None:
    v1(db)
    db.execute("ALTER TABLE notes ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
    db.execute("UPDATE notes SET pinned = 1 WHERE id = 2")
    db.execute("INSERT INTO notes (title, body, created_at, pinned) VALUES (?, ?, ?, 0)",
               ("Recipes", "pancakes", 1700000004000))
    db.execute("PRAGMA user_version = 2")


def v3(db: sqlite3.Connection) -> None:
    v2(db)
    db.execute("CREATE TABLE folders (id INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, name TEXT NOT NULL)")
    db.execute("ALTER TABLE notes ADD COLUMN folder_id INTEGER")
    db.executemany("INSERT INTO folders (name) VALUES (?)", [("Work",), ("Home",)])
    db.execute("UPDATE notes SET folder_id = 2 WHERE id = 1")
    db.execute("UPDATE notes SET folder_id = 1 WHERE id = 4")
    db.execute("PRAGMA user_version = 3")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, build in (("v1", v1), ("v2", v2), ("v3", v3)):
        path = OUT / f"{name}.db"
        path.unlink(missing_ok=True)
        db = sqlite3.connect(path)
        build(db)
        db.commit()
        db.close()
        print(f"wrote {path.relative_to(OUT.parents[5])}")


if __name__ == "__main__":
    main()
