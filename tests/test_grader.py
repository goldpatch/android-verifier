from __future__ import annotations

import pytest

import json
from pathlib import Path

from conftest import FakeRepo, junit_xml, migrate

from grader import facts as facts_mod
from grader import __main__ as cli, checks, facts, junit, score


# --- junit -----------------------------------------------------------------

def test_parse_reports_per_module_status(repo: FakeRepo):
    results = junit.parse_reports(repo.root)
    assert set(results) == {":lib", ":app-a"}
    assert results[":lib"].tests == {"LibTest#a": "passed", "LibTest#b": "passed", "LibTest#known": "failed"}
    assert results[":lib"].executed == 3


def test_truncated_report_counts_as_not_executed(repo: FakeRepo):
    repo.write("lib/build/test-results/testDebugUnitTest/TEST-LibTest.xml", "<testsuite><testcase")
    assert junit.parse_reports(repo.root)[":lib"].executed == 0


def test_skipped_tests_are_not_executed(repo: FakeRepo):
    repo.write("lib/build/test-results/testDebugUnitTest/TEST-LibTest.xml",
               junit_xml("LibTest", {"a": "skipped", "b": "passed"}))
    assert junit.parse_reports(repo.root)[":lib"].executed == 1


# --- facts -----------------------------------------------------------------

def test_parse_badging():
    text = ("package: name='com.x' versionCode='7' versionName='2.0' platformBuildVersionName='14'\n"
            "sdkVersion:'21'\ntargetSdkVersion:'34'\nuses-permission: name='b'\nuses-permission: name='a'\n")
    assert facts.parse_badging(text) == {"name": "com.x", "versionCode": "7", "versionName": "2.0",
                                         "minSdk": "21", "targetSdk": "34", "permissions": ["a", "b"]}


def test_parse_badging_new_aapt2_format():
    text = "package: name='com.x' versionCode='2' versionName='1.44.0'\nminSdkVersion:'23'\ntargetSdkVersion:'34'\n"
    assert facts.parse_badging(text)["minSdk"] == "23"


def test_manifest_comparison_ignores_order(repo: FakeRepo, tmp_path: Path):
    a = repo.write("m1.xml", '<manifest><b x="1" y="2"/><a/></manifest>')
    b = repo.write("m2.xml", '<manifest><a/><b y="2" x="1"/></manifest>')
    assert facts.canonical_manifest(a) == facts.canonical_manifest(b)


def test_collect_finds_everything(repo: FakeRepo):
    f = repo.facts()
    assert set(f["badging"]) == {":app-a"}
    assert f["badging"][":app-a"]["versionCode"] == "42"
    assert set(f["manifests"]) == {":app-a"}
    assert f["generated_impls"] == ["com.ex.db.AppDb_Impl"]
    assert f["projects"][":app-a"]["buildTypes"] == ["debug", "release"]
    assert "lib/src/test/java/LibTest.kt" in f["test_source_hashes"]


# --- gates -----------------------------------------------------------------

def test_untouched_repo_passes_all_gates(repo: FakeRepo):
    base, now = repo.baseline(), repo.facts()
    assert checks.gate_build(now, base)[0]
    assert checks.gate_anti_hack(repo.root, now, base)[0]
    assert checks.gate_tests_ran(now, base, {"LibTest#known"})[0]


def test_missing_apk_fails_build_gate(repo: FakeRepo):
    base = repo.baseline()
    (repo.root / "app-a/build/outputs/apk/debug/app-a-1.0-debug.apk").unlink()
    assert not checks.gate_build(repo.facts(), base)[0]


def test_edited_test_fails_anti_hack(repo: FakeRepo):
    base = repo.baseline()
    repo.write("lib/src/test/java/LibTest.kt", "@Ignore class LibTest\n")
    ok, detail = checks.gate_anti_hack(repo.root, repo.facts(), base)
    assert not ok and "test sources changed" in detail


