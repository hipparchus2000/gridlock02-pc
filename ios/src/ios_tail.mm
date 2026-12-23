// iOS tail for GRIDLOCK '02: UIKit + EAGL/OpenGL ES 3 + touch controls,
// replacing the Win32 window block. The game above is unchanged; the GLES3
// shader/texture patches are the Android port's (see tools/patch.py).
//
// UNTESTED: no Apple Developer subscription (GBP 79/year), so this has
// never been compiled in Xcode or run on a device/simulator. Expect to fix
// small things on first build. See ../README.md.
// Personal-use port; original game by Bijan Bowen / OminousIndustries.
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdarg>
#include <mutex>
#include <thread>
#include <vector>
#include <csignal>
#include <unistd.h>

#import <UIKit/UIKit.h>
#import <QuartzCore/QuartzCore.h>
#import <OpenGLES/EAGL.h>
#import <AudioToolbox/AudioToolbox.h>
#import <AVFoundation/AVFoundation.h>

std::string gSaveDir;  // Documents/GRIDLOCK 02, set at launch
static std::string gLogPath;
static std::string gLastLog;  // shown on the loading screen, so a crash names its stage

void gridLog(const char *msg) {
  gLastLog = msg;
  NSLog(@"Gridlock02: %s", msg);
  if (!gLogPath.empty())
    if (FILE *f = fopen(gLogPath.c_str(), "a")) {
      fprintf(f, "%s\n", msg);
      fclose(f);
    }
}
static void onSignal(int sig) {
  char m[80];
  snprintf(m, sizeof m, "CRASH signal %d", sig);
  gridLog(m);
  _exit(128 + sig);
}
static void ilog(const char *fmt, ...) {
  char buf[512];
  va_list a;
  va_start(a, fmt);
  vsnprintf(buf, sizeof buf, fmt, a);
  va_end(a);
  gridLog(buf);
}
static double nowSec() {
  using namespace std::chrono;
  return duration<double>(steady_clock::now().time_since_epoch()).count();
}

