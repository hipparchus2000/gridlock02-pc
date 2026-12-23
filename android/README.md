# GRIDLOCK '02 — Android port

Native C++ Android port of Bijan Bowen's GRIDLOCK '02 (original:
github.com/OminousIndustries/gridlock-02, created with Claude Opus 5.6,
about 74,000 lines of C++ in one file, no assets), via the Windows port in this
repository. Shared for personal, non-commercial use with attribution —
the original repo has no licence file, so this is not a relicensing.

## What it is

- **NativeActivity + OpenGL ES 3**, arm64, minSdk 26 (Android 8), landscape.
  No Java/Kotlin code at all (`hasCode=false`); the whole game is one
  `libgridlock.so`.
- The game body is byte-identical to the Windows port except for the
  platform patches in `tools/patch.py`, which regenerates
  `build/gridlock_android.cpp` from `../gridlock02-pc-repo/gridlock_win.cpp`
  and swaps the Win32 tail for `src/and_tail.cpp`. Every patch must match
  exactly or the build stops.
- **Touch controls**: left thumbstick (push far to sprint), drag right side
  to look, on-screen FIRE / AIM / JUMP / CAR / BOARD / ACT / TRICK / HORN,
  pause / map / camera / weapon-cycle / radio across the top, RUN sprint
  toggle. Menus are tap-driven. A Bluetooth/USB keyboard also works
  (WASD, space, shift, ctrl, esc, enter, tab).
- **Audio**: AAudio float stereo feeding the game's own mixer.
- **Lettering**: stb_truetype over the device's `/system/fonts`
  (Roboto Condensed for Impact/condensed faces, Roboto Bold for Helvetica,
  Noto Serif Bold for Copperplate/Rockwell, Coming Soon for marker, etc.).
- **Save**: internal storage, `GRIDLOCK 02/save.txt` in the app's private
  files directory, same format as PC.

## GLES3 adaptations (in patch.py)

- Shaders `#version 410 core` → `#version 300 es` with highp precision.
- No MSAA (tile GPU + HDR): main target is a plain RGBA16F texture +
  depth texture; sample-mask fades pick the majority side, camera-thin
  objects are left out, leaf alpha-to-coverage becomes plain cutout.
- Shadow cascades: texture-array layers need ES 3.2, so the four cascades
  are stacked in one 1024×4096 depth atlas (was 2048² layers on PC).
- Mirror clip plane: `gl_ClipDistance` → fragment discard.
- GPU timer queries don't exist in ES3: dynamic resolution is driven by
  timing one frame in four with `glFinish`.
- Starts at 0.7 render scale in the renderer's lite mode, budget 30 ms;
  the game's own dynamic resolution climbs if the GPU copes.

## Build

Needs `toolchain/` (NDK r26d, build-tools r34, platform 34, Temurin JRE 17 —
downloaded, not committed):

    ./build.sh

Produces `dist/gridlock02-android.apk`, debug-signed, verified with
apksigner. Install with `adb install -r dist/gridlock02-android.apk` or
copy to the tablet and tap it (allow install from unknown sources).

First launch generates the city, signs and sounds — give it a minute,
same as PC. Log tag: `Gridlock02` (`adb logcat -s Gridlock02`).

## Performance expectations

The Pixileak P60 (Unisoc T310, PowerVR GE8300, 65% of a Pi 5 by Jeff's
devices spreadsheet) is a weak GPU for a deferred-ish HDR renderer with
shadow cascades, SSR, AO and bloom. Native C++ removes the JS single-thread
ceiling Stormpier hit, and the dynamic resolution + lite mode should keep
it playable, but expect a soft picture and around 30 fps rather than 60,
with dips in dense traffic. A mid-range phone GPU should do much better.

## v0.2-lite (23 Dec 2026, Pixileak P60 T310/GE8300 crash ~4/24 loading blocks)
4/24 blocks = inside scene-shader compilation. Shader/link failure used to
exit(1) silently. Now: every compile + loading stage logged to
`Android/data/org.gridlock02.android/files/gridlock-crash.log` (Files app)
and logcat tag Gridlock02; signal handler logs crashes; failed shader falls
back to magenta instead of exiting; 5 mirror (low) scene compiles skipped
(lite mode never mirrors); shadows 512, wear texture 1024, render cap 960px
wide starting at 0.5 scale, lite locked on, largeHeap.

## v0.3-ultralite (23 Dec 2026, v0.2 crashed ~5/24 blocks, Android/data empty)
5/24 = P_GROUND compiled, P_WALL compiling: GE8300 driver compiler limit.
Scene shaders now compile LOW (hi=false) with compact stubs for room/shop
interiors and big screens, envAt without street canyon, 6 lamps (was 16),
1-tap shadows, no bump/drop-rings, single-tap river/mirror, SSR/AO/DOF/god-ray
tap counts cut, SSR off in lite even in rain, warm-up no longer resets
lite/scale. Log mirrored to Downloads/gridlock-crash.log via MediaStore
(Android/data is hidden by scoped storage) before each shader compile, and
the loading screen shows the last log line, so a crash names its stage.
All 25 programs compile+link on Mesa llvmpipe (tools/extract_ultralite.py).

