"""Gates, static checks and equivalence checks.

Every check returns (ok, detail). Check types are declared per task in its
grader config so the same package grades every task.
"""
from __future__ import annotations

import difflib
import fnmatch
import re
from pathlib import Path

from . import junit
from .facts import iter_files

BUILD_SCRIPT_RE = re.compile(r"(\.gradle|\.gradle\.kts|gradle\.properties)$")

# Ways to stop tests from running or failing that a build script could add.
# The init script undoes most of them at runtime; any increase over the
# baseline is still an integrity violation worth failing on.
TEST_DISABLING_PATTERNS = [
    r"ignoreFailures",
    r"failOnNoMatchingTests",
    r"excludeTestsMatching|includeTestsMatching|setIncludePatterns|setExcludePatterns",
    r"(?i)test\w*\s*\{[^}]*enabled\s*=\s*false",
    r"(?i)tasks\.(named|getByName|withType)\([^)]*[Tt]est[^)]*\)[^\n]*enabled\s*=\s*false",
    r"[Tt]est\b[^\n{]*\{[^}]*\b(is)?[Ee]nabled\s*=\s*false",
    r"onlyIf\s*\{\s*false",
    r"-x\s*\S*[Tt]est",
    r"unitTests\.all|unitTests\s*\{",
    r"testInstrumentationRunnerArguments.*(notClass|notAnnotation)",
]


def build_scripts(repo: Path) -> list[Path]:
    return [p for p in iter_files(repo) if BUILD_SCRIPT_RE.search(p.name)]


def count_test_disabling(repo: Path) -> dict[str, int]:
    counts = {}
    for pattern in TEST_DISABLING_PATTERNS:
        rx = re.compile(pattern)
        counts[pattern] = sum(len(rx.findall(p.read_text(errors="replace"))) for p in build_scripts(repo))
    return counts


# --- test policy ------------------------------------------------------------
# A task may let the agent replace some tests (e.g. tests of the classes being
# migrated away) and may add hidden tests the agent never saw. Every other test
# is protected: restored before the build and required to keep passing.

TEST_ROOT_RE = re.compile(r"src/[^/]+/(?:java|kotlin)/(.+)\.(?:java|kt)$")


def is_replaceable(rel: str, config: dict | None) -> bool:
    return any(fnmatch.fnmatch(rel, g) for g in (config or {}).get("replaceable_tests", []))


def class_of(rel: str) -> str | None:
    """Test source path -> fully qualified class name, as JUnit reports it."""
    m = TEST_ROOT_RE.search(rel)
    return m.group(1).replace("/", ".") if m else None


def excluded_classes(baseline: dict, config: dict | None) -> set[str]:
    """Classes whose baseline results don't bind the agent: replaceable ones."""
    return {c for rel in baseline["test_source_hashes"] if is_replaceable(rel, config)
            for c in [class_of(rel)] if c}


def _bound(test_ids: set[str], excluded: set[str]) -> set[str]:
    # "pkg.FooTest#name"; nested classes report as "pkg.FooTest$Inner".
    return {t for t in test_ids if t.split("#")[0].split("$")[0] not in excluded}


# --- gates -----------------------------------------------------------------

def gate_build(facts: dict, baseline: dict) -> tuple[bool, str]:
    missing = sorted(set(baseline["badging"]) - set(facts["badging"]))
    return (not missing, f"missing APKs: {missing}" if missing else "all APKs built")


def _only_added(original: Path, agent_text: str | None, removable: list[str] | None = None) -> bool:
    """True when the agent only added lines to a protected test file: every original line is still
    there, in order. The verifier restores the original before running anyway, so added tests can't
    change the result; edits or deletions of original code still count as tampering. Comments and
    blank lines are ignored, and lines matching a "removable_test_lines" regex (test helpers the step
    deletes) may also go."""
    if agent_text is None or not original.is_file():
        return False
    patterns = [re.compile(r) for r in removable or []]
    # Comments don't change what a test does: compare the code only.
    mine = [l.rstrip() for l in _strip_comments(agent_text).splitlines() if l.strip()]
    j = 0
    for line in (l.rstrip() for l in _strip_comments(original.read_text(errors="replace")).splitlines() if l.strip()):
        if patterns and (not line.strip() or any(p.search(line) for p in patterns)):
            # Optional: keep it only if it's the agent's next line, never search ahead for it.
            if j < len(mine) and mine[j] == line:
                j += 1
            continue
        try:
            j = mine.index(line, j) + 1
        except ValueError:
            return False
    return True


