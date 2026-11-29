# Agent environment: the sanitized start repo with a warm Gradle cache.
# scripts/package_task.sh copies the single-commit start repo in as ./repo.
FROM goldpatch/android-base:0.1
# Robolectric's android-all jars from the packager's machine (may be empty), so the agent's own
# test runs do not depend on a download Maven Central rate-limits.
COPY m2seed /root/.m2/repository/
# Optional Gradle cache seed (empty by default), see scripts/package_task.sh.
COPY gradle-seed /opt/gradle-home/
COPY repo /app
WORKDIR /app
RUN ./gradlew --no-daemon -q --max-workers=2 assembleDebug test -x testReleaseUnitTest \
      -Dorg.gradle.jvmargs="-Xmx3g" -Pkotlin.compiler.execution.strategy=in-process || true \
 && rm -rf /app/build /app/*/build /app/.gradle
