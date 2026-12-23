# GRIDLOCK '02 — iOS port (UNTESTED)

**Untested.** We do not have an Apple Developer subscription (£79/year),
so this port has never been compiled in Xcode, signed, or run on an
iPhone, iPad or simulator. It is written to the same pattern as the
known-good Android port and syntax-checked against stub headers only.
Expect small fixes on first build. Windows and Android are the tested
targets; iOS is not.

Native C++ iOS port of Bijan Bowen's GRIDLOCK '02 (original:
github.com/OminousIndustries/gridlock-02, created with Claude Opus 5.6,
about 74,000 lines of C++ in one file, no assets), via the Windows and
Android ports in this repository. Shared for personal, non-commercial
use with attribution — the original repo has no licence file, so this
is not a relicensing.

## What it is

- **UIKit + EAGL/OpenGL ES 3**, landscape, arm64, iOS 13+. OpenGL ES is
  deprecated by Apple (Metal is the blessed route) but still present in
  current iOS, and it lets the Android port's GLES3 shader patches carry
  over unchanged. No Metal rewrite, no ANGLE/MoltenVK bundled. If Apple
  removes OpenGLES, ANGLE (GLES-on-Metal) is the likely next step.
- The game body is generated, not forked: `tools/patch.py` reuses
  `../android/tools/patch.py` (same exact-match platform patches:
  GLSL ES 3.00 shaders, shadow atlas, no-MSAA targets, runtime GPU
  tier) and retargets only the platform names. It writes
  `build/gridlock_ios.mm` from `../gridlock_win.cpp`, swapping the
  Win32 tail for `src/ios_tail.mm`.
- **Lettering**: real CoreGraphics/CoreText, as in the original macOS
  game — iOS ships both, so no font shim is needed (`src/ios_compat.h`
  just includes them). Signage should look closer to the original than
  the Windows/Android substitutes.
- **Touch controls**: same layout as Android — left thumbstick (push
  far to sprint), drag right side to look, FIRE / AIM / JUMP / CAR /
  BOARD / ACT / TRICK / HORN, pause / map / camera / weapon / radio,
  RUN sprint toggle, tap-driven menus. Hardware keyboard (iPad /
  Bluetooth) maps WASD, space, shift, esc, etc.
- **Audio**: the shared patch turns the game's audio thread into an
  AAudio one; `ios_compat.h` declares that small AAudio surface and
  `ios_tail.mm` implements it over a RemoteIO AudioUnit with a blocking
  ring buffer, feeding the game's own mixer.
- **Save**: `Documents/GRIDLOCK 02/save.txt`, same format as PC/Android.
  Crash/stage log at `Documents/gridlock-crash.log`, visible in the
  Files app, and the loading screen shows the last log line.
- **Resolution/performance**: same runtime GPU tier as Android. Apple
  GPUs should take the full tier (full shaders, 1920px cap, scale 1.0,
  60fps budget, dynamic resolution adapting); anything reporting tiny
  GL limits falls back to ultralite (960px cap, ~30fps). Unverified —
  thermal behaviour on a phone is the obvious unknown.

## Build (needs a Mac with Xcode)

Open `Gridlock02.xcodeproj`, pick your team under Signing &
Capabilities (a free personal team works for installing on your own
device; the app then expires after 7 days), and Run. A shell-script
build phase runs `tools/patch.py` first to generate
`build/gridlock_ios.mm`; no signing is configured in the project, and
there is no App Store / TestFlight path without the £79/year Apple
Developer subscription.

First launch generates the city, signs and sounds — give it a minute,
same as PC/Android.

## Known risks on first build

- Never compiled by Xcode: expect minor Objective-C++/header nits.
- The game thread owns the EAGLContext and presents from that thread
  (as Android does with EGL); if iOS objects, the fallback is driving
  frames from a CADisplayLink on the main thread.
- Full-tier shader compile time/memory on Apple GPUs is unmeasured;
  the per-family stripped shaders from the Android work should help.
- OpenGL ES deprecation warnings in Xcode are expected and harmless
  for personal use.
