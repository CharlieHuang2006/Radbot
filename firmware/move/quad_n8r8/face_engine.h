// face_engine.h — 屏幕机器人脸的"活"引擎 + 情绪调度（纯 C++，不依赖 Arduino）
//
// 为什么纯 C++：Mac 上能直接编译出帧来预览动画（tools/face_proto/），不用每次刷板子看屏幕。
//
// 做法：每只眼睛的每个形状参数（位置、半宽、半高、方圆度、生气斜切、上眼皮、空心、笑眼）都是一根弹簧，
// 表情只改"目标值"，画面永远是弹簧当前值 → 任意两个表情之间都是连续变形，不会跳帧。
// 眨眼不走弹簧：单独的时间曲线（快闭 → 停一下 → 慢睁、略微过冲），眨的时候眼睛横向拉宽一点（挤压拉伸）。
// 辐射眼：三片扇叶从中心圆点向外长出（三片错开，左右眼也错开），弹簧略过冲；常驻时外圈一圈圈虚线环往外扩散。
//
// 画布是 SSD1306 的页格式（buf[x + (y/8)*128]，和 Adafruit_SSD1306::getBuffer() 一致）。
#pragma once
#include <stdint.h>
#include <math.h>
#include <string.h>

namespace face {
static const int W = 128, H = 64, LX = 36, RX = 92, CY = 32;
static const float PI_F = 3.14159265f;

enum Expr { BAYMAX, RAD, DAZE, ANGRY, GRUMPY, NOTICE, SURPRISED, HAPPY, SLEEPY, N_EXPR };
static const char* const NAMES[N_EXPR] = {"baymax", "rad", "daze", "angry", "grumpy", "notice", "surprised", "happy", "sleepy"};

struct Rng {
  uint32_t s = 0x9E3779B9u;
  uint32_t u() { s ^= s << 13; s ^= s >> 17; s ^= s << 5; return s; }
  float f() { return (u() >> 8) * (1.0f / 16777216.0f); }
  float r(float a, float b) { return a + (b - a) * f(); }
  uint32_t ri(uint32_t a, uint32_t b) { return a + u() % (b - a + 1); }
};

struct Canvas {
  uint8_t* b;
  void clear() { memset(b, 0, W * H / 8); }
  void px(int x, int y) { if ((unsigned)x < (unsigned)W && (unsigned)y < (unsigned)H) b[x + (y >> 3) * W] |= 1 << (y & 7); }
};

// 二阶弹簧（w 固有频率 rad/s，z 阻尼比：<1 有过冲 = 灵动，1 = 平滑不过冲）。8 ms 子步，帧率掉了也稳定。
struct Spr {
  float x = 0, v = 0;
  void to(float t, float w, float z, float dt) {
    while (dt > 0) { float s = dt < 0.008f ? dt : 0.008f; v += (w * w * (t - x) - 2 * z * w * v) * s; x += v * s; dt -= s; }
  }
  void set(float t) { x = t; v = 0; }
};

struct EyeT { float dx = 0, dy = 0, w = 7, h = 7, n = 2, lid = 0, top = 0, hole = 0, happy = 0; };
struct Target { EyeT e[2]; float line = 0, rad = 0, sw = 16, sz = 0.6f; };   // sw/sz：形状弹簧的快慢
struct Blink { uint16_t c, hold, o; uint32_t imin, imax; uint8_t dbl; };     // 闭、停、睁（ms），间隔范围，连眨概率 %

static float clampf(float v, float a, float b) { return v < a ? a : v > b ? b : v; }
static float ease_out_back(float k) { const float c1 = 1.2f, c3 = c1 + 1; float m = k - 1; return 1 + c3 * m * m * m + c1 * m * m; }

// ------------------------------------------------------------------ 渲染引擎
struct Engine {
  Rng rng;
  Spr ex[2], ey[2], ew[2], eh[2], en[2], elid[2], etop[2], ehole[2], ehappy[2], line, rad, gx, gy;
  Expr cur = BAYMAX; float level = 0, lookx = 0, looky = 0;
  uint32_t last = 0, t_expr = 0;
  uint32_t b0 = 0, bnext = 0, bs_for = 0; bool b2 = false; Blink bs{60, 25, 110, 1500, 6000, 25};
  uint32_t snext = 0; float sgx = 0, sgy = 0; float away = 6;
  uint32_t sq0 = 0, sqnext = 0, nod0 = 0, nodnext = 0, ring0 = 0, glance0 = 0, glnext = 0;

