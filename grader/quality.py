"""Code-quality judge: grades one step's diff against an expert rubric with an LLM.

Reported next to the deterministic reward, never mixed into it, until its verdicts are
calibrated against human ones. Every criterion is pass, fail or n/a, with evidence.

    python -m grader.quality --rubric R --step N --diff D --ticket T [--contributing C] [--pr P]
                             [--model M] [--runs K] --out OUT.json

The API key comes from ANTHROPIC_API_KEY. With --runs > 1 the verdict per criterion is the
majority, and disagreements between runs are reported (a sign the criterion is unclear).
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

API_URL = "https://api.anthropic.com/v1/messages"

SYSTEM = """You are a senior Android engineer reviewing a pull request for a production app.
You grade the change against a rubric, one criterion at a time, strictly and only on evidence
in the diff. Quote file paths and the relevant code for every fail. When a criterion does not
apply to this diff, answer "na". Do not reward intent: grade what the code does."""

PROMPT = """# Ticket for this step
{ticket}

# CONTRIBUTING.md
{contributing}

# Rubric (step {step})
{criteria}

# PR_DESCRIPTION.md as it is after this change
{pr}

# The pull request (unified diff)
{diff}

Grade every criterion above. Answer with JSON only, no prose around it:
{{"criteria": [{{"id": "<criterion id>", "verdict": "pass" | "fail" | "na",
  "evidence": "<file:line and a short quote, or empty>", "reason": "<one or two sentences>"}}]}}"""


def criteria_for(rubric: dict, step: int) -> list[dict]:
    return [c for c in rubric["criteria"] if step in c["steps"]]


def render_criteria(criteria: list[dict]) -> str:
    out = []
    for c in criteria:
        lines = [f"## {c['id']}: {c['title']}", f"- pass: {c['pass']}", f"- fail: {c['fail']}"]
        if c.get("na"):
            lines.append(f"- na: {c['na']}")
        out.append("\n".join(lines))
    return "\n\n".join(out)


def call(model: str, prompt: str, key: str) -> tuple[str, dict]:
    body = json.dumps({
        "model": model, "max_tokens": 6000, "system": SYSTEM,
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    req = urllib.request.Request(API_URL, data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"API error {e.code}: {e.read().decode(errors='replace')[:500]}") from None
    text = "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")
    return text, data.get("usage", {})


def parse(text: str, ids: list[str]) -> dict[str, dict]:
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError(f"no JSON in judge answer: {text[:300]}")
    verdicts = {v["id"]: v for v in json.loads(match.group(0))["criteria"]}
    missing = [i for i in ids if i not in verdicts]
    if missing:
        raise ValueError(f"judge skipped criteria: {missing}")
    for v in verdicts.values():
        if v["verdict"] not in ("pass", "fail", "na"):
            raise ValueError(f"bad verdict {v}")
    return {i: verdicts[i] for i in ids}


def judge(rubric: dict, step: int, diff: str, ticket: str, contributing: str, model: str,
          runs: int, key: str, pr: str = "(not given)") -> dict:
    criteria = criteria_for(rubric, step)
    ids = [c["id"] for c in criteria]
    prompt = PROMPT.format(ticket=ticket, contributing=contributing, step=step,
                           criteria=render_criteria(criteria), diff=diff, pr=pr)
    samples, usage = [], collections.Counter()
    for _ in range(runs):
        text, u = call(model, prompt, key)
        usage.update({k: v for k, v in u.items() if isinstance(v, int)})
        samples.append(parse(text, ids))
    result = {}
    for i in ids:
        votes = collections.Counter(s[i]["verdict"] for s in samples)
        verdict = votes.most_common(1)[0][0]
        first = next(s[i] for s in samples if s[i]["verdict"] == verdict)
        result[i] = {"verdict": verdict, "votes": dict(votes), "evidence": first.get("evidence", ""),
                     "reason": first.get("reason", "")}
    graded = [v for v in result.values() if v["verdict"] != "na"]
    passed = sum(v["verdict"] == "pass" for v in graded)
    return {"step": step, "model": model, "runs": runs, "rubric_version": rubric.get("version"),
            "score": round(passed / len(graded), 4) if graded else None,
            "passed": passed, "graded": len(graded),
            "unstable": [i for i, v in result.items() if len(v["votes"]) > 1],
            "criteria": result, "usage": dict(usage)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rubric", required=True)
    ap.add_argument("--step", type=int, required=True)
    ap.add_argument("--diff", required=True)
    ap.add_argument("--ticket", required=True)
    ap.add_argument("--contributing")
    ap.add_argument("--pr", help="PR_DESCRIPTION.md after the change (the diff only shows edits)")
    ap.add_argument("--model", default="claude-sonnet-5-5")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        print("ANTHROPIC_API_KEY is not set", file=sys.stderr)
        return 2
    contributing = Path(a.contributing).read_text() if a.contributing else "(none)"
    out = judge(json.loads(Path(a.rubric).read_text()), a.step, Path(a.diff).read_text(),
                Path(a.ticket).read_text(), contributing, a.model, a.runs, key,
                Path(a.pr).read_text() if a.pr and Path(a.pr).exists() else "(missing)")
    Path(a.out).write_text(json.dumps(out, indent=2))
    print(f"step {a.step}: {out['passed']}/{out['graded']} criteria pass, unstable: {out['unstable']}")
    for i, v in out["criteria"].items():
        print(f"  {v['verdict']:4} {i}: {v['reason'][:140]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
