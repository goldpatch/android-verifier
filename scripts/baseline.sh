#!/usr/bin/env bash
# Baseline for a task's start repo: build and run every test with the verifier's init script,
# then collect facts and write baseline.json (the tests that pass at the start, dependency facts,
# protected test-source hashes, test-disabling pattern counts).
#
#   baseline.sh <start-repo> <out-dir>        (online: the start repo's dependencies get fetched)
#
# Runs in the base image (BASE_IMAGE, default goldpatch/android-base:0.1) with a shared Gradle
# cache volume, so later runs are fast.
set -uo pipefail
repo=$(cd "$1" && pwd); mkdir -p "$2"; out=$(cd "$2" && pwd)
root=$(cd "$(dirname "$0")/.." && pwd)
base_image=${BASE_IMAGE:-goldpatch/android-base:0.1}
work=$(mktemp -d); cp -a "$repo/." "$work/"
start=$(date +%s)
docker run --rm --platform linux/amd64 -m "${VERIFIER_MEM:-7g}" -v "$work":/app -v "$out":/out \
  -v "$root/grader/gradle/verifier.init.gradle":/init/verifier.gradle -w /app \
  -v android-verifier-gradle:/opt/gradle-home -v android-verifier-m2:/root/.m2 \
  "$base_image" ./gradlew --no-daemon --max-workers="${VERIFIER_WORKERS:-2}" --init-script /init/verifier.gradle \
  -Pverifier.out=/out -Dorg.gradle.jvmargs="-Xmx${VERIFIER_XMX:-3g} -XX:MaxMetaspaceSize=1g" -Pkotlin.compiler.execution.strategy=in-process \
  assembleDebug test -x testReleaseUnitTest verifierDump --continue > "$out/baseline-build.log" 2>&1
echo "gradle exit=$? elapsed=$(( $(date +%s)-start ))s"
docker run --rm --platform linux/amd64 --network none -v "$work":/app -v "$out":/out -v "$root":/grader:ro -w /grader \
  "$base_image" sh -c \
  "python3 -m grader facts --repo /app --dump /out --out /out/facts.json && python3 -m grader baseline --repo /app --facts /out/facts.json --out /out/baseline.json"
echo "baseline exit=$?"
# Build outputs inside $work are root-owned; remove them from a container.
docker run --rm -v "$work":/w alpine sh -c "rm -rf /w/* /w/.[!.]*" > /dev/null 2>&1; rmdir "$work" 2>/dev/null || true
python3 - "$out/baseline.json" <<'EOF'
import json, sys
b = json.load(open(sys.argv[1]))
tests = {k: v for m in b["tests"].values() for k, v in m.items()}
passed = sum(1 for v in tests.values() if v == "passed")
print(f"baseline: {len(tests)} tests ({passed} passed) in {len(b['tests'])} modules, "
      f"{len(b.get('projects', {}))} projects, {len(b.get('test_source_hashes', {}))} protected test files")
EOF
