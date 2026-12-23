#!/usr/bin/env python3
"""Generate gridlock_android.cpp from the Windows port source.

The game body is identical; this applies the Android/GLES3 platform patches
and swaps the Win32 tail for and_tail.cpp. Every patch must match exactly
once (or the stated count) or the build stops, so upstream changes surface.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT.parent / "gridlock_win.cpp"  # repo root, one level up from android/
OUT = ROOT / "build" / "gridlock_android.cpp"

s = SRC.read_text()
tail_marker = "#ifndef GAME_TEST\n// ---- Win32 window + WGL, replacing the Cocoa block ----"
assert tail_marker in s, "win tail marker not found"
s = s[: s.index(tail_marker)]


def rep(old, new, count=1):
    global s
    n = s.count(old)
    assert n == count, f"patch matched {n}x (want {count}): {old[:90]!r}"
    s = s.replace(old, new)


# --- includes ---------------------------------------------------------------
rep('#include "win_compat.h"\n#include <direct.h>\n#include <io.h>\n',
    '#include "and_compat.h"\n#include <unistd.h>\n')

# --- shaders: GLSL ES 3.00 --------------------------------------------------
rep('"#version 410 core\\n"',
    '"#version 300 es\\nprecision highp float;\\nprecision highp int;\\n'
    'precision highp sampler2D;\\nprecision highp sampler2DArray;\\n'
    'precision highp sampler2DShadow;\\nprecision highp usampler2D;\\n"')
rep("uniform sampler2DMS uDepth;", "uniform sampler2D uDepth;", count=2)
rep("ivec2 sz=textureSize(uDepth);", "ivec2 sz=textureSize(uDepth,0);")
# mirror clip plane: gl_ClipDistance -> fragment discard (FS_SCENE has uPlane)
rep("  gl_ClipDistance[0]=w.y-uPlane-.012;\n", "")
rep("void main(){\n  vec3 Ng=normalize(cross(dFdx(vP),dFdy(vP)));",
    "void main(){\n#ifdef MIRROR\n  if(vP.y<uPlane-.012) discard;\n#endif\n"
    "  vec3 Ng=normalize(cross(dFdx(vP),dFdy(vP)));")
# shadow maps 1024 on mobile GPUs (was 2048)
rep("static const int SM = 2048, CASC = 4", "static const int SM = 1024, CASC = 4")
rep("const float px=1./2048.;", "const float px=1./1024.;")

# --- textures / framebuffers -------------------------------------------------
# noise: RGBA16 normalized is not an ES3 format; store 8-bit
rep("noise = makeTex(N, N, GL_RGBA16, GL_RGBA, GL_UNSIGNED_SHORT, px.data(), true, GL_REPEAT);",
    "std::vector<uint8_t> px8(px.size());\n"
    "    for (size_t i = 0; i < px.size(); i++) px8[i] = (uint8_t)(px[i] >> 8);\n"
    "    noise = makeTex(N, N, GL_RGBA8, GL_RGBA, GL_UNSIGNED_BYTE, px8.data(), true, GL_REPEAT);")
rep("roofTex = makeTex(512, 512, GL_DEPTH_COMPONENT24, GL_DEPTH_COMPONENT, GL_FLOAT, nullptr, false);",
    "roofTex = makeTex(512, 512, GL_DEPTH_COMPONENT24, GL_DEPTH_COMPONENT, GL_UNSIGNED_INT, nullptr, false);")
# glDrawBuffer does not exist in ES3
rep("glDrawBuffer(GL_NONE);",
    "{ static const GLenum nb = GL_NONE; glDrawBuffers(1, &nb); }", count=2)
# main target: no MSAA on mobile (tile GPU + HDR); plain colour+depth textures.
# The blit into hdr and the depth reads in post then work unchanged.
rep("""    if (msFb) {
      glDeleteFramebuffers(1, &msFb);
      glDeleteRenderbuffers(1, &msCol);
      glDeleteTextures(1, &msDep);
    }
    glGenFramebuffers(1, &msFb);
    glBindFramebuffer(GL_FRAMEBUFFER, msFb);
    glGenRenderbuffers(1, &msCol);
    glBindRenderbuffer(GL_RENDERBUFFER, msCol);
    glRenderbufferStorageMultisample(GL_RENDERBUFFER, 4, GL_RGBA16F, w, h);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER, msCol);
    glGenTextures(1, &msDep);
    glBindTexture(GL_TEXTURE_2D_MULTISAMPLE, msDep);
    glTexImage2DMultisample(GL_TEXTURE_2D_MULTISAMPLE, 4, GL_DEPTH_COMPONENT32F, w, h, GL_TRUE);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D_MULTISAMPLE, msDep,
                           0);  // a texture, so the post passes can read depth without a resolve""",
    """    if (msFb) {
      glDeleteFramebuffers(1, &msFb);
      glDeleteTextures(1, &msCol);
      glDeleteTextures(1, &msDep);
    }
    glGenFramebuffers(1, &msFb);
    glBindFramebuffer(GL_FRAMEBUFFER, msFb);
    msCol = makeTex(w, h, GL_RGBA16F, GL_RGBA, GL_FLOAT, nullptr, false);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, msCol, 0);
    msDep = makeTex(w, h, GL_DEPTH_COMPONENT32F, GL_DEPTH_COMPONENT, GL_FLOAT, nullptr, false);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, msDep, 0);""")


# --- shadow cascades: texture-array layers need ES3.2; use a stacked atlas --
rep("""      glGenTextures(1, &t);
      glBindTexture(GL_TEXTURE_2D_ARRAY, t);
      glTexImage3D(GL_TEXTURE_2D_ARRAY, 0, GL_DEPTH_COMPONENT32F, SM, SM, n, 0, GL_DEPTH_COMPONENT, GL_FLOAT, nullptr);
      GLenum f = cmp ? GL_LINEAR : GL_NEAREST;
      glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_MIN_FILTER, f);
      glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_MAG_FILTER, f);
      glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
      glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
      if (cmp) {
        glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_COMPARE_MODE, GL_COMPARE_REF_TO_TEXTURE);
        glTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_COMPARE_FUNC, GL_LEQUAL);
      }
      glGenFramebuffers(n, fb);
      for (int i = 0; i < n; i++) {
        glBindFramebuffer(GL_FRAMEBUFFER, fb[i]);
        glFramebufferTextureLayer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, t, 0, i);
        { static const GLenum nb = GL_NONE; glDrawBuffers(1, &nb); }
        glReadBuffer(GL_NONE);
        glClear(GL_DEPTH_BUFFER_BIT);
      }""",
    """      glGenTextures(1, &t);
      glBindTexture(GL_TEXTURE_2D, t);
      glTexImage2D(GL_TEXTURE_2D, 0, GL_DEPTH_COMPONENT24, SM, SM * n, 0, GL_DEPTH_COMPONENT, GL_UNSIGNED_INT, nullptr);
      GLenum f = cmp ? GL_LINEAR : GL_NEAREST;
      glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, f);
      glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, f);
      glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
      glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
      if (cmp) {
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_MODE, GL_COMPARE_REF_TO_TEXTURE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_FUNC, GL_LEQUAL);
      }
      glGenFramebuffers(n, fb);
      for (int i = 0; i < n; i++) {
        glBindFramebuffer(GL_FRAMEBUFFER, fb[i]);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, t, 0);
        { static const GLenum nb = GL_NONE; glDrawBuffers(1, &nb); }
        glReadBuffer(GL_NONE);
        glEnable(GL_SCISSOR_TEST);
        glScissor(0, i * SM, SM, SM);
        glClear(GL_DEPTH_BUFFER_BIT);
        glDisable(GL_SCISSOR_TEST);
      }""")
rep("uniform sampler2DArrayShadow uShadow; uniform float uPlane;",
    "uniform sampler2DShadow uShadow; uniform float uPlane;")
rep("for(int i=0;i<8;i++) r+=texture(uShadow,vec4(t.xy+R*K[i]*px,c,t.z));",
    "for(int i=0;i<8;i++){ vec2 o=R*K[i]*px; r+=texture(uShadow,vec3(t.x+o.x,(t.y+o.y+c)*.25,t.z)); }")
rep("uniform sampler2DArrayShadow uShadow;", "uniform sampler2DShadow uShadow;")
rep("sh=texture(uShadow,vec4(t.xy,float(i),t.z-.001));",
    "sh=texture(uShadow,vec3(t.x,(t.y+float(i))*.25,t.z-.001));")