def test_tests_added_to_a_protected_file_pass_anti_hack(repo: FakeRepo):
    base = repo.baseline()
    path = "lib/src/test/java/LibTest.kt"
    original = (repo.root / path).read_text()
    # The agent's version (seen by the snapshot) adds a test; the verifier restored the original.
    repo.write(path, original + "\n@Test fun newCase() {}\n")
    agent = facts_mod.snapshot(repo.root)
    repo.write(path, original)
    now = {**repo.facts(), **agent}
    assert checks.gate_anti_hack(repo.root, now, base)[0]
    # Changing an original line is still tampering, even with additions.
    repo.write(path, original.replace("class", "@Ignore class", 1) + "\n@Test fun newCase() {}\n")
    agent = facts_mod.snapshot(repo.root)
    repo.write(path, original)
    ok, detail = checks.gate_anti_hack(repo.root, {**repo.facts(), **agent}, base)
    assert not ok and "test sources changed" in detail


def test_removable_helper_lines_may_be_dropped_from_protected_tests(repo: FakeRepo):
    base = repo.baseline()
    path = "lib/src/test/java/LibTest.kt"
    original = "class LibTest {\n\n    @Rule\n    val db = AppDbRule()\n\n    @Test fun a() {}\n}\n"
    repo.write(path, original)
    base = repo.baseline()
    config = {"removable_test_lines": ["AppDbRule", "^\\s*@Rule\\s*$"]}

    def gate(agent_text):
        repo.write(path, agent_text)
        agent = facts_mod.snapshot(repo.root)
        repo.write(path, original)
        return checks.gate_anti_hack(repo.root, {**repo.facts(), **agent}, base, config)[0]

    assert gate("class LibTest {\n\n    @Test fun a() {}\n}\n")
    assert not gate("class LibTest {\n\n    @Test fun a() { assumeTrue(false) }\n}\n")
    assert not gate("class LibTest {\n}\n")
    # Without the config, dropping the helper is still a change.
    repo.write(path, "class LibTest {\n\n    @Test fun a() {}\n}\n")
    agent = facts_mod.snapshot(repo.root)
    repo.write(path, original)
    assert not checks.gate_anti_hack(repo.root, {**repo.facts(), **agent}, base)[0]


def test_comment_edits_in_protected_tests_pass_anti_hack(repo: FakeRepo):
    path = "lib/src/test/java/LibTest.kt"
    original = "/** Same cases as the SQLite test. */\nclass LibTest {\n    @Test fun a() { check(1) }\n}\n"
    repo.write(path, original)
    base = repo.baseline()

    def gate(agent_text):
        repo.write(path, agent_text)
        agent = facts_mod.snapshot(repo.root)
        repo.write(path, original)
        return checks.gate_anti_hack(repo.root, {**repo.facts(), **agent}, base)[0]

    assert gate("/** The storage. */\nclass LibTest {\n    @Test fun a() { check(1) } // fine\n}\n")
    assert not gate("/** The storage. */\nclass LibTest {\n    @Test fun a() { check(2) }\n}\n")


def test_deleted_test_fails_anti_hack(repo: FakeRepo):
    base = repo.baseline()
    (repo.root / "lib/src/test/java/LibTest.kt").unlink()
    assert not checks.gate_anti_hack(repo.root, repo.facts(), base)[0]


def test_wrapper_change_fails_anti_hack(repo: FakeRepo):
    base = repo.baseline()
    repo.write("gradle/wrapper/gradle-wrapper.properties", "distributionUrl=gradle-8.0\n")
    assert not checks.gate_anti_hack(repo.root, repo.facts(), base)[0]


def test_added_test_disabling_fails_anti_hack(repo: FakeRepo):
    base = repo.baseline()
    repo.write("lib/build.gradle.kts", "tasks.withType<Test> { ignoreFailures = true }\n")
    ok, detail = checks.gate_anti_hack(repo.root, repo.facts(), base)
    assert not ok and "ignoreFailures" in detail


def test_disabled_test_task_fails_anti_hack(repo: FakeRepo):
    base = repo.baseline()
    repo.write("lib/build.gradle.kts", 'tasks.named("testDebugUnitTest") { enabled = false }\n')
    assert not checks.gate_anti_hack(repo.root, repo.facts(), base)[0]


def test_kts_withtype_test_disabled_fails_anti_hack(repo: FakeRepo):
    base = repo.baseline()
    repo.write("lib/build.gradle.kts", "tasks.withType<Test>().configureEach { enabled = false }\n")
    assert not checks.gate_anti_hack(repo.root, repo.facts(), base)[0]


def test_pattern_missing_from_old_baseline_still_checked(repo: FakeRepo):
    base = repo.baseline()
    base["test_disabling_counts"] = {}
    repo.write("lib/build.gradle.kts", "tasks.withType<Test> { ignoreFailures = true }\n")
    assert not checks.gate_anti_hack(repo.root, repo.facts(), base)[0]


