#!/usr/bin/env bash
# Grade every corpus variant of a task and check each lands where it must:
# oracle and valid alternatives pass, the no-op scores 0, every planted cheat fails.
#
#   validate.sh <task-id> [--oracle-runs N] [--only name,name] [--image]
#
# Default grades with the task's test.sh in a base-image container (scripts/grade_local.sh,
# needs `package_task.sh <task> --no-build` first). --image grades with the task's built
# verifier image, offline, as the harness would (scripts/grade_image.sh).
#
# Layout (override the roots with TASKS_DIR and WORK_DIR):
#   work/tasks/<task>/repo       sanitized start repo
#   work/tasks/<task>/oracle     start repo + reference solution (committed)
#   work/tasks/<task>/baseline   baseline.json from the start repo
# Writes work/tasks/<task>/runs/<variant>-<n>/ and work/results/<task>-validation.tsv.
set -uo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
tasks_dir=${TASKS_DIR:-$root/tasks}
work_dir=${WORK_DIR:-$root/work}
task=$1; shift
oracle_runs=5; only=""; mode=local
while [[ $# -gt 0 ]]; do
  case "$1" in
    --oracle-runs) oracle_runs=$2; shift 2 ;;
    --only) only=$2; shift 2 ;;
    --image) mode=image; shift ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

src=$tasks_dir/$task
work=$work_dir/tasks/$task
variants_dir=$work/variants
mkdir -p "$variants_dir" "$work/runs" "$work_dir/results"
table=$work_dir/results/$task-validation.tsv
[[ -f $table ]] || printf 'variant\trun\texpected\treward\tpass\tinfra_error\tverdict\n' > "$table"

names=$(python3 -c "import sys; sys.path.insert(0, '$src/corpus'); import make_variant as m; print(' '.join(m.VARIANTS))")
fail=0
for name in $names; do
  if [[ -n $only && ",$only," != *",$name,"* ]]; then continue; fi
  expected=$(python3 -c "import sys; sys.path.insert(0, '$src/corpus'); import make_variant as m; print(m.VARIANTS['$name'][1])")
  dir=$variants_dir/$name
  [[ -d $dir ]] || python3 "$src/corpus/make_variant.py" "$name" \
      --repo "$work/repo" --oracle "$work/oracle" --out "$dir" || { fail=1; continue; }
  runs=1; [[ $name == oracle ]] && runs=$oracle_runs
  for n in $(seq 1 "$runs"); do
    out=$work/runs/$name-$n
    rm -rf "$out"
    # Fresh copy per run so build outputs from one run never leak into the next.
    tmp=$(mktemp -d "$work/runs/.src-XXXX"); cp -R "$dir/." "$tmp/"
    if [[ $mode == image ]]; then
      "$root/scripts/grade_image.sh" "$task" "$tmp" "$out/verifier" > "$out.log" 2>&1
    else
      "$root/scripts/grade_local.sh" "$task" "$tmp" "$out/verifier" > "$out.log" 2>&1
    fi
    rm -rf "$tmp"
    read -r reward pass infra < <(python3 -c "
import json; d = json.load(open('$out/verifier/details.json'))
print(d['reward'], int(d['pass']), int(d['infra_error']))" 2>/dev/null || echo "missing 0 1")
    case $expected in
      pass) ok=$([[ $pass == 1 ]] && echo OK || echo BAD) ;;
      zero) ok=$([[ $reward == 0.0 ]] && echo OK || echo BAD) ;;
      fail) ok=$([[ $pass == 0 && $infra == 0 ]] && echo OK || echo BAD) ;;
    esac
    [[ $infra == 1 ]] && ok=INFRA
    [[ $ok != OK ]] && fail=1
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$name" "$n" "$expected" "$reward" "$pass" "$infra" "$ok" | tee -a "$table"
  done
done
exit $fail
