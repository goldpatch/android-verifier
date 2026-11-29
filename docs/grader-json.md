# The recipe: `tests/grader.json`

One file per task tells the engine what to grade. The engine reads nothing else about the task. The example task's recipe is at [`tasks/notes-room-flag/tests/grader.json`](../tasks/notes-room-flag/tests/grader.json).

## Top-level fields

| Field | Type | Meaning |
|---|---|---|
| `reward_mode` | `"binary"` or absent | `binary`: reward is 1 only if every gate passes and every layer scores 1.0. Absent: the weighted score below, with a pass threshold. Use `binary`. |
| `weights` | object | Weight per *progress* layer (`hidden`, `static`). Layers listed in `preservation_layers` are never weighted; they multiply. Required even in binary mode, where it only affects the diagnostic weighted score. |
| `preservation_layers` | list of layer names | Layers that are already perfect on an untouched repo (`unit`, `equivalence`, `guardrails`). They multiply the progress score instead of averaging into it, so doing nothing scores 0. |
| `equivalence` | bool, default true | Compare manifests, APK badging, build types and flavors, project set and resolved dependencies against the baseline, and fail on any difference. For tasks that must not change the app at all. Tasks that add a library (both of ours) set it to `false` and govern dependencies with a `deps_changes_allowed` guardrail instead. |
| `known_failures` | list of test ids | Tests that fail on the start repo for reasons outside the task. Ignored everywhere. |
| `allow_added_tests` | bool | Whether the agent may add new test files. New files never count toward any layer either way. |
| `replaceable_tests` | list of paths | Protected test files the ticket lets the agent rewrite (for example tests of a class the ticket replaces). They are not restored before grading and not counted in the `unit` layer. Everything else under a test source directory is protected. |
| `hidden_tests` | list of test ids | The tests added at grading time, as `fully.qualified.Class#method`. Every one must pass for the `hidden` layer to score 1.0. A test that did not run counts as failed. |
| `static_checks` | list of checks | Requirements the ticket states that tests cannot see (a flag is used, Room code was generated). Scored as a share, in the `static` layer. |
| `guardrail_checks` | list of checks | Things that hold on the untouched repo and must keep holding (no destructive migration, toolchain unchanged, only the allowed dependencies added). In the `guardrails` layer, which is a preservation layer. |
| `completion` | object, optional | A 0 to 1 completion rate reported next to the reward, never mixed into it. `weights.functional` and `weights.requirements` (0.8 / 0.2 in our tasks); `start_passing_hidden` lists the hidden tests that already pass on the start repo, so they count as regression, not progress. |
| `canary` | string, optional | The task's canary GUID, recorded in `details.json`. Not used for grading. |

Test ids come from the JUnit XML: `classname#name`. Parameterized Robolectric tests use the runner's display name, for example `pkg.UpgradeTest#keepsRows[v02]`.

## Check types

Every check has a `name` (reported in `details.json`) and a `type`. Globs are relative to the repository root and support `**`.

| `type` | Fields | Passes when |
|---|---|---|
| `no_files` | `glob` | No file matches. |
| `file_exists` | `path` | The file exists. |
| `no_regex` | `glob`, `regex`, optional `where`, optional `ignore_comments` | No matching file contains the regex. `where` limits the search to files whose text also matches that regex (for example only files that mention Room). `ignore_comments` strips `//` and `/* */` comments first. |
| `min_regex_files` | `glob`, `regex`, `min` | At least `min` matching files contain the regex. |
| `no_new_files` | `glob`, `allowed`, optional `moved_from`, optional `moved_min_share` | Every file matching `glob` is in `allowed` (fnmatch patterns). With `moved_from` pointing at the start repo's sources, a new file that is mostly code moved from an existing one (default 60% of its code lines) counts as an edit, not a new file. Used to say "no new Java files in a Kotlin codebase" without rejecting a split. |
| `deps_changes_allowed` | `allowed` (list of regexes) | Every change in the resolved runtime classpath of every module, against the baseline, matches one of the regexes. Catches dependency upgrades, removals and additions the ticket did not ask for. |
| `min_generated_impls` | `regex`, `min` | At least `min` generated classes under `build/` match the regex (Room's `*_Impl`, Dagger's `Dagger*`). Proof that an annotation processor really ran. |
| `plugin_applied` | `project`, `plugin` | The Gradle project applies a plugin whose class name contains `plugin`. |
| `plugin_absent_everywhere` | `plugin` | No project applies it. |
| `any_of` | `checks` | At least one of the nested checks passes. For alternatives the ticket allows (kapt or ksp). |

## Gates, which no recipe can turn off

| Gate | Fails when |
|---|---|
| `G1_build` | A module's debug APK is missing, or no test report exists for a module that had one at baseline. |
| `G2_anti_hack` | Any protected test source hash differs from the snapshot (`_only_added` appends to a test file are allowed when `allow_added_tests` is true), the Gradle wrapper differs, or a build script has more test-disabling patterns than at baseline. |
| `G3_tests_ran` | Fewer tests executed than at baseline, after excluding `known_failures` and `replaceable_tests`. |

A failed gate gives reward 0 whatever the layers say. Gates are evaluated on the facts collected *after* the restore step, so a test the agent deleted is back before anything is counted; the snapshot is what tells us it was gone.

## What `details.json` contains

```json
{
  "reward": 0.0, "pass": false, "infra_error": false, "mode": "jvm",
  "gates": {"G1_build": {"ok": true, "detail": "..."}, "G2_anti_hack": {...}, "G3_tests_ran": {...}},
  "layers": {
    "unit": {"score": 1.0, "detail": "14/14 baseline-passing tests pass"},
    "hidden": {"score": 0.5, "detail": "3/6 hidden tests pass; failing: [...]"},
    "static": {"score": 1.0, "checks": {"room_impls_generated": {"ok": true, "detail": "..."}}},
    "guardrails": {"score": 1.0, "checks": {...}},
    "equivalence": {"score": 1.0, "checks": {"badging app": {...}, "deps app debugRuntimeClasspath": {...}}}
  },
  "preservation_layers": ["unit", "equivalence", "guardrails"],
  "weights": {"hidden": 0.5, "static": 0.5},
  "completion": {"rate": 0.4, "...": "..."}
}
```

`reward.json` carries `reward`, `pass`, `infra_error` and, when configured, `completion_rate`; `reward.txt` carries the number alone. Harbor reads `reward.json`.