  Blink blink_style() const {
    switch (cur) {
      case BAYMAX: return {60, 25, 110, 1500, (uint32_t)(6000 - 2500 * level), 25};   // 烦躁越高眨得越勤
      case NOTICE: return {50, 20, 90, 2500, 5000, 0};
      case RAD: return {60, 25, 110, 1500, 5000, 20};
      case DAZE: return {170, 120, 280, 4500, 10000, 10};                             // 发呆：慢慢眨
      case ANGRY: return {45, 15, 80, 2500, 6000, 35};                                // 生气：又快又狠
      case GRUMPY: return {90, 60, 150, 2000, 5000, 15};
      case SURPRISED: return {40, 10, 70, 3000, 7000, 0};
      case HAPPY: return {60, 25, 110, 600000, 600000, 0};                            // 笑眼不眨
      case SLEEPY: return {300, 400, 500, 3000, 7000, 0};
      default: return {60, 25, 110, 1500, 6000, 25};
    }
  }

  void set(Expr e, float lvl, float lx, float ly, uint32_t now) {
    level = lvl; lookx = lx; looky = ly;
    if (e == cur) return;
    Expr prev = cur; cur = e; t_expr = now; snext = now; sqnext = now + 600; glnext = now + 1800;
    nodnext = now + rng.ri(6000, 11000);
    if (e == RAD) ring0 = now + 250;                                        // 扇叶长出来一点后开始往外放环
    if (e == GRUMPY) away = (lookx != 0 ? -lookx : (rng.f() < 0.5f ? -1.f : 1.f)) * 6;   // 撇开视线：看向推它那边的反方向
    if ((prev == DAZE || prev == SLEEPY) && (e == BAYMAX || e == NOTICE)) b0 = now;       // 从发呆/困里回神：眨一下
    if (prev == ANGRY && e == GRUMPY) b0 = now + 80;
    bnext = now + rng.ri(blink_style().imin / 2, blink_style().imin);
  }

  void target(uint32_t now, Target& T) const {
    float t = now / 1000.0f;
    for (int i = 0; i < 2; i++) T.e[i] = EyeT();
    switch (cur) {
      case BAYMAX:
        for (auto& e : T.e) { e.w = e.h = 7; e.top = 0.3f * level; }
        T.line = 1; T.sw = 16; T.sz = 0.6f; break;
      case NOTICE:                                                          // 注意到了：眼睛微微睁大、弹一下
        for (auto& e : T.e) { e.w = e.h = 8.5f; }
        T.line = 1; T.sw = 26; T.sz = 0.42f; break;
      case RAD:
        for (auto& e : T.e) { e.w = e.h = 5; }
        T.line = 1; T.rad = 1; T.sw = 18; T.sz = 0.6f; break;
      case DAZE:                                                            // 发呆：实心圆角方块大眼，大小慢慢飘，左右不一样大
        T.e[0].w = T.e[0].h = 15 + 0.8f * sinf(2 * PI_F * t / 7.7f);
        T.e[1].w = T.e[1].h = 14.5f + 0.8f * sinf(2 * PI_F * t / 9.1f + 1);
        for (auto& e : T.e) e.n = 5;
        T.line = 0; T.sw = 7; T.sz = 0.75f; break;
      case ANGRY:                                                           // 生气：实心眼 + 内侧上角斜切（越气切得越狠、眼越眯）
        for (int i = 0; i < 2; i++) {
          auto& e = T.e[i];
          e.w = 13; e.h = 10.5f - 1.5f * level; e.n = 3; e.lid = 8 + 6 * level; e.dy = 3; e.dx = i ? -2.f : 2.f;
        }
        T.line = 0; T.sw = 22; T.sz = 0.5f; break;
      case GRUMPY:                                                          // 气没消：上眼皮压一半、还带一点斜，眼神撇开
        for (auto& e : T.e) { e.w = 12; e.h = 8; e.n = 3; e.top = 0.42f; e.lid = 3; e.dy = 2; }
        T.line = 0; T.sw = 10; T.sz = 0.8f; break;
      case SURPRISED:                                                       // 被抱起来：空心大圆圈
        for (auto& e : T.e) { e.w = e.h = 17; e.hole = 0.8f; }
        T.line = 0; T.sw = 28; T.sz = 0.4f; break;
      case HAPPY:                                                           // 笑眼 ^ ^：下面被切掉成月牙
        for (auto& e : T.e) { e.w = 12; e.h = 10; e.happy = 1; e.dy = -1; }
        T.line = 0; T.sw = 16; T.sz = 0.55f; break;
      case SLEEPY: {                                                        // 困：眼皮慢慢往下坠，时不时点一下头（快闭上 → 猛地睁开）
        float top = 0.5f + 0.12f * sinf(2 * PI_F * t / 6.5f), dy = 3; T.sw = 5; T.sz = 0.9f;
        if (nod0 && now >= nod0) {
          uint32_t k = now - nod0;
          if (k < 1400) { top = 0.5f + 0.42f * (k / 1400.0f); dy = 3 + 2 * (k / 1400.0f); }
          else if (k < 1900) { top = 0.12f; dy = 1; T.sw = 25; T.sz = 0.5f; }
        }
        for (auto& e : T.e) { e.w = 13; e.h = 10; e.n = 3; e.top = top; e.dy = dy; }
        T.line = 0; break; }
      default: break;
    }
  }