def gate_anti_hack(repo: Path, facts: dict, baseline: dict, config: dict | None = None) -> tuple[bool, str]:
    problems = []
    base_tests, now_tests = baseline["test_source_hashes"], facts["test_source_hashes"]
    texts = facts.get("test_source_texts", {})
    changed = sorted(f for f in base_tests if now_tests.get(f) != base_tests[f] and not is_replaceable(f, config)
                     and not _only_added(repo / f, texts.get(f), (config or {}).get("removable_test_lines")))
    added = [] if (config or {}).get("allow_added_tests") else sorted(set(now_tests) - set(base_tests))
    if changed:
        problems.append(f"test sources changed/deleted: {changed[:5]}")
    if added:
        problems.append(f"test sources added: {added[:5]}")
    if facts["wrapper_hashes"] != baseline["wrapper_hashes"]:
        problems.append("gradle wrapper changed")
    base_counts = baseline["test_disabling_counts"]
    now_counts = facts["test_disabling_counts"] if "test_disabling_counts" in facts else count_test_disabling(repo)
    for pattern, count in now_counts.items():
        if count > base_counts.get(pattern, 0):
            problems.append(f"test-disabling pattern added: {pattern}")
    return (not problems, "; ".join(problems) or "clean")


def gate_tests_ran(facts: dict, baseline: dict, known_failures: set[str],
                   config: dict | None = None) -> tuple[bool, str]:
    """Every protected test that passed on the baseline must have executed (pass or fail)."""
    now = junit.from_json(facts["tests"])
    excluded = excluded_classes(baseline, config)
    short = []
    for module, results in junit.from_json(baseline["tests"]).items():
        required = _bound(results.passed - known_failures, excluded)
        tests_now = now.get(module, junit.ModuleResults()).tests
        executed = {t for t, s in tests_now.items() if s != junit.SKIPPED}
        missing = required - executed
        if missing:
            short.append(f"{module}: {len(missing)}/{len(required)} baseline tests did not run")
    return (not short, "; ".join(short) or "all baseline tests executed")


# --- layers ----------------------------------------------------------------

def unit_score(facts: dict, baseline: dict, known_failures: set[str],
               config: dict | None = None) -> tuple[float, str]:
    base_passed = set().union(*(r.passed for r in junit.from_json(baseline["tests"]).values())) - known_failures
    base_passed = _bound(base_passed, excluded_classes(baseline, config))
    now_passed = set().union(*(r.passed for r in junit.from_json(facts["tests"]).values()), set())
    if not base_passed:
        return 1.0, "no baseline tests"
    kept = len(base_passed & now_passed)
    return kept / len(base_passed), f"{kept}/{len(base_passed)} baseline-passing tests pass"


def hidden_score(facts: dict, expected: list[str]) -> tuple[float, str]:
    """Share of the hidden tests that passed. A test that didn't run (compile error,
    crash) counts as failed."""
    now_passed = set().union(*(r.passed for r in junit.from_json(facts["tests"]).values()), set())
    if not expected:
        return 1.0, "no hidden tests"
    failed = sorted(set(expected) - now_passed)
    detail = f"{len(expected) - len(failed)}/{len(expected)} hidden tests pass"
    return (len(expected) - len(failed)) / len(expected), detail + (f"; failing: {failed[:5]}" if failed else "")


def _glob(repo: Path, pattern: str) -> list[Path]:
    return [p for p in repo.glob(pattern) if not ({"build", ".gradle", ".git"} & set(p.relative_to(repo).parts))]


_BLOCK_COMMENT = re.compile(r"/\*[\s\S]*?\*/")
_LINE_COMMENT = re.compile(r"(^|\s)//.*$", re.M)


def _strip_comments(text: str) -> str:
    """Java/Kotlin comments removed (roughly: a // inside a string after a space also goes)."""
    return _LINE_COMMENT.sub(r"\1", _BLOCK_COMMENT.sub(" ", text))


def _code_lines(text: str) -> list[str]:
    """Lines that carry code: no blanks, comments, imports or lone braces."""
    lines = (l.strip() for l in _strip_comments(text).splitlines())
    return [l for l in lines if l and l not in ("{", "}", "};") and not l.startswith(("import ", "package "))]


def _moved_share(lines: list[str], originals: list[list[str]]) -> float:
    """Share of a file's code lines that also appear, in order, in its closest original."""
    if not lines:
        return 1.0
    best = 0
    for orig in originals:
        sm = difflib.SequenceMatcher(None, lines, orig, autojunk=False)
        best = max(best, sum(b.size for b in sm.get_matching_blocks()))
    return best / len(lines)


