// ---- Win32 window + WGL, replacing the Cocoa block ----
static double now() {
  static LARGE_INTEGER f = [] { LARGE_INTEGER v; QueryPerformanceFrequency(&v); return v; }();
  LARGE_INTEGER t; QueryPerformanceCounter(&t);
  return (double)t.QuadPart / (double)f.QuadPart;
}
struct Window {
  HWND hwnd = nullptr;
  HDC dc = nullptr;
  HGLRC rc = nullptr;
  Held held;
  Pacer pace;
  bool quit = false, ready = false, fresh = true, grabbed = false, busy = false, menus = true;
  bool isFull = false, activeFlag = false, seenFlag = true;
  int pw = 1, ph = 1;
  float scale = 1;
  double hidden = 0, touched = 0;
  RECT savedRect{};
  DWORD savedStyle = 0;
  void grab(bool on) {
    if (on == grabbed) return;
    grabbed = on;
    ShowCursor(on ? FALSE : TRUE);
    if (on) {
      RECT r; GetClientRect(hwnd, &r);
      POINT a{r.left, r.top}, b{r.right, r.bottom};
      ClientToScreen(hwnd, &a); ClientToScreen(hwnd, &b);
      RECT clip{a.x, a.y, b.x, b.y};
      ClipCursor(&clip);
    } else ClipCursor(nullptr);
  }
  bool full() const { return isFull; }
  bool seen() const { return seenFlag && !IsIconic(hwnd); }
  bool active() const { return activeFlag; }
  bool inside(POINT q, float edge) const {
    RECT r; GetClientRect(hwnd, &r);
    return q.x >= edge && q.y >= edge && q.x < (r.right - r.left) - edge && q.y < (r.bottom - r.top);
  }
  void away() {
    held.none(game.in);
    front.press = false;
    grab(false);
    if (ready && game.mode == Game::PLAY) {
      game.mode = Game::PAUSE;
      front.openPause();
    }
  }
  void leave() {
    static bool done = false;
    if (done) return;
    done = true;
    saves.quit();
    grab(false);
    if (hwnd) ShowWindow(hwnd, SW_HIDE);
    snd.stop();
    W.shut();
  }
  void toggleFull() {
    if (!isFull) {
      GetWindowRect(hwnd, &savedRect);
      savedStyle = (DWORD)GetWindowLongPtr(hwnd, GWL_STYLE);
      HMONITOR mon = MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST);
      MONITORINFO mi{sizeof(mi)};
      GetMonitorInfo(mon, &mi);
      SetWindowLongPtr(hwnd, GWL_STYLE, WS_POPUP | WS_VISIBLE);
      SetWindowPos(hwnd, HWND_TOP, mi.rcMonitor.left, mi.rcMonitor.top, mi.rcMonitor.right - mi.rcMonitor.left,
                   mi.rcMonitor.bottom - mi.rcMonitor.top, SWP_FRAMECHANGED);
      isFull = true;
    } else {
      SetWindowLongPtr(hwnd, GWL_STYLE, savedStyle);
      SetWindowPos(hwnd, nullptr, savedRect.left, savedRect.top, savedRect.right - savedRect.left,
                   savedRect.bottom - savedRect.top, SWP_FRAMECHANGED | SWP_NOZORDER);
      isFull = false;
    }
    fresh = true;
  }
  void labels() {
    for (int i = 0; i < 26; i++) ink.label[i] = (char)('A' + i);
  }
  void open() {
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    HINSTANCE inst = GetModuleHandle(nullptr);
    WNDCLASSA wc{};
    wc.style = CS_OWNDC;
    wc.lpfnWndProc = [](HWND h, UINT m, WPARAM w, LPARAM l) -> LRESULT {
      Window *self = (Window *)GetWindowLongPtr(h, GWLP_USERDATA);
      if (self) return self->proc(h, m, w, l);
      return DefWindowProc(h, m, w, l);
    };
    wc.hInstance = inst;
    wc.hCursor = LoadCursor(nullptr, IDC_ARROW);
    wc.hbrBackground = (HBRUSH)GetStockObject(BLACK_BRUSH);
    wc.lpszClassName = "Gridlock02";
    RegisterClassA(&wc);
    RECT work{};
    SystemParametersInfo(SPI_GETWORKAREA, 0, &work, 0);
    double sw = work.right - work.left, sh = work.bottom - work.top;
    double w = std::min(1440.0, sw * .92), h = std::min(w * .5625, sh * .9);
    w = h / .5625;
    RECT r{0, 0, (LONG)w, (LONG)h};
    AdjustWindowRect(&r, WS_OVERLAPPEDWINDOW, FALSE);
    int ww = r.right - r.left, hh = r.bottom - r.top;
    hwnd = CreateWindowA("Gridlock02", "Gridlock '02", WS_OVERLAPPEDWINDOW, work.left + ((int)sw - ww) / 2,
                         work.top + ((int)sh - hh) / 2, ww, hh, nullptr, nullptr, inst, nullptr);
    if (!hwnd) { fprintf(stderr, "window failed\n"); exit(1); }
    SetWindowLongPtr(hwnd, GWLP_USERDATA, (LONG_PTR)this);
    dc = GetDC(hwnd);
    PIXELFORMATDESCRIPTOR pfd{};
    pfd.nSize = sizeof(pfd); pfd.nVersion = 1;
    pfd.dwFlags = PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER;
    pfd.iPixelType = PFD_TYPE_RGBA; pfd.cColorBits = 24; pfd.cDepthBits = 0;
    int pf = ChoosePixelFormat(dc, &pfd);
    if (!pf || !SetPixelFormat(dc, pf, &pfd)) { fprintf(stderr, "pixel format failed\n"); exit(1); }
    HGLRC tmp = wglCreateContext(dc);
    wglMakeCurrent(dc, tmp);
    typedef HGLRC(WINAPI * CreateCtx)(HDC, HGLRC, const int *);
    auto createCtx = (CreateCtx)wglGetProcAddress("wglCreateContextAttribsARB");
    typedef BOOL(WINAPI * SwapInt)(int);
    auto swapInt = (SwapInt)wglGetProcAddress("wglSwapIntervalEXT");
    if (createCtx) {
      const int attrs[] = {0x9126 /*major*/, 4, 0x9127 /*minor*/, 1, 0x9128 /*flags*/, 0,
                           0x9129 /*profile mask*/, 0x1 /*core*/, 0};
      rc = createCtx(dc, nullptr, attrs);
    }
    if (rc) {
      wglMakeCurrent(dc, rc);
      wglDeleteContext(tmp);
    } else rc = tmp;
    if (!loadGL()) { fprintf(stderr, "OpenGL 4.1 is not available on this PC.\n"); exit(1); }
    if (swapInt) swapInt(1);
    RAWINPUTDEVICE rid{0x01, 0x02, 0, hwnd};
    RegisterRawInputDevices(&rid, 1, sizeof(rid));
    ShowWindow(hwnd, SW_SHOW);
    SetForegroundWindow(hwnd);
    SetTimer(hwnd, 1, 16, nullptr);
    labels();
  }
  // macOS positional codes are kept as Held sources; Windows scan codes map onto them.
  static int srcForScan(int scan, bool ext) {
    // scan: set-1 make code; returns mac code or -1
    switch (scan) {
      case 0x11: return 13;  // W
      case 0x1F: return 1;   // S
      case 0x1E: return 0;   // A
      case 0x20: return 2;   // D
      case 0x39: return 49;  // space
      case 0x24: return 38;  // J
      case 0x25: return 40;  // K
      case 0x26: return 37;  // L
      case 0x16: return 32;  // U
      case 0x17: return 34;  // I
      case 0x18: return 31;  // O
      case 0x31: return 45;  // N
      case 0x32: return 46;  // M
      case 0x2C: return 6;   // Z
      case 0x2E: return 8;   // C
      case 0x13: return 15;  // R
      case 0x30: return 11;  // B
      case 0x19: return 35;  // P
      case 0x01: return 53;  // esc
      case 0x0F: return 48;  // tab
      case 0x21: return 3;   // F
      case 0x22: return 5;   // G
      case 0x23: return 4;   // H
      case 0x12: return 14;  // E
      case 0x10: return 12;  // Q
      case 0x2D: return 7;   // X
      case 0x2F: return 9;   // V
      case 0x14: return 17;  // T
      case 0x02: return 18;  // 1
      case 0x03: return 19;
      case 0x04: return 20;
      case 0x05: return 21;
      case 0x06: return 23;  // 5
      case 0x1C: return ext ? 76 : 36;  // enter
      case 0x48: return ext ? 126 : -1; // up
      case 0x50: return ext ? 125 : -1;
      case 0x4B: return ext ? 123 : -1;
      case 0x4D: return ext ? 124 : -1;
      default: return -1;
    }
  }
  LRESULT proc(HWND h, UINT m, WPARAM w, LPARAM l) {
    touched = now();
    switch (m) {
      case WM_CLOSE: quit = true; return 0;
      case WM_DESTROY: quit = true; return 0;
      case WM_ACTIVATE:
        activeFlag = LOWORD(w) != WA_INACTIVE;
        if (!activeFlag) away();
        return 0;
      case WM_SIZE:
      case WM_MOVE:
      case WM_DISPLAYCHANGE:
        fresh = true;
        seenFlag = w != SIZE_MINIMIZED;
        return DefWindowProc(h, m, w, l);
      case WM_GETMINMAXINFO: {
        auto *mm = (MINMAXINFO *)l;
        mm->ptMinTrackSize = {640, 360};
        return 0;
      }
      case WM_TIMER:
        if (ready && (game.mode == Game::TITLE || game.mode == Game::PAUSE)) picture();
        return 0;
      case WM_SYSKEYDOWN:
        if (w == VK_RETURN) { toggleFull(); return 0; }
        return DefWindowProc(h, m, w, l);
      case WM_KEYDOWN:
      case WM_KEYUP: {
        bool down = m == WM_KEYDOWN;
        int scan = (l >> 16) & 0xFF;
        bool ext = (l >> 24) & 1;
        if (down && w == VK_F11) { toggleFull(); return 0; }
        if (w == VK_SHIFT || w == VK_LSHIFT || w == VK_RSHIFT) { held.set(SRC_SHIFT, down, game.in); return 0; }
        if (w == VK_CONTROL || w == VK_LCONTROL || w == VK_RCONTROL) { held.set(SRC_CTRL, down, game.in); return 0; }
        int src = srcForScan(scan, ext);
        if (src >= 0) {
          if (!ready && down) return 0;
          held.set(src, down, game.in);
        } else if (down) game.in.any = true;
        return 0;
      }
      case WM_INPUT: {
        UINT size = 0;
        GetRawInputData((HRAWINPUT)l, RID_INPUT, nullptr, &size, sizeof(RAWINPUTHEADER));
        std::vector<uint8_t> buf(size);
        if (GetRawInputData((HRAWINPUT)l, RID_INPUT, buf.data(), &size, sizeof(RAWINPUTHEADER)) == size) {
          auto *ri = (RAWINPUT *)buf.data();
          if (ri->header.dwType == RIM_TYPEMOUSE && grabbed && !(ri->data.mouse.usFlags & MOUSE_MOVE_ABSOLUTE)) {
            game.in.mx += (float)ri->data.mouse.lLastX;
            game.in.my += (float)ri->data.mouse.lLastY;
          }
        }
        return DefWindowProc(h, m, w, l);
      }
      case WM_MOUSEMOVE: {
        POINT q{(short)LOWORD(l), (short)HIWORD(l)};
        RECT r; GetClientRect(hwnd, &r);
        if (game.mode == Game::TITLE || game.mode == Game::PAUSE)
          front.point((float)q.x / std::max(1L, r.right), (float)(1.0 - (double)q.y / std::max(1L, r.bottom)));
        return 0;
      }
      case WM_MOUSEWHEEL:
        if (game.mode == Game::TITLE || game.mode == Game::PAUSE) front.wheel += (float)GET_WHEEL_DELTA_WPARAM(w) / 40.f;
        return 0;
      case WM_LBUTTONDOWN: {
        POINT q{(short)LOWORD(l), (short)HIWORD(l)};
        if (game.mode == Game::TITLE || game.mode == Game::PAUSE) front.press = inside(q, 0);
        else if (!grabbed) { if (game.mode == Game::PLAY && inside(q, full() ? 0 : 6)) grab(true); }
        else held.set(SRC_LEFT, true, game.in);
        return 0;
      }
      case WM_LBUTTONUP:
        held.set(SRC_LEFT, false, game.in);
        if (game.mode == Game::TITLE || game.mode == Game::PAUSE) { front.click = front.press; front.press = false; }
        return 0;
      case WM_RBUTTONDOWN:
        if (grabbed) held.set(SRC_RIGHT, true, game.in);
        return 0;
      case WM_RBUTTONUP:
        held.set(SRC_RIGHT, false, game.in);
        return 0;
      default: return DefWindowProc(h, m, w, l);
    }
  }
  void pump() {
    MSG msg;
    while (PeekMessage(&msg, nullptr, 0, 0, PM_REMOVE)) {
      TranslateMessage(&msg);
      DispatchMessage(&msg);
    }
  }
  void place() {
    RECT r; GetClientRect(hwnd, &r);
    int w = std::max(1L, r.right), h = std::max(1L, r.bottom);
    if (!fresh && w == pw && h == ph) return;
    fresh = false;
    pw = w; ph = h;
    scale = std::min(1.f, 1700.f / pw);
    DEVMODEA dm{}; dm.dmSize = sizeof(dm);
    double hz = 60;
    if (EnumDisplaySettingsA(nullptr, ENUM_CURRENT_SETTINGS, &dm) && dm.dmDisplayFrequency > 1) hz = dm.dmDisplayFrequency;
    pace.screen(hz);
    R.budget = (float)std::min(13.5, 1000 / pace.hz * (pace.hz > 90 ? 1.62 : .82));
  }
  void show() {
    double t = now();
    const double due = t + pace.wait(t);
    if (due > t) {
      glFlush();
      if (t = now(); t < due) Sleep((DWORD)((due - t) * 1000));
      t = now();
    }
    SwapBuffers(dc);
    pace.shown(t, now());
  }
  void picture() {
    if (busy) return;
    busy = true;
    const double t0 = now();
    const float dt = pace.step(t0);
    place();
    game.frame(dt, 0, pw, ph, scale * R.scale);
    pace.cost(std::max((float)(now() - t0) * 1000, R.gpuMs));
    show();
    busy = false;
  }
  void loading(float k) {
    pump();
    place();
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    front.loading(k, 0, pw, ph);
    SwapBuffers(dc);
    if (quit) { leave(); exit(0); }
  }
  void run() {
    open();
    saves.open(Saves::folder());
    game.init([this](float k) { loading(k); });
    game.warm(0, pw, ph, scale, [this](float k) { loading(.95f + .05f * k); });
    game.in = Input();
    held.none(game.in);
    ready = true;
    picture();
    snd.start();
    while (!quit && !front.quit) {
      pump();
      const bool m0 = menus;
      menus = game.mode == Game::TITLE || game.mode == Game::PAUSE;
      if (menus) grab(false);
      else if (m0) {
        front.press = false;
        POINT q; GetCursorPos(&q); ScreenToClient(hwnd, &q);
        if (active() && inside(q, 0)) grab(true);
      }
      if (menus != m0) labels();
      const bool here = active(), see = seen();
      ears.away = !here || (hidden > 0 && now() - hidden > 1);
      if (!here) away();
      R.dozing = !see || !here || (game.mode == Game::PAUSE && now() - touched > 15);
      if (see) {
        hidden = 0;
        if (R.dozing) Sleep(40);
        picture();
      } else {
        const double t = now();
        if (hidden == 0) hidden = t;
        if (t - hidden > 1) away();
        Sleep(50);
        static int n = 0;
        if (++n % 10 == 0) picture();
      }
    }
    leave();
  }
};
static Window window;
int main() {
  window.run();
  return 0;
}
#endif