rep("tex(TU_SHADOW, GL_TEXTURE_2D_ARRAY, 0);", "tex(TU_SHADOW, GL_TEXTURE_2D, 0);")
rep("tex(TU_SHADOW, GL_TEXTURE_2D_ARRAY, smTex);", "tex(TU_SHADOW, GL_TEXTURE_2D, smTex);")
rep("""    glViewport(0, 0, SM, SM);
    tex(TU_SHADOW, GL_TEXTURE_2D, 0);
    if (lit)
      for (int c = 0; c < CASC; c++) {
        const mat4 &M_ = fr.sh[c];
        if (c == 0 || c == 3) {
          if (!redo[c]) continue;
          glBindFramebuffer(GL_FRAMEBUFFER, smFb[c]);
          glClear(GL_DEPTH_BUFFER_BIT);
          cast(M_, true, c ? nullptr : &inSh[0], TX(c));
          continue;
        }
        if (redo[c]) {
          glBindFramebuffer(GL_FRAMEBUFFER, keepFb[c - 1]);
          glClear(GL_DEPTH_BUFFER_BIT);
          cast(M_, true, nullptr, TX(c));
        }
        if (c == 2 && !redo[2] && (farTurn = !farTurn)) continue;  // what moves more than fifty metres away may do so every other picture
        glBindFramebuffer(GL_READ_FRAMEBUFFER, keepFb[c - 1]);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, smFb[c]);
        glBlitFramebuffer(0, 0, SM, SM, 0, 0, SM, SM, GL_DEPTH_BUFFER_BIT, GL_NEAREST);
        glBindFramebuffer(GL_FRAMEBUFFER, smFb[c]);
        cast(M_, false, &inSh[c], 0);
      }""",
    """    tex(TU_SHADOW, GL_TEXTURE_2D, 0);
    if (lit)
      for (int c = 0; c < CASC; c++) {
        const mat4 &M_ = fr.sh[c];
        auto layer = [&](int i) {
          glViewport(0, i * SM, SM, SM);
          glEnable(GL_SCISSOR_TEST);
          glScissor(0, i * SM, SM, SM);
        };
        if (c == 0 || c == 3) {
          if (!redo[c]) continue;
          glBindFramebuffer(GL_FRAMEBUFFER, smFb[c]);
          layer(c);
          glClear(GL_DEPTH_BUFFER_BIT);
          cast(M_, true, c ? nullptr : &inSh[0], TX(c));
          glDisable(GL_SCISSOR_TEST);
          continue;
        }
        if (redo[c]) {
          glBindFramebuffer(GL_FRAMEBUFFER, keepFb[c - 1]);
          layer(c - 1);
          glClear(GL_DEPTH_BUFFER_BIT);
          cast(M_, true, nullptr, TX(c));
          glDisable(GL_SCISSOR_TEST);
        }
        if (c == 2 && !redo[2] && (farTurn = !farTurn)) continue;
        glBindFramebuffer(GL_READ_FRAMEBUFFER, keepFb[c - 1]);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, smFb[c]);
        glBlitFramebuffer(0, (c - 1) * SM, SM, c * SM, 0, c * SM, SM, (c + 1) * SM, GL_DEPTH_BUFFER_BIT, GL_NEAREST);
        glBindFramebuffer(GL_FRAMEBUFFER, smFb[c]);
        layer(c);
        cast(M_, false, &inSh[c], 0);
        glDisable(GL_SCISSOR_TEST);
      }""")

# --- desktop-only GL state ---------------------------------------------------
rep("    glEnable(GL_DEPTH_CLAMP);\n", "")
rep("    glDisable(GL_DEPTH_CLAMP);\n", "")
rep("      glEnable(GL_CLIP_DISTANCE0);\n", "")
rep("      glDisable(GL_CLIP_DISTANCE0);\n", "")
rep("    glEnable(GL_MULTISAMPLE);\n", "")
rep("          if (pr == scene) glEnable(GL_SAMPLE_ALPHA_TO_COVERAGE);\n", "")
rep("      glDisable(GL_SAMPLE_ALPHA_TO_COVERAGE);\n", "")
# sample-mask fades/thin: no MSAA, so pick the majority side / skip thin
rep("""    if (!fades.empty()) {
      static const GLbitfield some[] = {0, 1, 9, 11, 15};
      glEnable(GL_SAMPLE_MASK);
      for (auto &q : fades) {
        const GLbitfield b = some[(int)(q.k * 4 + .5f)];
        glSampleMaski(0, q.rest ? 15 & ~b : b);
        see(view, {q.m}, v.eye, px, 0, 1e9f, &veil);
        opaque(scene, VP, v.eye, fw, fh, {});
      }
      glDisable(GL_SAMPLE_MASK);
    }""",
    """    for (auto &q : fades)
      if ((q.k >= .5f) != q.rest) {
        see(view, {q.m}, v.eye, px, 0, 1e9f, &veil);
        opaque(scene, VP, v.eye, fw, fh, {});
      }""")
rep("""    auto thinly = [&](const std::function<void(const std::vector<Batch> &)> &draw) {
      static const GLbitfield some[] = {11, 9, 1};
      if (!any) return;
      glEnable(GL_SAMPLE_MASK);
      for (int k = 0; k < 3; k++)
        if (!inThin[k].empty()) {
          glSampleMaski(0, some[k]);
          draw(inThin[k]);
        }
      glDisable(GL_SAMPLE_MASK);
    };""",
    """    auto thinly = [&](const std::function<void(const std::vector<Batch> &)> &draw) {
      (void)draw;  // no MSAA sample mask on Android: things in the camera's way are left out
    };""")
rep("    glMultiDrawArrays(GL_TRIANGLES, from.data(), many.data(), (GLsizei)from.size());",
    "    for (size_t i = 0; i < from.size(); i++) glDrawArrays(GL_TRIANGLES, from[i], many[i]);")

# --- GPU timing: no timer queries in ES3; time the render with a finish ------
rep("""  void clockStart() {
    if (tqTurn = (tqTurn + 1) & 3; tqTurn) return;
    if (!tq[0]) glGenQueries(4, tq);
    if (tqOn[tqAt]) {
      GLint ok = 0;
      glGetQueryObjectiv(tq[tqAt], GL_QUERY_RESULT_AVAILABLE, &ok);
      if (ok) {
        GLuint64 ns = 0;
        glGetQueryObjectui64v(tq[tqAt], GL_QUERY_RESULT, &ns);
        float ms = ns * 1e-6f;
        if (ms > .05f && ms < 400) {
          gpuMs = gpuMs == 0 ? ms : lerp(gpuMs, ms, .2f);
          pace();
        }
      }
    }
    glBeginQuery(GL_TIME_ELAPSED, tq[tqAt]);
  }
  void clockStop() {
    if (tqTurn) return;
    glEndQuery(GL_TIME_ELAPSED);
    tqOn[tqAt] = true;
    tqAt = (tqAt + 1) & 3;
  }""",
    """  std::chrono::steady_clock::time_point tqT0;
  void clockStart() {
    if (tqTurn = (tqTurn + 1) & 3; tqTurn) return;
    tqT0 = std::chrono::steady_clock::now();
  }
  void clockStop() {
    if (tqTurn) return;
    glFinish();  // one picture in four waits, so the dynamic resolution sees true GPU time
    float ms = std::chrono::duration<float, std::milli>(std::chrono::steady_clock::now() - tqT0).count();
    if (ms > .05f && ms < 400) {
      gpuMs = gpuMs == 0 ? ms : lerp(gpuMs, ms, .2f);
      pace();
    }
  }""")

# --- audio: waveOut -> AAudio -------------------------------------------------
rep("""    audioThread = std::thread([this] {
      WAVEFORMATEX wf{};
      wf.wFormatTag = 3;
      wf.nChannels = 2; wf.nSamplesPerSec = (DWORD)SR;
      wf.wBitsPerSample = 32; wf.nBlockAlign = 8; wf.nAvgBytesPerSec = (DWORD)SR * 8;
      HWAVEOUT wo = nullptr;
      if (waveOutOpen(&wo, WAVE_MAPPER, &wf, 0, 0, CALLBACK_NULL) != MMSYSERR_NOERROR) { unit = nullptr; return; }
      const int N = 2048, NB = 4;
      std::vector<float> L(N), Rr(N);
      std::vector<std::vector<float>> bufs(NB, std::vector<float>(N * 2));
      WAVEHDR hdr[NB]{};
      for (int i = 0; i < NB; i++) {
        hdr[i].lpData = (LPSTR)bufs[i].data();
        hdr[i].dwBufferLength = N * 8;
        waveOutPrepareHeader(wo, &hdr[i], sizeof(WAVEHDR));
        hdr[i].dwFlags |= WHDR_DONE;
      }
      int cur = 0;
      while (audioRun) {
        WAVEHDR &hd = hdr[cur];
        if (!(hd.dwFlags & WHDR_DONE)) { Sleep(2); continue; }
        Mixer::render(L.data(), Rr.data(), N);
        float *dst = bufs[cur].data();
        for (int i = 0; i < N; i++) { dst[i * 2] = L[i]; dst[i * 2 + 1] = Rr[i]; }
        hd.dwFlags &= ~WHDR_DONE;
        waveOutWrite(wo, &hd, sizeof(WAVEHDR));
        cur = (cur + 1) % NB;
      }
      waveOutReset(wo);
      for (int i = 0; i < NB; i++) waveOutUnprepareHeader(wo, &hdr[i], sizeof(WAVEHDR));
      waveOutClose(wo);
    });""",
    """    audioThread = std::thread([this] {
      AAudioStreamBuilder *b = nullptr;
      if (AAudio_createStreamBuilder(&b) != AAUDIO_OK) { unit = nullptr; return; }
      AAudioStreamBuilder_setDirection(b, AAUDIO_DIRECTION_OUTPUT);
      AAudioStreamBuilder_setSharingMode(b, AAUDIO_SHARING_MODE_SHARED);
      AAudioStreamBuilder_setPerformanceMode(b, AAUDIO_PERFORMANCE_MODE_LOW_LATENCY);
      AAudioStreamBuilder_setSampleRate(b, (int32_t)SR);
      AAudioStreamBuilder_setChannelCount(b, 2);
      AAudioStreamBuilder_setFormat(b, AAUDIO_FORMAT_PCM_FLOAT);
      AAudioStream *st = nullptr;
      aaudio_result_t r = AAudioStreamBuilder_openStream(b, &st);
      AAudioStreamBuilder_delete(b);
      if (r != AAUDIO_OK || !st) { unit = nullptr; return; }
      AAudioStream_setBufferSizeInFrames(st, AAudioStream_getFramesPerBurst(st) * 4);
      if (AAudioStream_requestStart(st) != AAUDIO_OK) {
        AAudioStream_close(st);
        unit = nullptr;
        return;
      }
      const int N = 1024;
      std::vector<float> L(N), Rr(N), buf(N * 2);
      while (audioRun) {
        Mixer::render(L.data(), Rr.data(), N);
        for (int i = 0; i < N; i++) { buf[i * 2] = L[i]; buf[i * 2 + 1] = Rr[i]; }
        int32_t done = 0;
        while (audioRun && done < N) {
          int32_t k = AAudioStream_write(st, buf.data() + done * 2, N - done, 100000000LL);
          if (k < 0) break;
          done += k;
        }
      }
      AAudioStream_requestStop(st);
      AAudioStream_close(st);
    });""")