// ---- AAudio subset over a RemoteIO AudioUnit (declared in ios_compat.h) --
struct AAudioStreamBuilder {
  int32_t rate = 44100, channels = 2;
};
struct AAudioStream {
  AudioUnit unit = nullptr;
  int32_t rate = 44100, channels = 2;
  std::vector<float> ring;  // interleaved frames, capacity in frames below
  size_t capFrames = 16384, head = 0, count = 0;  // head = read frame
  std::mutex mu;
  std::condition_variable cv;
  bool running = false, closed = false;
};
static OSStatus audioRender(void *ref, AudioUnitRenderActionFlags *, const AudioTimeStamp *,
                            UInt32, UInt32 frames, AudioBufferList *io) {
  auto *st = (AAudioStream *)ref;
  float *dst = (float *)io->mBuffers[0].mData;
  std::lock_guard<std::mutex> lk(st->mu);
  size_t ch = (size_t)st->channels;
  for (UInt32 i = 0; i < frames; i++) {
    if (st->count > 0) {
      for (size_t c = 0; c < ch; c++) dst[i * ch + c] = st->ring[st->head * ch + c];
      st->head = (st->head + 1) % st->capFrames;
      st->count--;
    } else {
      for (size_t c = 0; c < ch; c++) dst[i * ch + c] = 0;  // underrun: silence
    }
  }
  st->cv.notify_all();
  return noErr;
}
extern "C" {
aaudio_result_t AAudio_createStreamBuilder(AAudioStreamBuilder **b) {
  *b = new AAudioStreamBuilder;
  return AAUDIO_OK;
}
void AAudioStreamBuilder_setDirection(AAudioStreamBuilder *, int32_t) {}
void AAudioStreamBuilder_setSharingMode(AAudioStreamBuilder *, int32_t) {}
void AAudioStreamBuilder_setPerformanceMode(AAudioStreamBuilder *, int32_t) {}
void AAudioStreamBuilder_setSampleRate(AAudioStreamBuilder *b, int32_t r) { b->rate = r; }
void AAudioStreamBuilder_setChannelCount(AAudioStreamBuilder *b, int32_t c) { b->channels = c; }
void AAudioStreamBuilder_setFormat(AAudioStreamBuilder *, int32_t) {}  // float only
aaudio_result_t AAudioStreamBuilder_openStream(AAudioStreamBuilder *b, AAudioStream **out) {
  *out = nullptr;
  [[AVAudioSession sharedInstance] setCategory:AVAudioSessionCategoryPlayback error:nil];
  [[AVAudioSession sharedInstance] setActive:YES error:nil];
  auto *st = new AAudioStream;
  st->rate = b->rate;
  st->channels = b->channels;
  st->ring.assign(st->capFrames * (size_t)st->channels, 0.f);
  AudioComponentDescription desc{kAudioUnitType_Output, kAudioUnitSubType_RemoteIO,
                                 kAudioUnitManufacturer_Apple, 0, 0};
  AudioComponent comp = AudioComponentFindNext(nullptr, &desc);
  if (!comp || AudioComponentInstanceNew(comp, &st->unit) != noErr) {
    delete st;
    return AAUDIO_ERROR_DISCONNECTED;
  }
  AudioStreamBasicDescription fmt{};
  fmt.mSampleRate = st->rate;
  fmt.mFormatID = kAudioFormatLinearPCM;
  fmt.mFormatFlags = kAudioFormatFlagIsFloat | kAudioFormatFlagIsPacked;
  fmt.mChannelsPerFrame = (UInt32)st->channels;
  fmt.mBitsPerChannel = 32;
  fmt.mFramesPerPacket = 1;
  fmt.mBytesPerFrame = (UInt32)st->channels * 4;
  fmt.mBytesPerPacket = fmt.mBytesPerFrame;
  AURenderCallbackStruct cb{audioRender, st};
  bool ok = AudioUnitSetProperty(st->unit, kAudioUnitProperty_StreamFormat, kAudioUnitScope_Input,
                                 0, &fmt, sizeof fmt) == noErr &&
            AudioUnitSetProperty(st->unit, kAudioUnitProperty_SetRenderCallback,
                                 kAudioUnitScope_Input, 0, &cb, sizeof cb) == noErr &&
            AudioUnitInitialize(st->unit) == noErr;
  if (!ok) {
    AudioComponentInstanceDispose(st->unit);
    delete st;
    return AAUDIO_ERROR_DISCONNECTED;
  }
  *out = st;
  return AAUDIO_OK;
}
void AAudioStreamBuilder_delete(AAudioStreamBuilder *b) { delete b; }
int32_t AAudioStream_getFramesPerBurst(AAudioStream *) { return 512; }
int32_t AAudioStream_setBufferSizeInFrames(AAudioStream *, int32_t n) { return n; }
aaudio_result_t AAudioStream_requestStart(AAudioStream *st) {
  st->running = AudioOutputUnitStart(st->unit) == noErr;
  return st->running ? AAUDIO_OK : AAUDIO_ERROR_DISCONNECTED;
}
aaudio_result_t AAudioStream_requestStop(AAudioStream *st) {
  st->running = false;
  {
    std::lock_guard<std::mutex> lk(st->mu);
    st->closed = true;
  }
  st->cv.notify_all();
  return AudioOutputUnitStop(st->unit) == noErr ? AAUDIO_OK : AAUDIO_ERROR_DISCONNECTED;
}
aaudio_result_t AAudioStream_close(AAudioStream *st) {
  AudioUnitUninitialize(st->unit);
  AudioComponentInstanceDispose(st->unit);
  delete st;
  return AAUDIO_OK;
}
int32_t AAudioStream_write(AAudioStream *st, const void *buffer, int32_t numFrames,
                           int64_t timeoutNanoseconds) {
  const float *src = (const float *)buffer;
  size_t ch = (size_t)st->channels;
  std::unique_lock<std::mutex> lk(st->mu);
  int32_t done = 0;
  auto deadline = std::chrono::steady_clock::now() +
                  std::chrono::nanoseconds(timeoutNanoseconds > 0 ? timeoutNanoseconds : 0);
  while (done < numFrames) {
    if (st->closed) return done > 0 ? done : -1;
    size_t space = st->capFrames - st->count;
    if (space == 0) {
      if (st->cv.wait_until(lk, deadline) == std::cv_status::timeout) break;
      continue;
    }
    size_t n = std::min(space, (size_t)(numFrames - done));
    size_t tail = (st->head + st->count) % st->capFrames;
    for (size_t i = 0; i < n; i++)
      for (size_t c = 0; c < ch; c++)
        st->ring[((tail + i) % st->capFrames) * ch + c] = src[((size_t)done + i) * ch + c];
    st->count += n;
    done += (int32_t)n;
  }
  return done;
}
}  // extern "C"

