# Firmware

Three ESP32 boards, each with one job. All three compile from this tree (see *Build* below).

| board | folder | MCU | toolchain | job |
|---|---|---|---|---|
| SENSE | `sense/pdsgo_esp32/` | ESP32-S3 (16 MB flash, OPI PSRAM) | Arduino-ESP32 3.3.12 | USB host for the PDS-GO detector dock (own CP210x driver), read-only command whitelist, HMAC-SHA256-signed UDP telemetry, hazard line to MOVE, CAN heartbeat module |
| MOVE | `move/quad_n8r8/` | ESP32-S3 N8R8 (8 MB flash) | Arduino-ESP32 3.3.12 | signed UDP command intake, command timeout + radiation inhibit (blocks forward motion only), PCA9685 servo driver, BMI160/MPU6050 IMU, OLED status face, signed status replies |
| VISION | `vision/` | ESP32-S2 (4 MB flash) | ESP-IDF 5.3 | USB UVC camera host → MJPEG over Wi-Fi |

Each Arduino sketch is a list of independent modules (`Module` structs in `core_bus.h`) wired
through a small event bus; a module can be removed by deleting its line in `MODULES[]`.

## Status

- **Drive layer not implemented.** MOVE produces a validated, rate-limited drive command
  (`g_drive`), but no module yet turns it into wheel / steering outputs for the current chassis.
  Earlier quadruped gait modules were removed from this public copy.
- SENSE and VISION have been run on hardware by the author; MOVE's command, failsafe, IMU and
  display modules likewise. No automated hardware-in-the-loop tests exist.
- Wi-Fi credentials and the UDP signing key are entered at runtime over the serial console and
  stored in NVS. **No secrets are compiled in.**

## Build

```bash
arduino-cli core install esp32:esp32@3.3.12
arduino-cli lib install "Adafruit GFX Library@1.12.6" "Adafruit SSD1306@2.5.17" "Adafruit BusIO@1.17.4"
arduino-cli compile --fqbn "esp32:esp32:esp32s3:FlashSize=16M,PSRAM=opi,PartitionScheme=app3M_fat9M_16MB,USBMode=hwcdc,CDCOnBoot=default,FlashMode=qio" firmware/sense/pdsgo_esp32
arduino-cli compile --fqbn "esp32:esp32:esp32s3:PSRAM=disabled,FlashSize=8M,PartitionScheme=default_8MB,CDCOnBoot=default" firmware/move/quad_n8r8
```

```bash
cd firmware/vision && idf.py set-target esp32s2 && idf.py build
```

ESP-IDF fetches `espressif/usb_host_uvc` and `espressif/mdns` (Apache-2.0) at build time, pinned
by `dependencies.lock`; they are not stored in this repository.

## Licence notes

- `vision/main/main.c` started from Espressif's USB UVC example and keeps its
  `Apache-2.0` header and Espressif copyright line. The rest of `firmware/` is MIT.
- `move/quad_n8r8/glyphs_cn.h` holds seven 24×24 bitmap glyphs rendered from Noto Sans SC Medium
  (SIL Open Font License 1.1); the font itself is not stored. Regenerate with
  `move/tools/gen_cn_glyphs.py <font>`.
- Arduino-ESP32, ESP-IDF and the Adafruit libraries are build dependencies only.