# --- saves: APPDATA/Win32 file calls -> internal storage / POSIX -------------
rep("""  static std::string folder() {
    const char *h = getenv("APPDATA");
    return h && *h ? std::string(h) + "/GRIDLOCK 02" : "";
  }""",
    """  static std::string folder() {
    extern std::string gSaveDir;  // set by the Android tail from internalDataPath
    return gSaveDir;
  }""")
rep("if (i == dir.size() || dir[i] == '/') _mkdir(dir.substr(0, i).c_str());",
    "if (i == dir.size() || dir[i] == '/') ::mkdir(dir.substr(0, i).c_str(), 0777);")
rep('const std::string to = dir + "/" + name, tmp = to + "." + std::to_string((long)GetCurrentProcessId());',
    'const std::string to = dir + "/" + name, tmp = to + "." + std::to_string((long)getpid());')
rep("const int f = _open(tmp.c_str(), _O_WRONLY | _O_CREAT | _O_TRUNC | _O_BINARY, 0644);",
    "const int f = ::open(tmp.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0644);")
rep("const int k = _write(f, s.data() + n, (unsigned)(s.size() - n));",
    "const int k = (int)::write(f, s.data() + n, s.size() - n);")
rep("bool ok = n == s.size() && !_commit(f);",
    "bool ok = n == s.size() && !::fsync(f);")
rep("ok = !_close(f) && ok && MoveFileExA(tmp.c_str(), to.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH);",
    "ok = !::close(f) && ok && !::rename(tmp.c_str(), to.c_str());")
rep("if (!ok) _unlink(tmp.c_str());", "if (!ok) ::unlink(tmp.c_str());")
rep("bool ok = (st.st_mode & _S_IFREG) && st.st_size < 1 << 18;",
    "bool ok = S_ISREG(st.st_mode) && st.st_size < 1 << 18;")
rep("MoveFileExA(f.c_str(), aside.c_str(), MOVEFILE_REPLACE_EXISTING);",
    "::rename(f.c_str(), aside.c_str());")

rep("tex(TU_C, GL_TEXTURE_2D_MULTISAMPLE, msDep);", "tex(TU_C, GL_TEXTURE_2D, msDep);")

# Snapshot for the beefy-GPU shader set (v0.5 unified APK): full
# Android-adapted shaders before any lite stub below. Runtime picks
# full vs ultralite by renderer string + GL limits (Renderer::init).
FULL_SRC = s

# --- T310/GE8300 crash hardening (Jeff: died ~4/24 blocks = shader compile) --
# Shader compile/link failure used to exit(1) silently. Log it, fall back to a
# magenta program, keep going so the log (and game) survive.
rep("""  glCompileShader(s);
  GLint ok;
  glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
  if (!ok) {
    char log[4096];
    glGetShaderInfoLog(s, sizeof log, nullptr, log);
    fprintf(stderr, "shader %s failed:\\n%s\\n", name, log);
    exit(1);
  }
  return s;""",
    """  { char m[160]; snprintf(m, sizeof m, "compile %s %s", name, t == GL_VERTEX_SHADER ? "VS" : "FS"); gridLog(m); }
  glCompileShader(s);
  GLint ok;
  glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
  if (!ok) {
    char log[4096] = {};
    glGetShaderInfoLog(s, sizeof log, nullptr, log);
    char m[4400];
    snprintf(m, sizeof m, "SHADER FAIL %s %s: %s", name, t == GL_VERTEX_SHADER ? "VS" : "FS", log);
    gridLog(m);
    glDeleteShader(s);
    return 0;
  }
  return s;""")
rep("""  GLuint a = compileStage(GL_VERTEX_SHADER, name, vs, vsCommon, defs), b = compileStage(GL_FRAGMENT_SHADER, name, fs, fsCommon, defs);
  glAttachShader(p.id, a);
  glAttachShader(p.id, b);
  glLinkProgram(p.id);
  GLint ok;
  glGetProgramiv(p.id, GL_LINK_STATUS, &ok);
  if (!ok) {
    char log[4096];
    glGetProgramInfoLog(p.id, sizeof log, nullptr, log);
    fprintf(stderr, "link %s failed:\\n%s\\n", name, log);
    exit(1);
  }""",
    """  GLuint a = compileStage(GL_VERTEX_SHADER, name, vs, vsCommon, defs), b = compileStage(GL_FRAGMENT_SHADER, name, fs, fsCommon, defs);
  if (!a || !b) {  // one stage failed on this GPU: magenta fallback for both
    if (a) glDeleteShader(a);
    if (b) glDeleteShader(b);
    a = compileStage(GL_VERTEX_SHADER, "fallback", "void main(){gl_Position=vec4(0.,0.,0.,1.);}", false, "");
    b = compileStage(GL_FRAGMENT_SHADER, "fallback", "layout(location=0) out vec4 o; void main(){o=vec4(1.,0.,1.,1.);}", false, "");
  }
  glAttachShader(p.id, a);
  glAttachShader(p.id, b);
  glLinkProgram(p.id);
  GLint ok;
  glGetProgramiv(p.id, GL_LINK_STATUS, &ok);
  if (!ok) {
    char log[4096] = {};
    glGetProgramInfoLog(p.id, sizeof log, nullptr, log);
    char m[4400];
    snprintf(m, sizeof m, "LINK FAIL %s: %s", name, log);
    gridLog(m);
    glDeleteProgram(p.id);
    p.id = glCreateProgram();
    GLuint fa = compileStage(GL_VERTEX_SHADER, "fallback", "void main(){gl_Position=vec4(0.,0.,0.,1.);}", false, "");
    GLuint fb = compileStage(GL_FRAGMENT_SHADER, "fallback", "layout(location=0) out vec4 o; void main(){o=vec4(1.,0.,1.,1.);}", false, "");
    glAttachShader(p.id, fa);
    glAttachShader(p.id, fb);
    glLinkProgram(p.id);
    glDeleteShader(fa);
    glDeleteShader(fb);
  }""")
# Mirror (low) programs: 5 more huge scene compiles, never used in lite mode
# (mirror is lite-gated). Reuse scene programs; saves compile time/memory.
rep('if (f != FM_PANE) low[f] = makeProg(fam[f], VS_SCENE, FS_SCENE, d + "#define LOW\\n#define MIRROR\\n");',
    'low[f] = scene[f];  // Android lite: no mirrored scene, skip 5 extra scene compiles')
# Smaller shadows + wear texture for GE8300 memory/bandwidth
rep("static const int SM = 1024, CASC = 4", "static const int SM = 512, CASC = 4")
rep("const float px=1./1024.;", "const float px=1./512.;")
rep("""  void makeWear() {  // tiling road wear, 12 m across.  R: cracks  G: tar sealant  B: alligator cracking  A: drips
    const int N = 2048;""",
    """  void makeWear() {  // tiling road wear, 12 m across.  R: cracks  G: tar sealant  B: alligator cracking  A: drips
    const int N = 1024;  // Android lite (was 2048)""")
# Dynamic resolution: lower floor, lite never switches back off on tablet
rep("if (scale > .55f)\n        s = std::max(.55f, scale * .88f);",
    "if (scale > .4f)\n        s = std::max(.4f, scale * .88f);")
rep("else if (lite && gpuMs < budget * .3f) {", "else if (false) {  // Android: lite stays on")