// ---- app: EAGL surface, touch controls, game thread ----------------------
struct IosApp {
  EAGLContext *ctx = nil;
  CAEAGLLayer *layer = nil;
  GLuint fb = 0, colorRb = 0, depthRb = 0;
  int pw = 1, ph = 1;          // drawable pixels
  bool sizeDirty = true;
  std::mutex mu;
  bool quit = false, paused = false, ready = false;
  std::thread th;
  Held held;
  Pacer pace;

  struct Btn {
    const char *label;
    int src;
    float x, y, r;
    bool down = false;
    int ptr = -1;
  };
  std::vector<Btn> btns;
  int joyPtr = -1, lookPtr = -1, menuPtr = -1;
  float joyOx = 0, joyOy = 0, joyX = 0, joyY = 0;
  float lookLx = 0, lookLy = 0;
  bool sprintToggle = false;
  int wpn = 0;

  // touch/key events queued from the main thread, drained on the game thread
  struct Ev {
    int type;  // 0 down, 1 move, 2 up, 3 cancel, 4 key (x = src, y = down)
    int id;
    float x, y;
  };
  std::vector<Ev> queue;
  void post(Ev e) {
    std::lock_guard<std::mutex> lk(mu);
    queue.push_back(e);
  }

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
    else if (down && b.src == -2) {
      held.set(18 + wpn, true, game.in);
      held.set(18 + wpn, false, game.in);
      wpn = (wpn + 1) % 4;
    } else if (down && b.src == -3) {
      sprintToggle = !sprintToggle;
      held.set(SRC_SHIFT, sprintToggle, game.in);
    }
  }
  void joyKeys() {
    float dx = joyX - joyOx, dy = joyY - joyOy;
    float m = sqrtf(dx * dx + dy * dy);
    bool on = joyPtr >= 0 && m > 26;
    held.set(13, on && dy > 26, game.in);   // W
    held.set(1, on && dy < -26, game.in);   // S
    held.set(0, on && dx < -26, game.in);   // A
    held.set(2, on && dx > 26, game.in);    // D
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
    if (id == menuPtr) front.point(px / std::max(1, pw), 1.f - py / std::max(1, ph));
    else if (id == joyPtr) {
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
  void drainQueue() {
    std::vector<Ev> evs;
    {
      std::lock_guard<std::mutex> lk(mu);
      evs.swap(queue);
    }
    for (auto &e : evs) {
      if (e.type == 0) touchDown(e.id, e.x, e.y);
      else if (e.type == 1) touchMove(e.id, e.x, e.y);
      else if (e.type == 2) touchUp(e.id);
      else if (e.type == 3) releaseAll();
      else if (e.type == 4) held.set(e.id, e.y > 0, game.in);
    }
  }

  bool makeSurface() {
    [EAGLContext setCurrentContext:ctx];
    if (!fb) glGenFramebuffers(1, &fb);
    if (!colorRb) glGenRenderbuffers(1, &colorRb);
    if (!depthRb) glGenRenderbuffers(1, &depthRb);
    glBindRenderbuffer(GL_RENDERBUFFER, colorRb);
    if (![ctx renderbufferStorage:GL_RENDERBUFFER fromDrawable:layer]) {
      ilog("renderbufferStorage fromDrawable failed");
      return false;
    }
    GLint w = 0, h = 0;
    glGetRenderbufferParameteriv(GL_RENDERBUFFER, GL_RENDERBUFFER_WIDTH, &w);
    glGetRenderbufferParameteriv(GL_RENDERBUFFER, GL_RENDERBUFFER_HEIGHT, &h);
    pw = std::max(1, (int)w);
    ph = std::max(1, (int)h);
    glBindFramebuffer(GL_FRAMEBUFFER, fb);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER, colorRb);
    glBindRenderbuffer(GL_RENDERBUFFER, depthRb);
    glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT24, pw, ph);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, depthRb);
    GLenum st = glCheckFramebufferStatus(GL_FRAMEBUFFER);
    layout();
    ilog("surface %dx%d GL %s / %s fbStatus=0x%x", pw, ph, glGetString(GL_VERSION),
         glGetString(GL_RENDERER), st);
    return st == GL_FRAMEBUFFER_COMPLETE;
  }
  void present() {
    glBindFramebuffer(GL_FRAMEBUFFER, fb);
    glBindRenderbuffer(GL_RENDERBUFFER, colorRb);
    [ctx presentRenderbuffer:GL_RENDERBUFFER];
  }
  float lastK = -1;
  void loading(float k) {
    if (k != lastK) {
      lastK = k;
      ilog("loading %.2f (%d/24 blocks)", k, (int)(k * 24 + .5f));
    }
    drainQueue();
    front.loading(k, 0, pw, ph);
    ink.begin(0, pw, ph);
    ink.text(FN_CAPS, 16, 70, ink.H - 142, Ink::C(Ink::PAPER, .75f), gLastLog, -1);
    ink.flush();
    present();
  }
  void drawTouch() {
    if (menus()) return;
    ink.begin(0, pw, ph);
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
      ink.disc(b.x, b.y, b.r, Ink::C(on ? 0xfbb51c : 0x0d0c11, on ? .55f : .32f), 2,
               Ink::C(0xf7f0de, .4f));
      ink.text(FN_CAPS, b.r > 55 ? 30 : 24, b.x, b.y, Ink::C(0xf7f0de, .9f), b.label, 0);
    }
    ink.flush();
  }
  void picture() {
    const double t0 = nowSec();
    const float dt = pace.step(t0);
    float scale = std::min(1.f, (R.ultraLite ? 960.f : 1920.f) / pw);
    game.frame(dt, 0, pw, ph, scale * R.scale);
    drawTouch();
    pace.cost((float)(nowSec() - t0) * 1000);
    present();
    pace.shown(t0, nowSec());
  }
  void run() {
    @autoreleasepool {
      if (!makeSurface()) return;
      saves.open(Saves::folder());
      game.init([this](float k) { loading(k); });
      game.warm(0, pw, ph, std::min(1.f, (R.ultraLite ? 960.f : 1920.f) / pw) * (R.ultraLite ? .5f : 1.f),
                [this](float k) { loading(.95f + .05f * k); });
      game.in = Input();
      held.none(game.in);
      R.scale = R.ultraLite ? .5f : 1.f;
      R.lite = R.ultraLite;
      R.budget = R.ultraLite ? 33.f : 16.7f;
      pace.screen(60);
      ready = true;
      snd.start();
      ilog("running (untested iOS build)");
      while (!quit && !front.quit) {
        bool dirty, isPaused;
        {
          std::lock_guard<std::mutex> lk(mu);
          dirty = sizeDirty;
          sizeDirty = false;
          isPaused = paused;
        }
        if (dirty) makeSurface();
        drainQueue();
        if (isPaused) {
          ears.away = true;
          std::this_thread::sleep_for(std::chrono::milliseconds(50));
          continue;
        }
        ears.away = false;
        picture();
      }
      releaseAll();
      saves.quit();
      snd.stop();
    }
  }
};
static IosApp app;

