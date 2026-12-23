// Android tail for GRIDLOCK '02: NativeActivity + EGL/OpenGL ES 3 + touch
// controls, replacing the Win32 window block. The game above is unchanged.
// Personal-use port; original game by Bijan Bowen / OminousIndustries.
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <mutex>
#include <thread>
#include <csignal>
#include <unistd.h>
#include <jni.h>

std::string gSaveDir;  // internalDataPath + "/GRIDLOCK 02", set in onCreate
static std::string gLogA, gLogB;  // app-private crash logs (scoped storage hides these)
static std::string gLastLog;      // shown on the loading screen, so a crash names its stage
static std::string gLogBuf;       // whole session log, mirrored to Downloads (visible in Files)
static JavaVM *gVm = nullptr;
static jobject gActivity = nullptr;  // global ref
static int gSdk = 0;
static bool gInMirror = false;
// Mirror the session log to Downloads/gridlock-crash.log via MediaStore, so
// Jeff can actually find/send it (Android/data is hidden by scoped storage).
// Called before risky steps (shader compile) so the last line names the stage.
static void mirrorDownloads() {
  if (!gVm || !gActivity || gSdk < 29 || gInMirror) return;
  gInMirror = true;
  JNIEnv *env = nullptr;
  if (gVm->AttachCurrentThread(&env, nullptr) != JNI_OK || !env) { gInMirror = false; return; }
  auto clear = [&] { if (env->ExceptionCheck()) env->ExceptionClear(); };
  jclass actCls = env->GetObjectClass(gActivity);
  jmethodID getResolver = env->GetMethodID(actCls, "getContentResolver", "()Landroid/content/ContentResolver;");
  jobject resolver = getResolver ? env->CallObjectMethod(gActivity, getResolver) : nullptr;
  jclass dlCls = env->FindClass("android/provider/MediaStore$Downloads");
  jfieldID uriField = dlCls ? env->GetStaticFieldID(dlCls, "EXTERNAL_CONTENT_URI", "Landroid/net/Uri;") : nullptr;
  jobject uri = uriField ? env->GetStaticObjectField(dlCls, uriField) : nullptr;
  if (resolver && uri) {
    jclass resCls = env->GetObjectClass(resolver);
    jstring name = env->NewStringUTF("gridlock-crash.log");
    // delete any previous copy so the name stays exact (no "(1)" suffixes)
    jclass strCls = env->FindClass("java/lang/String");
    jobjectArray args = env->NewObjectArray(1, strCls, name);
    jmethodID del = env->GetMethodID(resCls, "delete", "(Landroid/net/Uri;Ljava/lang/String;[Ljava/lang/String;)I");
    if (del) env->CallIntMethod(resolver, del, uri, env->NewStringUTF("_display_name=?"), args);
    clear();
    jclass cvCls = env->FindClass("android/content/ContentValues");
    jobject cv = env->NewObject(cvCls, env->GetMethodID(cvCls, "<init>", "()V"));
    jmethodID put = env->GetMethodID(cvCls, "put", "(Ljava/lang/String;Ljava/lang/String;)V");
    env->CallVoidMethod(cv, put, env->NewStringUTF("_display_name"), name);
    env->CallVoidMethod(cv, put, env->NewStringUTF("mime_type"), env->NewStringUTF("text/plain"));
    env->CallVoidMethod(cv, put, env->NewStringUTF("relative_path"), env->NewStringUTF("Download"));
    jmethodID insert = env->GetMethodID(resCls, "insert", "(Landroid/net/Uri;Landroid/content/ContentValues;)Landroid/net/Uri;");
    jobject item = insert ? env->CallObjectMethod(resolver, insert, uri, cv) : nullptr;
    clear();
    if (item) {
      jmethodID open = env->GetMethodID(resCls, "openOutputStream", "(Landroid/net/Uri;Ljava/lang/String;)Ljava/io/OutputStream;");
      jobject out = open ? env->CallObjectMethod(resolver, open, item, env->NewStringUTF("wt")) : nullptr;
      clear();
      if (out) {
        jclass outCls = env->GetObjectClass(out);
        jbyteArray bytes = env->NewByteArray((jsize)gLogBuf.size());
        env->SetByteArrayRegion(bytes, 0, (jsize)gLogBuf.size(), (const jbyte *)gLogBuf.data());
        env->CallVoidMethod(out, env->GetMethodID(outCls, "write", "([B)V"), bytes);
        env->CallVoidMethod(out, env->GetMethodID(outCls, "close", "()V"));
        clear();
      }
    }
  }
  clear();
  gInMirror = false;
}
void gridLog(const char *msg) {
  gLastLog = msg;
  if (gLogBuf.size() < 200000) { gLogBuf += msg; gLogBuf += '\n'; }
  __android_log_print(ANDROID_LOG_INFO, "Gridlock02", "%s", msg);
  for (const std::string *path : {&gLogA, &gLogB}) {
    if (path->empty()) continue;
    if (FILE *f = fopen(path->c_str(), "a")) { fprintf(f, "%s\n", msg); fclose(f); }
  }
  // direct Downloads path works on older Android / some OEMs; harmless if denied
  if (FILE *f = fopen("/storage/emulated/0/Download/gridlock-crash.log", "w")) {
    fwrite(gLogBuf.data(), 1, gLogBuf.size(), f);
    fclose(f);
  }
  if (strstr(msg, "compile") || strstr(msg, "prog ok") || strstr(msg, "loading") ||
      strstr(msg, "session") || strstr(msg, "running") || strstr(msg, "FAIL"))
    mirrorDownloads();
}
static void onSignal(int sig) {
  char m[80]; snprintf(m, sizeof m, "CRASH signal %d", sig);
  gridLog(m);
  _exit(128 + sig);
}