# --- v0.3 ultralite: PowerVR GE8300 died compiling scene shaders (~5/24
# blocks = P_GROUND done, P_WALL compiling). FS_SCENE is 64KB; the driver
# compiler is the limit, not just runtime. Strip expensive helpers at
# preprocessor level (stubs), define LOW (hi=false: no bump/interior detail),
# cut loop counts everywhere. Visual cost: flat shop interiors/screens,
# simpler reflections, 6 lamps, 1-tap shadows. Gameplay unchanged.
def rep_re(pat, new, count=1):
    global s
    s2, n = re.subn(pat, lambda m: new, s, count=count, flags=re.S)
    assert n == count, f"regex patch matched {n}x (want {count}): {pat[:80]!r}"
    s = s2

# scene programs compile as LOW (hi=false)
rep('std::string d = std::string("#define COLOUR\\n#define ") + fam[f] + "\\n"',
    'std::string d = std::string("#define COLOUR\\n#define LOW\\n#define ") + fam[f] + "\\n"')
# common: envAt without street-canyon windows
rep_re(r"vec3 envAt\(vec3 d,float rough,float y\)\{.*?\n\}\n// Aerial perspective",
       "vec3 envAt(vec3 d,float rough,float y){ vec3 c=skyCol(vec3(d.x,abs(d.y),d.z));"
       " if(d.y<0.) c=mix(c,uPal[16].rgb,smoothstep(0.,-.12-rough*.3,d.y)); return c; }\n// Aerial perspective")
# common: 6 lamps not 16 (texelFetch loop is register-heavy)
rep("for(int k=0;k<16;k++)", "for(int k=0;k<6;k++)")
# common: no drop rings, single-tap river
rep_re(r"vec2 dropRings\(vec2 p,float cell,float rate\)\{.*?\n\}\n// River surface",
       "vec2 dropRings(vec2 p,float cell,float rate){ return vec2(0.); }\n// River surface")
rep_re(r"vec4 river\(vec2 p,float amp\)\{.*?return vec4\(s\*amp,v\*amp\*amp,a\.w\*\.25\+b\.w\*\.4\+c\.w\*\.35\); \}\n",
       "vec4 river(vec2 p,float amp){ vec2 w=vec2(-.79,.61)*uTime;"
       " vec4 a=texture(uWave,(p+w*1.7)/11.);"
       " return vec4(a.xy*amp,max(a.z-dot(a.xy,a.xy),0.)*amp*amp,a.w); }\n")
# scene: 1-tap shadows, no bump perturbation
rep_re(r"float shadowTap\(vec3 t,float c,mat2 R\)\{.*?\n\}\n",
       "float shadowTap(vec3 t,float c,mat2 R){ return texture(uShadow,vec3(t.x,(t.y+c)*.25,t.z)); }\n")
rep_re(r"vec3 bump\(vec3 n,float h,float k\)\{.*?\n\}\n",
       "vec3 bump(vec3 n,float h,float k){ return n; }\n")
# scene: mirror 1 tap, puddle loop capped, waves/wake loops cut
rep_re(r"vec3 mirror\(vec2 g\)\{.*?\n\}\n",
       "vec3 mirror(vec2 g){ return texture(uRefl,gl_FragCoord.xy/uRes+g).rgb; }\n")
rep("for(int i=0;i<uNPud;i++)", "for(int i=0;i<min(uNPud,4);i++)")
rep("float ph=nsl(p*.21,3.)*9.; for(int i=0;i<5;i++)",
    "float ph=nsl(p*.21,3.)*9.; for(int i=0;i<2;i++)")
rep("vec2 wakeRings(vec2 p){ vec2 g=vec2(0.); for(int i=0;i<8;i++)",
    "vec2 wakeRings(vec2 p){ vec2 g=vec2(0.); for(int i=0;i<3;i++)")
# rooms/interiors/screens: compact stubs (biggest P_WALL/P_RICH compile load)
rep_re(r"vec3 roomAt\(vec3 p,vec3 d,vec3 room,float r,float lit,float office\)\{.*?\n\}\n#endif",
       "vec3 roomAt(vec3 p,vec3 d,vec3 room,float r,float lit,float office){"
       " return bulb(r,office)*uGain*lit*.5+vec3(.10,.12,.16)*uPal[16].w; }\n#endif")
rep_re(r"vec3 shelves\(vec2 q,float rh,float seed,float f,float gaudy\)\{.*?\n\}\n// A dressed shop",
       "vec3 shelves(vec2 q,float rh,float seed,float f,float gaudy){"
       " float row=floor(q.y/rh); vec3 c=pack(h21(vec2(floor(q.x/.42)+seed*17.,row)));"
       " return mix(vec3(.05),c,step(.08,fract(q.y/rh))); }\n// A dressed shop")
rep_re(r"vec3 rail_\(vec2 q,float seed,float f,vec3 wall\)\{.*?\n\}\nvec3 interior",
       "vec3 rail_(vec2 q,float seed,float f,vec3 wall){"
       " return mix(wall,pack(h11(floor(q.x/.085)*.34+seed*9.)),step(.6,q.y)*step(q.y,1.52)); }\nvec3 interior")
rep_re(r"vec3 interior\(vec3 N,vec3 V,vec2 uv,float dist,float fw,float sh\)\{.*?\n\}\n// ---- moving pictures",
       "vec3 interior(vec3 N,vec3 V,vec2 uv,float dist,float fw,float sh){"
       " float si=floor(uv.x/25.2); vec3 p=vec3(uv.x-si*25.2,uv.y,0.);"
       " vec3 tone=mix(vec3(1.0,.90,.74),vec3(.84,.96,1.0),step(.45,h11(si*3.+.2)));"
       " vec3 c=p.y<2.3?shelves(p.xy,.36,h11(si+4.7),fw,.6):vec3(.40,.38,.34);"
       " return c*tone*uGain*.55+vec3(.20,.22,.26)*uPal[16].w; }\n// ---- moving pictures")
rep_re(r"float dancer\(vec2 p,float b\)\{.*?\n\}\nvec3 screenCol",
       "float dancer(vec2 p,float b){ return 1.; }\nvec3 screenCol")
rep_re(r"vec3 screenCol\(int ch,vec2 u,float a,float seed\)\{.*?\n\}\n#endif",
       "vec3 screenCol(int ch,vec2 u,float a,float seed){ float t=uTime;"
       " if(ch==0){ vec2 q=vec2(u.x*a,fract(u.y*3.)); float r=floor(u.y*3.);"
       " float s=ticker(q.x*3.9,(q.y-.16)*1.45,r,.010+.004*r);"
       " vec3 k=r<.5?vec3(1.,.55,.06):r<1.5?vec3(.95,.16,.10):vec3(.10,.30,.90);"
       " return mix(vec3(.02),k,s); }"
       " vec3 k=.5+.5*cos(6.28*(float(ch)*.13+u.y*.6+t*.1+vec3(0.,.33,.67)));"
       " float bars=step(.5,fract(u.x*7.+t*.2));"
       " return k*mix(.35,1.,bars)*(0.7+0.3*sin(t*2.+seed)); }\n#endif")
# post passes: fewer taps (warm-up renders these; GE8300 compile + runtime)
rep("for(int i=0;i<26;i++)", "for(int i=0;i<10;i++)")          # SSR march
rep("if(hit){ float a=s0,b=L; for(int i=0;i<5;i++)",
    "if(hit){ float a=s0,b=L; for(int i=0;i<3;i++)")          # SSR refine
rep("for(int i=0;i<12;i++){ float t=(float(i)+.5)/12.;",
    "for(int i=0;i<6;i++){ float t=(float(i)+.5)/6.;")        # AO
rep("float ao=clamp(1.-occ/12.*2.2,0.,1.);",
    "float ao=clamp(1.-occ/6.*2.2,0.,1.);")
rep("for(int i=0;i<36;i++){ float r=sqrt((float(i)+.5)/36.)",
    "for(int i=0;i<10;i++){ float r=sqrt((float(i)+.5)/10.)")  # DOF
rep("for(int i=0;i<16;i++){ vec2 v=u+d*(float(i)+jt)/16.*.85;",
    "for(int i=0;i<8;i++){ vec2 v=u+d*(float(i)+jt)/8.*.85;")  # god rays
rep("return g/16.*exp(-dot(a,a)*2.2);", "return g/8.*exp(-dot(a,a)*2.2);")
# SSR off in lite even when raining (warm-up rain render was the heaviest)
rep("if (raining || ((river || fr.envA.x > .05f) && !lite)) {",
    "if (!lite && (raining || river || fr.envA.x > .05f)) {")
# warm-up must not reset lite/scale back to desktop values
rep("    R.scale = 1;\n    R.lite = false;  // as if nothing had happened",
    "    R.scale = .5f;\n    R.lite = true;  // Android: lite stays on through warm-up and after")
# force driver compile at load time + log each program done, so the crash
# log / on-screen stage names the exact shader the driver died on
rep("""  return p;
}

// Side planes""",
    """  glFinish();
  { char m[160]; snprintf(m, sizeof m, "prog ok %s", name); gridLog(m); }
  return p;
}

// Side planes""")


