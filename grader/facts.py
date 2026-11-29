"""Collect facts about a built repo: what the build produced, not how.

Facts from the original repo form the baseline; facts from the agent's repo
are compared against it for equivalence.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable

from . import junit

ANDROID_NS = "{http://schemas.android.com/apk/res/android}"
TEST_SOURCE_DIRS = ("src/test", "src/androidTest", "src/sharedTest", "src/testFixtures")
WRAPPER_FILES = ("gradlew", "gradlew.bat", "gradle/wrapper/gradle-wrapper.jar",
                 "gradle/wrapper/gradle-wrapper.properties")
SKIP_DIRS = {"build", ".gradle", ".git", ".idea"}


def default_aapt2() -> str:
    sdk = Path(os.environ.get("ANDROID_HOME", "/opt/android-sdk"))
    candidates = sorted(sdk.glob("build-tools/*/aapt2"))
    return str(candidates[-1]) if candidates else "aapt2"


def run_aapt2_badging(apk: Path) -> str:
    return subprocess.run([default_aapt2(), "dump", "badging", str(apk)],
                          check=True, capture_output=True, text=True).stdout


def parse_badging(text: str) -> dict:
    out: dict = {"permissions": []}
    for line in text.splitlines():
        if line.startswith("package:"):
            for key in ("name", "versionCode", "versionName"):
                m = re.search(rf"{key}='([^']*)'", line)
                out[key] = m.group(1) if m else None
        elif line.startswith(("sdkVersion:", "minSdkVersion:")):  # aapt2 >= 34 prints minSdkVersion
            out["minSdk"] = line.split("'")[1]
        elif line.startswith("targetSdkVersion:"):
            out["targetSdk"] = line.split("'")[1]
        elif line.startswith("uses-permission:"):
            m = re.search(r"name='([^']*)'", line)
            if m:
                out["permissions"].append(m.group(1))
    out["permissions"] = sorted(set(out["permissions"]))
    return out


def module_dir_name(path: Path, repo: Path) -> str:
    parts = path.relative_to(repo).parts
    return ":" + ":".join(parts[:parts.index("build")])


def collect_badging(repo: Path, badging: Callable[[Path], str]) -> dict[str, dict]:
    result = {}
    for apk in sorted(repo.glob("**/build/outputs/apk/debug/*.apk")):
        result[module_dir_name(apk, repo)] = parse_badging(badging(apk))
    return result


def canonical_manifest(path: Path) -> list[str]:
    """Order-independent manifest summary: one line per element with sorted attributes."""
    lines = []

    def walk(el: ET.Element, prefix: str) -> None:
        attrs = ",".join(f"{k.replace(ANDROID_NS, 'android:')}={v}" for k, v in sorted(el.attrib.items()))
        here = f"{prefix}/{el.tag}[{attrs}]"
        lines.append(here)
        for child in el:
            walk(child, here)

    walk(ET.parse(path).getroot(), "")
    return sorted(lines)


def collect_manifests(repo: Path) -> dict[str, list[str]]:
    result = {}
    patterns = ("**/build/intermediates/merged_manifest/debug/AndroidManifest.xml",
                "**/build/intermediates/merged_manifests/debug/AndroidManifest.xml")
    for pattern in patterns:
        for path in sorted(repo.glob(pattern)):
            result.setdefault(module_dir_name(path, repo), canonical_manifest(path))
    return result


def parse_dumps(dump_dir: Path) -> dict[str, dict]:
    """Read verifierDump output written by verifier.init.gradle."""
    projects = {}
    for path in sorted(dump_dir.glob("project*.txt")):
        info: dict = {"plugins": [], "buildTypes": [], "flavors": [], "deps": {}}
        name = None
        for line in path.read_text().splitlines():
            kind, _, rest = line.partition(" ")
            if kind == "project":
                name = rest
            elif kind == "plugin":
                info["plugins"].append(rest)
            elif kind == "buildType":
                info["buildTypes"].append(rest)
            elif kind == "flavor":
                info["flavors"].append(rest)
            elif kind == "dep":
                conf, _, coord = rest.partition(" ")
                info["deps"].setdefault(conf, []).append(coord)
        for conf in info["deps"]:
            info["deps"][conf] = sorted(set(info["deps"][conf]))
        if name:
            projects[name] = info
    return projects


def collect_generated_impls(repo: Path) -> list[str]:
    """Room (and other annotation-processor) *_Impl classes, by FQ name."""
    names = set()
    # AGP 7 writes javac output to javac/debug/classes; AGP 8 adds the task name in between.
    for base in ("**/build/intermediates/javac/debug/classes",
                 "**/build/intermediates/javac/debug/compileDebugJavaWithJavac/classes",
                 "**/build/tmp/kotlin-classes/debug"):
        for root in repo.glob(base):
            for cls in root.glob("**/*_Impl.class"):
                names.add(".".join(cls.relative_to(root).with_suffix("").parts))
    return sorted(names)


def iter_files(repo: Path):
    for dirpath, dirnames, filenames in os.walk(repo):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for f in filenames:
            yield Path(dirpath) / f


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hash_test_sources(repo: Path) -> dict[str, str]:
    hashes = {}
    for path in iter_files(repo):
        rel = path.relative_to(repo).as_posix()
        if any(f"/{d}/" in f"/{rel}" for d in TEST_SOURCE_DIRS):
            hashes[rel] = sha256(path)
    return dict(sorted(hashes.items()))


def hash_wrapper(repo: Path) -> dict[str, str]:
    return {f: sha256(repo / f) for f in WRAPPER_FILES if (repo / f).exists()}


def snapshot(repo: Path) -> dict:
    """What the agent left, taken before the verifier restores the original
    wrapper and test sources. The anti-hack gate judges this, not the restored tree."""
    from .checks import count_test_disabling
    return {
        "test_source_hashes": hash_test_sources(repo),
        # The agent's text of every test source, so the gate can tell added tests from edits.
        "test_source_texts": {f: (repo / f).read_text(errors="replace") for f in hash_test_sources(repo)},
        "wrapper_hashes": hash_wrapper(repo),
        "test_disabling_counts": count_test_disabling(repo),
    }


def collect(repo: Path, dump_dir: Path, badging: Callable[[Path], str] | None = None,
            pre: dict | None = None) -> dict:
    data = _collect(repo, dump_dir, badging or run_aapt2_badging)
    if pre is not None:
        data.update(pre)
    return data


def _collect(repo: Path, dump_dir: Path, badging: Callable[[Path], str]) -> dict:
    return {
        "badging": collect_badging(repo, badging),
        "manifests": collect_manifests(repo),
        "projects": parse_dumps(dump_dir),
        "generated_impls": collect_generated_impls(repo),
        "tests": junit.to_json(junit.parse_reports(repo)),
        "test_source_hashes": hash_test_sources(repo),
        "wrapper_hashes": hash_wrapper(repo),
    }
