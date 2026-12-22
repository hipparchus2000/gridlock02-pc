// Windows compatibility shim for gridlock-02: CoreGraphics/CoreText subset
// (software rasterizer + GDI glyph outlines) and OpenGL 4.1 loader.
// Personal-use port; original game by OminousIndustries.
#pragma once
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <mmsystem.h>
#undef near
#undef far
#undef min
#undef max
#undef FAR
#undef NEAR
#include <GL/gl.h>
#include <GL/glext.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

// ---- OpenGL loader (functions beyond 1.1) ----
#define GLFUNCS(X) \
  X(glActiveTexture) X(glAttachShader) X(glBeginQuery) X(glBindBuffer) X(glBindBufferBase) \
  X(glBindFramebuffer) X(glBindRenderbuffer) X(glBindVertexArray) X(glBlendFuncSeparate) \
  X(glBlitFramebuffer) X(glBufferData) X(glCompileShader) X(glCreateProgram) X(glCreateShader) \
  X(glDeleteBuffers) X(glDeleteFramebuffers) X(glDeleteRenderbuffers) X(glDeleteShader) \
  X(glDeleteVertexArrays) X(glDrawElementsInstanced) X(glEnableVertexAttribArray) X(glEndQuery) \
  X(glFramebufferRenderbuffer) X(glFramebufferTexture2D) X(glFramebufferTextureLayer) \
  X(glGenBuffers) X(glGenFramebuffers) X(glGenQueries) X(glGenRenderbuffers) X(glGenVertexArrays) \
  X(glGenerateMipmap) X(glGetProgramInfoLog) X(glGetProgramiv) X(glGetQueryObjectiv) \
  X(glGetQueryObjectui64v) X(glGetShaderInfoLog) X(glGetShaderiv) X(glGetUniformBlockIndex) \
  X(glGetUniformLocation) X(glLinkProgram) X(glMultiDrawArrays) X(glRenderbufferStorageMultisample) \
  X(glSampleMaski) X(glShaderSource) X(glTexImage2DMultisample) X(glTexImage3D) X(glTexSubImage3D) \
  X(glUniform1f) X(glUniform1i) X(glUniform2f) X(glUniform3f) X(glUniform4fv) \
  X(glUniformBlockBinding) X(glUniformMatrix4fv) X(glUseProgram) X(glVertexAttrib1f) \
  X(glVertexAttrib4f) X(glVertexAttribDivisor) X(glVertexAttribPointer)
#define DECL_GL(f) extern PFN##f##PROC p_##f;
struct GLDummy;
// PFN names are uppercase in glext.h; declare via macro trick below instead.
#undef DECL_GL
// (pointers declared explicitly in win_gl.h generated section)
#include "win_gl.h"
static inline bool loadGL() {
#define X(f) p_##f = (decltype(p_##f))wglGetProcAddress(#f); if (!p_##f) return false;
  GLFUNCS(X)
#undef X
  return true;
}

