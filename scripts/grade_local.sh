#!/usr/bin/env bash
# Grade a repo with a task's verifier script (test.sh) in a base-image container. Dev loop.
#   grade_local.sh <task-id> <repo-dir> <out-dir>
# Needs work/build/<task>/verifier from `package_task.sh <task> --no-build`.
# Uses shared Gradle and Maven (Robolectric jars) cache volumes and public networking, so it is faster than the real
# verifier image but does not prove the image's warm cache is complete; use grade_image.sh for that.
set -uo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
tasks_dir=${TASKS_DIR:-$root/tasks}
work_dir=${WORK_DIR:-$root/work}
base_image=${BASE_IMAGE:-goldpatch/android-base:0.1}
task=$1; repo=$(cd "$2" && pwd); out=$3
mkdir -p "$out"; out=$(cd "$out" && pwd)
ver=$work_dir/build/$task/verifier
[[ -d $ver/original ]] || { echo "run scripts/package_task.sh $task --no-build first" >&2; exit 2; }
start=$(date +%s)
docker run --rm --platform linux/amd64 -m "${VERIFIER_MEM:-7g}" \
  -v "$repo":/app -v "$out":/logs/verifier \
  -v "$ver/original":/opt/verifier/original:ro -v "$ver/hidden":/opt/verifier/hidden:ro \
  -v "$ver/verifier.init.gradle":/opt/verifier/verifier.init.gradle:ro \
  -v "$ver/grader":/opt/grader:ro -v "$ver/baseline.json":/tests/baseline.json:ro \
  -v "$tasks_dir/$task/tests/grader.json":/tests/grader.json:ro -v "$tasks_dir/$task/tests/test.sh":/tests/test.sh:ro \
  -e PYTHONPATH=/opt/grader -v android-verifier-gradle:/opt/gradle-home -v android-verifier-m2:/root/.m2 \
  "$base_image" bash /tests/test.sh
echo "elapsed=$(( $(date +%s)-start ))s"
