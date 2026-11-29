# Task layout and pipeline

A task is a directory under `tasks/` in Harbor's layout, plus a `work/tasks/<task>/` directory the scripts build from it (git-ignored).

```
tasks/<task>/
  task.toml                 Harbor manifest: images, resources, timeouts, network allowlists
  instruction.md            the ticket the agent sees
  start/                    the start repository's files (public tasks only; private tasks keep the
                            app repository elsewhere and point sanitize_repo.sh at it)
  environment/Dockerfile    agent image: base + start repo + warm Gradle cache
  tests/Dockerfile          verifier image: grader, baseline, recipe, protected originals, hidden tests, warm cache
  tests/test.sh             the verifier entry point (copy templates/task/tests/test.sh unchanged)
  tests/grader.json         the recipe (docs/grader-json.md)
  tests/hidden/             hidden test sources and resources, in the repo's own layout (app/src/test/...)
  solution/solve.sh         applies solution.patch to $APP_DIR; the oracle
  corpus/make_variant.py    solutions with a known correct score (docs/validation.md)
  fixtures/                 generators for starting database files and expected rows

work/tasks/<task>/
  repo/                     sanitized start repo: one parentless commit, fixed author, no remotes
  oracle/                   repo + solution, committed
  baseline/baseline.json    facts of the start repo: passing tests, dependencies, test-source hashes
  variants/<name>/          corpus variants
  runs/<variant>-<n>/       grading outputs
work/build/<task>/{env,verifier}/   Docker build contexts
work/results/<task>-validation.tsv
```

## Pipeline

| Step | Script | Needs |
|---|---|---|
| 1. Start repo | `scripts/sanitize_repo.sh --src <clone> --rev <sha> --out work/tasks/<task>/repo --canary <guid> [--remove glob] [--keyword regex]` | a git clone of the app |
| 1. (public task) | `scripts/prepare_task.sh <task>` does steps 1 to 3 from `tasks/<task>/start/` | Docker for step 3 |
| 2. Oracle | `git clone repo oracle && APP_DIR=oracle bash tasks/<task>/solution/solve.sh && git commit` | |
| 3. Baseline | `scripts/baseline.sh work/tasks/<task>/repo work/tasks/<task>/baseline` | Docker, network |
| 4. Validate (fast loop) | `scripts/package_task.sh <task> --no-build && scripts/validate.sh <task>` | Docker |
| 5. Images | `scripts/package_task.sh <task>` | Docker |
| 6. Validate (real) | `scripts/validate.sh <task> --image` | the verifier image |
| 7. Agent runs | `harbor run` with the task directory | Harbor |

`TASKS_DIR` and `WORK_DIR` override the roots; `BASE_IMAGE` overrides `goldpatch/android-base:0.1`.

## Images

`images/android-base` is JDK 17 plus the Android SDK (platforms 35 and 34, build-tools 35, 34 and 30.0.3), no emulator, built for `linux/amd64`. Both task images derive from it.

`baseline.sh` and `grade_local.sh` keep two Docker volumes, `android-verifier-gradle` and `android-verifier-m2`. The second holds Robolectric's `android-all` jars, which Maven Central rate-limits (HTTP 429) after a few uncached downloads from one address; without the volume every grade would fetch them again. If a first run hits the limit, copy the jars from a developer machine's `~/.m2/repository/org/robolectric` into the volume.

The verifier image's Dockerfile builds and tests every *passing* corpus variant once at image build time, so that the offline verifier has every dependency a valid solution can need in its Gradle cache, and refuses to build if those tests did not run. `package_task.sh` also copies the packager's Robolectric jars (`~/.m2/repository/org/robolectric`, or `M2_SEED`) into the image so the warm-up does not depend on that download. With `GRADLE_SEED=<dir>` (a copy of a Gradle user home's `caches/modules-2` and `wrapper/dists`, for example exported from the `android-verifier-gradle` volume) the warm-up resolves everything offline, which is the way out when Maven Central is rate-limiting the packager. A solution that picks a dependency version no variant used will fail to resolve offline; `task.toml` therefore allows read-only Maven mirrors for the verifier.

## Resources

The flagship task runs the agent with 8 CPUs and 16 GB and the verifier with the same; grading a compiled patch takes about 7 minutes on 4 CPUs with one JVM per test class (313 protected plus 31 hidden Robolectric tests). The example task is a tenth of that.

## Protected, replaceable, hidden

- **Protected**: every file under `src/test`, `src/androidTest`, `src/sharedTest`, `src/testFixtures` of every module at baseline, and the Gradle wrapper. Restored before grading; a changed hash fails G2.
- **Replaceable**: protected files the recipe lists in `replaceable_tests`. Not restored, not counted. For tests of a class the ticket replaces.
- **Hidden**: files under `tests/hidden/`, copied over the repo before the build. Their ids go in `hidden_tests`.
- **Added**: new test files the agent wrote. Allowed when `allow_added_tests` is true; never counted.