// ---- CoreGraphics / CoreText subset ----
typedef double CGFloat;
typedef uint16_t CGGlyph, UniChar;
struct CGPoint { CGFloat x, y; };
struct CGSize { CGFloat width, height; };
struct CGRect { CGPoint origin; CGSize size; };
struct CGAffineTransform { CGFloat a, b, c, d, tx, ty; };
static const CGAffineTransform CGAffineTransformIdentity = {1, 0, 0, 1, 0, 0};
static inline CGRect CGRectMake(CGFloat x, CGFloat y, CGFloat w, CGFloat h) { return {{x, y}, {w, h}}; }
static inline CGSize CGSizeMake(CGFloat w, CGFloat h) { return {w, h}; }
enum { kCGImageAlphaNone = 0, kCGImageAlphaPremultipliedLast = 1 };
enum CGLineCap { kCGLineCapButt, kCGLineCapRound, kCGLineCapSquare };
enum CGLineJoin { kCGLineJoinMiter, kCGLineJoinRound, kCGLineJoinBevel };
enum CGBlendMode { kCGBlendModeNormal, kCGBlendModeClear };
enum CGTextDrawingMode { kCGTextFill, kCGTextFillStroke };
enum CTFontOrientation { kCTFontOrientationHorizontal };
typedef uint32_t CFStringEncoding;
enum { kCFStringEncodingUTF8 = 0x08000100 };
typedef long CFIndex;
struct CFString { std::string s; };
struct CTFont { std::string name; double size; };
struct CFDictionary { CTFont *font = nullptr; };
struct CFAttributedString { std::string s; CTFont *font = nullptr; };
struct CTLine { std::string s; CTFont *font = nullptr; };
typedef CFString *CFStringRef;
typedef CFDictionary *CFDictionaryRef;
typedef CFAttributedString *CFAttributedStringRef;
typedef CTFont *CTFontRef;
typedef CTLine *CTLineRef;
typedef const void *CFTypeRef;
struct CFDictionaryKeyCallBacks { int x; };
struct CFDictionaryValueCallBacks { int x; };
static const CFDictionaryKeyCallBacks kCFTypeDictionaryKeyCallBacks = {0};
static const CFDictionaryValueCallBacks kCFTypeDictionaryValueCallBacks = {0};
static CFString kCTFontAttr{"font"}, kCTFgAttr{"fg"};
static CFStringRef kCTFontAttributeName = &kCTFontAttr;
static CFStringRef kCTForegroundColorFromContextAttributeName = &kCTFgAttr;
static int kCFBooleanTrueVal = 1;
static const void *kCFBooleanTrue = &kCFBooleanTrueVal;
static inline CFStringRef CFStringCreateWithCString(const void *, const char *s, CFStringEncoding) { return new CFString{s ? s : ""}; }
static inline CFDictionaryRef CFDictionaryCreate(const void *, const void **keys, const void **vals, CFIndex n, const void *, const void *) {
  auto *d = new CFDictionary;
  for (CFIndex i = 0; i < n; i++)
    if (keys[i] == (const void *)kCTFontAttributeName) d->font = (CTFont *)vals[i];
  return d;
}
static inline CFAttributedStringRef CFAttributedStringCreate(const void *, CFStringRef s, CFDictionaryRef d) {
  return new CFAttributedString{s->s, d ? d->font : nullptr};
}
static inline void CFRelease(CFTypeRef p) { /* small leaks at startup only; fonts/lines freed by process exit */ (void)p; }
static inline CTFontRef CTFontCreateWithName(CFStringRef name, CGFloat size, const CGAffineTransform *) {
  return new CTFont{name ? name->s : "", (double)size};
}