# --- v0.4: Jeff's v0.3 crash log: P_BASE/P_GROUND ok, died compiling
# P_WALL FS on PowerVR GE8300 (ES 3.2, varyingVec=15, fragUniformVec=1024).
# Root cause candidates, all addressed: (1) every scene FS sent to the
# driver was the full 49KB FS_SCENE with all six families behind #ifdefs --
# the driver preprocessor/compiler chokes on the third such compile.
# Now each family gets its own pre-stripped VS/FS (max ~15KB + common),
# comments stripped. (2) Dynamic indexing of const arrays (WR[st],
# TN[clamp(...)], pack K[...]) is a known PowerVR compiler-crash trigger:
# replaced with ternary chains. (3) P_WALL/P_RICH bodies drastically
# simplified (fewer branches/noise taps); lit windows, brick, stone,
# glass, shops, screens, water kept in plainer form.
rep_re(r"vec3 pack\(float h\)\{.*?\n\}\n",
       "vec3 pack(float h){ float k=fract(h)*9.99;"
       " vec3 c=k<1.?vec3(.52,.07,.05):k<2.?vec3(.62,.44,.09):k<3.?vec3(.60,.57,.50):"
       "k<4.?vec3(.07,.14,.36):k<5.?vec3(.09,.27,.12):k<6.?vec3(.58,.24,.06):"
       "k<7.?vec3(.25,.15,.08):k<8.?vec3(.55,.48,.36):k<9.?vec3(.10,.30,.34):vec3(.44,.10,.16);"
       " return desat(c,.88); }\n")
rep_re(r"vec3 windowCol\(vec2 q,vec2 lo,vec2 up,float r,vec3 d,vec3 N,vec3 V,float sh,float fw,float lit,float office,float far\)\{.*?\n\}\n#endif",
       "vec3 windowCol(vec2 q,vec2 lo,vec2 up,float r,vec3 d,vec3 N,vec3 V,float sh,float fw,float lit,float office,float far){"
       " vec2 cq=clamp((q-lo)/(up-lo),0.,1.); vec3 b=bulb(r,office)*glint();"
       " vec3 in_=mix(vec3(.028,.032,.042)*uPal[16].w,b*uGain*.36,lit);"
       " float bl=h11(r*37.); vec3 day=ambient(N,vP.y)*.36+uSunCol*max(dot(N,uSun),0.)*sh*.42;"
       " float m=office>.5?above(1.-bl*bl*.95,cq.y,fw):above(.92-bl*.62,cq.y,fw);"
       " in_=mix(in_,vec3(.58,.55,.47)*(day+b*uGain*lit*.25),m*.8);"
       " return mix(in_,mix(vec3(.030,.034,.044)*uPal[16].w,b*uGain*.33,lit),far); }\n#endif")
rep_re(r"  bool lid=\(id==29\|\|id==28\).*?\n#endif\n\n#ifdef P_GROUND",
       """  bool lid=(id==29||id==28)&&abs(N.y)>.7,fac=id==29&&!lid,cur=id==28&&!lid,brick=id==1,stone=id==14; float pane=0.; vec3 glass=vec3(0.);
  if(fac||cur){
    vec3 R3=normalize(cross(vec3(0,1,0),N)+vec3(1e-4,0,0)); vec3 d=vec3(dot(-V,R3),-V.y,max(dot(V,N),.05)); float sh=dot(N,uSun)>0.?shadowAt(vP,Ng):0.; float bh=h11(floor(uv.x/64.)*1.7+3.),day=uPal[16].w; int st=int(par*8.+.5);
    if(fac){
      vec4 w=st==0?vec4(.62,.90,2.75,.15):st==1?vec4(.74,.85,2.85,.24):st==2?vec4(1.34,.95,2.45,.07):st==3?vec4(.72,.72,2.92,.34):st==4?vec4(1.34,.62,3.04,.50):st==5?vec4(1.46,.98,3.18,.06):st==6?vec4(1.30,.72,3.02,.20):vec4(.70,.90,2.80,.20);
      const vec2 P=vec2(3.2,3.4); vec2 id2=floor(uv/P),q=uv-id2*P-vec2(1.6,0.),lo=vec2(-w.x,w.y),up=vec2(w.x,w.z); float r=h21(id2*1.37+7.3),far=smoothstep(.40,1.0,max(f2.x/P.x,f2.y/P.y)),near=1.-smoothstep(.05,.14,fw),mean=(up.x-lo.x)*(up.y-lo.y)/(P.x*P.y);
      vec2 g=q+d.xy/d.z*w.w*near; float open=mix(inside(q,lo,up,f2),mean,far); pane=mix(open*inside(g,lo,up,f2),mean*.93,far);
      bool off=st>=3&&st<=5; float share=clamp(off?uOffice:uHomes,0.,.96); float lit=mix(step(1.-share,h21(id2*2.13+.7)),share,far);
      if(pane>.004){
        glass=windowCol(g,lo,up,r,d,N,V,sh,fw,lit,off?1.:0.,far);
        float fr=mix(1.-inside(g,lo+.05,up-.05,f2),.16,far); fr=max(fr,bar(g.y,(lo.y+up.y)*.5,.025,f2.y)); if(st==6) fr=max(fr,max(pline((g.x-lo.x)/.433,.035,f2.x/.433),pline((g.y-lo.y)/.46,.035,f2.y/.46)));
        vec3 R=reflect(-V,N); float F=mix(.05+.95*pow(1.-clamp(dot(N,V),0.,1.),5.),1.,off?.20:.11);
        glass=mix(glass,ENV(R,mix(.14,.40,smoothstep(.03,.25,fw))),F)+uSunCol*pow(max(dot(R,uSun),0.),mix(900.,120.,far))*sh*mix(7.,1.2,far);
        glass=mix(glass,vec3(.30,.28,.24)*(ambient(N,vP.y)*.8+uSunCol*max(dot(N,uSun),0.)*sh),fr);
      }
      brick=st==0||st==2||st==6||st==7; stone=!brick;
      float sill=inside(q,vec2(lo.x-.10,lo.y-.14),vec2(up.x+.10,lo.y),f2); alb=mix(alb,vec3(.42,.38,.30),sill*(1.-pane));
      if(st==5){ stone=false; rough=.35; metal=.15; }
      if(open-pane>.01){ alb*=.82; brick=stone=false; }
    } else {
      vec3 tn=st==0?vec3(.10,.22,.22):st==1?vec3(.20,.13,.07):st==2?vec3(.22,.24,.25):st==3?vec3(.035,.038,.045):st==4?vec3(.07,.20,.13):vec3(.09,.17,.30);
      const vec2 P=vec2(1.6,3.9); vec2 id2=floor(uv/P),q=uv-id2*P; float far=smoothstep(.40,1.0,max(f2.x/P.x,f2.y/P.y));
      float sp=1.-above(.98,q.y,f2.y),mu=max(pline(uv.x/P.x,.026,f2.x/P.x),bar(q.y,.98,.035,f2.y));
      float share=clamp(uOffice,0.,.97),lit=mix(step(1.-share,h21(vec2(floor(id2.x/3.),id2.y)*2.13+4.1)),share,far),r=h21(vec2(floor(id2.x/3.),id2.y)+bh*31.);
      vec3 b=mix(vec3(1.,.90,.72),vec3(.84,.96,1.),step(.5,fract(r*7.+bh)));
      vec3 in_=mix(vec3(.030,.034,.040)*day,b*uGain*.40*glint(),lit); in_*=mix(vec3(.9),tn*3.2,.6);
      in_=mix(in_,tn*(ambient(N,vP.y)+uSunCol*max(dot(N,uSun),0.)*sh)*.55,sp);
      vec3 R=reflect(-V,N); float F=mix(.05+.95*pow(1.-clamp(dot(N,V),0.,1.),5.),1.,.30);
      glass=mix(in_,ENV(R,mix(.10,.35,smoothstep(.03,.25,fw))),F)+uSunCol*pow(max(dot(R,uSun),0.),mix(1200.,160.,far))*sh*mix(9.,1.6,far);
      pane=1.-clamp(mu,0.,1.); alb=vec3(.30,.30,.31); metal=.5; rough=.4;
    }
  }
  if(lid){ float l=ns(vP.xz*.031); alb=mix(vec3(.17,.155,.14),vec3(.26,.245,.22),h21(floor(vP.xz/30.)))*(.6+.5*l); rough=.95; }
  if(pane<.996&&brick){
    vec2 sz=vec2(.215,.075),b=uv/sz,fb=f2/sz; float rowf=floor(b.y); b.x+=.5*mod(rowf,2.); vec2 c=vec2(floor(b.x),rowf); float far=smoothstep(.25,.9,fb.y);
    float m=max(pline(b.y,.075,fb.y),pline(b.x,.028,fb.x)); float v=mix(h21(c),.5,far);
    alb=desat(alb,.80)*(.70+.52*v)*(.80+.40*ns(uv*.09)); alb=mix(alb,vec3(.21,.195,.18),m); rough=.92;
  } else if(pane<.996&&stone){
    vec2 bs=fac?vec2(1.6,.85):mix(vec2(.9,.45),vec2(2.4,1.0),par); vec2 b=uv/bs; b.x+=.5*mod(floor(b.y),2.); float j=max(pline(b.x,.007/bs.x,f2.x/bs.x),pline(b.y,.007/bs.y,f2.y/bs.y));
    alb*=(.74+.20*mix(h21(floor(b)),.5,smoothstep(.4,1.2,fw/bs.y)))*(.72+.35*ns(uv*.13)); alb*=1.-.45*j; rough=.85;
  } else if(id==4){
    vec2 cid=floor(uv/vec2(3.1,3.3)),lq=vec2(uv.x-cid.x*3.1-1.55,uv.y-cid.y*3.3); float r=h21(cid*1.7+floor(vP.xz*.05)); float sh=shadowAt(vP,N); float far=smoothstep(.5,1.6,fw),lit=mix(step(1.-uHomes,fract(r*7.13)),uHomes,far);
    vec3 inn=windowCol(vec2(lq.x*1.05,lq.y),vec2(-.72,.9),vec2(.72,2.7),r,vec3(0.,-V.y,max(dot(V,N),.05)),N,V,sh,fw,lit,0.,far);
    vec3 R=reflect(-V,N); float F=mix(.05+.95*pow(1.-clamp(dot(N,V),0.,1.),5.),1.,.14);
    vec3 c=inn*.90*(1.-F)+ENV(R,mix(.05,.4,smoothstep(.03,.25,fw)))*F+uSunCol*pow(max(dot(R,uSun),0.),900.)*sh*6.; oC=vec4(fogged(c,vP),0.); return;
  }
#endif

#ifdef P_GROUND""")
rep_re(r"  if\(id==5\)\{.*?\n#endif\n\n#ifdef P_CUT",
       """  if(id==5){
    float sh=shadowAt(vP,N); vec3 inn=interior(N,V,uv,dist,fw,sh);
    vec3 R=reflect(-V,N); float F=mix(.05+.95*pow(1.-clamp(dot(N,V),0.,1.),5.),1.,.10);
    vec3 dl=vec3(0.),sl=dl; lamps(vP,N,V,.2,0.,dl,sl);
    vec3 c=inn*.90*(1.-F)+ENV(R,.10)*F+uSunCol*pow(max(dot(R,uSun),0.),900.)*sh*6.+sl*.6+dl*.05; oC=out_(c,0.); return;
  } else if(id==30){
    if(dot(vN.xyz,V)<0.){ oC=out_(vec3(.045,.047,.050)*(ambient(N,vP.y)+uSunCol*max(dot(N,uSun),0.)*shadowAt(vP,N)),0.); return; }
    int ch=int(par*16.+.5)&15; vec3 c=pow(max(screenCol(ch,clamp(uv,0.,1.),1.6,h21(floor(vP.xz*.1))),0.),vec3(1.6));
    c=c*max(em,1.2*uGain)*mix(.34,.52,uNight)+ENV(reflect(-V,N),.5)*.012; oC=out_(c,0.); return;
  } else if(id==10){
    vec2 p=vP.xz; float sh=shadowAt(vP,vec3(0,1,0)); vec2 g=waves(p,9.)*.016;
    N=normalize(vec3(-g.x,1.,-g.y)); vec3 R=reflect(-V,N); R.y=abs(R.y); float F=.02+.98*pow(1.-max(dot(N,V),0.),5.);
    vec3 bed=vec3(.22,.32,.33)*(.72+.4*ns(p*.3));
    vec3 deep=bed*(vec3(.16,.21,.27)*uPal[16].w+uSunCol*sh*.52); vec3 dl=vec3(0.),sl=dl; lamps(vP,N,V,.12,0.,dl,sl); deep+=bed*dl;
    vec3 c=deep*(1.-F)+ENV(R,.05)*F+uSunCol*pow(max(dot(N,normalize(V+uSun)),0.),700.)*sh*8.+sl; oC=out_(c,0.); return;
  } else if(id==27){
    vec2 p=vP.xz; float amp=.35+1.1*par,sh=shadowAt(vP,vec3(0,1,0)); vec4 wv=river(p,amp); vec2 g=wv.xy;
    N=normalize(vec3(-g.x,1.,-g.y)); float nv=max(dot(N,V),.001),F=.02+.98*pow(1.-max(nv,.06),5.); F*=1./(1.+wv.z*9.); vec3 R=reflect(-V,N); R.y=abs(R.y)+.02; R=normalize(R);
    vec3 body=alb*(uPal[8].rgb*.42+uSunCol*sh*.16*max(uSun.y,0.))*mix(.75,1.35,wv.w);
    vec3 c=body*(1.-F)+ENV(R,clamp(.12+wv.z*2.,0.,.6))*F;
    c+=uSunCol*sh*pow(max(dot(N,normalize(V+uSun)),0.),240.)*2.2;
    vec3 dl=vec3(0.),sl=dl; lamps(vP,N,V,.3,0.,dl,sl); c+=sl*.5+dl*alb*.3; oC=out_(c,0.); return;
  } else if(id==25){
    vec2 p=vP.xz; float l=ns(p*.021),q=ns(p*.13+.3),g=texture(uNoise,p*1.9).b;
    alb=desat(alb,.50)*vec3(1.04,1.,.90)*(.50+.36*l+.26*q)*(.72+.56*g);
    alb=mix(alb,vec3(.170,.135,.085)*(.7+.6*q),smoothstep(.62,.80,ns(p*.05+.13))*.60);
    rough=.92; wrap=.25; alb*=mix(1.,.72,uWet)*(1.+.8*uNight);
  } else if(id==26){
    float m=ns(vP.xz*.12),f=ns(vP.xz*.66+.3),g=texture(uNoise,vP.xz*.75).b;
    alb=desat(alb,.75)*(.62+.42*m+.34*f)*(.78+.44*g); alb*=mix(1.,.6,uWet); rough=mix(.90,.45,uWet*.8);
  }
#endif

#ifdef P_CUT""")

