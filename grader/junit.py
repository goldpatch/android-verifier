"""Parse JUnit XML reports into per-module, per-test results.

Exit codes are never trusted; this is the source of truth for which tests ran.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

PASSED, FAILED, SKIPPED = "passed", "failed", "skipped"


@dataclass
class ModuleResults:
    tests: dict[str, str] = field(default_factory=dict)  # test id -> status

    @property
    def executed(self) -> int:
        return sum(1 for s in self.tests.values() if s != SKIPPED)

    @property
    def passed(self) -> set[str]:
        return {t for t, s in self.tests.items() if s == PASSED}


def module_of(report: Path, repo: Path) -> str:
    """Gradle project path for a report under <module>/build/test-results/."""
    parts = report.relative_to(repo).parts
    idx = parts.index("build")
    return ":" + ":".join(parts[:idx]) if idx else ":"


def parse_reports(repo: Path) -> dict[str, ModuleResults]:
    results: dict[str, ModuleResults] = {}
    for report in sorted(repo.glob("**/build/test-results/**/TEST-*.xml")):
        module = results.setdefault(module_of(report, repo), ModuleResults())
        try:
            root = ET.parse(report).getroot()
        except ET.ParseError:
            continue  # truncated report: its tests count as not executed
        for case in root.iter("testcase"):
            test_id = f"{case.get('classname')}#{case.get('name')}"
            if case.find("failure") is not None or case.find("error") is not None:
                status = FAILED
            elif case.find("skipped") is not None:
                status = SKIPPED
            else:
                status = PASSED
            # A test seen in several reports (e.g. reruns) keeps its worst status.
            if module.tests.get(test_id) != FAILED:
                module.tests[test_id] = status
    return results


def to_json(results: dict[str, ModuleResults]) -> dict[str, dict[str, str]]:
    return {m: dict(sorted(r.tests.items())) for m, r in sorted(results.items())}


def from_json(data: dict[str, dict[str, str]]) -> dict[str, ModuleResults]:
    return {m: ModuleResults(dict(tests)) for m, tests in data.items()}