static void alog(const char *fmt, ...) {
  char buf[512];
  va_list a;
  va_start(a, fmt);
  vsnprintf(buf, sizeof buf, fmt, a);
  va_end(a);
  gridLog(buf);
}
static double now() {
  using namespace std::chrono;
  return duration<double>(steady_clock::now().time_since_epoch()).count();
}

struct AndApp {
  ANativeActivity *act = nullptr;
  std::thread th;
  std::mutex mu;
  std::condition_variable cv;
  ANativeWindow *win = nullptr;
  AInputQueue *queue = nullptr;
  bool queueDirty = false, winDirty = false;
  bool quit = false, paused = false, focused = true;
  // EGL
  EGLDisplay dpy = EGL_NO_SURFACE;
  EGLContext ctx = EGL_NO_CONTEXT;
  EGLSurface surf = EGL_NO_SURFACE;
  EGLConfig cfg = nullptr;
  int pw = 1, ph = 1;
  bool ready = false;
  Held held;
  Pacer pace;

  // touch state
  struct Btn {
    const char *label;
    int src;      // Held source (mac code / SRC_*)
    float x, y;   // canvas coords, computed in layout()
    float r;
    bool down = false;
    int ptr = -1;
  };
  std::vector<Btn> btns;
  int joyPtr = -1, lookPtr = -1, menuPtr = -1;
  float joyOx = 0, joyOy = 0, joyX = 0, joyY = 0;  // canvas coords
  float lookLx = 0, lookLy = 0;                    // pixels
  bool sprintToggle = false;
  int wpn = 0;

  float canvasW() const { return 720.f * pw / std::max(1, ph); }
  void layout() {
    float W = canvasW(), H = 720;
    btns = {
        {"FIRE", SRC_LEFT, W - 105, 150, 64},   {"AIM", SRC_RIGHT, W - 238, 118, 48},
        {"JUMP", 49, W - 100, 292, 48},         {"CAR", 3, W - 238, 258, 48},
        {"BOARD", 5, W - 362, 140, 42},         {"ACT", 14, W - 362, 252, 42},
        {"TRICK", 38, W - 362, 362, 42},        {"HORN", 4, W - 238, 378, 42},
        {"||", 53, 58, H - 58, 40},             {"MAP", 46, 162, H - 58, 40},
        {"CAM", 8, W - 58, H - 58, 40},         {"WPN", -2, W - 162, H - 58, 40},
        {"RADIO", 11, W - 272, H - 58, 40},     {"RUN", -3, 150, 330, 44},
    };
  }
  void toCanvas(float px, float py, float &cx, float &cy) const {
    cx = px * canvasW() / std::max(1, pw);
    cy = 720.f - py * 720.f / std::max(1, ph);
  }
  bool menus() const { return game.mode == Game::TITLE || game.mode == Game::PAUSE; }