## v0.4-wall (23 Dec 2026, v0.3 crash log: P_BASE/P_GROUND ok, died compiling P_WALL FS)
Log proved the stage: GE8300, ES 3.2, varyingVec=15, fragUniformVec=1024.
Every scene FS sent to the driver was the full 49KB FS_SCENE with all six
material families behind #ifdefs. Now patch.py strips the #ifdefs per
family in Python (FS_P_WALL 9.9KB, max family ~11.7KB, +4.8KB common),
P_WALL/P_RICH bodies drastically simplified, and dynamic indexing of
const arrays (WR[st], TN[...], pack K[...]) replaced with ternary chains
(known PowerVR compiler-crash trigger). Lit windows/brick/stone/glass/
shops/screens/water kept in plainer form. All 25 programs compile+link
on Mesa llvmpipe. Preserved as dist/gridlock02-android-v0.4-wall.apk
(ultralite-only fallback for the Pixileak).

## v0.5-unified (23 Dec 2026, Jeff: one APK, choose by hardware)
Same code, runtime GPU tier in Renderer::init: renderer string contains
PowerVR/GE8300, or varyingVec<15, or fragUniformVec<512 -> ultralite
shaders (v0.4 set, lite locked, 960px cap, 0.5 start scale, 30fps
budget). Anything beefier -> full shaders snapshotted before the lite
stubs (hi=true, full interiors/screens/16 lamps/canyon reflections,
LOW+MIRROR puddle-mirror programs, full-tap SSR/AO/blur/post, 1920px
cap, scale 1.0, 60fps budget, dynamic resolution + pace() lite drop
still active). Tier + renderer + limits logged to
Downloads/gridlock-crash.log ("gpu tier ..."). Honest limits: shadow
atlas stays 512 and wear texture 1024 on both tiers (compile-time);
full tier untested on real beefy hardware here, Mesa-verified only.

## v0.6-unified (23 Dec 2026, Jeff: v0.5 menu loads + music, pink static background; v0.4 "not a package")
v0.4 refusal was a downgrade: versionCode 4 under installed 5, Android
refuses. Only ship the unified APK, versionCode always rising (now 6).
Pink static: three ES3 faults desktop GL forgave, PowerVR GE8300 does
not. (1) makeTarget created RG16F/RG8/R32F/R11F targets as
GL_RGBA/GL_FLOAT, rejected in ES3, leaving incomplete textures/FBOs
whose sampling is undefined on PowerVR (bloom/AO/Z static). Now
correct format/type per internal format. (2) TU_METER was texture
unit 16; GE8300 has 16 units (0..15), post meter sampler out of
range; meter now shares TU_DEF (9), bound after the scene pass.
(3) Depth attachments DEPTH_COMPONENT32F -> DEPTH_COMPONENT24 like
shadow/roof. Every target completeness-checked + logged to
Downloads/gridlock-crash.log ("main target ... status 0x8cd5" =
complete), RGBA8 fallback if float not renderable, targets cleared
at creation, default framebuffer cleared before post. Jeff's DevCheck
app: tablet system performance ~359, super low; ultralite tier is right.

## Known good: Pixileak P60, 23 Dec 2026

Verified working by Jeff on his Pixileak P60 tablet (Unisoc T310,
PowerVR GE8300): title screen, music, gameplay and touch controls all
run (screenshots in `../screenshots/android-title.jpg` and
`../screenshots/android-gameplay.jpg`). The DevCheck app rates this
tablet's system performance at about **359** — super low — and it still
works. That is the ultralite tier doing its job.

## Resolution and performance: runtime GPU tier

One APK, chosen at startup from the GPU renderer string and GL limits:

| Tier | When | Shaders | Render cap | Start scale | Budget |
| --- | --- | --- | --- | --- | --- |
| Ultralite | PowerVR/GE8300, or varyingVec<15, or fragUniformVec<512 | Simplified, lite locked | 960px wide | 0.5 | ~30fps |
| Full | Anything beefier | Full interiors/screens/reflections, full-tap post | 1920px wide | 1.0 | 60fps |

So yes: the same program on a more advanced Android tablet gets higher
resolution automatically — full shaders, up to 1920px wide at scale 1.0,
with dynamic resolution climbing if the GPU copes and dropping if it
does not. On the Pixileak it stays soft and around 30fps rather than
fighting hardware it cannot beat. The chosen tier is logged as
"gpu tier ..." in Downloads/gridlock-crash.log.
