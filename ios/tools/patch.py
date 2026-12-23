#!/usr/bin/env python3
"""Generate build/gridlock_ios.mm from the Windows port source.

UNTESTED (no Apple Developer subscription, GBP 79/year): never run in
Xcode, never run on a device. See ../README.md.

The GLES3 platform patches are exactly the Android port's, reused rather
than duplicated: this script reads ../android/tools/patch.py, retargets
the handful of Android-specific names (compat header, tail file, output
file), and executes it with __file__ pointing here so its ROOT/SRC/OUT
resolve under ios/. Every exact-match assertion in the Android script
therefore still guards the iOS build, and a fix there lands here too.

Differences the retarget relies on:
- src/ios_compat.h declares the AAudio subset the shared audio patch
  calls; src/ios_tail.mm implements it over an AudioUnit.
- src/ios_tail.mm replaces and_tail.cpp (UIKit/EAGL instead of
  NativeActivity/EGL), same touch layout and game-thread structure.
- Saves: the shared patch takes the folder from gSaveDir, which the iOS
  tail sets to Documents/GRIDLOCK 02.
"""
import pathlib

HERE = pathlib.Path(__file__).resolve()
ANDROID_PATCH = HERE.parent.parent.parent / "android" / "tools" / "patch.py"

src = ANDROID_PATCH.read_text()

RETARGET = [
    ("gridlock_android.cpp", "gridlock_ios.mm"),
    ("Android/GLES3", "iOS/GLES3"),
    ("and_tail.cpp", "ios_tail.mm"),
    ("and_compat.h", "ios_compat.h"),
    ("Android tail (NativeActivity + EGL + touch)",
     "iOS tail (UIKit + EAGL + touch, UNTESTED)"),
    ("set by the Android tail from internalDataPath",
     "set by the iOS tail to Documents/GRIDLOCK 02"),
    ("Android: lite stays on", "mobile: lite stays on"),
    # Apple ES3 may not answer the ES2-era varying-vectors query; a zero
    # would wrongly force ultralite. Fragment input components / 4 is the
    # same budget in ES3 terms.
    ("glGetIntegerv(GL_MAX_VARYING_VECTORS, &var);",
     "glGetIntegerv(GL_MAX_FRAGMENT_INPUT_COMPONENTS, &var); var /= 4;"),
    ("glGetIntegerv(GL_MAX_FRAGMENT_UNIFORM_VECTORS, &uni);",
     "glGetIntegerv(GL_MAX_FRAGMENT_UNIFORM_COMPONENTS, &uni); uni /= 4;"),
    ("// Android: lite stays on through warm-up and after",
     "// mobile: lite stays on through warm-up and after"),
]
for old, new in RETARGET:
    n = src.count(old)
    assert n >= 1, f"retarget matched {n}x: {old!r} (android/tools/patch.py changed?)"
    src = src.replace(old, new)

# Any remaining bare "Android" in comments/log strings is cosmetic; leave
# the AAudio names and shader logic untouched.
exec(compile(src, str(ANDROID_PATCH), "exec"),
     {"__file__": str(HERE), "__name__": "__main__"})
