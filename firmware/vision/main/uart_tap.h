// uart_tap — read-only listener for another board's debug UART TX (UART1, RX only).
// Wiring: other board TX -> GPIO4 (UART_TAP_RX), other board GND -> this board GND. Never connect VCC.
// Console command: `baud <n>` changes the listen baud (default 115200).
#pragma once
#include <stdbool.h>
#include "sdkconfig.h"
#if CONFIG_IDF_TARGET_ESP32S2
#define UART_TAP_RX 7      // S2 mini (VISION): GPIO4/5 are CAN (ELECTRICAL_V5 §15)
#else
#define UART_TAP_RX 4
#endif
void uart_tap_start(void);
bool uart_tap_cmd(const char *line);   // true if the line was a tap command