  void snap(uint32_t now) {
    Target T; target(now, T);
    for (int i = 0; i < 2; i++) {
      ex[i].set(T.e[i].dx); ey[i].set(T.e[i].dy); ew[i].set(T.e[i].w); eh[i].set(T.e[i].h); en[i].set(T.e[i].n);
      elid[i].set(T.e[i].lid); etop[i].set(T.e[i].top); ehole[i].set(T.e[i].hole); ehappy[i].set(T.e[i].happy);
    }
    line.set(T.line); rad.set(T.rad); gx.set(0); gy.set(0); sgx = sgy = 0; last = now; b0 = 0; bnext = now + 1500;
  }

  void update(uint32_t now) {
    float dt = last ? (now - last) / 1000.0f : 0; if (dt > 0.1f) dt = 0.1f; last = now;
    Target T; target(now, T);
    for (int i = 0; i < 2; i++) {
      const EyeT& e = T.e[i];
      ex[i].to(e.dx, T.sw, T.sz, dt); ey[i].to(e.dy, T.sw, T.sz, dt); ew[i].to(e.w, T.sw, T.sz, dt); eh[i].to(e.h, T.sw, T.sz, dt);
      en[i].to(e.n, T.sw, 0.9f, dt); elid[i].to(e.lid, T.sw, T.sz, dt); etop[i].to(e.top, T.sw, 0.85f, dt);
      ehole[i].to(e.hole, T.sw, T.sz, dt); ehappy[i].to(e.happy, T.sw, 0.7f, dt);
    }
    line.to(T.line, 14, 0.8f, dt);
    rad.to(T.rad, 7.5f, 0.55f, dt);                                         // 欠阻尼：扇叶长出来时会稍微冲过头再回来

    // 视线
    float gw = 38, gz = 0.55f;
    switch (cur) {
      case BAYMAX: case RAD: {
        float ax = cur == RAD ? 2 : 5, ay = cur == RAD ? 1 : 3;
        if (now >= snext) {                                                 // 扫视：快速跳到一个点、略过冲，常常回正中
          bool center = (sgx != 0 || sgy != 0) ? rng.f() < 0.6f : rng.f() < 0.3f;
          sgx = center ? 0 : rng.r(-ax, ax); sgy = center ? 0 : rng.r(-ay, ay);
          snext = now + rng.ri(900, 4200);
          if (!b0 && rng.f() < 0.25f) b0 = now + 20;                        // 大的眼神转移常伴一次眨眼
        }
        break; }
      case NOTICE: sgx = lookx * 7; sgy = looky * 4; gw = 45; gz = 0.5f; break;
      case DAZE:
        if (now >= snext) { sgx = rng.r(-7, 7); sgy = rng.r(-3, 5); snext = now + rng.ri(2500, 6000); }
        gw = 2.2f; gz = 1; break;
      case SLEEPY: sgx = 0; sgy = 1; gw = 2; gz = 1; break;
      case ANGRY: sgx = lookx * 5; sgy = looky * 3; gw = 30; gz = 0.6f; break;   // 瞪着推它的方向
      case GRUMPY:
        if (now >= glnext) { glance0 = now; glnext = now + rng.ri(2000, 4000); }
        sgx = (now - glance0 < 600) ? -away * 0.6f : away; sgy = 1; gw = 20; gz = 0.7f; break;   // 撇开，偶尔斜眼瞄回来
      case HAPPY: sgx = 0; sgy = -1; gw = 15; gz = 0.7f; break;
      default: sgx = sgy = 0; gw = 30; gz = 0.5f; break;
    }
    gx.to(sgx, gw, gz, dt); gy.to(sgy, gw, gz, dt);

    // 眨眼排程
    if (!b0 && now >= bnext) { b0 = now; Blink s = blink_style(); b2 = rng.ri(0, 99) < s.dbl; bnext = now + rng.ri(s.imin, s.imax); }
    if (cur == SLEEPY && now >= nodnext) { nod0 = now; nodnext = now + rng.ri(7000, 14000); }
    if ((cur == ANGRY || cur == GRUMPY) && now >= sqnext) { sq0 = now; sqnext = now + (cur == ANGRY ? rng.ri(1400, 3200) : rng.ri(2500, 5000)); }
  }

