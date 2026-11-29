#!/usr/bin/env bash
# Grade a repo with a task's built verifier image, as the harness would: only /app carried
# over, no network (the image's warm Gradle cache must be enough), test.sh from the image.
#   grade_image.sh <task-id> <repo-dir> <out-dir>
set -uo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
tasks_dir=${TASKS_DIR:-$root/tasks}
task=$1; repo=$(cd "$2" && pwd); out=$3
mkdir -p "$out"; out=$(cd "$out" && pwd)
image=$(awk '/^\[verifier.environment\]/ {s=1} s && /^docker_image/ {gsub(/.*= *"|"$/, ""); print; exit}' "$tasks_dir/$task/task.toml")
start=$(date +%s)
docker run --rm --network none -m "${VERIFIER_MEM:-14g}" --cpus "${VERIFIER_CPUS:-4}" \
  -v "$repo":/app -v "$out":/logs/verifier "$image" bash /tests/test.sh
echo "elapsed=$(( $(date +%s)-start ))s image=$image"
