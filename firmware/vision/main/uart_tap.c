#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "driver/uart.h"
#include "driver/gpio.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "uart_tap.h"

static const char *TAG = "uart_tap";
static int baud = 115200;

bool uart_tap_cmd(const char *line)
{
    if (strncmp(line, "baud ", 5)) return false;
    int b = atoi(line + 5);
    if (b < 1200 || b > 3000000) { ESP_LOGW(TAG, "bad baud"); return true; }
    baud = b;
    uart_set_baudrate(UART_NUM_1, baud);
    uart_flush_input(UART_NUM_1);
    ESP_LOGI(TAG, "listening at %d baud", baud);
    return true;
}

static void tap_task(void *arg)
{
    uint8_t buf[128];
    char line[200];
    int n = 0, bad = 0, total = 0;
    for (;;) {
        int r = uart_read_bytes(UART_NUM_1, buf, sizeof buf, pdMS_TO_TICKS(100));
        if (r > 0) {
            for (int i = 0; i < r; i++) {
                uint8_t c = buf[i];
                total++;
                bool ok = (c >= 32 && c < 127) || c == '\t';
                if (c == '\n' || c == '\r') {
                    if (n) { line[n] = 0; printf("[TAP] %s\n", line); n = 0; }
                    continue;
                }
                if (!ok) bad++;
                if (n < (int)sizeof line - 1) line[n++] = ok ? c : '.';
                if (n >= 120) { line[n] = 0; printf("[TAP] %s\n", line); n = 0; }
            }
        } else if (n) { line[n] = 0; printf("[TAP] %s\n", line); n = 0; }
        if (total >= 200) {
            if (bad * 4 > total) ESP_LOGW(TAG, "%d%% non-printable bytes: baud probably wrong (now %d). Try: baud 57600 / 921600 / 74880", bad * 100 / total, baud);
            total = bad = 0;
        }
    }
}

void uart_tap_start(void)
{
    uart_config_t c = { .baud_rate = baud, .data_bits = UART_DATA_8_BITS, .parity = UART_PARITY_DISABLE,
                        .stop_bits = UART_STOP_BITS_1, .flow_ctrl = UART_HW_FLOWCTRL_DISABLE, .source_clk = UART_SCLK_DEFAULT };
    ESP_ERROR_CHECK(uart_driver_install(UART_NUM_1, 2048, 0, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(UART_NUM_1, &c));
    ESP_ERROR_CHECK(uart_set_pin(UART_NUM_1, UART_PIN_NO_CHANGE, UART_TAP_RX, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
    gpio_set_pull_mode(UART_TAP_RX, GPIO_PULLUP_ONLY);   // idle high, no noise when unconnected
    xTaskCreate(tap_task, "uart_tap", 4096, NULL, 2, NULL);
    ESP_LOGI(TAG, "listening on GPIO%d at %d baud", UART_TAP_RX, baud);
}