// Glyph coverage via GDI GetGlyphOutline (GGO_GRAY8_BITMAP, 65 levels).
struct GlyphCov {
  int w = 0, h = 0, ox = 0, oy = 0;  // oy: top of black box above baseline
  double adv = 0;
  std::vector<uint8_t> cov;  // row 0 = top, 0..64
};
static inline const char *winFace(const std::string &n) {
  if (n.find("Impact") != std::string::npos) return "Impact";
  if (n.find("Marker") != std::string::npos || n.find("Chalk") != std::string::npos) return "Comic Sans MS";
  if (n.find("Brush") != std::string::npos) return "Brush Script MT";
  if (n.find("Copperplate") != std::string::npos) return "Copperplate Gothic Bold";
  if (n.find("Rockwell") != std::string::npos) return "Rockwell Extra Bold";
  if (n.find("Menlo") != std::string::npos) return "Consolas";
  if (n.find("Futura") != std::string::npos) return "Century Gothic";
  if (n.find("Condensed") != std::string::npos || n.find("DIN") != std::string::npos) return "Arial Narrow";
  return "Arial";
}
static inline GlyphCov glyphCov(const std::string &name, double size, int ch) {
  static std::mutex mu;
  static std::map<std::string, GlyphCov> cache;
  std::string key = name + "|" + std::to_string((int)(size * 4)) + "|" + std::to_string(ch);
  std::lock_guard<std::mutex> lk(mu);
  auto it = cache.find(key);
  if (it != cache.end()) return it->second;
  GlyphCov g;
  HDC dc = CreateCompatibleDC(nullptr);
  LOGFONTA lf{};
  lf.lfHeight = -(LONG)llround(size);
  lf.lfWeight = FW_BOLD;
  lf.lfCharSet = DEFAULT_CHARSET;
  lf.lfQuality = ANTIALIASED_QUALITY;
  strncpy(lf.lfFaceName, winFace(name), sizeof(lf.lfFaceName) - 1);
  HFONT f = CreateFontIndirectA(&lf);
  HGDIOBJ old = SelectObject(dc, f);
  MAT2 m2{{0, 1}, {0, 0}, {0, 0}, {0, 1}};
  GLYPHMETRICS gm{};
  DWORD need = GetGlyphOutlineW(dc, (UINT)ch, GGO_GRAY8_BITMAP, &gm, 0, nullptr, &m2);
  g.adv = gm.gmCellIncX;
  g.w = (int)gm.gmBlackBoxX;
  g.h = (int)gm.gmBlackBoxY;
  g.ox = gm.gmptGlyphOrigin.x;
  g.oy = gm.gmptGlyphOrigin.y;
  if (need != GDI_ERROR && need > 0 && g.w > 0 && g.h > 0) {
    std::vector<uint8_t> buf(need);
    if (GetGlyphOutlineW(dc, (UINT)ch, GGO_GRAY8_BITMAP, &gm, need, buf.data(), &m2) != GDI_ERROR) {
      int row = (int)((g.w + 3) & ~3);
      g.cov.assign((size_t)g.w * g.h, 0);
      for (int y = 0; y < g.h; y++)
        for (int x = 0; x < g.w; x++) g.cov[(size_t)y * g.w + x] = std::min<uint8_t>(64, buf[(size_t)y * row + x]);
    }
  }
  SelectObject(dc, old);
  DeleteObject(f);
  DeleteDC(dc);
  cache[key] = g;
  return g;
}
static inline CGFloat CTFontGetCapHeight(CTFontRef f) {
  GlyphCov g = glyphCov(f->name, f->size, 'H');
  return g.oy > 0 ? g.oy : f->size * 0.7;
}
static inline bool CTFontGetGlyphsForCharacters(CTFontRef, const UniChar *chars, CGGlyph *glyphs, CFIndex n) {
  for (CFIndex i = 0; i < n; i++) glyphs[i] = chars[i];
  return true;
}
static inline CGRect CTFontGetBoundingRectsForGlyphs(CTFontRef f, CTFontOrientation, const CGGlyph *g, CGRect *r, CFIndex n) {
  for (CFIndex i = 0; i < n; i++) {
    GlyphCov c = glyphCov(f->name, f->size, g[i]);
    r[i] = CGRectMake(c.ox, c.oy - c.h, c.w, c.h);
  }
  return n ? r[0] : CGRectMake(0, 0, 0, 0);
}
static inline CGSize CTFontGetAdvancesForGlyphs(CTFontRef f, CTFontOrientation, const CGGlyph *g, CGSize *a, CFIndex n) {
  for (CFIndex i = 0; i < n; i++) a[i] = CGSizeMake(glyphCov(f->name, f->size, g[i]).adv, 0);
  return n ? a[0] : CGSizeMake(0, 0);
}
static inline CTLineRef CTLineCreateWithAttributedString(CFAttributedStringRef a) { return new CTLine{a->s, a->font}; }
static inline double CTLineGetTypographicBounds(CTLineRef ln, CGFloat *, CGFloat *, CGFloat *) {
  double w = 0;
  if (ln->font)
    for (unsigned char c : ln->s) w += glyphCov(ln->font->name, ln->font->size, c).adv;
  return w;
}

struct CGColorSpace { bool gray; };
typedef CGColorSpace *CGColorSpaceRef;
static inline CGColorSpaceRef CGColorSpaceCreateDeviceRGB() { return new CGColorSpace{false}; }
static inline CGColorSpaceRef CGColorSpaceCreateDeviceGray() { return new CGColorSpace{true}; }
static inline void CGColorSpaceRelease(CGColorSpaceRef c) { delete c; }
struct CGPath { std::vector<std::vector<std::pair<double, double>>> subs; };
typedef CGPath *CGPathRef;
struct CGImage { int w, h; };
typedef CGImage *CGImageRef;
static inline void CGPathRelease(CGPathRef p) { delete p; }
static inline void CGImageRelease(CGImageRef p) { delete p; }
static inline CGPathRef CGPathCreateWithRoundedRect(CGRect r, CGFloat rx, CGFloat ry, const CGAffineTransform *) {
  auto *p = new CGPath;
  std::vector<std::pair<double, double>> s;
  double x0 = r.origin.x, y0 = r.origin.y, x1 = x0 + r.size.width, y1 = y0 + r.size.height;
  const double corners[4][3] = {{x1 - rx, y0 + ry, -1.5708}, {x1 - rx, y1 - ry, 0}, {x0 + rx, y1 - ry, 1.5708}, {x0 + rx, y0 + ry, 3.1416}};
  for (auto &c : corners)
    for (int i = 0; i <= 8; i++) {
      double a = c[2] + i / 8.0 * 1.5708;
      s.push_back({c[0] + rx * cos(a), c[1] + ry * sin(a)});
    }
  p->subs.push_back(s);
  return p;
}

