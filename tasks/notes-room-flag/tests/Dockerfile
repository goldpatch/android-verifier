# Verifier image: grader, baseline, protected + hidden tests, and a Gradle cache warm enough
# to build and test any valid solution offline (every passing corpus variant is built once here).
# scripts/package_task.sh assembles this build context.
FROM goldpatch/android-base:0.1
COPY grader /opt/grader
COPY verifier.init.gradle /opt/verifier/verifier.init.gradle
COPY baseline.json grader.json test.sh /tests/
COPY original /opt/verifier/original
COPY hidden /opt/verifier/hidden
# Robolectric's android-all jars from the packager's machine, so the warm-up need not download
# them (Maven Central rate-limits those downloads). Empty when the packager has none.
COPY m2seed /root/.m2/repository/
# Optional: a Gradle cache (caches/modules-2, wrapper/dists) from the packager's machine, so the
# warm-up resolves offline when a repository rate-limits downloads. Empty by default.
COPY gradle-seed /opt/gradle-home/
COPY warm /tmp/warm
# Build and test every passing variant, then refuse to produce an image in which the tests did
# not run: an offline verifier with a half-warm cache would grade every solution 0.
RUN for d in /tmp/warm/*; do (cd "$d" && ./gradlew --no-daemon -q --max-workers=2 assembleDebug test -x testReleaseUnitTest \
      -Dorg.gradle.jvmargs="-Xmx3g" -Pkotlin.compiler.execution.strategy=in-process || true); done \
 && for d in /tmp/warm/*; do find "$d" -path '*/test-results/*' -name 'TEST-*.xml' | grep -q . \
      || { echo "warm-up: no test reports in $d; the cache is incomplete" >&2; exit 1; }; done \
 && rm -rf /tmp/warm
ENV PYTHONPATH=/opt/grader