  void setBtn(Btn &b, bool down) {
    if (b.down == down) return;
    b.down = down;
    if (b.src >= 0) held.set(b.src, down, game.in);
    else if (down && b.src == -2) {  // weapon cycle 1..4
      held.set(18 + wpn, true, game.in);
      held.set(18 + wpn, false, game.in);
      wpn = (wpn + 1) % 4;
    } else if (down && b.src == -3) {  // sprint toggle
      sprintToggle = !sprintToggle;
      held.set(SRC_SHIFT, sprintToggle, game.in);
    }
  }
  void joyKeys() {
    float dx = joyX - joyOx, dy = joyY - joyOy;
    float m = sqrtf(dx * dx + dy * dy);
    bool on = joyPtr >= 0 && m > 26;
    held.set(13, on && dy > 26, game.in);    // W
    held.set(1, on && dy < -26, game.in);    // S
    held.set(0, on && dx < -26, game.in);    // A
    held.set(2, on && dx > 26, game.in);     // D
    if (!sprintToggle) held.set(SRC_SHIFT, joyPtr >= 0 && m > 105, game.in);
  }
  void releaseAll() {
    for (auto &b : btns) {
      b.ptr = -1;
      setBtn(b, false);
    }
    joyPtr = lookPtr = menuPtr = -1;
    sprintToggle = false;
    held.none(game.in);
    front.press = false;
  }

  void touchDown(int id, float px, float py) {
    float cx, cy;
    toCanvas(px, py, cx, cy);
    if (menus()) {
      menuPtr = id;
      front.point(px / std::max(1, pw), 1.f - py / std::max(1, ph));
      front.press = true;
      return;
    }
    for (auto &b : btns) {
      float dx = cx - b.x, dy = cy - b.y;
      if (dx * dx + dy * dy < b.r * b.r * 1.44f && b.ptr < 0) {
        b.ptr = id;
        setBtn(b, true);
        return;
      }
    }
    if (cx < canvasW() * .42f && cy < 430 && joyPtr < 0) {
      joyPtr = id;
      joyOx = joyX = cx;
      joyOy = joyY = cy;
      return;
    }
    if (lookPtr < 0) {
      lookPtr = id;
      lookLx = px;
      lookLy = py;
    }
  }
  void touchMove(int id, float px, float py) {
    float cx, cy;
    toCanvas(px, py, cx, cy);
    if (id == menuPtr) {
      front.point(px / std::max(1, pw), 1.f - py / std::max(1, ph));
    } else if (id == joyPtr) {
      joyX = cx;
      joyY = cy;
      joyKeys();
    } else if (id == lookPtr) {
      game.in.mx += (px - lookLx) * 1.7f;
      game.in.my += (py - lookLy) * 1.7f;
      lookLx = px;
      lookLy = py;
    }
  }
  void touchUp(int id) {
    if (id == menuPtr) {
      menuPtr = -1;
      front.click = front.press;
      front.press = false;
    }
    if (id == joyPtr) {
      joyPtr = -1;
      joyKeys();
    }
    if (id == lookPtr) lookPtr = -1;
    for (auto &b : btns)
      if (b.ptr == id) {
        b.ptr = -1;
        setBtn(b, false);
      }
  }

  static int keySrc(int32_t code) {
    switch (code) {
      case AKEYCODE_W: return 13;
      case AKEYCODE_A: return 0;
      case AKEYCODE_S: return 1;
      case AKEYCODE_D: return 2;
      case AKEYCODE_SPACE: return 49;
      case AKEYCODE_SHIFT_LEFT: return SRC_SHIFT;
      case AKEYCODE_CTRL_LEFT: return SRC_CTRL;
      case AKEYCODE_ESCAPE: return 53;
      case AKEYCODE_ENTER: return 36;
      case AKEYCODE_TAB: return 48;
      default: return -1;
    }
  }
  bool handleEvent(AInputEvent *e) {
    int32_t type = AInputEvent_getType(e);
    if (type == AINPUT_EVENT_TYPE_MOTION) {
      int32_t act = AMotionEvent_getAction(e);
      int32_t what = act & AMOTION_EVENT_ACTION_MASK;
      size_t idx = (size_t)((act >> AMOTION_EVENT_ACTION_POINTER_INDEX_SHIFT) & 0xff);
      if (what == AMOTION_EVENT_ACTION_DOWN || what == AMOTION_EVENT_ACTION_POINTER_DOWN) {
        touchDown(AMotionEvent_getPointerId(e, idx), AMotionEvent_getX(e, idx), AMotionEvent_getY(e, idx));
      } else if (what == AMOTION_EVENT_ACTION_MOVE) {
        for (size_t i = 0; i < AMotionEvent_getPointerCount(e); i++)
          touchMove(AMotionEvent_getPointerId(e, i), AMotionEvent_getX(e, i), AMotionEvent_getY(e, i));
      } else if (what == AMOTION_EVENT_ACTION_UP || what == AMOTION_EVENT_ACTION_POINTER_UP) {
        touchUp(AMotionEvent_getPointerId(e, idx));
      } else if (what == AMOTION_EVENT_ACTION_CANCEL) {
        releaseAll();
      }
      return true;
    }
    if (type == AINPUT_EVENT_TYPE_KEY) {
      int32_t code = AKeyEvent_getKeyCode(e);
      bool down = AKeyEvent_getAction(e) == AKEY_EVENT_ACTION_DOWN;
      if (code == AKEYCODE_BACK) {
        if (down) held.set(53, true, game.in);
        else held.set(53, false, game.in);
        return true;
      }
      int src = keySrc(code);
      if (src >= 0) {
        held.set(src, down, game.in);
        return true;
      }
    }
    return false;
  }
  void pumpInput() {
    AInputQueue *q;
    {
      std::lock_guard<std::mutex> lk(mu);
      q = queue;
    }
    if (!q) return;
    AInputEvent *e = nullptr;
    while (AInputQueue_getEvent(q, &e) >= 0) {
      if (AInputQueue_preDispatchEvent(q, e)) continue;
      AInputQueue_finishEvent(q, e, handleEvent(e) ? 1 : 0);
    }
  }

