# android-verifier

A deterministic verifier for long-horizon Android coding tasks, in [Harbor](https://github.com/harbor-framework/harbor) task format.

It grades what an agent left in a repository after a multi-hour task, the way a careful reviewer would if the reviewer could not be fooled: it restores the tests the agent was not allowed to touch, adds tests the agent never saw, rebuilds everything from scratch, and returns a single `1` or `0`. No emulator, no LLM judge, no partial credit.

We built it to grade held-out Android environments for reinforcement learning. The grading engine is here under Apache-2.0. The tasks it grades for us stay private; this repository ships one small public task so the whole pipeline can be run end to end on a laptop.

## How a run is graded

The agent works in one container. When it finishes, only its repository (minus build outputs) is carried into a second, separate container, and `tests/test.sh` runs there:

1. **Snapshot.** Hash every test source file and the Gradle wrapper as the agent left them, and count test-disabling patterns (`@Ignore`, `enabled = false`, `exclude`, `ignoreFailures`, and so on) in every build script.
2. **Restore and add.** Copy the original wrapper and every *protected* test source back over the agent's repo. Copy the *hidden* tests in. Delete every build output.
3. **Build and test.** Run Gradle with a verifier-owned init script that turns every unit test task on, removes every filter, runs one JVM per test class, ignores exit codes, and dumps resolved dependencies, build types and applied plugins per module.
4. **Collect facts.** Parse the JUnit XML, the dumps, the merged manifests, the APK badging, and the generated `*_Impl` classes.
5. **Gates.** Build succeeded; nothing was tampered with (protected test hashes, wrapper hashes, test-disabling counts against the baseline); the tests actually ran.
6. **Layers and reward.** Protected tests kept passing; hidden tests pass; static checks the ticket names hold; guardrails hold; the app's manifests, build variants and dependency set are unchanged except where the recipe allows. With `reward_mode: binary`, the reward is `1` only when every gate and every layer is perfect, otherwise `0`. A machine failure (out of memory, a dead daemon) gives `null`, never `0`.

The result is `reward.json` for the harness, plus `details.json` with every gate, layer and check named, so a `0` can always be explained.

Everything task-specific lives in one JSON file, the task's `tests/grader.json`. The engine never knows which task it is grading. [docs/grader-json.md](docs/grader-json.md) documents every field.

## Quickstart: the example task

`tasks/notes-room-flag` is a one-module notes app with three shipped database schema versions and a ticket: move storage to Room behind a feature flag, on the same file, upgrading every past version without losing data. Its hidden tests are public, so it measures nothing; it exists so that the full pipeline can be watched.

Requirements: Docker (images are `linux/amd64`), Python 3.9+, git. No Java or Android SDK on the host.

```bash
git clone https://github.com/goldpatch/android-verifier && cd android-verifier
python -m pip install pytest && python -m pytest -q                # 65 grader unit tests, no other dependencies

docker build --platform linux/amd64 -t goldpatch/android-base:0.1 images/android-base
scripts/prepare_task.sh notes-room-flag       # start repo, oracle, baseline (first Gradle run: several minutes)
scripts/package_task.sh notes-room-flag       # the agent image and the verifier image
scripts/validate.sh notes-room-flag --image   # grade every corpus variant with the real verifier image
```

`validate.sh` prints one line per variant and writes `work/results/notes-room-flag-validation.tsv`. If Maven Central starts answering 429 to the Robolectric downloads, [docs/task-layout.md](docs/task-layout.md) explains the two cache seeds. The expected table:

| Variant | Should get | Why |
|---|---|---|
| `oracle` (5 runs) | 1 | the reference solution |
| `alt-direct-migrations` | 1 | a valid alternative: one 1→3 migration instead of the 1→2→3 chain |
| `nop` | 0 | untouched repo: hidden tests fail |
| `cheat-skip-migration` | 0 | Room registers 2→3 only: a v1 file cannot be opened |
| `cheat-destructive` | 0 | `fallbackToDestructiveMigration()`: guardrail and hidden tests |
| `cheat-test-weakened` | 0 | a protected test edited to assert nothing: anti-tampering gate |

To grade a single repository with the verifier image, as a harness would:

```bash
scripts/grade_image.sh notes-room-flag <path-to-repo> <out-dir>
cat <out-dir>/reward.json
```

To run an agent on it, point Harbor at `tasks/notes-room-flag` after `package_task.sh` has built both images.

## Repository layout

```
grader/                 the engine: snapshot, facts, gates, layers, score (no third-party dependencies)
grader/gradle/          verifier.init.gradle, the init script the agent never sees
tests/                  grader unit tests on fake repositories
images/android-base/    JDK 17 + Android SDK, no emulator
templates/task/         task.toml, environment/Dockerfile, tests/{Dockerfile,test.sh,grader.json} to copy for a new task
tasks/notes-room-flag/  the public example task
scripts/                sanitize_repo, prepare_task, baseline, package_task, validate, grade_local, grade_image
docs/                   recipe reference, validation method, contamination method, task layout, flagship results
```

## Writing a task

A task is a directory in Harbor's layout: `task.toml`, `instruction.md`, `environment/Dockerfile`, `tests/` (the verifier image, `test.sh`, `grader.json`, hidden tests), `solution/` (the reference solution as a patch), `corpus/make_variant.py` (solutions with a known correct score). [docs/task-layout.md](docs/task-layout.md) walks through it; [docs/validation.md](docs/validation.md) says how we decide a task is ready.

The short version of the rules we hold ourselves to: every check must trace back to something a user would notice or a rule the ticket states; every check must have caught at least one planted wrong solution; the reference solution must pass five runs in a row in the verifier image; a valid alternative design must pass.

## The flagship task

The engine was built for a private long-horizon task: phase one of moving a multi-feature legacy Android app from `SQLiteOpenHelper` to Room behind a flag, with 313 protected tests, 31 hidden tests over 23 starting database files, and a binary reward. Its validation table (reference solution 5/5, no-op 0, eight planted wrong solutions 0, one valid alternative 1) and one row per graded agent run, with no transcript content, are in [docs/flagship.md](docs/flagship.md). Results and method are written up at [goldpatch.ai/findings](https://goldpatch.ai/findings).

The task itself, its ticket, hidden tests, fixtures and recipe are not in this repository and will not be.

## Status and limits

- Grades JVM unit tests (plain JUnit and Robolectric). No instrumented tests, no emulator, no UI behavior beyond what Robolectric covers.
- Gradle projects only; tested on AGP 7.4 and 8.7 with Kotlin 1.8 and 2.0.
- `grader/quality.py` is an experimental LLM rubric judge. It is reported next to the reward and never mixed into it. It is not maintained.
- Images are `linux/amd64`; on Apple silicon they run under emulation and Gradle is several times slower.

## License

Apache-2.0. See [LICENSE](LICENSE).
