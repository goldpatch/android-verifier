#!/usr/bin/env bash
# Assemble the Docker build contexts for a task and build its two images:
# the agent environment and the separate verifier. Image tags come from task.toml.
#
#   package_task.sh <task-id> [--no-build]
#
# Layout (override the roots with TASKS_DIR and WORK_DIR):
#   tasks/<task>/                          task.toml, environment/, tests/, corpus/
#   work/tasks/<task>/repo                 sanitized start repo (scripts/sanitize_repo.sh)
#   work/tasks/<task>/baseline/baseline.json
#   work/tasks/<task>/variants/<name>      corpus variants; the passing ones warm the verifier cache
# Writes work/build/<task>/{env,verifier}/.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
tasks_dir=${TASKS_DIR:-$root/tasks}
work_dir=${WORK_DIR:-$root/work}
task=$1; shift
build=1
[[ "${1:-}" == "--no-build" ]] && build=0

src=$tasks_dir/$task
work=$work_dir/tasks/$task
out=$work_dir/build/$task
rm -rf "$out"; mkdir -p "$out/env" "$out/verifier"

image() {  # image <section>: docker_image from that [section] of task.toml
  awk -v sec="[$1]" '/^\[/ {cur=$0} cur==sec && /^docker_image/ {gsub(/.*= *"|"$/, ""); print; exit}' "$src/task.toml"
}
env_image=$(image environment)
verifier_image=$(image verifier.environment)
[[ -n $env_image && -n $verifier_image ]] || { echo "docker_image missing in task.toml" >&2; exit 1; }

# Robolectric android-all jars from this machine (M2_SEED overrides) go into both images, so neither
# the agent's test runs nor the verifier's warm-up depend on that download; the directory is always
# present so the Dockerfiles' COPY works.
seed=${M2_SEED:-$HOME/.m2/repository/org/robolectric}
m2seed() { mkdir -p "$1"; if [[ -d $seed ]]; then mkdir -p "$1/org" && cp -R "$seed" "$1/org/robolectric"; fi; }
# Optional Gradle cache seed (GRADLE_SEED=<dir with caches/ and wrapper/>) for both images; empty otherwise.
gradleseed() { mkdir -p "$1"; if [[ -n ${GRADLE_SEED:-} && -d $GRADLE_SEED/caches ]]; then cp -R "$GRADLE_SEED/." "$1/"; fi; }

# Agent environment: start repo (single sanitized commit).
env=$out/env
cp "$src/environment/Dockerfile" "$env/"
m2seed "$env/m2seed"
gradleseed "$env/gradle-seed"
git clone -q "$work/repo" "$env/repo"
git -C "$env/repo" remote remove origin
# The clone's reflog records the packager's name, email and local path.
rm -rf "$env/repo/.git/logs"
leaks=$(grep -rIl -e "$(git config user.email || echo '@@none@@')" -e "$HOME" -e "$(git config user.name || echo '@@none@@')" "$env/repo/.git" || true)
[[ -z $leaks ]] || { echo "packager identity leaked into the agent repo: $leaks" >&2; exit 1; }

# Verifier: grader, baseline, recipe, original wrapper + protected test sources, hidden tests, warm repos.
ver=$out/verifier
cp "$src/tests/Dockerfile" "$src/tests/test.sh" "$src/tests/grader.json" "$ver/"
cp "$work/baseline/baseline.json" "$ver/"
# Hidden tests are copied over the agent's repo before the build. Never in the agent image.
mkdir -p "$ver/hidden"
[[ -d $src/tests/hidden ]] && cp -R "$src/tests/hidden/." "$ver/hidden/"
mkdir -p "$ver/grader"
cp -R "$root/grader" "$ver/grader/grader"
find "$ver/grader" -name __pycache__ -prune -exec rm -rf {} +
cp "$root/grader/gradle/verifier.init.gradle" "$ver/"
# Only what the restore step needs: the wrapper and every protected test source, at their
# original paths. Tests the task lets the agent replace stay as the agent left them.
PYTHONPATH=$root python3 - "$work/repo" "$ver/original" "$src/tests/grader.json" <<'EOF'
import json, shutil, sys
from pathlib import Path
from grader.checks import is_replaceable
from grader.facts import WRAPPER_FILES, hash_test_sources
repo, dest = Path(sys.argv[1]), Path(sys.argv[2])
config = json.loads(Path(sys.argv[3]).read_text())
files = [f for f in hash_test_sources(repo) if not is_replaceable(f, config)]
files += [f for f in WRAPPER_FILES if (repo / f).exists()]
for rel in files:
    (dest / rel).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(repo / rel, dest / rel)
print(f"original: {len(files)} files")
EOF
m2seed "$ver/m2seed"
gradleseed "$ver/gradle-seed"
mkdir -p "$ver/warm"
for v in $(python3 -c "import sys; sys.path.insert(0, '$src/corpus'); import make_variant as m; print(' '.join(n for n, (_, e, _) in m.VARIANTS.items() if e == 'pass'))"); do
  [[ -d $work/variants/$v ]] || python3 "$src/corpus/make_variant.py" "$v" --repo "$work/repo" --oracle "$work/oracle" --out "$work/variants/$v"
  git clone -q "$work/variants/$v" "$ver/warm/$v"
  rm -rf "$ver/warm/$v/.git/logs"
done

du -sh "$env" "$ver" | sed 's/^/context /'
[[ $build == 1 ]] || exit 0
docker build --platform linux/amd64 -t "$env_image" "$env"
docker build --platform linux/amd64 -t "$verifier_image" "$ver"
echo "built $env_image $verifier_image"