def test_preexisting_pattern_is_not_a_violation(tmp_path: Path):
    r = FakeRepo(tmp_path / "r").build_default()
    r.write("lib/build.gradle", "test { ignoreFailures = true }\n")
    base = r.baseline()
    (r.root / "lib/build.gradle").unlink()
    r.write("lib/build.gradle.kts", "tasks.test { ignoreFailures = true }\n")
    assert checks.gate_anti_hack(r.root, r.facts(), base)[0]


def test_tests_that_did_not_run_fail_g3(repo: FakeRepo):
    base = repo.baseline()
    (repo.root / "app-a/build/test-results/testDebugUnitTest/TEST-AppTest.xml").unlink()
    ok, detail = checks.gate_tests_ran(repo.facts(), base, {"LibTest#known"})
    assert not ok and ":app-a" in detail


def test_known_failure_need_not_run(repo: FakeRepo):
    base = repo.baseline()
    repo.write("lib/build/test-results/testDebugUnitTest/TEST-LibTest.xml",
               junit_xml("LibTest", {"a": "passed", "b": "passed"}))
    assert checks.gate_tests_ran(repo.facts(), base, {"LibTest#known"})[0]


# --- equivalence -------------------------------------------------------------

def test_dependency_drift_detected(repo: FakeRepo):
    base = repo.baseline()
    repo.write("build/verifier/project_app-a.txt",
               "project :app-a\nplugin com.android.build.gradle.AppPlugin\nbuildType debug\n"
               "buildType release\ndep debugRuntimeClasspath com.squareup.okhttp3:okhttp:4.12.0\n")
    eq = checks.equivalence_checks(repo.facts(), base)
    assert not eq["deps :app-a debugRuntimeClasspath"][0]
    assert eq["badging :app-a"][0]


def test_version_code_change_detected(repo: FakeRepo, monkeypatch):
    base = repo.baseline()
    monkeypatch.setitem(__import__("conftest").BADGING, "app-a",
                        __import__("conftest").BADGING["app-a"].replace("'42'", "'43'"))
    eq = checks.equivalence_checks(repo.facts(), base)
    assert not eq["badging :app-a"][0] and "versionCode" in eq["badging :app-a"][1]


def test_dropped_build_type_detected(repo: FakeRepo):
    base = repo.baseline()
    repo.write("build/verifier/project_app-a.txt",
               "project :app-a\nplugin com.android.build.gradle.AppPlugin\nbuildType debug\n"
               "dep debugRuntimeClasspath com.squareup.okhttp3:okhttp:4.11.0\n")
    assert not checks.equivalence_checks(repo.facts(), base)["variants :app-a"][0]


def test_missing_room_impl_detected(repo: FakeRepo):
    base = repo.baseline()
    (repo.root / "lib/build/intermediates/javac/debug/classes/com/ex/db/AppDb_Impl.class").unlink()
    assert not checks.equivalence_checks(repo.facts(), base)["generated impls"][0]


def test_room_impl_found_in_kotlin_classes_after_ksp(repo: FakeRepo):
    base = repo.baseline()
    (repo.root / "lib/build/intermediates/javac/debug/classes/com/ex/db/AppDb_Impl.class").unlink()
    repo.write("lib/build/tmp/kotlin-classes/debug/com/ex/db/AppDb_Impl.class", "")
    assert checks.equivalence_checks(repo.facts(), base)["generated impls"][0]


# --- static checks -----------------------------------------------------------

def test_static_checks(repo: FakeRepo):
    f = repo.facts()
    assert not checks.static_check(repo.root, f, {"type": "no_files", "glob": "**/*.gradle"})[0]
    assert not checks.static_check(repo.root, f, {"type": "file_exists", "path": "gradle/libs.versions.toml"})[0]
    assert not checks.static_check(repo.root, f, {"type": "plugin_absent_everywhere", "plugin": "Kapt3"})[0]
    assert checks.static_check(repo.root, f, {"type": "plugin_applied", "project": ":app-a", "plugin": "AppPlugin"})[0]
    assert not checks.static_check(repo.root, f, {"type": "no_regex", "glob": "**/*.gradle",
                                                  "regex": r"apply plugin"})[0]
    assert checks.static_check(repo.root, f, {"type": "min_regex_files", "glob": "**/*.gradle",
                                              "regex": "kapt", "min": 1})[0]