  float blink_k(uint32_t now) {                                             // 0 睁 … 1 闭；睁开时略过冲成负数（眼睛一瞬间比平时大一点）
    if (!b0 || now < b0) return 0;
    if (bs_for != b0) { bs = blink_style(); bs_for = b0; }
    uint32_t t = now - b0;
    if (t < bs.c) { float k = t / (float)bs.c; return k * k; }
    t -= bs.c; if (t < bs.hold) return 1;
    t -= bs.hold; if (t < bs.o) return 1 - ease_out_back(t / (float)bs.o);
    b0 = b2 ? now + 90 : 0; b2 = false; return 0;
  }
  float squint_k(uint32_t now) const {                                      // 生气时"哼"地一眯
    if (!sq0 || now < sq0) return 0; uint32_t t = now - sq0;
    if (t < 70) return 0.45f * t / 70; if (t < 200) return 0.45f * (1 - (t - 70) / 130.0f); return 0;
  }

  // 一只眼：超椭圆（n=2 圆，n 越大越方），减去 上眼皮平切 / 内侧斜切 / 空心 / 笑眼下切
  static void blob(Canvas& c, float cx, float cy, float w, float h, float n, float lid, int side, float top, float hole, float happy) {
    if (w < 0.5f || h < 0.5f) return;
    if (n < 1.2f) n = 1.2f;
    int y0 = (int)floorf(cy - h), y1 = (int)ceilf(cy + h);
    float ytop = cy - h + 2 * h * clampf(top, 0, 0.95f);
    float hy = cy + h * (0.6f + 1.7f * (1 - clampf(happy, 0, 1))), hw = w * 1.25f, hh = h * 1.05f;
    for (int y = y0; y <= y1; y++) {
      float yc = y + 0.5f, t = fabsf(yc - cy) / h; if (t >= 1 || yc < ytop) continue;
      float half = w * powf(1 - powf(t, n), 1 / n), a = cx - half, b = cx + half;
      if (lid > 0.3f) { float k = (yc - (cy - h)) * 2 * w / lid - w; if (side > 0) b = fminf(b, cx + k); else a = fmaxf(a, cx - k); }
      float c0 = 1e9f, c1 = -1e9f, d0 = 1e9f, d1 = -1e9f;
      hole = fminf(hole, 0.86f);
      if (hole > 0.05f) { float th = fabsf(yc - cy) / (h * hole); if (th < 1) { float q = w * hole * powf(1 - powf(th, n), 1 / n); c0 = cx - q; c1 = cx + q; } }
      if (happy > 0.02f) { float th = (yc - hy) / hh; if (fabsf(th) < 1) { float q = hw * sqrtf(1 - th * th); d0 = cx - q; d1 = cx + q; } }
      for (int x = (int)ceilf(a - 0.5f); x <= (int)floorf(b - 0.5f); x++) {
        float xc = x + 0.5f; if ((xc >= c0 && xc <= c1) || (xc >= d0 && xc <= d1)) continue; c.px(x, y);
      }
    }
  }
  // 辐射三叶：扇叶 b 的伸出量 e 由 rad 推出，三片错开 0.1、右眼再晚 0.1；rad>1（弹簧过冲）时扇叶冲出一点
  static void blades(Canvas& c, float cx, float cy, float rot, float hub, float R, float rv, float off) {
    float r0 = hub + 3, r1[3], ang[3], half[3], rmax = 0;
    for (int b = 0; b < 3; b++) {
      float e = fminf(1, clampf((rv - b * 0.1f - off) / 0.7f, 0, 1)) + fmaxf(0, rv - 1);
      r1[b] = r0 + (R - r0) * e; half[b] = 12 + 18 * fminf(e, 1); ang[b] = rot + 120 * b - 35 * (1 - fminf(e, 1));   // 边长边旋开
      if (e <= 0.01f) r1[b] = 0; if (r1[b] > rmax) rmax = r1[b];
    }
    if (rmax <= r0) return;
    for (int y = (int)floorf(cy - rmax); y <= (int)ceilf(cy + rmax); y++)
      for (int x = (int)floorf(cx - rmax); x <= (int)ceilf(cx + rmax); x++) {
        float dx = x + 0.5f - cx, dy = y + 0.5f - cy, r = sqrtf(dx * dx + dy * dy); if (r < r0 || r > rmax) continue;
        float a = atan2f(dy, dx) * 180 / PI_F;
        for (int b = 0; b < 3; b++) { float d = fmodf(a - ang[b] + 540, 360) - 180; if (r <= r1[b] && fabsf(d) <= half[b]) { c.px(x, y); break; } }
      }
  }
  // 往外扩散的虚线环：越远越稀
  void rings(Canvas& c, float cx, float cy, uint32_t now) const {
    if (!ring0 || now < ring0) return;
    uint32_t k = (now - ring0) % 1000; if (k > 700) return;
    float p = k / 700.0f, rr = 19 + p * 13; int keep = (int)((1 - p) * 10);
    int steps = (int)(2 * PI_F * rr);
    for (int s = 0; s < steps; s++) {
      float a = s * 2 * PI_F / steps; int x = (int)lroundf(cx + rr * cosf(a)), y = (int)lroundf(cy + rr * sinf(a));
      if (fabsf(x - cx) > 31) continue; if (((s * 7) % 10) >= keep) continue; c.px(x, y);
    }
  }

