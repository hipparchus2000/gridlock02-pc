#!/bin/sh
# Build GRIDLOCK '02 for Android (arm64, NativeActivity, OpenGL ES 3).
# Needs the toolchain/ folder: NDK r26d, build-tools r34, platform 34, JRE 17.
set -e
cd "$(dirname "$0")"
TC="$PWD/toolchain"
NDK="$TC/android-ndk-r26d"
BT="$TC/android-14"
export JAVA_HOME="$TC/jdk-17.0.21.1+2-jre"
export PATH="$JAVA_HOME/bin:$PATH"
CXX="$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android26-clang++"

mkdir -p build/lib/arm64-v8a dist
python3 tools/patch.py

echo "== compiling libgridlock.so (this is the big file, give it a minute)"
"$CXX" -std=c++17 -O2 -fPIC -c -o build/gridlock_android.o build/gridlock_android.cpp -Isrc
"$CXX" -shared -o build/lib/arm64-v8a/libgridlock.so build/gridlock_android.o \
  -static-libstdc++ \
  -lEGL -lGLESv3 -landroid -llog -laaudio -lm -ldl \
  -Wl,--no-undefined -Wl,-soname,libgridlock.so
"$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-strip" build/lib/arm64-v8a/libgridlock.so
ls -lh build/lib/arm64-v8a/libgridlock.so

echo "== packaging APK"
rm -rf build/res.zip build/unsigned.apk build/aligned.apk
"$BT/aapt2" compile --dir res -o build/res.zip
"$BT/aapt2" link -o build/unsigned.apk -I "$TC/android-34/android.jar" \
  --manifest AndroidManifest.xml build/res.zip
(cd build && zip -q -0 unsigned.apk lib/arm64-v8a/libgridlock.so)
"$BT/zipalign" -f -p 4 build/unsigned.apk build/aligned.apk

if [ ! -f build/debug.keystore ]; then
  keytool -genkeypair -keystore build/debug.keystore -storepass android -keypass android \
    -alias gridlock -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Gridlock 02 personal build" >/dev/null 2>&1
fi
"$BT/apksigner" sign --ks build/debug.keystore --ks-pass pass:android --key-pass pass:android \
  --out dist/gridlock02-android.apk build/aligned.apk
"$BT/apksigner" verify --verbose dist/gridlock02-android.apk | head -5
"$BT/aapt2" dump badging dist/gridlock02-android.apk | head -5
ls -lh dist/gridlock02-android.apk
sha256sum dist/gridlock02-android.apk
