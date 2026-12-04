#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdarg.h>
#include "esp_system.h"
#include "esp_timer.h"
#include "esp_log.h"
#include "esp_wifi.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "mdns.h"
#include "esp_http_server.h"
#include "esp_heap_caps.h"
#include "nvs_flash.h"
#include "nvs.h"
#include "driver/uart.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "wifi_stream.h"
#include "uart_tap.h"
#include "event_mode.h"

static const char *TAG = "wifi_stream";
#define MAX_JPG (160 * 1024)

static uint8_t *latest;
static size_t latest_len;
static uint32_t latest_seq;
static SemaphoreHandle_t mtx;
static char cur_ip[16] = "-";
static bool wifi_inited;
static volatile int viewers;
bool wifi_stream_online(void) { return cur_ip[0] != '-'; }
uint32_t wifi_stream_frames(void) { return latest_seq; }
int wifi_stream_viewers(void) { return viewers; }

// 2026-11-18：正式版 USB 口当相机主机、手边没杜邦线读 UART → 把状态挂到 /status，浏览器就能看。
#define NOTE_N 8
static char notes[NOTE_N][96];
static unsigned note_i;
void wifi_stream_note(const char *fmt, ...)
{
    char b[80];
    va_list ap; va_start(ap, fmt); vsnprintf(b, sizeof b, fmt, ap); va_end(ap);
    snprintf(notes[note_i % NOTE_N], sizeof notes[0], "[%llus] %s", (unsigned long long)(esp_timer_get_time() / 1000000), b);
    note_i++;
}

void wifi_stream_push(const uint8_t *jpeg, size_t len)
{
    if (!latest || len < 4 || len > MAX_JPG) return;
    while (len > 2 && !(jpeg[len - 2] == 0xFF && jpeg[len - 1] == 0xD9) && len + 8 > len) { // trim trailing padding
        len--;
        if (len < 2) return;
    }
    xSemaphoreTake(mtx, portMAX_DELAY);
    memcpy(latest, jpeg, len);
    latest_len = len;
    latest_seq++;
    xSemaphoreGive(mtx);
}