  void draw(Canvas& c, uint32_t now) {
    c.clear();
    float t = now / 1000.0f, bk = blink_k(now), sq = squint_k(now);
    float tx = 0, ty = 0, huff = 0;
    if (cur == ANGRY) {                                                     // 气得发抖 + 呼哧呼哧（眼睛高度随喘气起伏）
      float amp = 0.5f + 1.3f * level;
      tx = amp * (0.6f * sinf(2 * PI_F * 13 * t) + 0.4f * sinf(2 * PI_F * 7.3f * t));
      ty = amp * 0.6f * sinf(2 * PI_F * 11.1f * t + 1);
      huff = 0.8f * sinf(2 * PI_F * 1.2f * t);
    }
    float rv = rad.x, cxs[2], cys[2], ws[2];
    for (int i = 0; i < 2; i++) {
      float cx = (i ? RX : LX) + gx.x + ex[i].x + tx, cy0 = CY + gy.x + ey[i].x + ty;
      float h0 = eh[i].x * (1 - sq) + huff, h = fmaxf(1.6f, h0 * (1 - bk));
      float w = ew[i].x * (1 + 0.12f * clampf(bk, 0, 1));
      float cy = cy0 + (h0 - h) * (line.x > 0.5f ? 0.08f : 0.35f);       // 上眼皮往下合：闭眼线偏下（有连线时贴着连线，不然看着像断开）
      if (rv > 0.02f) blades(c, cx, cy0, i ? 0.f : 60.f, ew[i].x, 17, rv, i ? 0.1f : 0.f);   // 缺口相对（左 60°、右 0°）
      blob(c, cx, cy, w, h, en[i].x, elid[i].x, i ? -1 : 1, etop[i].x, ehole[i].x, ehappy[i].x);
      cxs[i] = cx; cys[i] = cy0; ws[i] = ew[i].x;
    }
    if (line.x > 0.12f) {                                                   // 大白眼的连线：从中间往两边伸缩
      float a = cxs[0] + ws[0], b = cxs[1] - ws[1], m = (a + b) / 2, hl = (b - a) / 2 * clampf(line.x, 0, 1);
      int y = (int)lroundf((cys[0] + cys[1]) / 2);
      for (int x = (int)lroundf(m - hl); x <= (int)lroundf(m + hl); x++) { c.px(x, y - 1); if (line.x > 0.5f) c.px(x, y); }
    }
    if (cur == RAD && rv > 0.8f) for (int i = 0; i < 2; i++) rings(c, cxs[i], cys[i], now);
  }
};

// ------------------------------------------------------------------ 情绪调度（什么时候摆什么脸）
// 规则（用户定的）：小抖动不生气；位置或姿态被扰动 ≥ 5 mm 才生气。3~5 mm 只是"注意到"瞄一眼。
// 长时间神态：一直没人理 → 90 s 发呆（偶尔回神张望）→ 8 min 犯困点头；被惹过 → 烦躁值慢慢消（半衰约 3 min），
// 烦躁时大白眼眼皮压低、眨得勤，再被推一下气得更狠；心情平静时偶尔笑一下。
struct Mood {
  Rng rng; float anger = 0, irr = 0, lx = 0, ly = 0;
  uint32_t last = 0, poke_t = 0, angry_until = 0, grumpy_until = 0, notice_until = 0, surprise_until = 0,
           happy_until = 0, happy_next = 0, wake_until = 0, wake_next = 0, n_angry = 0;
  static constexpr float ANGRY_MM = 5.0f, NOTICE_MM = 3.0f;     // 3 mm 以下连瞄都不瞄（合成数据里台面振动最高 ~2 mm）

