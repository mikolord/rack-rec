#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
SDK="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
if [[ -z "${JAVA_HOME:-}" && -x "$SDK/java/Contents/Home/bin/javac" ]]; then
    export JAVA_HOME="$SDK/java/Contents/Home"
fi
if [[ -n "${JAVA_HOME:-}" ]]; then export PATH="$JAVA_HOME/bin:$PATH"; fi
BT="$SDK/build-tools/35.0.1"
JAR="$SDK/platforms/android-35/android.jar"
KEY="$HOME/.local/share/viora-tv/signing"
OUT="$HOME/.local/share/viora-tv/build"
[ -f "$KEY/release.p12" ] && [ -f "$KEY/store.pass" ] || { echo 'Нет ключа подписи Viora TV' >&2; exit 1; }
mkdir -p "$OUT/classes" "$OUT/gen" "$OUT/dex" "$HOME/.local/share/viora-tv/releases"
rm -rf "$OUT/classes" "$OUT/gen" "$OUT/dex"
mkdir -p "$OUT/classes" "$OUT/gen" "$OUT/dex"
"$BT/aapt2" compile --dir app/src/main/res -o "$OUT/res.zip"
"$BT/aapt2" link -I "$JAR" --manifest app/src/main/AndroidManifest.xml --java "$OUT/gen" -o "$OUT/base.apk" "$OUT/res.zip"
find app/src/main/java "$OUT/gen" -name '*.java' -print > "$OUT/sources"
javac -encoding UTF-8 -source 8 -target 8 -bootclasspath "$JAR" -classpath "$BT/core-lambda-stubs.jar" -d "$OUT/classes" @"$OUT/sources"
jar cf "$OUT/code.jar" -C "$OUT/classes" .
"$BT/d8" --release --min-api 26 --lib "$JAR" --output "$OUT/dex" "$OUT/code.jar"
(cd "$OUT/dex" && zip -q -0 "$OUT/base.apk" classes*.dex)
"$BT/zipalign" -f -p 4 "$OUT/base.apk" "$OUT/aligned.apk"
"$BT/apksigner" sign --ks "$KEY/release.p12" --ks-key-alias viora-tv --ks-pass "file:$KEY/store.pass" --v4-signing-enabled false --out "$HOME/.local/share/viora-tv/releases/viora-tv.apk" "$OUT/aligned.apk"
"$BT/apksigner" verify --verbose "$HOME/.local/share/viora-tv/releases/viora-tv.apk"
"$BT/zipalign" -c -p 4 "$HOME/.local/share/viora-tv/releases/viora-tv.apk"
