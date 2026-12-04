# Indoor background, PDS-GO via SENSE board (2026-10-27)

One continuous log of the detector's own readings, captured through the RadBot data path
(PDS-GO → USB host on the SENSE ESP32-S3 → signed UDP → host receiver → JSON Lines).

| item | value |
|---|---|
| file | `bg_indoor.jsonl`, one JSON object per line |
| start / end (device clock) | 2026-10-27T01:01:54.875 → 2026-10-27T01:11:55.222 (≈ 10 min) |
| records | 593, all with `ok: true` |
| dose rate, `dose_rate_uSv_h` | mean 0.0412, SD 0.0066, min 0.0294, max 0.0662 µSv/h |
| count rate, `cps` | mean 14.69 |
| alarms / faults | none recorded |

Summary statistics were computed from the file itself; re-run them with
`python -c "import json,statistics as s; r=[json.loads(l) for l in open('bg_indoor.jsonl')]; print(s.mean(x['dose_rate_uSv_h'] for x in r))"`.

## What this data is and is not

- **Is:** evidence that the end-to-end acquisition path works and a sample of the instrument's
  indoor background readings over ten minutes.
- **Is not:** a calibrated measurement. The dose rate is the instrument's displayed value; no
  independent reference was used. Detector position, orientation and building details were not
  recorded. `cps` is the instrument count rate and is **not** convertible to dose rate without an
  energy-dependent calibration.
- It is a static capture, not a mapping run: no positions are attached to the readings.

## Fields

`time` device time · `uptime_ms` SENSE board uptime · `ok` read succeeded · `dose_rate_uSv_h`,
`dose_rate_uR_h` instrument dose rate · `background_uSv_h` instrument's background estimate ·
`cps` total count rate · `window_cps` five energy-window count rates (window edges not published
by the manufacturer) · `status`, `alarms`, `faults`, `alarm` instrument state · `src` sender address.

## Changes from the raw log

`src` held the SENSE board's LAN address; it was replaced with `192.0.2.8` (RFC 5737 documentation
range). No other value was changed, no records were removed.