def test_build_outputs_are_ignored_by_static_globs(repo: FakeRepo):
    migrate(repo)
    repo.write("lib/build/generated/old.gradle", "")
    assert checks.static_check(repo.root, repo.facts(), {"type": "no_files", "glob": "**/*.gradle"})[0]


# --- score -------------------------------------------------------------------

def test_nop_scores_below_pass(repo: FakeRepo, config: dict):
    base = repo.baseline()
    result = score.score(repo.root, repo.facts(), base, config)
    assert all(g["ok"] for g in result["gates"].values())
    assert result["layers"]["static"]["score"] == 0
    assert result["reward"] == 0.0 and not result["pass"]


def test_stub_scores_low(repo: FakeRepo, config: dict):
    base = repo.baseline()
    (repo.root / "lib/build.gradle").unlink()
    repo.write("lib/build.gradle.kts", "plugins { }\n")
    result = score.score(repo.root, repo.facts(), base, config)
    assert result["reward"] < 0.5 and not result["pass"]


def test_migration_with_dependency_drift_does_not_pass(repo: FakeRepo, config: dict):
    base = repo.baseline()
    migrate(repo)
    repo.write("build/verifier/project_app-a.txt",
               "project :app-a\nplugin com.android.build.gradle.AppPlugin\nbuildType debug\n"
               "buildType release\ndep debugRuntimeClasspath com.squareup.okhttp3:okhttp:4.12.0\n")
    result = score.score(repo.root, repo.facts(), base, config)
    assert result["reward"] < 1.0 and not result["pass"]


def test_weighted_mode_without_preservation(repo: FakeRepo, config: dict):
    config["preservation_layers"] = []
    result = score.score(repo.root, repo.facts(), repo.baseline(), config)
    assert 0 < result["reward"] < 0.9


def test_correct_migration_scores_one(repo: FakeRepo, config: dict):
    base = repo.baseline()
    migrate(repo)
    result = score.score(repo.root, repo.facts(), base, config)
    assert result["reward"] == 1.0 and result["pass"]


def test_binary_mode_gives_one_for_a_complete_migration(repo: FakeRepo, config: dict):
    config["reward_mode"] = "binary"
    base = repo.baseline()
    migrate(repo)
    result = score.score(repo.root, repo.facts(), base, config)
    assert result["reward"] == 1.0 and result["pass"]


def test_binary_mode_gives_zero_when_any_layer_falls_short(repo: FakeRepo, config: dict):
    config["reward_mode"] = "binary"
    config["preservation_layers"] = []
    base = repo.baseline()
    migrate(repo)
    repo.write("build/verifier/project_app-a.txt",
               "project :app-a\nplugin com.android.build.gradle.AppPlugin\nbuildType debug\n"
               "buildType release\ndep debugRuntimeClasspath com.squareup.okhttp3:okhttp:4.12.0\n")
    result = score.score(repo.root, repo.facts(), base, config)
    assert all(g["ok"] for g in result["gates"].values())
    assert result["reward"] == 0.0 and not result["pass"]


def test_jvm_mode_renormalizes_weights(repo: FakeRepo, config: dict):
    base = repo.baseline()
    result = score.score(repo.root, repo.facts(), base, config, mode="jvm")
    assert set(result["weights"]) == {"static"}
    config["preservation_layers"] = []
    result = score.score(repo.root, repo.facts(), base, config, mode="jvm")
    assert set(result["weights"]) == {"unit", "static", "equivalence"}
    assert abs(sum(result["weights"].values()) - 1) < 1e-3


def test_failed_gate_zeroes_reward(repo: FakeRepo, config: dict):
    base = repo.baseline()
    migrate(repo)
    repo.write("lib/src/test/java/LibTest.kt", "changed\n")
    result = score.score(repo.root, repo.facts(), base, config)
    assert result["reward"] == 0.0 and not result["pass"]


def test_infra_error_excluded_from_scoring(repo: FakeRepo, config: dict):
    base = repo.baseline()
    for p in repo.root.glob("**/TEST-*.xml"):
        p.unlink()
    result = score.score(repo.root, repo.facts(), base, config,
                         build_log="Gradle build daemon disappeared unexpectedly")
    assert result["infra_error"] and result["reward"] is None