  bool eglInit() {
    dpy = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (dpy == EGL_NO_SURFACE || !eglInitialize(dpy, nullptr, nullptr)) {
      alog("eglInitialize failed %d", eglGetError());
      return false;
    }
    const EGLint attrs[] = {EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT,
                            EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8,
                            EGL_DEPTH_SIZE, 24, EGL_NONE};
    EGLint n = 0;
    if (!eglChooseConfig(dpy, attrs, &cfg, 1, &n) || n < 1) {
      alog("eglChooseConfig failed %d", eglGetError());
      return false;
    }
    const EGLint ctxAttrs[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
    ctx = eglCreateContext(dpy, cfg, EGL_NO_CONTEXT, ctxAttrs);
    if (ctx == EGL_NO_CONTEXT) {
      alog("eglCreateContext failed %d", eglGetError());
      return false;
    }
    return true;
  }
  bool makeSurface() {
    ANativeWindow *w;
    {
      std::lock_guard<std::mutex> lk(mu);
      w = win;
    }
    if (!w) return false;
    ANativeWindow_setBuffersGeometry(w, 0, 0, WINDOW_FORMAT_RGBA_8888);
    surf = eglCreateWindowSurface(dpy, cfg, w, nullptr);
    if (surf == EGL_NO_SURFACE) {
      alog("eglCreateWindowSurface failed %d", eglGetError());
      return false;
    }
    if (!eglMakeCurrent(dpy, surf, surf, ctx)) {
      alog("eglMakeCurrent failed %d", eglGetError());
      return false;
    }
    eglSwapInterval(dpy, 1);
    EGLint width = 0, height = 0;
    eglQuerySurface(dpy, surf, EGL_WIDTH, &width);
    eglQuerySurface(dpy, surf, EGL_HEIGHT, &height);
    pw = std::max(1, (int)width);
    ph = std::max(1, (int)height);
    layout();
    alog("surface %dx%d GL %s / %s", pw, ph, glGetString(GL_VERSION), glGetString(GL_RENDERER));
    const char *ext = (const char *)glGetString(GL_EXTENSIONS);
    alog("EXT_color_buffer_float=%d", ext && strstr(ext, "GL_EXT_color_buffer_float") ? 1 : 0);
    GLint v[4] = {};
    glGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS, &v[0]);
    glGetIntegerv(GL_MAX_FRAGMENT_UNIFORM_VECTORS, &v[1]);
    glGetIntegerv(GL_MAX_VARYING_VECTORS, &v[2]);
    glGetIntegerv(GL_MAX_TEXTURE_SIZE, &v[3]);
    alog("limits texUnits=%d fragUniformVec=%d varyingVec=%d maxTex=%d", v[0], v[1], v[2], v[3]);
    return true;
  }
  void dropSurface() {
    if (surf != EGL_NO_SURFACE) {
      eglMakeCurrent(dpy, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
      eglDestroySurface(dpy, surf);
      surf = EGL_NO_SURFACE;
    }
  }
  float lastK = -1;
  void loading(float k) {
    if (k != lastK) { lastK = k; alog("loading %.2f (%d/24 blocks)", k, (int)(k * 24 + .5f)); }
    pumpInput();
    if (surf == EGL_NO_SURFACE) return;
    front.loading(k, 0, pw, ph);
    ink.begin(0, pw, ph);
    ink.text(FN_CAPS, 16, 70, ink.H - 142, Ink::C(Ink::PAPER, .75f), gLastLog, -1);
    ink.flush();
    eglSwapBuffers(dpy, surf);
  }
  void drawTouch() {
    if (menus()) return;
    ink.begin(0, pw, ph);
    float W = canvasW();
    (void)W;
    // joystick
    float bx = joyPtr >= 0 ? joyOx : 150, by = joyPtr >= 0 ? joyOy : 150;
    ink.disc(bx, by, 92, Ink::C(0x0d0c11, .30f), 2, Ink::C(0xf7f0de, .35f));
    float kx = bx, ky = by;
    if (joyPtr >= 0) {
      float dx = joyX - joyOx, dy = joyY - joyOy, m = sqrtf(dx * dx + dy * dy);
      if (m > 62) {
        dx *= 62 / m;
        dy *= 62 / m;
      }
      kx += dx;
      ky += dy;
    }
    ink.disc(kx, ky, 40, Ink::C(0xf7f0de, .35f));
    for (auto &b : btns) {
      bool on = b.down || (b.src == -3 && sprintToggle);
      ink.disc(b.x, b.y, b.r, Ink::C(on ? 0xfbb51c : 0x0d0c11, on ? .55f : .32f), 2, Ink::C(0xf7f0de, .4f));
      ink.text(FN_CAPS, b.r > 55 ? 30 : 24, b.x, b.y, Ink::C(0xf7f0de, .9f), b.label, 0);
    }
    ink.flush();
  }
  void picture() {
    const double t0 = now();
    const float dt = pace.step(t0);
    float scale = std::min(1.f, (R.ultraLite ? 960.f : 1920.f) / pw);  // render cap by GPU tier
    game.frame(dt, 0, pw, ph, scale * R.scale);
    drawTouch();
    pace.cost((float)(now() - t0) * 1000);
    eglSwapBuffers(dpy, surf);
    pace.shown(t0, now());
  }

  void run() {
    ALooper *looper = ALooper_prepare(ALOOPER_PREPARE_ALLOW_NON_CALLBACKS);
    // wait for the first window
    {
      std::unique_lock<std::mutex> lk(mu);
      cv.wait(lk, [&] { return win != nullptr || quit; });
      if (quit) return;
    }
    if (!eglInit() || !makeSurface()) return;
    saves.open(Saves::folder());
    game.init([this](float k) { loading(k); });
    game.warm(0, pw, ph, std::min(1.f, (R.ultraLite ? 960.f : 1920.f) / pw) * (R.ultraLite ? .5f : 1.f), [this](float k) { loading(.95f + .05f * k); });
    game.in = Input();
    held.none(game.in);
    // mobile starting point: dynamic resolution climbs if the GPU copes
    R.scale = R.ultraLite ? .5f : 1.f;
    R.lite = R.ultraLite;
    R.budget = R.ultraLite ? 33.f : 16.7f;  // ultralite: steady 30 fps; full tier aims at 60, dynamic resolution adapts
    pace.screen(60);
    ready = true;
    snd.start();
    alog("running");
    while (!quit && !front.quit) {
      // attach input queue when it (re)appears
      {
        std::lock_guard<std::mutex> lk(mu);
        if (queueDirty) {
          queueDirty = false;
          if (queue) AInputQueue_attachLooper(queue, looper, 1, nullptr, nullptr);
        }
        if (winDirty) {
          winDirty = false;
          if (!win) {
            dropSurface();
          } else if (surf == EGL_NO_SURFACE) {
            makeSurface();
          } else {
            EGLint width = 0, height = 0;
            eglQuerySurface(dpy, surf, EGL_WIDTH, &width);
            eglQuerySurface(dpy, surf, EGL_HEIGHT, &height);
            if (width > 0 && (width != pw || height != ph)) {
              pw = width;
              ph = height;
              layout();
            }
          }
        }
      }
      ALooper_pollOnce(surf == EGL_NO_SURFACE || paused ? 100 : 0, nullptr, nullptr, nullptr);
      pumpInput();
      if (paused || surf == EGL_NO_SURFACE) {
        ears.away = true;
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
        continue;
      }
      ears.away = !focused;
      R.dozing = menus() && false;
      picture();
    }
    releaseAll();
    saves.quit();
    snd.stop();
    dropSurface();
    if (ctx != EGL_NO_CONTEXT) eglDestroyContext(dpy, ctx);
    if (dpy != EGL_NO_SURFACE) eglTerminate(dpy);
    if (front.quit && act) ANativeActivity_finish(act);
  }
};
static AndApp app;

static void onStart(ANativeActivity *) {}
static void onResume(ANativeActivity *) {
  std::lock_guard<std::mutex> lk(app.mu);
  app.paused = false;
  app.cv.notify_all();
}
static void onPause(ANativeActivity *) {
  {
    std::lock_guard<std::mutex> lk(app.mu);
    app.paused = true;
  }
  if (app.ready && game.mode == Game::PLAY) {
    game.mode = Game::PAUSE;
    front.openPause();
  }
  app.releaseAll();
}
static void onStop(ANativeActivity *) {}
static void onDestroy(ANativeActivity *) {
  {
    std::lock_guard<std::mutex> lk(app.mu);
    app.quit = true;
    app.paused = false;
    app.cv.notify_all();
  }
  if (app.th.joinable()) app.th.join();
}
static void onFocus(ANativeActivity *, int has) { app.focused = has != 0; }
static void onWinCreated(ANativeActivity *, ANativeWindow *w) {
  ANativeWindow_acquire(w);
  std::lock_guard<std::mutex> lk(app.mu);
  app.win = w;
  app.winDirty = true;
  app.cv.notify_all();
}
static void onWinResized(ANativeActivity *, ANativeWindow *) {
  std::lock_guard<std::mutex> lk(app.mu);
  app.winDirty = true;
}
static void onWinDestroyed(ANativeActivity *, ANativeWindow *w) {
  {
    std::lock_guard<std::mutex> lk(app.mu);
    if (app.win == w) app.win = nullptr;
    app.winDirty = true;
  }
  // give the game thread a moment to drop the EGL surface
  std::this_thread::sleep_for(std::chrono::milliseconds(120));
  ANativeWindow_release(w);
}
static void onQueueCreated(ANativeActivity *, AInputQueue *q) {
  std::lock_guard<std::mutex> lk(app.mu);
  app.queue = q;
  app.queueDirty = true;
}
static void onQueueDestroyed(ANativeActivity *, AInputQueue *q) {
  std::lock_guard<std::mutex> lk(app.mu);
  if (app.queue == q) app.queue = nullptr;
  app.queueDirty = true;
}
static void onConfig(ANativeActivity *) {}
static void onLowMem(ANativeActivity *) {}

extern "C" void ANativeActivity_onCreate(ANativeActivity *activity, void *, size_t) {
  app.act = activity;
  gVm = (JavaVM *)activity->vm;
  gSdk = activity->sdkVersion;
  if (activity->env && activity->clazz)
    gActivity = ((JNIEnv *)activity->env)->NewGlobalRef((jobject)activity->clazz);
  if (activity->internalDataPath) gSaveDir = std::string(activity->internalDataPath) + "/GRIDLOCK 02";
  if (activity->externalDataPath) gLogA = std::string(activity->externalDataPath) + "/gridlock-crash.log";
  if (activity->internalDataPath) gLogB = std::string(activity->internalDataPath) + "/gridlock-crash.log";
  // append, never truncate: a relaunch after a crash must not wipe the evidence
  signal(SIGSEGV, onSignal); signal(SIGABRT, onSignal); signal(SIGBUS, onSignal);
  signal(SIGILL, onSignal); signal(SIGFPE, onSignal);
  alog("=== session v0.5-unified ===");
  activity->callbacks->onStart = onStart;
  activity->callbacks->onResume = onResume;
  activity->callbacks->onPause = onPause;
  activity->callbacks->onStop = onStop;
  activity->callbacks->onDestroy = onDestroy;
  activity->callbacks->onWindowFocusChanged = onFocus;
  activity->callbacks->onNativeWindowCreated = onWinCreated;
  activity->callbacks->onNativeWindowResized = onWinResized;
  activity->callbacks->onNativeWindowDestroyed = onWinDestroyed;
  activity->callbacks->onInputQueueCreated = onQueueCreated;
  activity->callbacks->onInputQueueDestroyed = onQueueDestroyed;
  activity->callbacks->onConfigurationChanged = onConfig;
  activity->callbacks->onLowMemory = onLowMem;
  alog("onCreate sdk=%d save=%s", activity->sdkVersion, gSaveDir.c_str());
  app.th = std::thread([] { app.run(); });
}