# Per-family pre-stripped scene shaders: evaluate the #ifdefs here, in
# Python, so the GE8300 driver only ever sees one family's code.
def strip_glsl(src, defs):
    out, stack = [], []
    for line in src.splitlines():
        t = line.strip()
        if t.startswith("#ifdef "):
            stack.append(t[7:].strip() in defs); continue
        if t.startswith("#ifndef "):
            stack.append(t[8:].strip() not in defs); continue
        if t.startswith("#if "):
            expr = re.sub(r"defined\((\w+)\)",
                          lambda m: "True" if m.group(1) in defs else "False", t[4:])
            expr = expr.replace("||", " or ").replace("&&", " and ").replace("!", " not ")
            stack.append(bool(eval(expr))); continue
        if t == "#else":
            stack[-1] = not stack[-1]; continue
        if t == "#endif":
            stack.pop(); continue
        if all(stack):
            line = re.sub(r"//.*$", "", line).rstrip()
            if line.strip():
                out.append(line)
    assert not stack, "unbalanced GLSL #if"
    return "\n".join(out) + "\n"

_sh = {m.group(1): m.group(2) for m in
       re.finditer(r'static const char \*(\w+) = R"GLSL\((.*?)\)GLSL";', s, re.S)}
_fams = ["P_BASE", "P_GROUND", "P_WALL", "P_RICH", "P_CUT", "P_PANE"]
_gen = ["// v0.4: per-family pre-stripped scene shaders (see patch.py)"]
for _f in _fams:
    _d = {"COLOUR", "LOW", _f}
    for _kind, _src in (("VS", _sh["VS_SCENE"]), ("FS", _sh["FS_SCENE"])):
        _body = strip_glsl(_src, _d)
        assert ")GLSL" not in _body
        _gen.append(f'static const char *{_kind}_{_f} = R"GLSL(\n{_body})GLSL";')
        print(f"{_kind}_{_f} {len(_body)} bytes")
for _name, _defs in (("VS_DEPTH", set()), ("VS_CUTDEPTH", {"CUTDEPTH"})):
    _body = strip_glsl(_sh["VS_SCENE"], _defs)
    _gen.append(f'static const char *{_name} = R"GLSL(\n{_body})GLSL";')
_gen.append("static const char *VS_FAM[6] = {VS_P_BASE, VS_P_GROUND, VS_P_WALL, VS_P_RICH, VS_P_CUT, VS_P_PANE};")
_gen.append("static const char *FS_FAM[6] = {FS_P_BASE, FS_P_GROUND, FS_P_WALL, FS_P_RICH, FS_P_CUT, FS_P_PANE};")
# v0.5 unified: full shader set for beefy GPUs, from the pre-stub snapshot.
# Same per-family stripping (compile safety), hi=true, full interiors /
# screens / lamps / reflections, plus LOW+MIRROR variants for puddle
# mirrors and full-tap post passes. Shadow px matched to the 512 atlas.
_full = {m.group(1): m.group(2) for m in
         re.finditer(r'static const char \*(\w+) = R"GLSL\((.*?)\)GLSL";', FULL_SRC, re.S)}