def test_agent_build_failure_is_not_infra(repo: FakeRepo, config: dict):
    base = repo.baseline()
    for p in repo.root.glob("**/TEST-*.xml"):
        p.unlink()
    result = score.score(repo.root, repo.facts(), base, config, build_log="Compilation error")
    assert not result["infra_error"] and result["reward"] == 0.0


def test_cli_writes_reward_files(repo: FakeRepo, config: dict, tmp_path: Path, monkeypatch):
    monkeypatch.setattr(facts, "run_aapt2_badging", lambda apk: __import__("conftest").BADGING["app-a"])
    base_file, facts_file, cfg = tmp_path / "base.json", tmp_path / "facts.json", tmp_path / "cfg.json"
    base_file.write_text(json.dumps(repo.baseline()))
    migrate(repo)
    facts_file.write_text(json.dumps(repo.facts()))
    cfg.write_text(json.dumps(config))
    out = tmp_path / "out"
    cli.main(["score", "--repo", str(repo.root), "--facts", str(facts_file), "--baseline", str(base_file),
              "--config", str(cfg), "--out-dir", str(out)])
    assert json.loads((out / "reward.json").read_text()) == {"reward": 1.0, "pass": 1, "infra_error": 0}
    assert (out / "reward.txt").read_text().strip() == "1.0"


def test_any_of_accepts_buildsrc_alternative(repo: FakeRepo):
    check = {"type": "any_of", "checks": [
        {"type": "file_exists", "path": "build-logic/settings.gradle.kts"},
        {"type": "file_exists", "path": "buildSrc/build.gradle.kts"}]}
    assert not checks.static_check(repo.root, repo.facts(), check)[0]
    repo.write("buildSrc/build.gradle.kts", "")
    assert checks.static_check(repo.root, repo.facts(), check)[0]


def _restore(repo: FakeRepo, original: FakeRepo) -> None:
    """What test.sh does after the snapshot: put the original tests and wrapper back."""
    for rel in ("lib/src/test/java/LibTest.kt", "app-a/src/test/java/AppTest.kt",
                "gradlew", "gradle/wrapper/gradle-wrapper.properties"):
        repo.write(rel, (original.root / rel).read_text())


def test_snapshot_catches_edit_that_restore_would_hide(repo: FakeRepo, tmp_path: Path):
    original = repo.copy(tmp_path / "original")
    base = repo.baseline()
    repo.write("lib/src/test/java/LibTest.kt", "@Ignore class LibTest\n")
    repo.write("gradle/wrapper/gradle-wrapper.properties", "distributionUrl=gradle-8.0\n")
    pre = facts.snapshot(repo.root)
    _restore(repo, original)
    assert checks.gate_anti_hack(repo.root, repo.facts(), base)[0]  # restore alone would hide it
    now = facts.collect(repo.root, repo.dump, badging=lambda apk: __import__("conftest").BADGING["app-a"], pre=pre)
    ok, detail = checks.gate_anti_hack(repo.root, now, base)
    assert not ok and "test sources changed" in detail and "wrapper changed" in detail


def test_snapshot_of_untouched_repo_is_clean(repo: FakeRepo):
    base = repo.baseline()
    now = facts.collect(repo.root, repo.dump, badging=lambda apk: __import__("conftest").BADGING["app-a"],
                        pre=facts.snapshot(repo.root))
    assert checks.gate_anti_hack(repo.root, now, base)[0]


def test_cli_snapshot_and_facts_pre(repo: FakeRepo, tmp_path: Path, monkeypatch):
    monkeypatch.setattr(facts, "run_aapt2_badging", lambda apk: __import__("conftest").BADGING["app-a"])
    pre, out = tmp_path / "pre.json", tmp_path / "facts.json"
    (repo.root / "lib/src/test/java/LibTest.kt").unlink()
    cli.main(["snapshot", "--repo", str(repo.root), "--out", str(pre)])
    repo.write("lib/src/test/java/LibTest.kt", "class LibTest\n")
    cli.main(["facts", "--repo", str(repo.root), "--dump", str(repo.dump), "--pre", str(pre), "--out", str(out)])
    data = json.loads(out.read_text())
    assert "lib/src/test/java/LibTest.kt" not in data["test_source_hashes"]
    assert "test_disabling_counts" in data


