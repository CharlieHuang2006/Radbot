// status_led — S2 mini 板载蓝灯（GPIO15，单色）当状态灯。2026-11-19 用户要 S2 的灯也亮起来。
// 灯语（一眼看出卡在哪一步，不用接线读日志）：
//   没连上 Wi-Fi        快闪两下、停一会（像心跳）
//   Wi-Fi 好，没画面    1 Hz 慢闪（相机没插 / 没出帧）
//   有画面              呼吸，周期 2.4 s
//   有人在看 :81 画面   呼吸加快到 1.0 s
#include <math.h>
#include "driver/ledc.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_timer.h"
#include "wifi_stream.h"
#include "status_led.h"

#define LED_GPIO 15
#define DUTY_MAX 1023          // 10 位

static void set(float x)       // x: 0..1，伽马 2.2，人眼觉得亮度均匀
{
    if (x < 0) x = 0;
    if (x > 1) x = 1;
    ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0, (uint32_t)(powf(x, 2.2f) * DUTY_MAX));
    ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0);
}

static void led_task(void *arg)
{
    uint32_t last_frames = 0; int64_t t_frame = 0;
    for (;;) {
        int64_t now = esp_timer_get_time() / 1000;          // ms
        uint32_t f = wifi_stream_frames();
        if (f != last_frames) { last_frames = f; t_frame = now; }
        bool video = t_frame && now - t_frame < 1000;
        float x;
        if (!wifi_stream_online()) {
            int p = now % 1200;                              // 亮 80 灭 120 亮 80，然后暗
            x = (p < 80 || (p >= 200 && p < 280)) ? 1.0f : 0.0f;
        } else if (!video) {
            x = (now % 1000) < 500 ? 0.8f : 0.0f;
        } else {
            float period = wifi_stream_viewers() > 0 ? 1000.0f : 2400.0f;
            x = 0.04f + 0.96f * 0.5f * (1.0f - cosf(2.0f * (float)M_PI * (now % (int)period) / period));
        }
        set(x);
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

void status_led_start(void)
{
    ledc_timer_config_t t = {
        .speed_mode = LEDC_LOW_SPEED_MODE, .duty_resolution = LEDC_TIMER_10_BIT,
        .timer_num = LEDC_TIMER_0, .freq_hz = 5000, .clk_cfg = LEDC_AUTO_CLK,
    };
    ledc_timer_config(&t);
    ledc_channel_config_t c = {
        .gpio_num = LED_GPIO, .speed_mode = LEDC_LOW_SPEED_MODE, .channel = LEDC_CHANNEL_0,
        .timer_sel = LEDC_TIMER_0, .duty = 0, .hpoint = 0,
    };
    ledc_channel_config(&c);
    xTaskCreate(led_task, "status_led", 2048, NULL, 2, NULL);   // 低优先级，不抢 USB / Wi-Fi
}
