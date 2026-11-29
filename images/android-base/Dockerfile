# Shared base for agent and verifier images: JDK 17 + Android SDK, no emulator.
# Built for linux/amd64 because aapt2 and other Linux build tools are x86_64-only.
#
#   docker build --platform linux/amd64 -t goldpatch/android-base:0.1 images/android-base
FROM eclipse-temurin:17-jdk-jammy

ARG CMDLINE_TOOLS_VERSION=11076708
ARG ANDROID_PLATFORM=android-35
# AGP installs its default build-tools on first build; preinstall every version a task's
# AGP may ask for, so the network-less verifier never needs to download.
# AGP 8.7 defaults to 34.0.0; AGP 7.4 with compileSdk 34 asks for 30.0.3.
ARG BUILD_TOOLS="35.0.0 34.0.0 30.0.3"
ARG EXTRA_PLATFORMS="android-34"

ENV ANDROID_HOME=/opt/android-sdk \
    ANDROID_SDK_ROOT=/opt/android-sdk \
    GRADLE_USER_HOME=/opt/gradle-home \
    GRADLE_OPTS="-Dorg.gradle.vfs.watch=false"
ENV PATH=$PATH:$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/platform-tools

RUN apt-get update \
 && apt-get install -y --no-install-recommends unzip curl git python3 \
 && rm -rf /var/lib/apt/lists/*

RUN mkdir -p $ANDROID_HOME/cmdline-tools \
 && curl -fsSL -o /tmp/cmdline-tools.zip \
      https://dl.google.com/android/repository/commandlinetools-linux-${CMDLINE_TOOLS_VERSION}_latest.zip \
 && unzip -q /tmp/cmdline-tools.zip -d $ANDROID_HOME/cmdline-tools \
 && mv $ANDROID_HOME/cmdline-tools/cmdline-tools $ANDROID_HOME/cmdline-tools/latest \
 && rm /tmp/cmdline-tools.zip

RUN yes | sdkmanager --licenses > /dev/null \
 && pkgs="platform-tools platforms;${ANDROID_PLATFORM}"; \
    for p in $EXTRA_PLATFORMS; do pkgs="$pkgs platforms;$p"; done; \
    for b in $BUILD_TOOLS; do pkgs="$pkgs build-tools;$b"; done; \
    sdkmanager --install $pkgs > /dev/null

WORKDIR /app