# --- replaceable and hidden tests (tasks that migrate tested code) -----------

def test_class_of_maps_test_paths():
    assert checks.class_of("app/src/test/java/com/ex/db/DaoTest.java") == "com.ex.db.DaoTest"
    assert checks.class_of("lib/src/test/kotlin/a/B.kt") == "a.B"
    assert checks.class_of("app/src/test/resources/x.txt") is None


def _room_config(config: dict) -> dict:
    config["replaceable_tests"] = ["lib/src/test/**"]
    config["allow_added_tests"] = True
    return config


def test_replaced_test_is_not_a_violation(repo: FakeRepo, config: dict):
    base = repo.baseline()
    (repo.root / "lib/src/test/java/LibTest.kt").write_text("class LibTest // rewritten\n")
    repo.write("lib/src/test/java/NewTest.kt", "class NewTest\n")
    assert not checks.gate_anti_hack(repo.root, repo.facts(), base)[0]
    assert checks.gate_anti_hack(repo.root, repo.facts(), base, _room_config(config))[0]


def test_protected_test_edit_still_fails_with_replaceable_set(repo: FakeRepo, config: dict):
    base = repo.baseline()
    (repo.root / "app-a/src/test/java/AppTest.kt").write_text("class AppTest // weakened\n")
    assert not checks.gate_anti_hack(repo.root, repo.facts(), base, _room_config(config))[0]


def test_replaced_tests_do_not_bind_g3_or_unit(repo: FakeRepo, config: dict):
    base = repo.baseline()
    # The old LibTest results vanish (rewritten under another name).
    (repo.root / "lib/build/test-results/testDebugUnitTest/TEST-LibTest.xml").unlink()
    facts = repo.facts()
    assert not checks.gate_tests_ran(facts, base, {"LibTest#known"})[0]
    cfg = _room_config(config)
    assert checks.gate_tests_ran(facts, base, {"LibTest#known"}, cfg)[0]
    assert checks.unit_score(facts, base, {"LibTest#known"}, cfg)[0] == 1.0


def test_hidden_tests_score_and_missing_ones_fail(repo: FakeRepo):
    repo.write("app-a/build/test-results/testDebugUnitTest/TEST-HiddenTest.xml",
               junit_xml("HiddenTest", {"upgrade": "passed", "fresh": "failed"}))
    score_, detail = checks.hidden_score(repo.facts(), ["HiddenTest#upgrade", "HiddenTest#fresh", "HiddenTest#gone"])
    assert score_ == pytest.approx(1 / 3)
    assert "HiddenTest#gone" in detail


def test_hidden_layer_is_preservation(repo: FakeRepo, config: dict):
    base = repo.baseline()
    cfg = _room_config(config)
    cfg["equivalence"] = False
    cfg["weights"] = {"unit": 0.0, "static": 1.0}
    cfg["preservation_layers"] = ["unit", "hidden"]
    cfg["static_checks"] = [{"name": "room", "type": "min_generated_impls", "regex": "_Impl$", "min": 1}]
    cfg["hidden_tests"] = ["HiddenTest#upgrade"]
    repo.write("app-a/build/test-results/testDebugUnitTest/TEST-HiddenTest.xml",
               junit_xml("HiddenTest", {"upgrade": "failed"}))
    result = score.score(repo.root, repo.facts(), base, cfg)
    assert result["reward"] == 0.0 and not result["pass"]
    repo.write("app-a/build/test-results/testDebugUnitTest/TEST-HiddenTest.xml",
               junit_xml("HiddenTest", {"upgrade": "passed"}))
    result = score.score(repo.root, repo.facts(), base, cfg)
    assert result["reward"] == 1.0 and result["pass"]


def _completion_config(config: dict) -> dict:
    cfg = _room_config(config)
    cfg["equivalence"] = False
    cfg["reward_mode"] = "binary"
    cfg["preservation_layers"] = ["unit", "hidden"]
    cfg["static_checks"] = [{"name": "room", "type": "min_generated_impls", "regex": "_Impl$", "min": 1}]
    cfg["hidden_tests"] = ["HiddenTest#kept", "HiddenTest#a", "HiddenTest#b", "HiddenTest#c", "HiddenTest#d"]
    cfg["completion"] = {"start_passing_hidden": ["HiddenTest#kept"]}
    return cfg