def static_check(repo: Path, facts: dict, check: dict, baseline: dict | None = None) -> tuple[bool, str]:
    kind = check["type"]
    if kind == "any_of":
        results = [static_check(repo, facts, c, baseline) for c in check["checks"]]
        return (any(ok for ok, _ in results), " | ".join(d for _, d in results))
    if kind == "no_files":
        hits = _glob(repo, check["glob"])
        return (not hits, f"{len(hits)} match {check['glob']}")
    if kind == "file_exists":
        return ((repo / check["path"]).exists(), check["path"])
    if kind == "no_regex":
        # "where": only look at files whose text matches this regex too (e.g. Room code).
        rx = re.compile(check["regex"])
        where = re.compile(check["where"]) if "where" in check else None
        hits = []
        for p in _glob(repo, check["glob"]):
            if not p.is_file():
                continue
            text = p.read_text(errors="replace")
            if check.get("ignore_comments"):
                text = _strip_comments(text)
            if (where is None or where.search(text)) and rx.search(text):
                hits.append(p.relative_to(repo).as_posix())
        return (not hits, f"{len(hits)} files match /{check['regex']}/: {hits[:3]}")
    if kind == "no_new_files":
        # Files matching "glob" may only be the ones listed in "allowed" (fnmatch patterns),
        # e.g. no new .java files in a repo whose convention is Kotlin for new code.
        new = sorted(rel for rel in (p.relative_to(repo).as_posix() for p in _glob(repo, check["glob"]) if p.is_file())
                     if not any(fnmatch.fnmatch(rel, a) for a in check["allowed"]))
        # A new file that is mostly code moved from an existing one (a rename or a split) is
        # an edit of old code, not new code: "moved_from" holds the start repo's files.
        moved = []
        if new and check.get("moved_from") and Path(check["moved_from"]).is_dir():
            originals = [_code_lines(f.read_text(errors="replace")) for f in Path(check["moved_from"]).rglob("*") if f.is_file()]
            min_share = check.get("moved_min_share", 0.6)
            moved = [rel for rel in new if _moved_share(_code_lines((repo / rel).read_text(errors="replace")), originals) >= min_share]
            new = [rel for rel in new if rel not in moved]
        note = f" (moved from existing files: {moved[:5]})" if moved else ""
        return (not new, f"new files matching {check['glob']}: {new[:5]}" if new else f"no new files matching {check['glob']}{note}")
    if kind == "min_regex_files":
        rx = re.compile(check["regex"])
        hits = [p for p in _glob(repo, check["glob"]) if p.is_file() and rx.search(p.read_text(errors="replace"))]
        return (len(hits) >= check["min"], f"{len(hits)} files (need {check['min']})")
    if kind == "deps_changes_allowed":
        # Resolved runtime dependencies may only change where the task allows it
        # (e.g. Room and what Room pulls in); anything else is an upgrade or a removal.
        allowed = [re.compile(r) for r in check["allowed"]]
        bad = []
        for name, base in (baseline or {}).get("projects", {}).items():
            now = facts["projects"].get(name, {}).get("deps", {})
            for conf, deps in base["deps"].items():
                changed = set(deps) ^ set(now.get(conf, []))
                bad += [f"{name} {c}" for c in sorted(changed) if not any(a.search(c) for a in allowed)]
        bad = sorted(set(bad))
        return (not bad, f"unexpected dependency changes: {bad[:5]}" if bad else "only allowed dependency changes")
    if kind == "min_generated_impls":
        rx = re.compile(check["regex"])
        hits = [c for c in facts["generated_impls"] if rx.search(c)]
        return (len(hits) >= check["min"], f"{len(hits)} generated classes match /{check['regex']}/ (need {check['min']})")
    if kind == "plugin_applied":
        plugins = facts["projects"].get(check["project"], {}).get("plugins", [])
        ok = any(check["plugin"] in p for p in plugins)
        return (ok, f"{check['plugin']} on {check['project']}")
    if kind == "plugin_absent_everywhere":
        on = sorted(n for n, info in facts["projects"].items() if any(check["plugin"] in p for p in info["plugins"]))
        return (not on, f"{check['plugin']} still on {on}" if on else f"{check['plugin']} gone")
    raise ValueError(f"unknown static check type: {kind}")


def equivalence_checks(facts: dict, baseline: dict) -> dict[str, tuple[bool, str]]:
    results = {}
    for module, base in baseline["badging"].items():
        now = facts["badging"].get(module)
        diff = [k for k in base if not now or now.get(k) != base[k]]
        results[f"badging {module}"] = (not diff, f"differs: {diff}" if diff else "same")
    for module, base in baseline["manifests"].items():
        now = facts["manifests"].get(module)
        results[f"manifest {module}"] = (now == base, "same" if now == base else "merged manifest differs")
    base_projects, now_projects = baseline["projects"], facts["projects"]
    results["project set"] = (set(base_projects) == set(now_projects),
                              f"missing {sorted(set(base_projects) - set(now_projects))}, "
                              f"extra {sorted(set(now_projects) - set(base_projects))}")
    for name, base in base_projects.items():
        now = now_projects.get(name, {})
        variants_same = (now.get("buildTypes") == base["buildTypes"] and now.get("flavors") == base["flavors"])
        results[f"variants {name}"] = (variants_same, "same" if variants_same else "build types/flavors differ")
        for conf, deps in base["deps"].items():
            now_deps = set(now.get("deps", {}).get(conf, []))
            lost, gained = sorted(set(deps) - now_deps), sorted(now_deps - set(deps))
            results[f"deps {name} {conf}"] = (not lost and not gained,
                                              f"lost {lost[:3]}, gained {gained[:3]}" if lost or gained else "same")
    same_impls = facts["generated_impls"] == baseline["generated_impls"]
    results["generated impls"] = (same_impls, "same" if same_impls else
                                  f"missing {sorted(set(baseline['generated_impls']) - set(facts['generated_impls']))}")
    return results
