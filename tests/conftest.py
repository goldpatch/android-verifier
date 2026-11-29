"""Fake built repos: just the files the grader reads, no Gradle needed."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from grader import checks, facts

MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="{pkg}">
  <uses-permission android:name="android.permission.CAMERA"/>
  <uses-permission android:name="android.permission.INTERNET"/>
  <application android:label="App"/>
</manifest>
"""

BADGING = {
    "app-a": "package: name='com.example.a' versionCode='42' versionName='1.0-main'\n"
             "sdkVersion:'23'\ntargetSdkVersion:'34'\n"
             "uses-permission: name='android.permission.CAMERA'\n"
             "uses-permission: name='android.permission.INTERNET'\n",
}


def junit_xml(cls: str, cases: dict[str, str]) -> str:
    body = []
    for name, status in cases.items():
        inner = {"passed": "", "failed": "<failure message='boom'/>", "skipped": "<skipped/>"}[status]
        body.append(f'<testcase name="{name}" classname="{cls}" time="0.01">{inner}</testcase>')
    return (f'<?xml version="1.0"?><testsuite name="{cls}" tests="{len(cases)}">'
            + "".join(body) + "</testsuite>")


class FakeRepo:
    """A repo after the build ran: sources, reports, outputs, dump files."""

    def __init__(self, root: Path):
        self.root = root
        self.dump = root / "build" / "verifier"

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def build_default(self) -> "FakeRepo":
        self.write("settings.gradle", "include ':app-a', ':lib'\n")
        self.write("app-a/build.gradle", "apply plugin: 'com.android.application'\n")
        self.write("lib/build.gradle", "apply plugin: 'kotlin-kapt'\n")
        self.write("gradlew", "#!/bin/sh\n")
        self.write("gradle/wrapper/gradle-wrapper.properties", "distributionUrl=gradle-7.5\n")
        self.write("lib/src/test/java/LibTest.kt", "class LibTest\n")
        self.write("app-a/src/test/java/AppTest.kt", "class AppTest\n")
        self.write("lib/build/test-results/testDebugUnitTest/TEST-LibTest.xml",
                   junit_xml("LibTest", {"a": "passed", "b": "passed", "known": "failed"}))
        self.write("app-a/build/test-results/testDebugUnitTest/TEST-AppTest.xml",
                   junit_xml("AppTest", {"c": "passed"}))
        self.write("app-a/build/outputs/apk/debug/app-a-1.0-debug.apk", "apk")
        self.write("app-a/build/intermediates/merged_manifest/debug/AndroidManifest.xml",
                   MANIFEST.format(pkg="com.example.a"))
        self.write("lib/build/intermediates/javac/debug/classes/com/ex/db/AppDb_Impl.class", "")
        self.write("build/verifier/project_app-a.txt",
                   "project :app-a\nplugin com.android.build.gradle.AppPlugin\nbuildType debug\n"
                   "buildType release\ndep debugRuntimeClasspath com.squareup.okhttp3:okhttp:4.11.0\n")
        self.write("build/verifier/project_lib.txt",
                   "project :lib\nplugin org.jetbrains.kotlin.gradle.internal.Kapt3GradleSubplugin\n"
                   "dep runtimeClasspath androidx.room:room-runtime:2.5.2\n")
        return self

    def facts(self) -> dict:
        return facts.collect(self.root, self.dump, badging=lambda apk: BADGING[apk.parts[-6]])

    def baseline(self) -> dict:
        data = self.facts()
        data["test_disabling_counts"] = checks.count_test_disabling(self.root)
        return data

    def copy(self, dest: Path) -> "FakeRepo":
        shutil.copytree(self.root, dest)
        return FakeRepo(dest)


@pytest.fixture
def repo(tmp_path: Path) -> FakeRepo:
    return FakeRepo(tmp_path / "repo").build_default()


CONFIG = {
    "weights": {"unit": 0.35, "static": 0.25, "equivalence": 0.25, "instrumentation": 0.30, "visual": 0.10},
    "known_failures": ["LibTest#known"],
    "preservation_layers": ["unit", "equivalence"],
    "static_checks": [
        {"name": "no groovy", "type": "no_files", "glob": "**/*.gradle"},
        {"name": "catalog", "type": "file_exists", "path": "gradle/libs.versions.toml"},
        {"name": "no kapt", "type": "plugin_absent_everywhere", "plugin": "Kapt3"},
    ],
}


@pytest.fixture
def config() -> dict:
    return json.loads(json.dumps(CONFIG))


def migrate(r: FakeRepo) -> FakeRepo:
    """What a correct migration looks like to the grader."""
    for rel in ("settings.gradle", "app-a/build.gradle", "lib/build.gradle"):
        (r.root / rel).unlink()
        r.write(rel + ".kts", "plugins { }\n")
    r.write("gradle/libs.versions.toml", "[versions]\n")
    r.write("build/verifier/project_lib.txt",
            "project :lib\nplugin com.google.devtools.ksp.gradle.KspGradleSubplugin\n"
            "dep runtimeClasspath androidx.room:room-runtime:2.5.2\n")
    return r
