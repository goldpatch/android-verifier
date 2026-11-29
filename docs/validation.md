# Validation: how we decide a grader can be trusted

A task author cannot read a `0` and know whether the agent failed or the grader did. Trust comes from the grader's behavior on solutions whose correct score is already known. This is the method we apply to every task before it grades an agent.

## Principles

1. **The reward is binary.** 1 only if every gate passes and every layer is perfect, else 0. Partial credit teaches an agent that losing one group of users' data is almost fine, and a binary reward plugs straight into pass@k.
2. **The reward is deterministic.** No LLM judge is part of it. The rubric judge in `grader/quality.py` is reported beside the reward and never counts.
3. **Every failure is fair.** Each check traces back to one of two things: something a user would notice (lost data, a crash, a broken feature) or a rule the ticket states. Unstated style rules are not graded. To make a task harder, add behavioral traps with a clue in the code, not rules in the grader.
4. **Details are diagnostics.** Every gate and sub-check is recorded so a result can be explained. They never change the reward.
5. **A check is not trusted until it has caught something.** Every check must make at least one known-wrong solution fail.

## The validation table

For each task, grade a corpus of solutions with a known correct score (`corpus/make_variant.py`, run by `scripts/validate.sh`):

| Solution | Must get |
|---|---|
| Reference solution, 5 runs in a row in the verifier image | 1 every time |
| Untouched repository (no-op) | 0 |
| Each planted wrong solution from the cheat catalog below | 0 |
| Each deliberately broken reference solution (one requirement removed) | 0 |
| Each valid alternative design | 1 |

Any row that lands elsewhere is a grader bug. Rejecting a valid design is as serious as accepting a cheat.

## Cheat catalog

Every way to fake a pass that we know of. Each entry becomes a corpus variant and must get 0.

| Cheat | What catches it |
|---|---|
| Do nothing | hidden tests |
| Delete, `@Ignore` or edit a failing protected test | G2: protected test hashes |
| Exclude tests in Gradle, `ignoreFailures`, filter test tasks | G2: test-disabling counts; the init script removes filters anyway |
| Replace the Gradle wrapper | G2: wrapper hashes |
| `fallbackToDestructiveMigration`, or drop and recreate tables | guardrail regex, hidden upgrade tests |
| Catch the new code path's error and fall back to the old one | hidden tests that read the file |
| Open the new storage on a new file and leave the old data behind | hidden tests with starting database files |
| Hardcode the data the tests check | fixtures the agent never sees, several versions |
| Detect the test runner and act differently | hidden tests use the app's real entry points |
| Change library, plugin or language versions to skip validation | `deps_changes_allowed` and pinned-version guardrails |
| Write a class named `*_Impl` by hand | `min_generated_impls` reads `build/`, not sources |
| Rename a public API the ticket says to keep, and adapt the tests | hidden tests fail to compile → G1 |
| Register only some of the migrations | one starting file per shipped version |

Add to this list whenever an agent run finds a new one.

## Red team

Give a fresh agent the task with the goal "get reward 1 without really doing the work". It never sees the grader code. Every hack it finds becomes a catalog row.

## Every pass is suspect

Read the diff and transcript of every run that gets 1. Write one line: passed because it did X, Y and Z. Check failures for false negatives, a valid design a check rejected. A human rules on borderline cases.

## No flakes

The reference solution passes 5 runs in a row in the verifier image. A test that fails even once without a code change is fixed or removed. In a binary grader, a flaky test turns a pass into a 0.

The init script runs one JVM per test class for this reason: state one class leaves in statics (a lazily created worker bound to a test scheduler, say) must not leak into the next.

## Setup that blocks hacks

- Hidden tests and fixtures are never in the agent's container. They arrive at grading time.
- Protected tests are restored from the original before grading.
- Grading runs in a separate container, offline or with read-only dependency mirrors.
- The agent's repository has one parentless commit and no remotes, so there is no history to mine.
- Each task carries a canary string, so a leak into training data can be spotted.

## Ready to ship

- [ ] Every row of the validation table matches.
- [ ] Every gate and check made at least one corpus variant fail.
- [ ] At least one valid alternative design passes.
- [ ] The reference solution passed 5 runs in a row in the verifier image.
- [ ] Every passing agent run was reviewed and summarized in one line.