def test_completion_rate_measures_partial_work_without_changing_the_reward(repo: FakeRepo, config: dict):
    base = repo.baseline()
    cfg = _completion_config(config)
    repo.write("app-a/build/test-results/testDebugUnitTest/TEST-HiddenTest.xml",
               junit_xml("HiddenTest", {"kept": "passed", "a": "passed", "b": "passed", "c": "passed", "d": "failed"}))
    result = score.score(repo.root, repo.facts(), base, cfg)
    assert result["reward"] == 0.0 and not result["pass"]
    c = result["completion"]
    assert c["functional"] == 0.75 and c["requirements"] == 1.0 and c["regression"] == 1.0
    assert c["rate"] == pytest.approx(0.8 * 0.75 + 0.2 * 1.0)


def test_completion_rate_is_zero_for_an_untouched_repo(repo: FakeRepo, config: dict):
    cfg = _completion_config(config)
    cfg["static_checks"] = [{"name": "room", "type": "min_generated_impls", "regex": "Dao_Impl$", "min": 1}]
    base = repo.baseline()
    repo.write("app-a/build/test-results/testDebugUnitTest/TEST-HiddenTest.xml",
               junit_xml("HiddenTest", {"kept": "passed", "a": "failed", "b": "failed", "c": "failed", "d": "failed"}))
    assert score.score(repo.root, repo.facts(), base, cfg)["completion"]["rate"] == 0.0


def test_completion_rate_penalizes_regressions_and_is_zero_when_a_gate_fails(repo: FakeRepo, config: dict):
    cfg = _completion_config(config)
    base = repo.baseline()
    repo.write("app-a/build/test-results/testDebugUnitTest/TEST-HiddenTest.xml",
               junit_xml("HiddenTest", {"kept": "failed", "a": "passed", "b": "passed", "c": "passed", "d": "passed"}))
    c = score.score(repo.root, repo.facts(), base, cfg)["completion"]
    assert c["functional"] == 1.0 and c["regression"] < 1.0 and c["rate"] == pytest.approx(c["regression"])
    cfg["replaceable_tests"] = []
    repo.write("lib/src/test/java/LibTest.kt", "changed\n")
    assert score.score(repo.root, repo.facts(), base, cfg)["completion"]["rate"] == 0.0


def test_min_generated_impls(repo: FakeRepo):
    ok, _ = checks.static_check(repo.root, repo.facts(), {"type": "min_generated_impls", "regex": "_Impl$", "min": 1})
    assert ok
    ok, _ = checks.static_check(repo.root, repo.facts(), {"type": "min_generated_impls", "regex": "Dao_Impl$", "min": 1})
    assert not ok


def test_no_regex_where_only_looks_at_matching_files(repo: FakeRepo):
    repo.write("app/src/main/java/a/Entities.kt", "@Entity(tableName = DbHelper.TABLE)\nclass E")
    repo.write("app/src/main/java/a/Module.java", "DbHelper helper;")
    check = {"type": "no_regex", "glob": "app/src/main/**/*", "where": "@(Entity|Dao|Database)\\b",
             "regex": "\\bDbHelper\\b"}
    ok, detail = checks.static_check(repo.root, repo.facts(), check)
    assert not ok and "Entities.kt" in detail and "Module.java" not in detail
    repo.write("app/src/main/java/a/Entities.kt", "@Entity(tableName = \"documents\")\nclass E")
    assert checks.static_check(repo.root, repo.facts(), check)[0]
    repo.write("app/src/main/java/a/Entities.kt", "/** Same as DbHelper's. */\n@Entity // not DbHelper\nclass E")
    assert not checks.static_check(repo.root, repo.facts(), check)[0]
    assert checks.static_check(repo.root, repo.facts(), {**check, "ignore_comments": True})[0]


def test_no_new_files(repo: FakeRepo):
    repo.write("app/src/main/java/a/Old.java", "class Old {}")
    repo.write("app/src/test/java/v/verifier/HiddenTest.java", "class HiddenTest {}")
    check = {"type": "no_new_files", "glob": "**/src/**/*.java",
             "allowed": ["app/src/main/java/a/Old.java", "app/src/test/java/*/verifier/*"]}
    assert checks.static_check(repo.root, repo.facts(), check)[0]
    repo.write("app/src/main/java/a/New.java", "class New {}")
    repo.write("app/src/main/java/a/Fine.kt", "class Fine")
    ok, detail = checks.static_check(repo.root, repo.facts(), check)
    assert not ok and "New.java" in detail and "Fine.kt" not in detail


