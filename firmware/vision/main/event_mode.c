#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include "esp_system.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_heap_caps.h"
#include "nvs.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "event_mode.h"

#define MAXW 160
#define MAXH 120
#define LOGQ 1024.0f                 // log1p(luma) * LOGQ, stored as int16

static int mode = -1;
static int ew, eh;                   // event-grid size
static int16_t lut[256];
static int16_t *ref;                 // per-pixel reference (log units * LOGQ)
static uint8_t *luma;                // latest downsampled luma
static uint16_t *evbuf;              // latest frame's events, packed (pol<<15)|(y<<8)|x
static uint8_t *tmp;                 // downsample scratch (PSRAM: internal RAM is reserved for Wi-Fi)
static volatile uint32_t seq, nev;
static volatile uint32_t frame_ms;
static SemaphoreHandle_t mtx;
static int16_t theta_q = (int16_t)(0.15f * LOGQ);
static int16_t dither_q = 0;
// stats
static uint64_t cpu_us_sum, ev_sum, bytes_sent, luma_sent;
static uint32_t frames;

bool event_mode_on(void)
{
    if (mode < 0) {
        nvs_handle_t h; uint8_t v = 0;
        if (nvs_open("vision", NVS_READONLY, &h) == ESP_OK) { nvs_get_u8(h, "mode", &v); nvs_close(h); }
        mode = v ? 1 : 0;
    }
    return mode == 1;
}

static void ensure_init(int w, int h)
{
    if (ref) return;
    int s = (w + MAXW - 1) / MAXW; if (s < 1) s = 1;
    ew = w / s; eh = h / s;
    if (ew > MAXW) ew = MAXW;
    if (eh > MAXH) eh = MAXH;
    for (int i = 0; i < 256; i++) lut[i] = (int16_t)lrintf(log1pf((float)i) * LOGQ);
    ref = heap_caps_calloc(ew * eh, sizeof(int16_t), MALLOC_CAP_SPIRAM);
    luma = heap_caps_calloc(ew * eh, 1, MALLOC_CAP_SPIRAM);
    evbuf = heap_caps_calloc(ew * eh, sizeof(uint16_t), MALLOC_CAP_SPIRAM);
    tmp = heap_caps_calloc(ew * eh, 1, MALLOC_CAP_SPIRAM);
    mtx = xSemaphoreCreateMutex();
}

void event_mode_frame(const uint8_t *yuy2, int w, int h)
{
    ensure_init(w, h);
    int64_t t0 = esp_timer_get_time();
    int s = w / ew;
    // box-downsample luma (YUY2: Y0 U Y1 V -> luma at even byte offsets)
    for (int y = 0; y < eh; y++) {
        for (int x = 0; x < ew; x++) {
            uint32_t acc = 0;
            for (int dy = 0; dy < s; dy++) {
                const uint8_t *row = yuy2 + ((y * s + dy) * w + x * s) * 2;
                for (int dx = 0; dx < s; dx++) acc += row[dx * 2];
            }
            tmp[y * ew + x] = acc / (s * s);
        }
    }
    bool first = (frames == 0);
    uint32_t n = 0;
    uint32_t rnd = 0; int rbits = 0;
    xSemaphoreTake(mtx, portMAX_DELAY);
    for (int i = 0; i < ew * eh; i++) {
        int16_t L = lut[tmp[i]];
        if (first) { ref[i] = L; continue; }
        int16_t th = theta_q;
        if (dither_q) {
            if (rbits < 16) { rnd = esp_random(); rbits = 32; }
            int16_t u = (int16_t)(rnd & 0xFFFF); rnd >>= 16; rbits -= 16;      // uniform in [-32768, 32767]
            th += (int16_t)(((int32_t)u * dither_q) >> 15);
        }
        int16_t d = L - ref[i];
        if (d > th || d < -th) {
            ref[i] = L;
            evbuf[n++] = (uint16_t)(((d > 0) ? 0x8000 : 0) | ((i / ew) << 8) | (i % ew));
        }
    }
    memcpy(luma, tmp, ew * eh);
    nev = n; seq++; frame_ms = (uint32_t)(esp_timer_get_time() / 1000);
    xSemaphoreGive(mtx);
    cpu_us_sum += esp_timer_get_time() - t0;
    ev_sum += n; frames++;
}

/* ---------------- HTTP ---------------- */
static void save_mode(uint8_t v)
{
    nvs_handle_t h;
    if (nvs_open("vision", NVS_READWRITE, &h) == ESP_OK) { nvs_set_u8(h, "mode", v); nvs_commit(h); nvs_close(h); }
}

static void reboot_task(void *a) { vTaskDelay(pdMS_TO_TICKS(500)); esp_restart(); }

static esp_err_t mode_h(httpd_req_t *r)
{
    char q[32] = "", m[8] = "";
    httpd_req_get_url_query_str(r, q, sizeof q);
    httpd_query_key_value(q, "m", m, sizeof m);
    if (!strcmp(m, "ev")) save_mode(1);
    else if (!strcmp(m, "mjpeg")) save_mode(0);
    else return httpd_resp_sendstr(r, event_mode_on() ? "ev\n" : "mjpeg\n");
    httpd_resp_sendstr(r, "saved, rebooting\n");
    xTaskCreate(reboot_task, "rb", 2048, NULL, 5, NULL);
    return ESP_OK;
}