/* ---------- HTTP ---------- */
static esp_err_t status_h(httpd_req_t *r)
{
    static const char *rr[] = {"UNKNOWN","POWERON","EXT","SW","PANIC","INT_WDT","TASK_WDT","WDT","DEEPSLEEP","BROWNOUT","SDIO","USB","JTAG","EFUSE","PWR_GLITCH","CPU_LOCKUP"};
    int why = esp_reset_reason();
    char *b = malloc(1400);
    if (!b) return httpd_resp_send_500(r);
    int n = snprintf(b, 1400, "uptime_s %llu\nreset %s\nheap_internal %u\nheap_psram %u\nframes %lu\nlast_jpeg_bytes %u\nip %s\n--- camera log ---\n",
        (unsigned long long)(esp_timer_get_time() / 1000000), (why >= 0 && why < 16) ? rr[why] : "?",
        (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL), (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
        (unsigned long)latest_seq, (unsigned)latest_len, cur_ip);
    unsigned first = note_i > NOTE_N ? note_i - NOTE_N : 0;
    for (unsigned i = first; i < note_i && n < 1300; i++) n += snprintf(b + n, 1400 - n, "%s\n", notes[i % NOTE_N]);
    if (note_i == 0) n += snprintf(b + n, 1400 - n, "(none yet)\n");
    httpd_resp_set_type(r, "text/plain");
    esp_err_t e = httpd_resp_send(r, b, n);
    free(b);
    return e;
}

static esp_err_t index_h(httpd_req_t *r)
{
    // 画面走 81 端口（独立的 httpd 任务），80 端口的 /status /snap.jpg 不会被正在播放的画面堵住。
    static const char page[] = "<!doctype html><meta name=viewport content='width=device-width'>"
        "<body style='margin:0;background:#111'><img id=v style='width:100%'>"
        "<script>v.src='http://'+location.hostname+':81/stream'</script></body>";
    httpd_resp_set_type(r, "text/html");
    return httpd_resp_send(r, page, sizeof(page) - 1);
}

static esp_err_t stream_redirect_h(httpd_req_t *r)
{
    // 旧地址 :80/stream 兼容：跳到 :81/stream
    char host[64] = "";
    if (httpd_req_get_hdr_value_str(r, "Host", host, sizeof host) != ESP_OK) snprintf(host, sizeof host, "%s", cur_ip);
    char *colon = strchr(host, ':'); if (colon) *colon = 0;
    char loc[96]; snprintf(loc, sizeof loc, "http://%s:81/stream", host);
    httpd_resp_set_status(r, "302 Found");
    httpd_resp_set_hdr(r, "Location", loc);
    return httpd_resp_send(r, NULL, 0);
}

static esp_err_t snap_h(httpd_req_t *r)
{
    uint8_t *c = heap_caps_malloc(MAX_JPG, MALLOC_CAP_SPIRAM);
    if (!c) return httpd_resp_send_500(r);
    xSemaphoreTake(mtx, portMAX_DELAY);
    size_t n = latest_len;
    memcpy(c, latest, n);
    xSemaphoreGive(mtx);
    esp_err_t e;
    if (!n) { e = httpd_resp_send_err(r, HTTPD_404_NOT_FOUND, "no frame yet"); }
    else { httpd_resp_set_type(r, "image/jpeg"); e = httpd_resp_send(r, (char *)c, n); }
    free(c);
    return e;
}

static esp_err_t stream_h(httpd_req_t *r)
{
    httpd_resp_set_type(r, "multipart/x-mixed-replace;boundary=frame");
    uint8_t *c = heap_caps_malloc(MAX_JPG, MALLOC_CAP_SPIRAM);
    if (!c) return httpd_resp_send_500(r);
    uint32_t last = 0;
    viewers++;
    for (;;) {
        size_t n = 0;
        xSemaphoreTake(mtx, portMAX_DELAY);
        if (latest_seq != last) { n = latest_len; memcpy(c, latest, n); last = latest_seq; }
        xSemaphoreGive(mtx);
        if (!n) { vTaskDelay(pdMS_TO_TICKS(10)); continue; }
        char h[96];
        int hl = snprintf(h, sizeof h, "--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n", (unsigned)n);
        if (httpd_resp_send_chunk(r, h, hl) != ESP_OK ||
            httpd_resp_send_chunk(r, (char *)c, n) != ESP_OK ||
            httpd_resp_send_chunk(r, "\r\n", 2) != ESP_OK) break;
    }
    viewers--;
    free(c);
    return ESP_OK;
}

static void http_start(void)
{
    // 两个 httpd 实例 = 两个任务。esp_http_server 一个实例只有一个任务，/stream 的死循环会把它占满，
    // 2026-11-18 实测：浏览器开着画面时 /status 和 /snap.jpg 全部超时。所以画面单独放 81。
    httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
    cfg.stack_size = 8192;
    cfg.max_open_sockets = 4;
    cfg.max_uri_handlers = 12;
    cfg.lru_purge_enable = true;
    httpd_handle_t srv;
    if (httpd_start(&srv, &cfg) != ESP_OK) { ESP_LOGE(TAG, "httpd :80 start failed"); return; }
    httpd_uri_t u1 = { .uri = "/", .method = HTTP_GET, .handler = index_h };
    httpd_uri_t u2 = { .uri = "/stream", .method = HTTP_GET, .handler = stream_redirect_h };
    httpd_uri_t u3 = { .uri = "/snap.jpg", .method = HTTP_GET, .handler = snap_h };
    httpd_uri_t u4 = { .uri = "/status", .method = HTTP_GET, .handler = status_h };
    httpd_register_uri_handler(srv, &u1);
    httpd_register_uri_handler(srv, &u2);
    httpd_register_uri_handler(srv, &u3);
    httpd_register_uri_handler(srv, &u4);

    httpd_config_t sc = HTTPD_DEFAULT_CONFIG();
    sc.server_port = 81;
    sc.ctrl_port = cfg.ctrl_port + 1;
    sc.stack_size = 6144;
    sc.max_open_sockets = 2;          // 同时看画面的人很少；多了挤掉最老的
    sc.lru_purge_enable = true;
    httpd_handle_t ss;
    if (httpd_start(&ss, &sc) != ESP_OK) { ESP_LOGE(TAG, "httpd :81 start failed"); return; }
    httpd_uri_t s1 = { .uri = "/stream", .method = HTTP_GET, .handler = stream_h };
    httpd_register_uri_handler(ss, &s1);
    event_mode_register(srv, ss);          // experiment 01: /mode, /ev/*, /luma.bin, :81 /luma /events
}

/* ---------- Wi-Fi ---------- */
static void wifi_evt(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) esp_wifi_connect();
    else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) { strcpy(cur_ip, "-"); esp_wifi_connect(); }
    else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *e = (ip_event_got_ip_t *)data;
        snprintf(cur_ip, sizeof cur_ip, IPSTR, IP2STR(&e->ip_info.ip));
        ESP_LOGI(TAG, "Wi-Fi up. Viewer: http://%s/", cur_ip);
    }
}

