// event_mode — on-chip ternary event vision (experiment 01, phase 1).
// The camera streams raw YUY2; we keep only luma, box-downsample to <=160 wide,
// and emit +1/-1 events where log-luma moved past theta since that pixel last reported.
// Optional threshold dither from the hardware RNG (noise as a resource).
// Mode is stored in NVS ("vision"/"mode"): 0 = MJPEG (default, unchanged), 1 = events.
// HTTP :80  /mode?m=ev|mjpeg (saves + reboots)   /ev/cfg?theta=0.15&dither=0.0   /ev/stats   /luma.bin
// HTTP :81  /luma (multipart raw luma frames)    /events (binary event stream, see event_mode.c)
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "esp_http_server.h"

bool event_mode_on(void);                       // read once at boot
void event_mode_frame(const uint8_t *yuy2, int w, int h);
void event_mode_register(httpd_handle_t s80, httpd_handle_t s81);