static esp_err_t cfg_h(httpd_req_t *r)
{
    char q[64] = "", v[16];
    httpd_req_get_url_query_str(r, q, sizeof q);
    if (httpd_query_key_value(q, "theta", v, sizeof v) == ESP_OK) theta_q = (int16_t)lrintf(strtof(v, NULL) * LOGQ);
    if (httpd_query_key_value(q, "dither", v, sizeof v) == ESP_OK) dither_q = (int16_t)lrintf(strtof(v, NULL) * LOGQ);
    cpu_us_sum = ev_sum = bytes_sent = luma_sent = 0; frames = 0;   // new config = new measurement window
    char b[96];
    snprintf(b, sizeof b, "theta %.4f dither %.4f\n", theta_q / LOGQ, dither_q / LOGQ);
    return httpd_resp_sendstr(r, b);
}

static esp_err_t stats_h(httpd_req_t *r)
{
    char b[320];
    snprintf(b, sizeof b, "mode %s\ngrid %dx%d\nframes %lu\ncpu_us_per_frame %.1f\nevents_per_frame %.1f\n"
             "event_bytes_sent %llu\nluma_bytes_sent %llu\ntheta %.4f\ndither %.4f\nuptime_ms %lu\n",
             event_mode_on() ? "ev" : "mjpeg", ew, eh, (unsigned long)frames,
             frames ? (double)cpu_us_sum / frames : 0.0, frames ? (double)ev_sum / frames : 0.0,
             (unsigned long long)bytes_sent, (unsigned long long)luma_sent, theta_q / LOGQ, dither_q / LOGQ,
             (unsigned long)(esp_timer_get_time() / 1000));
    httpd_resp_set_type(r, "text/plain");
    return httpd_resp_sendstr(r, b);
}

// header for luma frames and event packets: "EV" | seq u32 | t_ms u32 | w u8 | h u8 | n u16  (14 bytes, little endian)
static int hdr(uint8_t *h, uint32_t s, uint32_t t, uint16_t n)
{
    h[0] = 'E'; h[1] = 'V';
    memcpy(h + 2, &s, 4); memcpy(h + 6, &t, 4);
    h[10] = (uint8_t)ew; h[11] = (uint8_t)eh; memcpy(h + 12, &n, 2);
    return 14;
}

static esp_err_t luma_bin_h(httpd_req_t *r)
{
    if (!ref) return httpd_resp_send_err(r, HTTPD_404_NOT_FOUND, "no frame yet");
    uint8_t *c = heap_caps_malloc(14 + ew * eh, MALLOC_CAP_SPIRAM);
    if (!c) return httpd_resp_send_500(r);
    xSemaphoreTake(mtx, portMAX_DELAY);
    hdr(c, seq, frame_ms, 0); memcpy(c + 14, luma, ew * eh);
    xSemaphoreGive(mtx);
    httpd_resp_set_type(r, "application/octet-stream");
    esp_err_t e = httpd_resp_send(r, (char *)c, 14 + ew * eh);
    free(c);
    return e;
}

static esp_err_t luma_stream_h(httpd_req_t *r)
{
    httpd_resp_set_type(r, "application/octet-stream");
    while (!ref) vTaskDelay(pdMS_TO_TICKS(50));
    uint8_t *c = heap_caps_malloc(14 + ew * eh, MALLOC_CAP_SPIRAM);
    if (!c) return httpd_resp_send_500(r);
    uint32_t last = seq;
    for (;;) {
        if (seq == last) { vTaskDelay(pdMS_TO_TICKS(5)); continue; }
        xSemaphoreTake(mtx, portMAX_DELAY);
        last = seq; hdr(c, seq, frame_ms, 0); memcpy(c + 14, luma, ew * eh);
        xSemaphoreGive(mtx);
        if (httpd_resp_send_chunk(r, (char *)c, 14 + ew * eh) != ESP_OK) break;
        luma_sent += 14 + ew * eh;
    }
    free(c);
    return ESP_OK;
}

static esp_err_t events_stream_h(httpd_req_t *r)
{
    httpd_resp_set_type(r, "application/octet-stream");
    while (!ref) vTaskDelay(pdMS_TO_TICKS(50));
    uint8_t *c = heap_caps_malloc(14 + 2 * ew * eh, MALLOC_CAP_SPIRAM);
    if (!c) return httpd_resp_send_500(r);
    uint32_t last = seq;
    for (;;) {
        if (seq == last) { vTaskDelay(pdMS_TO_TICKS(5)); continue; }
        xSemaphoreTake(mtx, portMAX_DELAY);
        last = seq; uint16_t n = (uint16_t)nev;
        hdr(c, seq, frame_ms, n); memcpy(c + 14, evbuf, 2 * n);
        xSemaphoreGive(mtx);
        if (httpd_resp_send_chunk(r, (char *)c, 14 + 2 * n) != ESP_OK) break;
        bytes_sent += 14 + 2 * n;
    }
    free(c);
    return ESP_OK;
}

void event_mode_register(httpd_handle_t s80, httpd_handle_t s81)
{
    httpd_uri_t a = { .uri = "/mode", .method = HTTP_GET, .handler = mode_h };
    httpd_uri_t b = { .uri = "/ev/cfg", .method = HTTP_GET, .handler = cfg_h };
    httpd_uri_t c = { .uri = "/ev/stats", .method = HTTP_GET, .handler = stats_h };
    httpd_uri_t d = { .uri = "/luma.bin", .method = HTTP_GET, .handler = luma_bin_h };
    httpd_register_uri_handler(s80, &a);
    httpd_register_uri_handler(s80, &b);
    httpd_register_uri_handler(s80, &c);
    httpd_register_uri_handler(s80, &d);
    if (s81) {
        httpd_uri_t e = { .uri = "/luma", .method = HTTP_GET, .handler = luma_stream_h };
        httpd_uri_t f = { .uri = "/events", .method = HTTP_GET, .handler = events_stream_h };
        httpd_register_uri_handler(s81, &e);
        httpd_register_uri_handler(s81, &f);
    }
}