@interface GLView : UIView
@end
@implementation GLView
+ (Class)layerClass { return [CAEAGLLayer class]; }
- (int)ptrId:(UITouch *)t { return (int)((uintptr_t)t >> 4) & 0x3fffffff; }
- (void)post:(int)type touches:(NSSet<UITouch *> *)touches {
  CGFloat s = self.contentScaleFactor;
  for (UITouch *t in touches) {
    CGPoint p = [t locationInView:self];
    app.post({type, [self ptrId:t], (float)(p.x * s), (float)(p.y * s)});
  }
}
- (void)touchesBegan:(NSSet<UITouch *> *)t withEvent:(UIEvent *)e { [self post:0 touches:t]; }
- (void)touchesMoved:(NSSet<UITouch *> *)t withEvent:(UIEvent *)e { [self post:1 touches:t]; }
- (void)touchesEnded:(NSSet<UITouch *> *)t withEvent:(UIEvent *)e { [self post:2 touches:t]; }
- (void)touchesCancelled:(NSSet<UITouch *> *)t withEvent:(UIEvent *)e { app.post({3, 0, 0, 0}); }
- (BOOL)canBecomeFirstResponder { return YES; }
// Hardware keyboard (iPad / Bluetooth): HID usage -> mac key code the game maps.
- (int)keySrc:(UIKeyboardHIDUsage)u {
  switch (u) {
    case UIKeyboardHIDUsageKeyboardW: return 13;
    case UIKeyboardHIDUsageKeyboardA: return 0;
    case UIKeyboardHIDUsageKeyboardS: return 1;
    case UIKeyboardHIDUsageKeyboardD: return 2;
    case UIKeyboardHIDUsageKeyboardSpacebar: return 49;
    case UIKeyboardHIDUsageKeyboardLeftShift: return SRC_SHIFT;
    case UIKeyboardHIDUsageKeyboardLeftControl: return SRC_CTRL;
    case UIKeyboardHIDUsageKeyboardEscape: return 53;
    case UIKeyboardHIDUsageKeyboardReturnOrEnter: return 36;
    case UIKeyboardHIDUsageKeyboardTab: return 48;
    case UIKeyboardHIDUsageKeyboardF: return 3;
    case UIKeyboardHIDUsageKeyboardG: return 5;
    case UIKeyboardHIDUsageKeyboardE: return 14;
    case UIKeyboardHIDUsageKeyboardH: return 4;
    case UIKeyboardHIDUsageKeyboardB: return 11;
    case UIKeyboardHIDUsageKeyboardC: return 8;
    case UIKeyboardHIDUsageKeyboardM: return 46;
    default: return -1;
  }
}
- (void)presses:(NSSet<UIPress *> *)presses down:(BOOL)down {
  for (UIPress *p in presses) {
    if (!p.key) continue;
    int src = [self keySrc:p.key.keyCode];
    if (src >= 0) app.post({4, src, 0, down ? 1.f : 0.f});
  }
}
- (void)pressesBegan:(NSSet<UIPress *> *)p withEvent:(UIPressesEvent *)e { [self presses:p down:YES]; }
- (void)pressesEnded:(NSSet<UIPress *> *)p withEvent:(UIPressesEvent *)e { [self presses:p down:NO]; }
@end

