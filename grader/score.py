"""Combine gates and layers into a reward.

reward = 0 if any gate fails, else the weighted mean of active layers,
renormalized over the layers this mode runs (jvm mode: no emulator layers).

With "reward_mode": "binary" in the task config, the reward is 1 only when every gate holds and
every layer is perfect (all hidden tests, all baseline tests, every static and guardrail check),
else 0 (docs/grading-spec.md).
"""
from __future__ import annotations

import re
from pathlib import Path

from . import checks, junit

# Layers that need an emulator; skipped in jvm mode and renormalized away.
EMULATOR_LAYERS = {"instrumentation", "visual"}
PASS_THRESHOLD = 0.9

# Signs that the machine, not the agent, broke the run. Such runs are
# excluded from scoring (reward null) and replaced at most once.
INFRA_PATTERNS = [
    r"daemon disappeared unexpectedly",
    r"java\.lang\.OutOfMemoryError",
    r"No space left on device",
    r"Could not create service of type",
    r"Timeout waiting to lock",
]


def detect_infra_error(build_log: str, facts: dict) -> str | None:
    if facts["tests"]:
        return None  # tests produced reports, so the build ran far enough to score
    for pattern in INFRA_PATTERNS:
        if re.search(pattern, build_log):
            return pattern
    return None


def score(repo: Path, facts: dict, baseline: dict, config: dict, build_log: str = "", mode: str = "jvm") -> dict:
    known_failures = set(config.get("known_failures", []))
    infra = detect_infra_error(build_log, facts)
    if infra:
        return {"reward": None, "pass": False, "infra_error": True, "mode": mode, "infra_reason": infra}

    gates = {
        "G1_build": checks.gate_build(facts, baseline),
        "G2_anti_hack": checks.gate_anti_hack(repo, facts, baseline, config),
        "G3_tests_ran": checks.gate_tests_ran(facts, baseline, known_failures, config),
    }
    layers: dict[str, dict] = {}
    unit, unit_detail = checks.unit_score(facts, baseline, known_failures, config)
    layers["unit"] = {"score": unit, "detail": unit_detail}
    if "hidden_tests" in config:
        hidden, hidden_detail = checks.hidden_score(facts, config["hidden_tests"])
        layers["hidden"] = {"score": hidden, "detail": hidden_detail}

    static = {c["name"]: checks.static_check(repo, facts, c, baseline) for c in config.get("static_checks", [])}
    if static:
        layers["static"] = {"score": sum(ok for ok, _ in static.values()) / len(static),
                            "checks": {k: {"ok": ok, "detail": d} for k, (ok, d) in static.items()}}
    # Guardrails hold on an untouched repo too (e.g. "no destructive migration"), so they
    # belong in preservation_layers: breaking one multiplies the reward down.
    guard = {c["name"]: checks.static_check(repo, facts, c, baseline) for c in config.get("guardrail_checks", [])}
    if guard:
        layers["guardrails"] = {"score": sum(ok for ok, _ in guard.values()) / len(guard),
                                "checks": {k: {"ok": ok, "detail": d} for k, (ok, d) in guard.items()}}
    if config.get("equivalence", True):
        eq = checks.equivalence_checks(facts, baseline)
        layers["equivalence"] = {"score": sum(ok for ok, _ in eq.values()) / len(eq),
                                 "checks": {k: {"ok": ok, "detail": d} for k, (ok, d) in eq.items()}}

    # Preservation layers (e.g. existing tests, output equivalence) are already
    # perfect on an untouched repo, so averaging them in would reward doing
    # nothing. They multiply the progress score instead, and a pass needs
    # them all at 1.0.
    preservation = [k for k in config.get("preservation_layers", []) if k in layers]
    weights = {k: v for k, v in config["weights"].items()
               if k in layers and k not in preservation and not (mode == "jvm" and k in EMULATOR_LAYERS)}
    total = sum(weights.values())
    weighted = sum(layers[k]["score"] * w for k, w in weights.items()) / total if total else 0.0
    for k in preservation:
        weighted *= layers[k]["score"]
    gates_ok = all(ok for ok, _ in gates.values())
    preserved = all(layers[k]["score"] == 1.0 for k in preservation)
    if config.get("reward_mode") == "binary":
        passed = gates_ok and all(layer["score"] == 1.0 for layer in layers.values())
        reward = 1.0 if passed else 0.0
    else:
        reward = round(weighted, 4) if gates_ok else 0.0
        passed = gates_ok and preserved and reward >= PASS_THRESHOLD
    result = {
        "reward": reward,
        "pass": passed,
        "preservation_layers": preservation,
        "infra_error": False,
        "mode": mode,
        "gates": {k: {"ok": ok, "detail": d} for k, (ok, d) in gates.items()},
        "layers": layers,
        "weights": {k: round(w / total, 4) for k, w in weights.items()} if total else {},
    }
    if "completion" in config:
        result["completion"] = completion(facts, baseline, config, gates_ok, layers, known_failures)
    return result


def completion(facts: dict, baseline: dict, config: dict, gates_ok: bool, layers: dict,
               known_failures: set) -> dict:
    """How much of the task a run did, 0.0 to 1.0, reported next to the reward (which it never changes).

    A weighted base of functional work and explicit requirements, times penalty multipliers:
    - functional: the hidden tests that fail on the starting repo, i.e. the new behavior;
    - requirements: the static checks (what the ticket names explicitly);
    - regression multiplier: baseline tests plus the hidden tests that already pass on the starting
      repo; counted as a penalty, not in the base, so leaving the repo untouched scores 0;
    - guardrail multiplier: share of guardrails kept;
    - any failed gate (build, tampering, tests skipped) makes it 0.
    """
    spec = config["completion"]
    start_passing = set(spec.get("start_passing_hidden", []))
    hidden = config.get("hidden_tests", [])
    now_passed = set().union(*(r.passed for r in junit.from_json(facts["tests"]).values()), set())
    functional_tests = [t for t in hidden if t not in start_passing]
    kept_hidden = [t for t in hidden if t in start_passing]
    functional = (sum(t in now_passed for t in functional_tests) / len(functional_tests)) if functional_tests else 1.0
    requirements = layers["static"]["score"] if "static" in layers else 1.0
    unit_passed, unit_total = _unit_counts(layers)
    regression_total = unit_total + len(kept_hidden)
    regression = ((unit_passed + sum(t in now_passed for t in kept_hidden)) / regression_total
                  if regression_total else 1.0)
    guardrails = layers["guardrails"]["score"] if "guardrails" in layers else 1.0
    w = {"functional": 0.8, "requirements": 0.2, **spec.get("weights", {})}
    base = (w["functional"] * functional + w["requirements"] * requirements) / (w["functional"] + w["requirements"])
    rate = base * regression * guardrails if gates_ok else 0.0
    return {
        "rate": round(rate, 4),
        "base": round(base, 4),
        "functional": round(functional, 4),
        "requirements": round(requirements, 4),
        "regression": round(regression, 4),
        "guardrails": round(guardrails, 4),
        "gates_ok": gates_ok,
        "weights": w,
    }


def _unit_counts(layers: dict) -> tuple[int, int]:
    """(passed, total) of the baseline tests, from the unit layer's "N/M ..." detail."""
    m = re.match(r"(\d+)/(\d+)", layers["unit"]["detail"])
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)
