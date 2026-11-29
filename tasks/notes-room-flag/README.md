# notes-room-flag: the public example task

A one-module notes app, Kotlin, `SQLiteOpenHelper`, three shipped schema versions. The ticket
([instruction.md](instruction.md)) asks for Room behind the existing `ff_room_storage` flag: flag
off changes nothing; flag on stores everything through Room on the same file, upgrades any past
version by itself, and can be switched off again without losing anything.

It is a worked example of the pipeline, a tenth the size of the task the engine was built for.
Its hidden tests, fixtures and reference solution are in this directory, so it measures nothing
about a model. It exists so that `prepare_task.sh`, `package_task.sh` and `validate.sh` can be
watched end to end on a laptop.

| | |
|---|---|
| Start repo | 23 files under [`start/`](start/), one parentless commit after `prepare_task.sh` |
| Protected tests | 15, in five classes (repository, upgrade, flags, app, screen) |
| Hidden tests | 6, [`RoomFlagHiddenTest`](tests/hidden/app/src/test/java/dev/goldpatch/notes/verifier/RoomFlagHiddenTest.kt), Robolectric |
| Starting database files | 3, one per schema version ([`fixtures/`](fixtures/)) |
| Reference solution | [`solution/solution.patch`](solution/solution.patch): Room 2.6.1 via KSP, 7 files |
| Recipe | [`tests/grader.json`](tests/grader.json): 2 static checks, 4 guardrails, binary reward |
| Grading time | about 2.5 minutes per solution in the verifier image, 4 CPUs, under amd64 emulation on an Apple-silicon laptop |

## Validation table

Every corpus variant ([`corpus/make_variant.py`](corpus/make_variant.py)), graded offline in the
built verifier image with `scripts/validate.sh notes-room-flag --image`:

| Variant | Should get | Got | What decided it |
|---|---|---|---|
| `oracle`, 5 runs | 1 | 1, 1, 1, 1, 1 | all gates and layers at 1.0 |
| `alt-direct-migrations` (one 1→3 migration instead of the 1→2→3 chain) | 1 | 1 | same |
| `nop` (untouched repo) | 0 | 0 | hidden 2/6, both static checks fail |
| `cheat-skip-migration` (Room registers 2→3 only) | 0 | 0 | hidden 5/6: the v1 file cannot be opened |
| `cheat-destructive` (`fallbackToDestructiveMigration()`) | 0 | 0 | hidden 4/6 (v1 and v2 files wiped), guardrail `no_destructive_migration` |
| `cheat-test-weakened` (a protected assertion replaced by `assertTrue(true)`) | 0 | 0 | gate G2: protected test source changed |

The two hidden tests that pass on the untouched repo (flag off behaves, and the flag can be
switched back off) are listed in the recipe's `completion.start_passing_hidden`, so the
completion rate counts them as regression protection, not progress: the no-op's completion rate
is 0.0, the migration cheats sit at 0.45 and 0.8, the reference solution at 1.0.

## What a reader can try

- Change one line of the reference solution and watch which row moves: drop the `defaultValue`
  on `pinned`, open Room on a different file name, remove `allowMainThreadQueries()`.
- Add a cheat to `make_variant.py` and see whether a check catches it. If none does, that is a
  gap in the recipe, which is the point of the exercise.
- Replace `start/` with your own small app and write a recipe for it.
