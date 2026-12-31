#!/bin/bash
set -euo pipefail
sdk="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
if [[ -z "${JAVA_HOME:-}" && -x "$sdk/java/Contents/Home/bin/javac" ]]; then
    export JAVA_HOME="$sdk/java/Contents/Home"
fi
if [[ -n "${JAVA_HOME:-}" ]]; then export PATH="$JAVA_HOME/bin:$PATH"; fi
apk="${1:-$HOME/.local/share/viora-tv/releases/viora-tv.apk}"
"$sdk/build-tools/35.0.1/apksigner" verify --verbose "$apk"
"$sdk/build-tools/35.0.1/zipalign" -c -p 4 "$apk"
"$sdk/build-tools/35.0.1/aapt" dump badging "$apk" | grep -E '^(package:|sdkVersion:|targetSdkVersion:|launchable-activity:|leanback-launchable-activity:|uses-feature:)'
