// util_json.h — 拼 JSON 的小工具，和对时状态（不依赖别的积木）
#pragma once
#include <Arduino.h>
#include <time.h>
#include <sys/time.h>

static String fmt_num(double v, int decimals) {
  char b[32];
  snprintf(b, sizeof b, "%.*f", decimals, v);
  char* dot = strchr(b, '.');
  if (dot) {                                          // 去掉多余的 0，至少留一位小数（和 Python 一样输出 5.0）
    char* e = b + strlen(b) - 1;
    while (e > dot + 1 && *e == '0') *e-- = 0;
  }
  return b;
}

static String json_quote(const String& v) {
  String s = "\"";
  for (size_t i = 0; i < v.length(); i++) {
    char c = v[i];
    if (c == '"' || c == '\\') { s += '\\'; s += c; }
    else if ((uint8_t)c < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", c); s += b; }
    else s += c;
  }
  return s + "\"";
}

class Json {
 public:
  Json() { s_.reserve(400); s_ = "{"; }
  Json& str(const char* k, const String& v) { key(k); s_ += json_quote(v); return *this; }
  Json& num(const char* k, double v, int dec) { key(k); s_ += fmt_num(v, dec); return *this; }
  Json& integer(const char* k, long v) { key(k); s_ += String(v); return *this; }
  Json& boolean(const char* k, bool v) { key(k); s_ += v ? "true" : "false"; return *this; }
  Json& raw(const char* k, const String& v) { key(k); s_ += v; return *this; }
  String end() { return s_ + "}"; }
 private:
  void key(const char* k) {
    if (s_.length() > 1) s_ += ',';
    s_ += '"';
    s_ += k;
    s_ += "\":";
  }
  String s_;
};

struct BitName { uint8_t bit; const char* name; };

static String names_json(uint8_t value, const BitName* table, size_t n, uint8_t only = 0xFF) {
  String s = "[";
  for (size_t i = 0; i < n; i++) {
    if (!(value & table[i].bit & only)) continue;
    if (s.length() > 1) s += ',';
    s += json_quote(table[i].name);
  }
  return s + "]";
}

static bool time_known() { return time(nullptr) > 1700000000; }   // NTP 对过时

static void add_time(Json& j) {
  if (time_known()) {
    struct timeval tv;
    gettimeofday(&tv, nullptr);
    struct tm t;
    localtime_r(&tv.tv_sec, &t);
    char b[40];
    size_t n = strftime(b, sizeof b, "%Y-%m-%dT%H:%M:%S", &t);
    snprintf(b + n, sizeof b - n, ".%03d", (int)(tv.tv_usec / 1000));
    j.str("time", b);
  }
  j.integer("uptime_ms", millis());
}
