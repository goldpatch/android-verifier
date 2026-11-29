#!/usr/bin/env bash
# Build a task's work directory from its sources: the single-commit start repo, the oracle
# (start repo + reference solution, committed) and the baseline facts of the start repo.
#
#   prepare_task.sh <task-id> [--canary <guid>] [--skip-baseline]
#
# Reads  tasks/<task>/start/            the start repo's files (no .git)
#        tasks/<task>/solution/solve.sh  applies the reference solution to $APP_DIR
# Writes work/tasks/<task>/repo, work/tasks/<task>/oracle, work/tasks/<task>/baseline/
# Override the roots with TASKS_DIR and WORK_DIR. The baseline step needs Docker.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
tasks_dir=${TASKS_DIR:-$root/tasks}
work_dir=${WORK_DIR:-$root/work}
task=$1; shift
canary=""; baseline=1
while [[ $# -gt 0 ]]; do
  case "$1" in
    --canary) canary=$2; shift 2 ;;
    --skip-baseline) baseline=0; shift ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done
[[ -n $canary ]] || canary=$(python3 -c "import uuid; print(uuid.uuid4())")

src=$tasks_dir/$task
work=$work_dir/tasks/$task
[[ -d $src/start ]] || { echo "no start/ in $src" >&2; exit 1; }
[[ -e $work/repo ]] && { echo "refusing to overwrite $work/repo" >&2; exit 1; }
mkdir -p "$work"

# 1. A throwaway git repo of the start files, then the sanitized single-commit copy.
tmp=$(mktemp -d)
cp -R "$src/start/." "$tmp/"
git -C "$tmp" init -q -b main
git -C "$tmp" add -A
git -C "$tmp" -c user.name=tmp -c user.email=tmp@example.invalid -c commit.gpgsign=false commit -q -m tmp
"$root/scripts/sanitize_repo.sh" --src "$tmp" --rev HEAD --out "$work/repo" --canary "$canary"
rm -rf "$tmp"

# 2. The oracle: start repo plus the reference solution, as one commit.
git clone -q "$work/repo" "$work/oracle"
git -C "$work/oracle" remote remove origin
APP_DIR=$work/oracle bash "$src/solution/solve.sh"
export GIT_AUTHOR_NAME=task-author GIT_AUTHOR_EMAIL=tasks@example.invalid
export GIT_COMMITTER_NAME=$GIT_AUTHOR_NAME GIT_COMMITTER_EMAIL=$GIT_AUTHOR_EMAIL
export GIT_AUTHOR_DATE="2000-01-01T00:00:00Z" GIT_COMMITTER_DATE="2000-01-01T00:00:00Z"
git -C "$work/oracle" add -A
git -C "$work/oracle" -c commit.gpgsign=false commit -q -m "Reference solution"
echo "oracle: $(git -C "$work/oracle" diff --stat HEAD~1 | tail -1)"

# 3. Baseline facts of the start repo (what passes before any change).
[[ $baseline == 1 ]] || exit 0
"$root/scripts/baseline.sh" "$work/repo" "$work/baseline"
