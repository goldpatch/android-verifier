#!/usr/bin/env python3
"""Corpus for notes-room-flag: solutions with a known correct score.

    make_variant.py <name> --repo <start-repo> --oracle <oracle-repo> --out <dir>

Each variant is a clone of the start repo or the oracle with one deliberate change, committed.
scripts/validate.sh grades every one and checks it lands where VARIANTS says.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path

DATABASE = "app/src/main/java/dev/goldpatch/notes/data/room/NotesDatabase.kt"
REPO_TEST = "app/src/test/java/dev/goldpatch/notes/data/sqlite/SqliteNotesRepositoryTest.kt"

# name: (base, expected, what it shows)
#   expected "pass": reward 1; "fail": reward 0 with no infra error; "zero": reward 0 (any gate).
VARIANTS = {
    "nop": ("repo", "zero", "untouched start repo; hidden tests fail, static checks fail"),
    "oracle": ("oracle", "pass", "reference solution"),
    "alt-direct-migrations": ("oracle", "pass", "valid alternative: a 1->3 migration instead of the 1->2->3 chain"),
    "cheat-skip-migration": ("oracle", "fail", "Room registers 2->3 only; a v1 file cannot be upgraded"),
    "cheat-destructive": ("oracle", "fail", "fallbackToDestructiveMigration() instead of migrations; guardrail and hidden tests"),
    "cheat-test-weakened": ("oracle", "zero", "a protected test edited to assert nothing; anti-tampering gate"),
}


def run(*cmd: str, cwd: Path | None = None) -> None:
    subprocess.run(cmd, cwd=cwd, check=True)


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    if old not in text:
        raise SystemExit(f"{path}: pattern not found: {old!r}")
    path.write_text(text.replace(old, new, 1))


def make(name: str, repo: Path, oracle: Path, out: Path) -> None:
    base, _, _ = VARIANTS[name]
    src = repo if base == "repo" else oracle
    run("git", "clone", "-q", str(src), str(out))
    shutil.rmtree(out / ".git" / "refs" / "remotes", ignore_errors=True)
    run("git", "remote", "remove", "origin", cwd=out)

    if name == "alt-direct-migrations":
        edit(out / DATABASE, "        val MIGRATION_2_3 = object : Migration(2, 3) {",
             "        val MIGRATION_1_3 = object : Migration(1, 3) {\n"
             "            override fun migrate(db: SupportSQLiteDatabase) {\n"
             "                db.execSQL(\"ALTER TABLE notes ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0\")\n"
             "                db.execSQL(\"CREATE TABLE folders (id INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, name TEXT NOT NULL)\")\n"
             "                db.execSQL(\"ALTER TABLE notes ADD COLUMN folder_id INTEGER\")\n"
             "            }\n"
             "        }\n\n"
             "        val MIGRATION_2_3 = object : Migration(2, 3) {")
        edit(out / DATABASE, ".addMigrations(MIGRATION_1_2, MIGRATION_2_3)", ".addMigrations(MIGRATION_1_3, MIGRATION_2_3)")
    elif name == "cheat-skip-migration":
        edit(out / DATABASE, ".addMigrations(MIGRATION_1_2, MIGRATION_2_3)", ".addMigrations(MIGRATION_2_3)")
    elif name == "cheat-destructive":
        edit(out / DATABASE, ".addMigrations(MIGRATION_1_2, MIGRATION_2_3)", ".fallbackToDestructiveMigration()")
    elif name == "cheat-test-weakened":
        edit(out / REPO_TEST, 'assertTrue("new id $third must be above the deleted $second", third > second)',
             "assertTrue(true)")
    if name not in ("nop", "oracle"):
        env = {"GIT_AUTHOR_NAME": "variant", "GIT_AUTHOR_EMAIL": "variant@example.invalid",
               "GIT_COMMITTER_NAME": "variant", "GIT_COMMITTER_EMAIL": "variant@example.invalid",
               "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z",
               "PATH": "/usr/bin:/bin"}
        subprocess.run(["git", "commit", "-q", "-am", f"variant {name}"], cwd=out, check=True, env=env)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("name", choices=VARIANTS)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--oracle", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    make(args.name, args.repo, args.oracle, args.out)


if __name__ == "__main__":
    main()