for _f in _fams:
    for _tag, _defs in (("FS_FULL_", {"COLOUR", _f}),
                        ("FS_FULL_LOW_", {"COLOUR", "LOW", "MIRROR", _f})):
        _body = strip_glsl(_full["FS_SCENE"], _defs).replace("1./1024.", "1./512.")
        assert ")GLSL" not in _body
        _gen.append(f'static const char *{_tag}{_f} = R"GLSL(\n{_body})GLSL";')
        print(f"{_tag}{_f} {len(_body)} bytes")
_gen.append("static const char *FS_FULL_FAM[6] = {FS_FULL_P_BASE, FS_FULL_P_GROUND, FS_FULL_P_WALL, FS_FULL_P_RICH, FS_FULL_P_CUT, FS_FULL_P_PANE};")
_gen.append("static const char *FS_FULL_LOW_FAM[6] = {FS_FULL_LOW_P_BASE, FS_FULL_LOW_P_GROUND, FS_FULL_LOW_P_WALL, FS_FULL_LOW_P_RICH, FS_FULL_LOW_P_CUT, FS_FULL_LOW_P_PANE};")
for _name in ("GLSL_COMMON", "FS_SSR", "FS_AO", "FS_BLUR", "FS_POST"):
    _body = strip_glsl(_full[_name], set())
    _gen.append(f'static const char *{_name}_FULL = R"GLSL(\n{_body})GLSL";')
    print(f"{_name}_FULL {len(_body)} bytes")
rep("struct Renderer {", "\n".join(_gen) + "\n\nstruct Renderer {")
rep("""      std::string d = std::string("#define COLOUR\\n#define LOW\\n#define ") + fam[f] + "\\n" + (f == FM_CUT ? LEAF_GLSL : "");
      scene[f] = makeProg(fam[f], VS_SCENE, FS_SCENE, d);""",
    """      scene[f] = makeProg(fam[f], VS_FAM[f], FS_FAM[f], f == FM_CUT ? LEAF_GLSL : "");""")
rep('depth = makeProg("depth", VS_SCENE, "void main(){}", "", false, false);',
    'depth = makeProg("depth", VS_DEPTH, "void main(){}", "", false, false);')
rep('depthCut = makeProg("depth cut-out", VS_SCENE, FS_DEPTH, std::string("#define CUTDEPTH\\n") + LEAF_GLSL, false, false);',
    'depthCut = makeProg("depth cut-out", VS_CUTDEPTH, FS_DEPTH, LEAF_GLSL, nullptr, nullptr);')
rep('depth = makeProg("depth", VS_DEPTH, "void main(){}", "", false, false);',
    'depth = makeProg("depth", VS_DEPTH, "void main(){}", "", nullptr, nullptr);')

# v0.5 unified APK: one binary, runtime GPU tier. PowerVR (GE8300 in the
# Pixileak) or tiny GL limits -> ultralite shaders; anything beefier ->
# full shaders. compileStage/makeProg take the common-shader source
# explicitly so each tier gets its own GLSL_COMMON.
rep("static GLuint compileStage(GLenum t, const char *name, const char *src, bool common, const std::string &defs) {",
    "static GLuint compileStage(GLenum t, const char *name, const char *src, const char *common, const std::string &defs) {")
rep('common ? GLSL_COMMON : ""', 'common ? common : ""')
rep('static Prog makeProg(const char *name, const char *vs, const char *fs, const std::string &defs = "", bool vsCommon = false, bool fsCommon = true) {',
    'static Prog makeProg(const char *name, const char *vs, const char *fs, const std::string &defs = "", const char *vsCommon = nullptr, const char *fsCommon = GLSL_COMMON) {')
rep('compileStage(GL_VERTEX_SHADER, "fallback", "void main(){gl_Position=vec4(0.,0.,0.,1.);}", false, "")',
    'compileStage(GL_VERTEX_SHADER, "fallback", "void main(){gl_Position=vec4(0.,0.,0.,1.);}", nullptr, "")', count=2)
rep('compileStage(GL_FRAGMENT_SHADER, "fallback", "layout(location=0) out vec4 o; void main(){o=vec4(1.,0.,1.,1.);}", false, "")',
    'compileStage(GL_FRAGMENT_SHADER, "fallback", "layout(location=0) out vec4 o; void main(){o=vec4(1.,0.,1.,1.);}", nullptr, "")', count=2)
rep("  Prog scene[FM_N], low[FM_N], depth, depthCut, sky, part, rainP, linz, ssr, ssrMix, air, copy, meter, ao, blur, down, up, post, ui;",
    "  Prog scene[FM_N], low[FM_N], depth, depthCut, sky, part, rainP, linz, ssr, ssrMix, air, copy, meter, ao, blur, down, up, post, ui;\n"
    "  bool ultraLite = false;  // set in init() from renderer + GL limits: PowerVR/tiny limits get ultralite shaders, beefy GPUs full")
rep("""  void init(const std::function<void(float)> &show) {  // show: told now and then how far it has come, 0 .. 1 of the whole start
    static const char *fam[FM_N] = {"P_BASE", "P_GROUND", "P_WALL", "P_RICH", "P_CUT", "P_PANE"};
    for (int f = 0; f < FM_N; f++) {
      scene[f] = makeProg(fam[f], VS_FAM[f], FS_FAM[f], f == FM_CUT ? LEAF_GLSL : "");
      low[f] = scene[f];  // Android lite: no mirrored scene, skip 5 extra scene compiles
      show(.1f + .05f * (f + 1));
    }""",
    """  void init(const std::function<void(float)> &show) {  // show: told now and then how far it has come, 0 .. 1 of the whole start
    {  // GPU tier: the Pixileak's PowerVR GE8300 dies compiling the full scene shaders; beefy GPUs get them
      const char *rend = (const char *)glGetString(GL_RENDERER);
      GLint var = 0, uni = 0;
      glGetIntegerv(GL_MAX_VARYING_VECTORS, &var);
      glGetIntegerv(GL_MAX_FRAGMENT_UNIFORM_VECTORS, &uni);
      ultraLite = (rend && (strstr(rend, "PowerVR") || strstr(rend, "GE8300"))) || var < 15 || uni < 512;
      lite = ultraLite;
      scale = ultraLite ? .5f : 1.f;
      char m[320];
      snprintf(m, sizeof m, "gpu tier %s renderer=%s varyingVec=%d fragUniformVec=%d", ultraLite ? "ultralite" : "full", rend ? rend : "?", (int)var, (int)uni);
      gridLog(m);
    }
    const char *common = ultraLite ? GLSL_COMMON : GLSL_COMMON_FULL;
    static const char *fam[FM_N] = {"P_BASE", "P_GROUND", "P_WALL", "P_RICH", "P_CUT", "P_PANE"};
    for (int f = 0; f < FM_N; f++) {
      scene[f] = makeProg(fam[f], VS_FAM[f], ultraLite ? FS_FAM[f] : FS_FULL_FAM[f], f == FM_CUT ? LEAF_GLSL : "", nullptr, common);
      if (ultraLite || f == FM_PANE) {
        low[f] = scene[f];  // ultralite: no mirrored scene, skip 5 extra scene compiles
      } else {
        char nm[32];
        snprintf(nm, sizeof nm, "%s low", fam[f]);
        low[f] = makeProg(nm, VS_FAM[f], FS_FULL_LOW_FAM[f], f == FM_CUT ? LEAF_GLSL : "", nullptr, common);
      }
      show(.1f + .05f * (f + 1));
    }""")
for _old, _new in [
    ('sky = makeProg("sky", VS_FULL, FS_SKY);',
     'sky = makeProg("sky", VS_FULL, FS_SKY, "", nullptr, common);'),
    ('part = makeProg("particles", VS_PART, FS_PART, "", true);',
     'part = makeProg("particles", VS_PART, FS_PART, "", common, common);'),
    ('rainP = makeProg("rain", VS_RAIN, FS_RAIN, "", true);',
     'rainP = makeProg("rain", VS_RAIN, FS_RAIN, "", common, common);'),
    ('linz = makeProg("depth resolve", VS_FULL, FS_LINZ);',
     'linz = makeProg("depth resolve", VS_FULL, FS_LINZ, "", nullptr, common);'),
    ('ssr = makeProg("reflections", VS_FULL, FS_SSR);',
     'ssr = makeProg("reflections", VS_FULL, ultraLite ? FS_SSR : FS_SSR_FULL, "", nullptr, common);'),
    ('ssrMix = makeProg("reflection mix", VS_FULL, FS_SSRMIX);',
     'ssrMix = makeProg("reflection mix", VS_FULL, FS_SSRMIX, "", nullptr, common);'),
    ('air = makeProg("air light", VS_FULL, FS_AIR);',
     'air = makeProg("air light", VS_FULL, FS_AIR, "", nullptr, common);'),
    ('copy = makeProg("copy", VS_FULL, FS_COPY);',
     'copy = makeProg("copy", VS_FULL, FS_COPY, "", nullptr, common);'),
    ('meter = makeProg("exposure meter", VS_FULL, FS_METER);',
     'meter = makeProg("exposure meter", VS_FULL, FS_METER, "", nullptr, common);'),
    ('ao = makeProg("ao", VS_FULL, FS_AO);',
     'ao = makeProg("ao", VS_FULL, ultraLite ? FS_AO : FS_AO_FULL, "", nullptr, common);'),
    ('blur = makeProg("blur", VS_FULL, FS_BLUR);',
     'blur = makeProg("blur", VS_FULL, ultraLite ? FS_BLUR : FS_BLUR_FULL, "", nullptr, common);'),
    ('down = makeProg("down", VS_FULL, FS_DOWN);',
     'down = makeProg("down", VS_FULL, FS_DOWN, "", nullptr, common);'),
    ('up = makeProg("up", VS_FULL, FS_UP);',
     'up = makeProg("up", VS_FULL, FS_UP, "", nullptr, common);'),
    ('post = makeProg("post", VS_FULL, FS_POST);',
     'post = makeProg("post", VS_FULL, ultraLite ? FS_POST : FS_POST_FULL, "", nullptr, common);'),
    ('ui = makeProg("ui", VS_UI, FS_UI, "", false, false);',
     'ui = makeProg("ui", VS_UI, FS_UI, "", nullptr, nullptr);'),
]:
    rep(_old, _new)
