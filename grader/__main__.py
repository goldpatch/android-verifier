"""CLI.

  python -m grader snapshot --repo R --out pre.json   # before restoring tests/wrapper
  python -m grader facts    --repo R --dump D [--pre pre.json] --out facts.json
  python -m grader baseline --repo R --facts facts.json --out baseline.json
  python -m grader score    --repo R --facts facts.json --baseline baseline.json
                            --config grader.json [--log build.log] [--out-dir /logs/verifier]
  python -m grader init-script        # print the verifier init script path
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import checks, facts as facts_mod, score as score_mod


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="grader")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("snapshot")
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("facts")
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--dump", type=Path, required=True)
    p.add_argument("--pre", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("baseline")
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--facts", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("score")
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--facts", type=Path, required=True)
    p.add_argument("--baseline", type=Path, required=True)
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--log", type=Path)
    p.add_argument("--out-dir", type=Path, default=Path("/logs/verifier"))
    p.add_argument("--mode", default="jvm", choices=["jvm", "full"])
    sub.add_parser("init-script")
    args = parser.parse_args(argv)

    if args.cmd == "init-script":
        print(Path(__file__).parent / "gradle" / "verifier.init.gradle")
    elif args.cmd == "snapshot":
        args.out.write_text(json.dumps(facts_mod.snapshot(args.repo), indent=1))
    elif args.cmd == "facts":
        pre = json.loads(args.pre.read_text()) if args.pre else None
        args.out.write_text(json.dumps(facts_mod.collect(args.repo, args.dump, pre=pre), indent=1))
    elif args.cmd == "baseline":
        data = json.loads(args.facts.read_text())
        data["test_disabling_counts"] = checks.count_test_disabling(args.repo)
        args.out.write_text(json.dumps(data, indent=1))
    elif args.cmd == "score":
        result = score_mod.score(
            args.repo,
            json.loads(args.facts.read_text()),
            json.loads(args.baseline.read_text()),
            json.loads(args.config.read_text()),
            args.log.read_text(errors="replace") if args.log and args.log.exists() else "",
            args.mode,
        )
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "details.json").write_text(json.dumps(result, indent=1))
        # Harbor reads numeric metrics from reward.json.
        reward = result["reward"]
        (args.out_dir / "reward.json").write_text(json.dumps({
            "reward": 0.0 if reward is None else reward,
            "pass": int(result["pass"]),
            "infra_error": int(result["infra_error"]),
            **({"completion_rate": result["completion"]["rate"]} if "completion" in result else {}),
        }))
        (args.out_dir / "reward.txt").write_text(f"{0.0 if reward is None else reward}\n")
        print(json.dumps({k: result[k] for k in ("reward", "pass", "infra_error")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