@interface GameViewController : UIViewController
@end
@implementation GameViewController
- (void)loadView {
  GLView *v = [[GLView alloc] initWithFrame:[UIScreen mainScreen].bounds];
  v.contentScaleFactor = [UIScreen mainScreen].nativeScale;
  v.multipleTouchEnabled = YES;
  CAEAGLLayer *layer = (CAEAGLLayer *)v.layer;
  layer.opaque = YES;
  layer.drawableProperties = @{
    kEAGLDrawablePropertyRetainedBacking : @NO,
    kEAGLDrawablePropertyColorFormat : kEAGLColorFormatRGBA8
  };
  self.view = v;
}
- (void)viewDidLayoutSubviews {
  std::lock_guard<std::mutex> lk(app.mu);
  app.sizeDirty = true;
}
- (void)viewDidAppear:(BOOL)animated {
  [super viewDidAppear:animated];
  [self.view becomeFirstResponder];
  static dispatch_once_t once;
  dispatch_once(&once, ^{
    app.layer = (CAEAGLLayer *)self.view.layer;
    app.ctx = [[EAGLContext alloc] initWithAPI:kEAGLRenderingAPIOpenGLES3];
    if (!app.ctx) {
      ilog("EAGLContext OpenGLES3 creation failed");
      return;
    }
    app.th = std::thread([] { app.run(); });
  });
}
- (BOOL)prefersStatusBarHidden { return YES; }
- (BOOL)prefersHomeIndicatorAutoHidden { return YES; }
- (UIInterfaceOrientationMask)supportedInterfaceOrientations {
  return UIInterfaceOrientationMaskLandscape;
}
@end

@interface AppDelegate : UIResponder <UIApplicationDelegate>
@property(nonatomic, retain) UIWindow *window;
@end
@implementation AppDelegate
- (BOOL)application:(UIApplication *)application
    didFinishLaunchingWithOptions:(NSDictionary *)options {
  NSArray<NSString *> *docs =
      NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES);
  NSString *doc = docs.count ? [docs objectAtIndex:0] : NSTemporaryDirectory();
  gSaveDir = std::string([doc UTF8String]) + "/GRIDLOCK 02";
  gLogPath = std::string([doc UTF8String]) + "/gridlock-crash.log";
  signal(SIGSEGV, onSignal);
  signal(SIGABRT, onSignal);
  signal(SIGBUS, onSignal);
  signal(SIGILL, onSignal);
  signal(SIGFPE, onSignal);
  ilog("=== session iOS untested ===");
  ilog("launch save=%s", gSaveDir.c_str());
  self.window = [[UIWindow alloc] initWithFrame:[UIScreen mainScreen].bounds];
  self.window.rootViewController = [[GameViewController alloc] init];
  [self.window makeKeyAndVisible];
  return YES;
}
- (void)applicationWillResignActive:(UIApplication *)application {
  {
    std::lock_guard<std::mutex> lk(app.mu);
    app.paused = true;
  }
  if (app.ready && game.mode == Game::PLAY) {
    game.mode = Game::PAUSE;
    front.openPause();
  }
  app.post({3, 0, 0, 0});
}
- (void)applicationDidBecomeActive:(UIApplication *)application {
  std::lock_guard<std::mutex> lk(app.mu);
  app.paused = false;
}
@end

int main(int argc, char *argv[]) {
  @autoreleasepool {
    return UIApplicationMain(argc, argv, nil, NSStringFromClass([AppDelegate class]));
  }
}