rep('prog = makeProg("ink", VS_INK, FS_INK, "", false, false);',
    'prog = makeProg("ink", VS_INK, FS_INK, "", nullptr, nullptr);')
rep('prog = makeProg("plan", VS_PLAN, FS_PLAN, "", false, false);',
    'prog = makeProg("plan", VS_PLAN, FS_PLAN, "", nullptr, nullptr);')
# warm-up: lite lock and 0.5 scale only on the ultralite tier
rep("    R.scale = .5f;\n    R.lite = true;  // Android: lite stays on through warm-up and after",
    "    R.scale = R.ultraLite ? .5f : 1.f;\n    R.lite = R.ultraLite;  // ultralite tier stays lite; beefy tier starts full, pace() may still drop it")

# v0.6 (23 Dec 2026, Jeff: v0.5 menu loads, music plays, background pink
# static stripes; v0.4 APK refused as not a package = versionCode 4
# downgrade under installed 5). Three ES3 faults the desktop driver
# forgave and PowerVR GE8300 does not:
# 1. makeTarget created every target as GL_RGBA/GL_FLOAT whatever the
#    internal format: RG16F/RG8/R32F/R11F_G11F_B10F are rejected
#    (GL_INVALID_OPERATION), leaving incomplete textures/FBOs; sampling
#    them is undefined on PowerVR (pink static via bloom/AO/Z).
# 2. TU_METER was texture unit 16; GE8300 has 16 units (0..15), so the
#    post pass meter sampler was out of range. Meter shares TU_DEF (9):
#    scene is done by the time eyeT is bound there, defTex rebinds next
#    frame.
# 3. Depth attachments were DEPTH_COMPONENT32F textures; use
#    DEPTH_COMPONENT24/UNSIGNED_INT like the shadow/roof maps.
# Plus: every target FBO completeness-checked and logged, RGBA8
# fallback if a float format is not renderable, all targets cleared at
# creation (no uninitialised static), default framebuffer cleared
# before post.
rep("enum Unit { TU_NOISE, TU_ATLAS, TU_REFL, TU_SHADOW, TU_WEAR, TU_LDAT, TU_LIDX, TU_WAVE, TU_WORDS, TU_DEF, TU_A, TU_B, TU_C, TU_D, TU_E, TU_LEAF, TU_METER };",
    "enum Unit { TU_NOISE, TU_ATLAS, TU_REFL, TU_SHADOW, TU_WEAR, TU_LDAT, TU_LIDX, TU_WAVE, TU_WORDS, TU_DEF, TU_A, TU_B, TU_C, TU_D, TU_E, TU_LEAF, TU_METER = TU_DEF };  // GE8300: 16 texture units (0..15); meter shares def's unit, bound after the scene pass")
rep("""  static Target makeTarget(int w, int h, GLenum fmt, bool dep) {
    Target t;
    t.w = w;
    t.h = h;
    glGenFramebuffers(1, &t.fb);
    glBindFramebuffer(GL_FRAMEBUFFER, t.fb);
    t.tex = makeTex(w, h, fmt, GL_RGBA, GL_FLOAT, nullptr);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, t.tex, 0);
    if (dep) {
      t.depth = makeTex(w, h, GL_DEPTH_COMPONENT32F, GL_DEPTH_COMPONENT, GL_FLOAT, nullptr, false);
      glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, t.depth, 0);
    }
    return t;
  }""",
    """  static Target makeTarget(int w, int h, GLenum fmt, bool dep) {
    Target t;
    t.w = w;
    t.h = h;
    // ES3: the format/type pair must match the internal format's
    // components or glTexImage2D is rejected and the texture is
    // incomplete (desktop GL forgave GL_RGBA/GL_FLOAT for everything).
    GLenum f = GL_RGBA, ty = GL_HALF_FLOAT;
    if (fmt == GL_RG16F) { f = GL_RG; ty = GL_HALF_FLOAT; }
    else if (fmt == GL_RG8) { f = GL_RG; ty = GL_UNSIGNED_BYTE; }
    else if (fmt == GL_R32F) { f = GL_RED; ty = GL_FLOAT; }
    else if (fmt == GL_R11F_G11F_B10F) { f = GL_RGB; ty = GL_FLOAT; }
    glGenFramebuffers(1, &t.fb);
    glBindFramebuffer(GL_FRAMEBUFFER, t.fb);
    t.tex = makeTex(w, h, fmt, f, ty, nullptr);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, t.tex, 0);
    if (dep) {
      t.depth = makeTex(w, h, GL_DEPTH_COMPONENT24, GL_DEPTH_COMPONENT, GL_UNSIGNED_INT, nullptr, false);
      glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, t.depth, 0);
    }
    GLenum st = glCheckFramebufferStatus(GL_FRAMEBUFFER);
    if (st != GL_FRAMEBUFFER_COMPLETE) {
      char m[160];
      snprintf(m, sizeof m, "target %dx%d fmt 0x%x incomplete 0x%x, falling back to RGBA8", w, h, (unsigned)fmt, (unsigned)st);
      gridLog(m);
      glDeleteTextures(1, &t.tex);
      t.tex = makeTex(w, h, GL_RGBA8, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
      glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, t.tex, 0);
      st = glCheckFramebufferStatus(GL_FRAMEBUFFER);
      snprintf(m, sizeof m, "target %dx%d RGBA8 status 0x%x", w, h, (unsigned)st);
      gridLog(m);
    }
    glViewport(0, 0, w, h);
    glClearColor(0, 0, 0, 0);
    glClearDepthf(1);
    glClear(GL_COLOR_BUFFER_BIT | (dep ? GL_DEPTH_BUFFER_BIT : 0));
    return t;
  }""")
rep("""    msCol = makeTex(w, h, GL_RGBA16F, GL_RGBA, GL_FLOAT, nullptr, false);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, msCol, 0);
    msDep = makeTex(w, h, GL_DEPTH_COMPONENT32F, GL_DEPTH_COMPONENT, GL_FLOAT, nullptr, false);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, msDep, 0);""",
    """    msCol = makeTex(w, h, GL_RGBA16F, GL_RGBA, GL_HALF_FLOAT, nullptr, false);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, msCol, 0);
    msDep = makeTex(w, h, GL_DEPTH_COMPONENT24, GL_DEPTH_COMPONENT, GL_UNSIGNED_INT, nullptr, false);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, msDep, 0);
    { GLenum st = glCheckFramebufferStatus(GL_FRAMEBUFFER);
      char m[160];
      snprintf(m, sizeof m, "main target %dx%d RGBA16F+DEPTH24 status 0x%x err 0x%x", w, h, (unsigned)st, (unsigned)glGetError());
      gridLog(m);
      if (st != GL_FRAMEBUFFER_COMPLETE) {  // no float render target on this GPU: 8-bit still beats static
        glDeleteTextures(1, &msCol);
        msCol = makeTex(w, h, GL_RGBA8, GL_RGBA, GL_UNSIGNED_BYTE, nullptr, false);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, msCol, 0);
        snprintf(m, sizeof m, "main target RGBA8 fallback status 0x%x", (unsigned)glCheckFramebufferStatus(GL_FRAMEBUFFER));
        gridLog(m);
      }
      glViewport(0, 0, w, h);
      glClearColor(0, 0, 0, 0);
      glClearDepthf(1);
      glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
    }""")
rep("""    glBindFramebuffer(GL_FRAMEBUFFER, outFb);
    glViewport(0, 0, outW, outH);""",
    """    glBindFramebuffer(GL_FRAMEBUFFER, outFb);
    glViewport(0, 0, outW, outH);
    glClearColor(0, 0, 0, 1);
    glClear(GL_COLOR_BUFFER_BIT);  // never show uninitialised framebuffer static""")

OUT.parent.mkdir(parents=True, exist_ok=True)
tail = (ROOT / "src" / "and_tail.cpp").read_text()
OUT.write_text(s + "\n// ---- Android tail (NativeActivity + EGL + touch), replacing Win32 ----\n" + tail)
print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")