static void wifi_connect_with(const char *ssid, const char *pass)
{
    wifi_config_t wc = { 0 };
    strlcpy((char *)wc.sta.ssid, ssid, sizeof wc.sta.ssid);
    strlcpy((char *)wc.sta.password, pass, sizeof wc.sta.password);
    wc.sta.threshold.authmode = pass[0] ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;
    if (!wifi_inited) {
        ESP_ERROR_CHECK(esp_netif_init());
        ESP_ERROR_CHECK(esp_event_loop_create_default());
        esp_netif_t *sta = esp_netif_create_default_wifi_sta();
        esp_netif_set_hostname(sta, "vision");   // 路由器客户端列表里显示的名字
        wifi_init_config_t ic = WIFI_INIT_CONFIG_DEFAULT();
        ESP_ERROR_CHECK(esp_wifi_init(&ic));
        ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_evt, NULL));
        ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_evt, NULL));
        ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
        ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wc));
        ESP_ERROR_CHECK(esp_wifi_start());
        esp_wifi_set_ps(WIFI_PS_NONE);
        http_start();
        // mDNS：vision.local 跟着 DHCP 拿到的 IP 走，Mac 不需要知道具体 IP。失败只影响名字，不影响视频。
        if (mdns_init() == ESP_OK) {
            mdns_hostname_set("vision");
            mdns_instance_name_set("RadBot VISION camera");
            mdns_service_add(NULL, "_http", "_tcp", 80, NULL, 0);
        } else {
            ESP_LOGW(TAG, "mDNS init failed; use the IP");
        }
        wifi_inited = true;
    } else {
        esp_wifi_disconnect();
        esp_wifi_set_config(WIFI_IF_STA, &wc);
        esp_wifi_connect();
    }
    ESP_LOGI(TAG, "Connecting to \"%s\" ...", ssid);
}

static bool nvs_load(char *ssid, size_t sl, char *pass, size_t pl)
{
    nvs_handle_t h;
    if (nvs_open("wifi", NVS_READONLY, &h) != ESP_OK) return false;
    bool ok = nvs_get_str(h, "ssid", ssid, &sl) == ESP_OK;
    if (ok && nvs_get_str(h, "pass", pass, &pl) != ESP_OK) pass[0] = 0;
    nvs_close(h);
    return ok && ssid[0];
}

static void nvs_save(const char *ssid, const char *pass)
{
    nvs_handle_t h;
    if (nvs_open("wifi", NVS_READWRITE, &h) != ESP_OK) return;
    if (ssid) { nvs_set_str(h, "ssid", ssid); nvs_set_str(h, "pass", pass); }
    else { nvs_erase_all(h); }
    nvs_commit(h);
    nvs_close(h);
}

static void console_task(void *arg)
{
    char line[160];
    int n = 0;
    for (;;) {
        uint8_t ch;
        if (uart_read_bytes(UART_NUM_0, &ch, 1, pdMS_TO_TICKS(200)) != 1) continue;
        if (ch == '\r' || ch == '\n') {
            line[n] = 0; n = 0;
            if (!line[0]) continue;
            if (!strncmp(line, "wifi clear", 10)) { nvs_save(NULL, NULL); ESP_LOGI(TAG, "credentials cleared"); }
            else if (!strncmp(line, "wifi ", 5)) {
                char *ssid = line + 5;
                while (*ssid == ' ') ssid++;
                char *pass = strchr(ssid, ' ');
                if (pass) { *pass++ = 0; while (*pass == ' ') pass++; } else pass = (char *)"";
                nvs_save(ssid, pass);
                wifi_connect_with(ssid, pass);
            } else if (!strcmp(line, "ip")) ESP_LOGI(TAG, "ip=%s", cur_ip);
            else if (uart_tap_cmd(line)) {}
            else ESP_LOGI(TAG, "commands: wifi <ssid> <pass> | wifi clear | ip | baud <n>");
        } else if (n < (int)sizeof line - 1) line[n++] = ch;
    }
}

void wifi_stream_start(void)
{
    mtx = xSemaphoreCreateMutex();
    latest = heap_caps_malloc(MAX_JPG, MALLOC_CAP_SPIRAM);
    esp_err_t e = nvs_flash_init();
    if (e == ESP_ERR_NVS_NO_FREE_PAGES || e == ESP_ERR_NVS_NEW_VERSION_FOUND) { nvs_flash_erase(); nvs_flash_init(); }
    uart_driver_install(UART_NUM_0, 512, 0, 0, NULL, 0);
    xTaskCreate(console_task, "console", 4096, NULL, 3, NULL);
    char ssid[33] = { 0 }, pass[65] = { 0 };
    if (nvs_load(ssid, sizeof ssid, pass, sizeof pass)) wifi_connect_with(ssid, pass);
    else ESP_LOGW(TAG, "No Wi-Fi saved. On the serial console type: wifi <ssid> <pass>");
}
