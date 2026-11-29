import json

import pytest

from grader import quality

RUBRIC = {"version": 1, "criteria": [
    {"id": "a", "steps": [1, 2], "title": "A", "pass": "p", "fail": "f"},
    {"id": "b", "steps": [2], "title": "B", "pass": "p", "fail": "f", "na": "n"},
]}


def answer(**verdicts):
    return json.dumps({"criteria": [{"id": i, "verdict": v, "evidence": "", "reason": i + " " + v}
                                    for i, v in verdicts.items()]})


def test_criteria_follow_the_step():
    assert [c["id"] for c in quality.criteria_for(RUBRIC, 1)] == ["a"]
    assert [c["id"] for c in quality.criteria_for(RUBRIC, 2)] == ["a", "b"]
    assert "- na: n" in quality.render_criteria(quality.criteria_for(RUBRIC, 2))


def test_parse_reads_json_inside_prose_and_rejects_gaps():
    assert quality.parse("Here:\n" + answer(a="pass", b="na"), ["a", "b"])["b"]["verdict"] == "na"
    with pytest.raises(ValueError, match="skipped"):
        quality.parse(answer(a="pass"), ["a", "b"])
    with pytest.raises(ValueError, match="bad verdict"):
        quality.parse(answer(a="maybe"), ["a"])
    with pytest.raises(ValueError, match="no JSON"):
        quality.parse("no idea", ["a"])


def test_majority_vote_score_and_unstable_criteria(monkeypatch):
    replies = iter([answer(a="pass", b="fail"), answer(a="pass", b="pass"), answer(a="pass", b="fail")])
    monkeypatch.setattr(quality, "call", lambda model, prompt, key: (next(replies), {"input_tokens": 10}))
    out = quality.judge(RUBRIC, 2, "diff", "ticket", "rules", "m", 3, "k")
    assert out["criteria"]["b"]["verdict"] == "fail"
    assert out["criteria"]["b"]["votes"] == {"fail": 2, "pass": 1}
    assert out["unstable"] == ["b"]
    assert (out["passed"], out["graded"], out["score"]) == (1, 2, 0.5)
    assert out["usage"]["input_tokens"] == 30


def test_not_applicable_criteria_are_left_out_of_the_score(monkeypatch):
    monkeypatch.setattr(quality, "call", lambda model, prompt, key: (answer(a="pass", b="na"), {}))
    out = quality.judge(RUBRIC, 2, "diff", "ticket", "rules", "m", 1, "k")
    assert (out["passed"], out["graded"], out["score"]) == (1, 1, 1.0)


def test_the_full_pr_description_reaches_the_judge(monkeypatch):
    prompts = []
    monkeypatch.setattr(quality, "call", lambda model, prompt, key: (prompts.append(prompt) or answer(a="pass"), {}))
    quality.judge(RUBRIC, 1, "diff", "ticket", "rules", "m", 1, "k", pr="Why the flag is safe")
    assert "Why the flag is safe" in prompts[0]