struct CGContext {
  uint8_t *data = nullptr;
  bool owns = false, gray = false;
  int w = 0, h = 0, bpr = 0;
  struct State {
    double a = 1, b = 0, c = 0, d = 1, tx = 0, ty = 0;  // user -> device (y up), device row = h-1-y
    float fr = 0, fg = 0, fb = 0, fa = 1, sr = 0, sg = 0, sb = 0, sa = 1;
    double lw = 1;
    int cap = 0, join = 0, blend = 0, textMode = 0;
    double tpx = 0, tpy = 0;
    double clipX0 = -1e9, clipY0 = -1e9, clipX1 = 1e9, clipY1 = 1e9;  // device y-up coords
  };
  State cur;
  std::vector<State> stack;
  std::vector<std::vector<std::pair<double, double>>> path;
  std::vector<char> pathClosed;
  std::pair<double, double> curPt{0, 0};
  bool hasCur = false;
  void dev(double x, double y, double &dx, double &dy) const {
    dx = cur.a * x + cur.c * y + cur.tx;
    dy = cur.b * x + cur.d * y + cur.ty;
  }
  bool inv(double dx, double dy, double &x, double &y) const {
    double det = cur.a * cur.d - cur.b * cur.c;
    if (fabs(det) < 1e-12) return false;
    dx -= cur.tx; dy -= cur.ty;
    x = (cur.d * dx - cur.c * dy) / det;
    y = (-cur.b * dx + cur.a * dy) / det;
    return true;
  }
  // composite coverage cov (0..1) at device pixel (px, pyBottom) with colour
  void plot(int px, int pyB, float cov, float r, float g, float b, float a) {
    if (cov <= 0 || px < 0 || pyB < 0 || px >= w || pyB >= h) return;
    if (px + 0.5 < cur.clipX0 || px + 0.5 > cur.clipX1 || pyB + 0.5 < cur.clipY0 || pyB + 0.5 > cur.clipY1) return;
    int row = h - 1 - pyB;
    if (gray) {
      uint8_t &dst = data[(size_t)row * bpr + px];
      float lum = 0.299f * r + 0.587f * g + 0.114f * b;
      if (cur.blend == kCGBlendModeClear) dst = (uint8_t)(dst * (1 - cov * a) + 0.5f);
      else dst = (uint8_t)(std::clamp(lum * 255 * cov * a + dst * (1 - cov * a), 0.f, 255.f) + 0.5f);
      return;
    }
    uint8_t *dst = data + (size_t)row * bpr + px * 4;
    if (cur.blend == kCGBlendModeClear) {
      float k = 1 - cov * a;
      for (int i = 0; i < 4; i++) dst[i] = (uint8_t)(dst[i] * k + 0.5f);
      return;
    }
    float sa = a * cov, ia = 1 - sa;
    dst[0] = (uint8_t)(std::clamp(r * 255 * sa + dst[0] * ia, 0.f, 255.f) + 0.5f);
    dst[1] = (uint8_t)(std::clamp(g * 255 * sa + dst[1] * ia, 0.f, 255.f) + 0.5f);
    dst[2] = (uint8_t)(std::clamp(b * 255 * sa + dst[2] * ia, 0.f, 255.f) + 0.5f);
    dst[3] = (uint8_t)(std::clamp(255 * sa + dst[3] * ia, 0.f, 255.f) + 0.5f);
  }
  // Fill device bbox by testing user-space predicate at 2x2 subsamples.
  template <class F>
  void raster(double ux0, double uy0, double ux1, double uy1, F inside, float r, float g, float b, float a) {
    double xs[4], ys[4];
    const double cx[4] = {ux0, ux1, ux0, ux1}, cy[4] = {uy0, uy0, uy1, uy1};
    for (int i = 0; i < 4; i++) dev(cx[i], cy[i], xs[i], ys[i]);
    int x0 = std::max(0, (int)floor(*std::min_element(xs, xs + 4)) - 1);
    int x1 = std::min(w - 1, (int)ceil(*std::max_element(xs, xs + 4)) + 1);
    int y0 = std::max(0, (int)floor(*std::min_element(ys, ys + 4)) - 1);
    int y1 = std::min(h - 1, (int)ceil(*std::max_element(ys, ys + 4)) + 1);
    for (int py = y0; py <= y1; py++)
      for (int px = x0; px <= x1; px++) {
        int hit = 0;
        for (int sy = 0; sy < 2; sy++)
          for (int sx = 0; sx < 2; sx++) {
            double ux, uy;
            if (inv(px + 0.25 + 0.5 * sx, py + 0.25 + 0.5 * sy, ux, uy) && inside(ux, uy)) hit++;
          }
        if (hit) plot(px, py, hit / 4.f, r, g, b, a);
      }
  }
};
typedef CGContext *CGContextRef;
static inline CGContextRef CGBitmapContextCreate(void *data, size_t w, size_t h, size_t, size_t bpr, CGColorSpaceRef cs, uint32_t) {
  auto *c = new CGContext;
  c->w = (int)w; c->h = (int)h; c->bpr = (int)bpr;
  c->gray = cs && cs->gray;
  if (data) c->data = (uint8_t *)data;
  else { c->data = (uint8_t *)calloc(h, bpr); c->owns = true; }
  return c;
}
static inline void CGContextRelease(CGContextRef c) {
  if (!c) return;
  if (c->owns) free(c->data);
  delete c;
}
static inline CGImageRef CGBitmapContextCreateImage(CGContextRef c) { return new CGImage{c->w, c->h}; }
static inline void CGContextSaveGState(CGContextRef c) { c->stack.push_back(c->cur); }
static inline void CGContextRestoreGState(CGContextRef c) {
  if (!c->stack.empty()) { c->cur = c->stack.back(); c->stack.pop_back(); }
}
static inline void concatCTM(CGContextRef c, double a, double b, double cc, double d, double tx, double ty) {
  auto &s = c->cur;
  double na = s.a * a + s.c * b, nb = s.b * a + s.d * b, nc = s.a * cc + s.c * d, nd = s.b * cc + s.d * d;
  double ntx = s.a * tx + s.c * ty + s.tx, nty = s.b * tx + s.d * ty + s.ty;
  s.a = na; s.b = nb; s.c = nc; s.d = nd; s.tx = ntx; s.ty = nty;
}
static inline void CGContextTranslateCTM(CGContextRef c, CGFloat x, CGFloat y) { concatCTM(c, 1, 0, 0, 1, x, y); }
static inline void CGContextScaleCTM(CGContextRef c, CGFloat x, CGFloat y) { concatCTM(c, x, 0, 0, y, 0, 0); }
static inline void CGContextRotateCTM(CGContextRef c, CGFloat a) { concatCTM(c, cos(a), sin(a), -sin(a), cos(a), 0, 0); }
static inline void CGContextSetRGBFillColor(CGContextRef c, CGFloat r, CGFloat g, CGFloat b, CGFloat a) {
  c->cur.fr = (float)r; c->cur.fg = (float)g; c->cur.fb = (float)b; c->cur.fa = (float)a;
}
static inline void CGContextSetRGBStrokeColor(CGContextRef c, CGFloat r, CGFloat g, CGFloat b, CGFloat a) {
  c->cur.sr = (float)r; c->cur.sg = (float)g; c->cur.sb = (float)b; c->cur.sa = (float)a;
}
static inline void CGContextSetGrayFillColor(CGContextRef c, CGFloat g, CGFloat a) { CGContextSetRGBFillColor(c, g, g, g, a); }
static inline void CGContextSetLineWidth(CGContextRef c, CGFloat w) { c->cur.lw = w; }
static inline void CGContextSetLineCap(CGContextRef c, CGLineCap v) { c->cur.cap = v; }
static inline void CGContextSetLineJoin(CGContextRef c, CGLineJoin v) { c->cur.join = v; }
static inline void CGContextSetBlendMode(CGContextRef c, CGBlendMode v) { c->cur.blend = v; }
static inline void CGContextSetShadow(CGContextRef, CGSize, CGFloat) {}
static inline void CGContextSetTextMatrix(CGContextRef, CGAffineTransform) {}
static inline void CGContextSetTextPosition(CGContextRef c, CGFloat x, CGFloat y) { c->cur.tpx = x; c->cur.tpy = y; }
static inline void CGContextSetTextDrawingMode(CGContextRef c, CGTextDrawingMode v) { c->cur.textMode = v; }
static inline void CGContextClipToRect(CGContextRef c, CGRect r) {
  double xs[4], ys[4];
  const double cx[4] = {r.origin.x, r.origin.x + r.size.width, r.origin.x, r.origin.x + r.size.width};
  const double cy[4] = {r.origin.y, r.origin.y, r.origin.y + r.size.height, r.origin.y + r.size.height};
  for (int i = 0; i < 4; i++) c->dev(cx[i], cy[i], xs[i], ys[i]);
  c->cur.clipX0 = std::max(c->cur.clipX0, *std::min_element(xs, xs + 4));
  c->cur.clipX1 = std::min(c->cur.clipX1, *std::max_element(xs, xs + 4));
  c->cur.clipY0 = std::max(c->cur.clipY0, *std::min_element(ys, ys + 4));
  c->cur.clipY1 = std::min(c->cur.clipY1, *std::max_element(ys, ys + 4));
}
static inline void CGContextMoveToPoint(CGContextRef c, CGFloat x, CGFloat y) {
  c->path.push_back({{x, y}});
  c->pathClosed.push_back(0);
  c->curPt = {x, y}; c->hasCur = true;
}
static inline void CGContextAddLineToPoint(CGContextRef c, CGFloat x, CGFloat y) {
  if (!c->hasCur) { CGContextMoveToPoint(c, x, y); return; }
  c->path.back().push_back({x, y});
  c->curPt = {x, y};
}
static inline void CGContextAddQuadCurveToPoint(CGContextRef c, CGFloat cx, CGFloat cy, CGFloat x, CGFloat y) {
  auto p0 = c->curPt;
  for (int i = 1; i <= 12; i++) {
    double t = i / 12.0, u = 1 - t;
    CGContextAddLineToPoint(c, u * u * p0.first + 2 * u * t * cx + t * t * x, u * u * p0.second + 2 * u * t * cy + t * t * y);
  }
}
static inline void CGContextClosePath(CGContextRef c) {
  if (!c->path.empty()) c->pathClosed.back() = 1;
}
static inline void CGContextAddPath(CGContextRef c, CGPathRef p) {
  for (auto &s : p->subs) { c->path.push_back(s); c->pathClosed.push_back(1); }
}
static inline bool inPath(CGContextRef c, double x, double y) {
  int wind = 0;
  for (auto &s : c->path) {
    size_t n = s.size();
    for (size_t i = 0; i < n; i++) {
      auto a = s[i], b = s[(i + 1) % n];
      if (a.second <= y) { if (b.second > y && (b.first - a.first) * (y - a.second) - (x - a.first) * (b.second - a.second) > 0) wind++; }
      else if (b.second <= y && (b.first - a.first) * (y - a.second) - (x - a.first) * (b.second - a.second) < 0) wind--;
    }
  }
  return wind != 0;
}
static inline double segDist(double x, double y, std::pair<double, double> a, std::pair<double, double> b) {
  double dx = b.first - a.first, dy = b.second - a.second, L = dx * dx + dy * dy;
  double t = L > 0 ? std::clamp(((x - a.first) * dx + (y - a.second) * dy) / L, 0.0, 1.0) : 0;
  double ex = a.first + t * dx - x, ey = a.second + t * dy - y;
  return sqrt(ex * ex + ey * ey);
}
static inline void pathBBox(CGContextRef c, double &x0, double &y0, double &x1, double &y1) {
  x0 = y0 = 1e18; x1 = y1 = -1e18;
  for (auto &s : c->path)
    for (auto &p : s) { x0 = std::min(x0, p.first); y0 = std::min(y0, p.second); x1 = std::max(x1, p.first); y1 = std::max(y1, p.second); }
}
static inline void CGContextFillPath(CGContextRef c) {
  double x0, y0, x1, y1; pathBBox(c, x0, y0, x1, y1);
  if (x1 > x0) c->raster(x0, y0, x1, y1, [&](double x, double y) { return inPath(c, x, y); }, c->cur.fr, c->cur.fg, c->cur.fb, c->cur.fa);
  c->path.clear(); c->pathClosed.clear(); c->hasCur = false;
}
static inline void strokePath(CGContextRef c, float r, float g, float b, float a) {
  double x0, y0, x1, y1; pathBBox(c, x0, y0, x1, y1);
  double pad = c->cur.lw;
  auto subs = c->path; auto closed = c->pathClosed;
  c->raster(x0 - pad, y0 - pad, x1 + pad, y1 + pad, [&](double x, double y) {
    for (size_t s = 0; s < subs.size(); s++) {
      size_t n = subs[s].size();
      size_t m = closed[s] ? n : n - 1;
      for (size_t i = 0; i < m; i++)
        if (segDist(x, y, subs[s][i], subs[s][(i + 1) % n]) <= c->cur.lw / 2) return true;
    }
    return false;
  }, r, g, b, a);
}
static inline void CGContextStrokePath(CGContextRef c) {
  strokePath(c, c->cur.sr, c->cur.sg, c->cur.sb, c->cur.sa);
  c->path.clear(); c->pathClosed.clear(); c->hasCur = false;
}
static inline void CGContextClip(CGContextRef c) {
  double x0, y0, x1, y1; pathBBox(c, x0, y0, x1, y1);
  double dx0, dy0, dx1, dy1;
  c->dev(x0, y0, dx0, dy0); c->dev(x1, y1, dx1, dy1);
  c->cur.clipX0 = std::max(c->cur.clipX0, std::min(dx0, dx1));
  c->cur.clipX1 = std::min(c->cur.clipX1, std::max(dx0, dx1));
  c->cur.clipY0 = std::max(c->cur.clipY0, std::min(dy0, dy1));
  c->cur.clipY1 = std::min(c->cur.clipY1, std::max(dy0, dy1));
  c->path.clear(); c->pathClosed.clear(); c->hasCur = false;
}
static inline void CGContextFillRect(CGContextRef c, CGRect r) {
  c->raster(r.origin.x, r.origin.y, r.origin.x + r.size.width, r.origin.y + r.size.height,
            [&](double x, double y) { return x >= r.origin.x && x < r.origin.x + r.size.width && y >= r.origin.y && y < r.origin.y + r.size.height; },
            c->cur.fr, c->cur.fg, c->cur.fb, c->cur.fa);
}
static inline void CGContextClearRect(CGContextRef c, CGRect r) {
  int saved = c->cur.blend; c->cur.blend = kCGBlendModeClear;
  c->raster(r.origin.x, r.origin.y, r.origin.x + r.size.width, r.origin.y + r.size.height,
            [&](double x, double y) { return x >= r.origin.x && x < r.origin.x + r.size.width && y >= r.origin.y && y < r.origin.y + r.size.height; },
            0, 0, 0, 1);
  c->cur.blend = saved;
}
static inline void CGContextStrokeRect(CGContextRef c, CGRect r) {
  CGContextMoveToPoint(c, r.origin.x, r.origin.y);
  CGContextAddLineToPoint(c, r.origin.x + r.size.width, r.origin.y);
  CGContextAddLineToPoint(c, r.origin.x + r.size.width, r.origin.y + r.size.height);
  CGContextAddLineToPoint(c, r.origin.x, r.origin.y + r.size.height);
  CGContextClosePath(c);
  CGContextStrokePath(c);
}
static inline void CGContextFillEllipseInRect(CGContextRef c, CGRect r) {
  double cx = r.origin.x + r.size.width / 2, cy = r.origin.y + r.size.height / 2, rx = r.size.width / 2, ry = r.size.height / 2;
  c->raster(r.origin.x, r.origin.y, r.origin.x + r.size.width, r.origin.y + r.size.height,
            [&](double x, double y) { double u = (x - cx) / rx, v = (y - cy) / ry; return u * u + v * v <= 1; },
            c->cur.fr, c->cur.fg, c->cur.fb, c->cur.fa);
}
static inline void CGContextStrokeEllipseInRect(CGContextRef c, CGRect r) {
  double cx = r.origin.x + r.size.width / 2, cy = r.origin.y + r.size.height / 2, rx = r.size.width / 2, ry = r.size.height / 2;
  for (int i = 0; i <= 64; i++) {
    double a = i / 64.0 * 6.283185307;
    if (i == 0) CGContextMoveToPoint(c, cx + rx * cos(a), cy + ry * sin(a));
    else CGContextAddLineToPoint(c, cx + rx * cos(a), cy + ry * sin(a));
  }
  CGContextClosePath(c);
  CGContextStrokePath(c);
}
// Draw glyph coverage with baseline origin at user (bx,by); outline dilates.
static inline void drawGlyph(CGContextRef c, const GlyphCov &g, double bx, double by, float r, float gg, float b, float a, double outline) {
  if (g.cov.empty()) return;
  double ux0 = bx + g.ox - outline - 1, uy0 = by + g.oy - g.h - outline - 1;
  double ux1 = bx + g.ox + g.w + outline + 1, uy1 = by + g.oy + outline + 1;
  double xs[4], ys[4];
  const double cx[4] = {ux0, ux1, ux0, ux1}, cy[4] = {uy0, uy0, uy1, uy1};
  for (int i = 0; i < 4; i++) c->dev(cx[i], cy[i], xs[i], ys[i]);
  int x0 = std::max(0, (int)floor(*std::min_element(xs, xs + 4)) - 1);
  int x1 = std::min(c->w - 1, (int)ceil(*std::max_element(xs, xs + 4)) + 1);
  int y0 = std::max(0, (int)floor(*std::min_element(ys, ys + 4)) - 1);
  int y1 = std::min(c->h - 1, (int)ceil(*std::max_element(ys, ys + 4)) + 1);
  int rad = (int)ceil(outline);
  for (int py = y0; py <= y1; py++)
    for (int px = x0; px <= x1; px++) {
      double ux, uy;
      if (!c->inv(px + 0.5, py + 0.5, ux, uy)) continue;
      int gx = (int)floor(ux - bx - g.ox), gyTop = (int)floor(by + g.oy - uy);
      int best = 0;
      for (int dy = -rad; dy <= rad; dy++)
        for (int dx = -rad; dx <= rad; dx++) {
          if (dx * dx + dy * dy > outline * outline + 0.5) continue;
          int sx = gx + dx, sy = gyTop + dy;
          if (sx >= 0 && sy >= 0 && sx < g.w && sy < g.h) best = std::max(best, (int)g.cov[(size_t)sy * g.w + sx]);
        }
      if (best) c->plot(px, py, best / 64.f, r, gg, b, a);
    }
}
static inline void CTFontDrawGlyphs(CTFontRef f, const CGGlyph *g, const CGPoint *pos, CFIndex n, CGContextRef c) {
  for (CFIndex i = 0; i < n; i++)
    drawGlyph(c, glyphCov(f->name, f->size, g[i]), pos[i].x, pos[i].y, c->cur.fr, c->cur.fg, c->cur.fb, c->cur.fa, 0);
}
static inline void CTLineDraw(CTLineRef ln, CGContextRef c) {
  if (!ln->font) return;
  double x = c->cur.tpx, y = c->cur.tpy;
  bool outline = c->cur.textMode == kCGTextFillStroke;
  for (unsigned char ch : ln->s) {
    GlyphCov g = glyphCov(ln->font->name, ln->font->size, ch);
    if (outline) drawGlyph(c, g, x, y, c->cur.sr, c->cur.sg, c->cur.sb, c->cur.sa, c->cur.lw / 2);
    drawGlyph(c, g, x, y, c->cur.fr, c->cur.fg, c->cur.fb, c->cur.fa, 0);
    x += g.adv;
  }
  c->cur.tpx = x;
}