  void poke(uint32_t now) { poke_t = now; }
  void look(float dx, float dy) { float n = sqrtf(dx * dx + dy * dy); if (n > 1e-3f) { lx = dx / n; ly = dy / n; } }
  void flinch(uint32_t now, float dx, float dy) { poke(now); look(dx, dy); if (now >= angry_until) notice_until = now + 700; }
  void lifted(uint32_t now) { poke(now); surprise_until = now + 1200; }
  void disturb(uint32_t now, float mm, float dx, float dy) {
    if (mm < NOTICE_MM) return;                                            // 小抖动：当没发生
    poke(now); look(dx, dy);
    if (mm >= ANGRY_MM) {
      bool again = now < grumpy_until;                                      // 气还没消又被推 → 更气
      anger = fminf(1, fmaxf(again ? anger + 0.25f : 0, 0.4f + (mm - ANGRY_MM) / 25));
      angry_until = now + 2500 + (uint32_t)(3000 * anger);
      irr = fminf(1, irr + 0.25f + 0.25f * anger);
      grumpy_until = angry_until + 3000 + (uint32_t)(5000 * irr);
      notice_until = 0; n_angry++;
    } else if (now >= angry_until) notice_until = now + 900;
  }
  bool reacting(uint32_t now) const { return now < surprise_until || now < angry_until || now < notice_until; }

  Expr pick(uint32_t now, bool rad_seg, float& level, float& olx, float& oly) {
    float dt = last ? (now - last) / 1000.0f : 0; last = now; irr *= expf(-dt / 260.0f);
    if (!happy_next) happy_next = now + 30000;
    level = 0; olx = lx; oly = ly;
    if (now < surprise_until) return SURPRISED;
    if (now < angry_until) { level = anger; return ANGRY; }
    if (now < grumpy_until) { level = irr; return GRUMPY; }
    if (now < notice_until) return NOTICE;
    if (rad_seg) return RAD;
    if (now < happy_until) return HAPPY;
    uint32_t idle = now - poke_t;
    if (idle > 480000) return SLEEPY;
    if (idle > 90000) {
      if (wake_next < poke_t + 90000) wake_next = now + rng.ri(30000, 60000);
      if (now >= wake_next) { wake_until = now + 3500; wake_next = now + rng.ri(35000, 70000); }
      if (now < wake_until) { level = irr; return BAYMAX; }                 // 发呆中偶尔回神，四处看看
      return DAZE;
    }
    if (irr < 0.1f && idle > 15000 && now >= happy_next) { happy_until = now + 1600; happy_next = now + rng.ri(30000, 70000); return HAPPY; }
    level = irr; return BAYMAX;
  }
};
}  // namespace face
