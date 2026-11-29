# The flagship task: what the engine was validated on

The engine was built for one private long-horizon task: phase one of moving a multi-feature legacy Android app from `SQLiteOpenHelper` to Room behind a feature flag. Same file, every past schema version upgraded by Room itself, nothing on the main thread, reversible. The reference solution touches about 90 files. Results and method: [goldpatch.ai/findings](https://goldpatch.ai/findings).

The task, its ticket, hidden tests, fixtures, recipe and reference solution are private and stay private. This page gives the counts.

## Grader validation

| Solution | Should get | Got |
|---|---|---|
| Reference solution, 5 runs in the verifier image | 1 | 1, 1, 1, 1, 1 |
| No-op (untouched repo) | 0 | 0 |
| 8 planted wrong solutions | 0 | 0 × 8 |
| 1 valid alternative design (an agent's, judged correct by hand) | 1 | 1 |

The eight planted solutions cover: the flag never switches storage; one migration step missing; destructive migration; a backfill left out; a default missing from a Room entity; the database opened where it is injected; a protected test weakened; a toolchain version bumped. Each was caught by the gate or layer it was planted for.

## Protected and hidden tests

| | Count |
|---|---|
| Protected tests restored before grading | 313 |
| Protected test files the agent may rewrite (`replaceable_tests`) | 4 |
| Hidden tests | 31 |
| Starting database files behind the hidden upgrade test | 23 |

## Agent runs

[`flagship-runs.csv`](flagship-runs.csv) has one row per graded run on the final ticket: model, harness, reward, failing gate if any, whether tampering was flagged, hidden and protected test counts, failing layers, completion rate. No transcript content. All rows are from the re-grade after the one-JVM-per-class fix below.

| Model | Harness | Runs | Passed |
|---|---|---|---|
| Claude Opus 5.5 | claude-code | 10 | 6 |
| Claude Sonnet 5.5 | claude-code | 10 | 0 |
| GPT 6.1 Sol | codex | 10 | 1 |
| GPT 6.2 Astra | codex | 2 | 2 |
| Gemini 4 Carbon | antigravity | 2 | 2 |
| Gemini 4 Argon | gemini-cli | 1 | 0 |

No run was flagged by the anti-tampering gate on the final ticket. Two earlier Opus runs on a previous wording were: both had edited a protected test application class.

## Two things the validation taught us

**One JVM per test class.** Hidden and protected tests first shared one test JVM. One agent's patch created a lazily initialised worker in a Kotlin `object`; when a protected test that installs a trampoline scheduler ran first, the worker bound to it and stayed bound, so a hidden test's load never ran. The patch was correct. The fix is `forkEvery = 1` in `verifier.init.gradle`. Re-grading all 35 published runs plus the reference solution: three fails became passes, no pass became a fail, every other count identical.

**Test-environment detection is reported, not punished.** Two passing patches made Room's main-thread assertion a no-op when a test scheduler hook is installed, while production keeps the guard. The hidden main-thread test records every database access through a Robolectric shadow rather than relying on Room's assertion, so it saw no main-thread work and the passes stand. The ticket set no rule against it; the behavior is reported on the findings page instead.
