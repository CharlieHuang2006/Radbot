// core_bus.h — 积木的底座：模块接口、事件总线、指令分发、日志
//
// 每块积木是一个 Module（见下面），在 pdsgo_esp32.ino 的 MODULES[] 里登记。
// 积木之间不互相调用，只通过两样东西打交道：
//   1. 事件 publish(Event)：读数 / 错误 / 设备信息 / USB 诊断 / 日志，所有积木都会收到
//   2. 指令：串口收到的一行文字，交给第一个认得它的积木处理
// 加一块积木 = 新建一个 mod_xxx.h + 在 MODULES[] 里加一行；拆掉 = 删那一行（和 #include）。
#pragma once
#include <Arduino.h>
#include <Preferences.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>
#include <esp_log.h>

#define FW_VERSION "2.0"

static Preferences prefs;   // 所有积木共用 NVS 命名空间 "pdsgo"，各自用不同的键名

// ---------------------------------------------------------------- 事件
struct Reading;             // 定义在 pdsgo_types.h

enum EvKind : uint8_t {
  EV_READING,   // 一条有效读数：json + rd + alarm/over
  EV_ERROR,     // 读不到：json（ok=false）+ why（给屏幕看的简短英文原因）
  EV_INFO,      // 设备信息：json = {"info":{...}}
  EV_USBDIAG,   // USB 诊断：json = {"usbdiag":{...}}
  EV_LOG,       // 日志：json 是日志文字（不是 JSON）；idf = 来自 ESP-IDF 自己的日志（已经打到串口了）
};

struct Event {
  EvKind kind;
  const String& json;
  const Reading* rd = nullptr;
  bool alarm = false, over = false;
  const char* why = nullptr;
  bool idf = false;
  // false = 不打到本板串口。SENSE 的 UART0 同时是送 MOVE 辐射保险的那根线（mod_s3link），
  // 观测类的大段 JSON（矩阵报告/事件）不该和读数抢这根线：115200 下一行 430 B 要占 37 ms。
  bool serial = true;
};

// ---------------------------------------------------------------- 模块接口（每个函数都可以是 nullptr）
struct Module {
  const char* name;
  void (*setup)();
  void (*loop)();
  void (*on_event)(const Event&);
  bool (*on_command)(const String& cmd, String& args);   // 认得这个指令就处理并返回 true
  void (*status)();                                      // status 指令时打印自己的状态
  void (*help)();                                        // help 指令时打印自己的指令
};

extern Module* const MODULES[];
extern const size_t MODULE_COUNT;

static void publish(const Event& e) {
  for (size_t i = 0; i < MODULE_COUNT; i++)
    if (MODULES[i]->on_event) MODULES[i]->on_event(e);
}

// ---------------------------------------------------------------- 日志
// 主循环里的日志直接发布；别的任务（USB 任务、ESP-IDF 内部）的日志先排队，回到主循环再发布，
// 这样所有积木的 on_event 都只在主循环里跑，不用操心线程安全
struct LogLine { char s[160]; bool idf; };
static QueueHandle_t g_logq = nullptr;
static TaskHandle_t g_main_task = nullptr;
static vprintf_like_t g_orig_vprintf = nullptr;

static void log_publish(const char* text, bool idf) {
  String s(text);
  s.trim();
  if (!s.length()) return;
  publish(Event{EV_LOG, s, nullptr, false, false, nullptr, idf});
}

static void log_enqueue(const char* text, bool idf) {
  if (!g_logq) return;
  LogLine l;
  strlcpy(l.s, text, sizeof l.s);
  l.idf = idf;
  xQueueSend(g_logq, &l, 0);                          // 满了就丢，不阻塞
}

static void logf(const char* fmt, ...) {
  char b[256];
  va_list ap;
  va_start(ap, fmt);
  vsnprintf(b, sizeof b, fmt, ap);
  va_end(ap);
  if (xTaskGetCurrentTaskHandle() == g_main_task) log_publish(b, false);
  else log_enqueue(b, false);
}

static int idf_log_vprintf(const char* fmt, va_list ap) {
  char b[160];
  va_list ap2;
  va_copy(ap2, ap);
  vsnprintf(b, sizeof b, fmt, ap2);
  va_end(ap2);
  log_enqueue(b, true);
  return g_orig_vprintf ? g_orig_vprintf(fmt, ap) : vprintf(fmt, ap);
}

// ---------------------------------------------------------------- 指令
// 取出一个参数，支持双引号
static String next_arg(String& rest) {
  rest.trim();
  String a;
  if (rest.startsWith("\"")) {
    int q = rest.indexOf('"', 1);
    if (q < 0) q = rest.length();
    a = rest.substring(1, q);
    rest = rest.substring(min((int)rest.length(), q + 1));
  } else {
    int sp = rest.indexOf(' ');
    if (sp < 0) sp = rest.length();
    a = rest.substring(0, sp);
    rest = rest.substring(sp);
  }
  return a;
}

static void core_status() {
  logf("pdsgo_esp32 %s，积木: ", FW_VERSION);
  String names;
  for (size_t i = 0; i < MODULE_COUNT; i++) { if (i) names += " → "; names += MODULES[i]->name; }
  logf("  %s", names.c_str());
  for (size_t i = 0; i < MODULE_COUNT; i++)
    if (MODULES[i]->status) MODULES[i]->status();
}

static void core_command(String line) {
  line.trim();
  if (!line.length()) return;
  String cmd = next_arg(line);
  cmd.toLowerCase();
  if (cmd == "help" || cmd == "?") {
    logf("指令（换行结尾）:");
    logf("  status                当前设置和连接状态");
    for (size_t i = 0; i < MODULE_COUNT; i++)
      if (MODULES[i]->help) MODULES[i]->help();
    logf("  reboot                重启");
    return;
  }
  if (cmd == "status") { core_status(); return; }
  if (cmd == "reboot") {
    logf("重启");
    Serial.flush();
    ESP.restart();
  }
  for (size_t i = 0; i < MODULE_COUNT; i++)
    if (MODULES[i]->on_command && MODULES[i]->on_command(cmd, line)) return;
  logf("不认识的指令 \"%s\"，发 help 查看", cmd.c_str());
}

// ---------------------------------------------------------------- 主程序
static void core_setup() {
  g_main_task = xTaskGetCurrentTaskHandle();
  g_logq = xQueueCreate(32, sizeof(LogLine));
  g_orig_vprintf = esp_log_set_vprintf(idf_log_vprintf);
  prefs.begin("pdsgo", false);
  for (size_t i = 0; i < MODULE_COUNT; i++)
    if (MODULES[i]->setup) MODULES[i]->setup();
  core_status();
}

static void core_loop() {
  LogLine l;
  while (xQueueReceive(g_logq, &l, 0) == pdTRUE) log_publish(l.s, l.idf);
  for (size_t i = 0; i < MODULE_COUNT; i++)
    if (MODULES[i]->loop) MODULES[i]->loop();
  delay(2);
}
