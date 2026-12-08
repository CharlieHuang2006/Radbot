# Provenance and change record

This repository was assembled on 2026-12-05 by copying selected files from the author's private
working tree. Originals were not modified or deleted. This file records where each folder came
from and every change made on the way.

| public path | private source | changes |
|---|---|---|
| `hardware/cad/arm/`, `hardware/cad/chassis/` | `radbot/source/` (2026-11-30 snapshot, itself extracted from the working model) | dropped the machine-specific `scad` wrapper and the old Chinese renders; `export_all.sh` now calls `${SCAD:-openscad}`; README lines about the private toolchain rewritten; added `*_en.py` English-label renderers (labels only) |
| `hardware/electronics/` | `diagrams/V5_wiring_full.html`, `V5_system.svg`, `V5_arm_r5.svg` | none |
| `firmware/sense/pdsgo_esp32/` | `esp32/pdsgo_esp32/` | removed the experimental `src/trimatrix` module (include, module entry, pin block in `board.h`); build folders excluded |
| `firmware/move/quad_n8r8/` | `esp32/quad_n8r8/` | removed quadruped-era modules `mod_gait.h`, `mod_walk.h`, `mod_lab.h`, the `trimatrix` module and the unused `canlink` copy; removed `SERVO_SETTINGS.md` (quadruped servo table); OLED no longer waits for the removed wave gesture; telemetry drops the `lab_*` fields; comments updated to match |
| `firmware/move/tools/` | `esp32/quad_n8r8/tools/` | `face_proto/` excluded; `gen_cn_glyphs.py` now requires an explicit open-licence font instead of a macOS system font; `quad_n8r8/glyphs_cn.h` regenerated from Noto Sans SC Medium (OFL-1.1) |
| `firmware/vision/` | `esp32/vision_uvc/` | local `sdkconfig*` build state, `managed_components/`, build folders and `tools/psram_probe` (Espressif example) excluded; tool default IP replaced |
| `software/radmap/` | `radmap/` | git history, logs and camera snapshots excluded; panel default IP replaced; one comment that named private notes and a local path rewritten |
| `software/receiver/` | `esp32/mac/pdsgo/`, `pdsgo_receiver.py`, `log_counts.py` | usage-example IPs replaced; host firewall and autostart scripts excluded |
| `data/experiments/bg_indoor/` | `radmap/logs/bg_indoor.jsonl` | `src` address replaced with `192.0.2.8`; nothing else changed |
| `docs/RADBOT_V5.md`, `docs/ELECTRICAL_V5.md` | top-level design notes | market-analysis section removed; links to unpublished files turned into plain text; a note at the top says so |
| `images/` | rendered from the CAD above; two photos from the build log; two photos of the assembled chassis (2026-12-05); one photo of the core system (2026-12-06); one photo of the core system mounted on the chassis (2026-12-08) | photos cropped, background clutter darkened, re-encoded without EXIF metadata |

Firmware builds after these changes were verified locally (see README, *Verification*).

## Third-party material

| item | where | licence | handling |
|---|---|---|---|
| Espressif USB UVC example | `firmware/vision/main/main.c` | Apache-2.0 | header and copyright kept |
| `espressif/usb_host_uvc`, `espressif/mdns` | fetched at build time | Apache-2.0 | not stored |
| Arduino-ESP32, Adafruit GFX / SSD1306 / BusIO | build dependencies | LGPL-2.1 (core) / BSD (GFX, SSD1306) / MIT (BusIO) | not stored |
| Noto Sans SC Medium | rendered into `firmware/move/quad_n8r8/glyphs_cn.h` | OFL-1.1 | font not stored |
| PDS-GO serial protocol | `firmware/sense/pdsgo_esp32/` | — | independent implementation for interoperability; comments compare behaviour with the vendor's desktop software; no vendor code included |
