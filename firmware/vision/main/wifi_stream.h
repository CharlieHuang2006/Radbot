// wifi_stream — Wi-Fi + HTTP MJPEG server module.
// interface: wifi_stream_start(); wifi_stream_push(jpeg, len)  (call per camera frame)
// Wi-Fi credentials are never in source: type `wifi SSID PASS` on the UART console (stored in NVS).
// Serial commands: wifi <ssid> <pass> | wifi clear | ip
// Reachable as http://vision.local/ (mDNS, hostname "vision") whatever IP DHCP hands out.
// HTTP: /  (viewer page)   /stream -> 302 to :81/stream (multipart MJPEG, own httpd task)   /snap.jpg (single frame)   /status (text: reset reason, heap, camera log)
#pragma once
#include <stddef.h>
#include <stdint.h>
void wifi_stream_start(void);
void wifi_stream_push(const uint8_t *jpeg, size_t len);
// Note a camera/USB event for /status (no wires needed to see it). printf-style, keeps the last few.
void wifi_stream_note(const char *fmt, ...);
// For status_led: Wi-Fi has an IP / frames pushed so far / clients currently on :81/stream
bool wifi_stream_online(void);
uint32_t wifi_stream_frames(void);
int wifi_stream_viewers(void);
