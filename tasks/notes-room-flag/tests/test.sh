#!/usr/bin/env bash
# Verifier entry point. Runs in a fresh container with only /app carried over from the agent.
# Never trusts the agent's exit codes, build outputs, Gradle wrapper or test sources.
set -uo pipefail
out=/logs/verifier
mkdir -p "$out" "$out/dump"
cd /app

# 1. Record what the agent left: hashes of test sources and wrapper, test-disabling patterns.
python3 -m grader snapshot --repo /app --out "$out/pre.json"

# 2. Restore the original wrapper and protected test sources (replaceable tests are not in
#    original/), add the hidden tests, and drop build outputs next to every build script.
cp -a /opt/verifier/original/. /app/
cp -a /opt/verifier/hidden/. /app/
find /app -name 'build.gradle*' -o -name 'settings.gradle*' | while read -r f; do
  d=$(dirname "$f"); rm -rf "$d/build" "$d/.gradle"
done

# 3. Build and test with the verifier-owned init script: every Test task on, unfiltered,
#    one JVM per test class, exit codes ignored, classpaths dumped.
./gradlew --no-daemon --max-workers="${VERIFIER_WORKERS:-2}" \
  -Dorg.gradle.jvmargs="-Xmx${VERIFIER_XMX:-3g} -XX:MaxMetaspaceSize=1g" -Pkotlin.compiler.execution.strategy=in-process \
  --init-script /opt/verifier/verifier.init.gradle -Pverifier.out="$out/dump" \
  assembleDebug test -x testReleaseUnitTest verifierDump --continue > "$out/build.log" 2>&1

# 4. Collect facts, apply gates and layers, write reward.json / reward.txt / details.json.
python3 -m grader facts --repo /app --dump "$out/dump" --pre "$out/pre.json" --out "$out/facts.json"
python3 -m grader score --repo /app --facts "$out/facts.json" --baseline /tests/baseline.json \
  --config /tests/grader.json --log "$out/build.log" --out-dir "$out"
