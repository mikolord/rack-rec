#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -z "${JAVA_HOME:-}" && -n "${ANDROID_HOME:-}" && -x "$ANDROID_HOME/java/Contents/Home/bin/javac" ]]; then export JAVA_HOME="$ANDROID_HOME/java/Contents/Home"; fi
if [[ -n "${JAVA_HOME:-}" ]]; then export PATH="$JAVA_HOME/bin:$PATH"; fi
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
javac -d "$tmp" app/src/main/java/org/viora/tv/SemVer.java tests/SemVerTest.java app/src/main/java/org/viora/tv/WallLayout.java tests/WallLayoutTest.java app/src/main/java/org/viora/tv/ArchivePosition.java tests/ArchivePositionTest.java app/src/main/java/org/viora/tv/ArchiveClipPlan.java tests/ArchiveClipPlanTest.java app/src/main/java/org/viora/tv/HubPaths.java tests/HubPathsTest.java
java -cp "$tmp" org.viora.tv.SemVerTest
java -cp "$tmp" org.viora.tv.WallLayoutTest
java -cp "$tmp" org.viora.tv.ArchivePositionTest
java -cp "$tmp" org.viora.tv.ArchiveClipPlanTest
java -cp "$tmp" org.viora.tv.HubPathsTest
