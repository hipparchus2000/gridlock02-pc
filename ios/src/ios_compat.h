// iOS compatibility header for GRIDLOCK '02.
//
// UNTESTED: written without an Apple Developer subscription (GBP 79/year),
// so this has never run on a device, simulator or Xcode build. See
// ../README.md.
//
// Unlike Windows/Android, iOS ships the real CoreGraphics/CoreText the
// original macOS game used, so lettering needs no shim at all. Graphics go
// through OpenGL ES 3 (EAGL): deprecated by Apple since iOS 12 in favour of
// Metal, but still present and functional in current iOS. That lets the
// Android port's GLES3 shader patches (tools/patch.py) carry over unchanged
// instead of rewriting the renderer in Metal. If Apple ever removes
// OpenGLES, the route is ANGLE (GLES-on-Metal) or a Metal rewrite; neither
// is bundled here.
// Personal-use port; original game by Bijan Bowen / OminousIndustries.
#pragma once

#include <OpenGLES/ES3/gl.h>
#include <OpenGLES/ES3/glext.h>
#include <CoreGraphics/CoreGraphics.h>
#include <CoreText/CoreText.h>

#include <cstdint>

// crash/stage log (defined in the iOS tail): NSLog + Documents file
void gridLog(const char *msg);

// ---- AAudio subset, implemented over AudioUnit in the iOS tail ----------
// The shared patch script turns the game's waveOut audio thread into an
// AAudio one (that is what Android uses). Rather than patch the audio code
// a second way for iOS, this header declares the small AAudio surface that
// code calls, and ios_tail.mm implements it with a RemoteIO AudioUnit and
// a blocking ring buffer. Names/signatures follow the public AAudio API.
typedef int32_t aaudio_result_t;
enum { AAUDIO_OK = 0, AAUDIO_ERROR_BASE = -900, AAUDIO_ERROR_DISCONNECTED = -899 };
enum { AAUDIO_DIRECTION_OUTPUT = 0 };
enum { AAUDIO_SHARING_MODE_SHARED = 1 };
enum { AAUDIO_PERFORMANCE_MODE_LOW_LATENCY = 12 };
enum { AAUDIO_FORMAT_PCM_FLOAT = 2 };

struct AAudioStream;
struct AAudioStreamBuilder;

extern "C" {
aaudio_result_t AAudio_createStreamBuilder(AAudioStreamBuilder **builder);
void AAudioStreamBuilder_setDirection(AAudioStreamBuilder *, int32_t);
void AAudioStreamBuilder_setSharingMode(AAudioStreamBuilder *, int32_t);
void AAudioStreamBuilder_setPerformanceMode(AAudioStreamBuilder *, int32_t);
void AAudioStreamBuilder_setSampleRate(AAudioStreamBuilder *, int32_t);
void AAudioStreamBuilder_setChannelCount(AAudioStreamBuilder *, int32_t);
void AAudioStreamBuilder_setFormat(AAudioStreamBuilder *, int32_t);
aaudio_result_t AAudioStreamBuilder_openStream(AAudioStreamBuilder *, AAudioStream **);
void AAudioStreamBuilder_delete(AAudioStreamBuilder *);
int32_t AAudioStream_getFramesPerBurst(AAudioStream *);
int32_t AAudioStream_setBufferSizeInFrames(AAudioStream *, int32_t);
aaudio_result_t AAudioStream_requestStart(AAudioStream *);
aaudio_result_t AAudioStream_requestStop(AAudioStream *);
aaudio_result_t AAudioStream_close(AAudioStream *);
// Blocking write of interleaved frames; timeout in nanoseconds.
int32_t AAudioStream_write(AAudioStream *, const void *buffer, int32_t numFrames,
                            int64_t timeoutNanoseconds);
}