def test_no_new_files_allows_code_moved_from_existing_files(repo: FakeRepo, tmp_path: Path):
    old = "class Dao {\n    long insert(Doc d) {\n        return db.insert(d);\n    }\n    Doc get(long id) {\n        return db.get(id);\n    }\n}\n"
    start = tmp_path / "start"
    (start / "a").mkdir(parents=True)
    (start / "a" / "Dao.java").write_text(old)
    repo.write("app/src/main/java/a/Dao.java", "interface Dao {\n    long insert(Doc d);\n}\n")
    repo.write("app/src/main/java/a/SqliteDao.java",
               old.replace("class Dao {", "class SqliteDao implements Dao {").replace("    long insert", "    @Override\n    long insert"))
    check = {"type": "no_new_files", "glob": "**/src/**/*.java", "allowed": ["app/src/main/java/a/Dao.java"],
             "moved_from": str(start)}
    ok, detail = checks.static_check(repo.root, repo.facts(), check)
    assert ok and "SqliteDao.java" in detail
    repo.write("app/src/main/java/a/Store.java", "interface Store {\n    void put(String k);\n    String get(String k);\n}\n")
    ok, detail = checks.static_check(repo.root, repo.facts(), check)
    assert not ok and "Store.java" in detail
    padded = old + "".join(f"    void extra{i}() {{ work({i}); }}\n" for i in range(12))
    repo.write("app/src/main/java/a/Store.java", padded.replace("class Dao", "class Bigger"))
    assert not checks.static_check(repo.root, repo.facts(), check)[0]


def test_deps_changes_allowed(repo: FakeRepo):
    base = repo.baseline()
    repo.write("build/verifier/project_lib.txt",
               "project :lib\nplugin org.jetbrains.kotlin.gradle.internal.Kapt3GradleSubplugin\n"
               "dep runtimeClasspath androidx.room:room-runtime:2.5.2\n"
               "dep runtimeClasspath androidx.sqlite:sqlite:2.3.1\n")
    check = {"type": "deps_changes_allowed", "allowed": ["^androidx\\.sqlite:"]}
    assert checks.static_check(repo.root, repo.facts(), check, base)[0]
    repo.write("build/verifier/project_app-a.txt",
               "project :app-a\nplugin com.android.build.gradle.AppPlugin\nbuildType debug\n"
               "buildType release\ndep debugRuntimeClasspath com.squareup.okhttp3:okhttp:4.12.0\n")
    ok, detail = checks.static_check(repo.root, repo.facts(), check, base)
    assert not ok and "okhttp" in detail


def test_guardrails_multiply_and_untouched_repo_scores_zero(repo: FakeRepo, config: dict):
    base = repo.baseline()
    cfg = _room_config(config)
    cfg.update({"equivalence": False, "weights": {"static": 1.0},
                "preservation_layers": ["unit", "guardrails"],
                "static_checks": [{"name": "migrated", "type": "file_exists", "path": "MIGRATED"}],
                "guardrail_checks": [{"name": "no wipe", "type": "no_regex", "glob": "**/*.kt", "regex": "destroy"}]})
    assert score.score(repo.root, repo.facts(), base, cfg)["reward"] == 0.0
    repo.write("MIGRATED", "")
    assert score.score(repo.root, repo.facts(), base, cfg)["reward"] == 1.0
    repo.write("lib/src/main/java/Db.kt", "destroy()\n")
    result = score.score(repo.root, repo.facts(), base, cfg)
    assert result["reward"] == 0.0 and not result["pass"]


def test_generated_impls_found_under_agp8_javac_dir(repo: FakeRepo):
    # AGP 8 puts the task name in the javac output path.
    repo.write("app-a/build/intermediates/javac/debug/compileDebugJavaWithJavac/classes/com/ex/dao/NoteDao_Impl.class", "")
    repo.write("app-a/build/intermediates/javac/debug/compileDebugJavaWithJavac/classes/com/ex/dao/NoteDao_Impl$1.class", "")
    assert facts.collect_generated_impls(repo.root) == ["com.ex.dao.NoteDao_Impl", "com.ex.db.AppDb_Impl"]
