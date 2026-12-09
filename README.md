# RadBot — a mobile robot for gamma dose-rate mapping (prototype)

RadBot is a small wheeled robot that carries a commercial handheld gamma dose-rate meter
(PDS-GO) through an area, builds a dose-rate map, and keeps itself out of places that are too hot.
It is a personal engineering project covering mechanical design, electronics, embedded firmware,
and the mapping / safety software, developed between October and December 2026.

> **Status: research prototype.** The firmware and mapping software are working pieces; the
> robot has not yet completed an autonomous survey. Nothing here is validated for use around real
> radiation sources. See [Development status](#development-status).

![Core system mounted on the printed chassis](images/photo_vehicle_core_mounted.jpg)

*Integration in progress (December 2026): the redesigned core system — on-board computer, boards
and the folded arm — mounted on the printed chassis. The detector (front left) and the GNSS antenna
are not installed yet, and the robot does not drive yet — the drive layer is not implemented.*

### Current build (photos, December 2026)

The PDS-GO detector is now mounted on the core stack. A USB webcam sits on a printed mast, and the
full board stack is wired. The photos record the physical build only. They are not evidence of
driving or mapping, and the status above still applies.

| overview | side | front | powered on |
|---|---|---|---|
| ![](images/photo_v6_overview.jpg) | ![](images/photo_v6_side.jpg) | ![](images/photo_v6_front.jpg) | ![](images/photo_v6_powered_on.jpg) |

| core stack with detector | core stack (rear) | core stack (right) |
|---|---|---|
| ![](images/photo_v6_core_detector.jpg) | ![](images/photo_v6_core_rear.jpg) | ![](images/photo_v6_core_right.jpg) |

*The detector's serial-number label is blurred in these photos.*

#### Build notes (December 2026)

RadBot is aimed at future small modular reactors (SMRs): radiation mapping for routine
monitoring and emergency response, working as an operational assistant at the site.

**What is on the robot now**

- **Detector.** The PDS-GO is attached.
- **Mast.** A USB camera is on the mast. The RTK module and a GPS module will be mounted on top
  of the camera.
- **Positioning and arm board.** One ESP32-S3 will read the RTK and GPS modules. The same board
  will also drive the upcoming three-axis MG90S robot arm.
- **Arm camera.** A small camera attached to the VisionBoard will be mounted on that arm.
- **Servo and power arm.** A structure holds the servo driver and the power system. It reaches
  out from the core system and can move, so the servo cables from all four moving corners reach
  the driver.

**Cooling**

- **Top fan.** It cools the MoveBoard (the black ESP32-S3 N8R8). The air passes through the
  board, flows down through the structure and reaches the Orange Pi at the bottom.
- **Rear fan.** It cools the SenseBoard (the red ESP32-S3). The structure turns this airflow
  downward too, so it also cools the Orange Pi.
- **Heat sink.** At the very bottom sit two layers of steel plate. The upper plate is the heat
  sink, attached to the Orange Pi's CPU from below with thermal tape. It radiates the CPU's
  heat, and the air from both fans cools it as well.

**Core system**

The black parts that hold the core electronics were designed and assembled by the author. They
reuse parts taken from an old robot and failed 3D prints. The design principle is to follow
nature: build an efficient structure from limited parts, and put each part where it fits
naturally instead of forcing it.

- **MoveBoard.** It carries a short personal message, "I love you, my little one", stored in a
  hidden corner of its firmware.
- **SenseBoard.** It has an interface that reads values straight from the detector. It
  processes them with an upper bound from a gamma conjugate prior, Gaussian-process inference
  and a physics model. It timestamps both the readings and the positioning data, and logs the
  raw data.
- **Orange Pi (brain).** It is set up to run Nemotron-3.5-Bolt-E4B-Q4_K_M, ROS 2, and YOLO with
  OpenCV. All three are already on the SD card. **None of this has been tested on the robot
  yet**: testing starts when the 5 V / 5 A power supply arrives.

**Open question: power.** The battery pack and battery-protection design are not settled yet.
Suggestions are welcome; please open an issue.

![Chassis exploded view](images/vehicle_exploded.png)

## Why

Surveying an area for gamma hot spots is normally done by a person walking with a meter. A robot
can take the walk, but a naive one gets the map wrong in exactly the dangerous places: the meter
lags its position by seconds, it can saturate and *read low* above its range, and a single noisy
reading can mark a hot cell as safe. RadBot's design is driven by one question —
**how often does the map call a dangerous cell safe?** — and treats every other metric as secondary.

## Objectives

1. Carry the detector rigidly at a fixed, known height so readings are comparable across the map.
2. Know where each reading was taken (lag compensation now; RTK GNSS planned).
3. Produce a map whose cells are conservative upper bounds, and measure the false-safe rate.
4. Never drive into, or plan through, cells above a keep-out limit; retreat along a known-safe path.
5. Keep every part printable on a hobby FDM printer and every fastener M2.

## System architecture

![System diagram](hardware/electronics/V5_system.svg)

| layer | what it is | where |
|---|---|---|
| Mechanical | 4-corner independently steered chassis, parallelogram suspension, detector cradle in the nose, 6-axis tool arm, RTK mast | [`hardware/cad/`](hardware/cad/) |
| Electronics | three ESP32 boards, PCA9685 servo driver, STS3215 serial-bus servos; 2S LiPo for actuators, USB power bank for logic | [`hardware/electronics/`](hardware/electronics/), [`docs/ELECTRICAL_V5.md`](docs/ELECTRICAL_V5.md) |
| Firmware | SENSE: reads the detector over USB host; MOVE: commands, failsafe, IMU, display; VISION: USB camera to Wi-Fi | [`firmware/`](firmware/) |
| Software | host-side map, safety guard, mission planner, simulator, benchmark, signed-telemetry receiver | [`software/`](software/) |
| Data | measured detector logs | [`data/`](data/) |

Data flow: **PDS-GO → (USB) → SENSE → (HMAC-signed UDP) → host `radmap` → (signed UDP command) → MOVE**.
SENSE also sends a local hazard flag to MOVE over a UART, so MOVE can block forward motion even if
the host link is lost.

### Next revision: on-board compute (in progress)

![Core system: on-board computer, servo driver and status displays](images/photo_core_system.jpg)

*Core system of the next revision (December 2026). The author redesigned the core hardware layout;
it has passed a power-on test, and the software below is not installed yet.*

The architecture above sends the map and the mission to a host computer. The next revision moves
them onto the robot:

| board | role | state |
|---|---|---|
| Orange Pi 4 Pro, 6 GB (Allwinner A733) | main brain: ROS 2, system services, and a local language model, NVIDIA Nemotron 3.5 Bolt E4B. The model has first priority on the board; other processes yield memory and CPU to it. A cloud model (DeepSeek) is an optional fallback when the network is available | assembled, power-on test passed |
| ESP32-S31 | object detection (a YOLO nano model) and lightweight image processing through Espressif's ESP-DL | planned; YOLO support on this chip is not yet verified |
| SENSE and MOVE (ESP32-S3) | unchanged: detector readout, command timeout, radiation inhibit | as above |

The safety rule does not change. Stopping on a lost command link and blocking motion toward a hazard
stay on the ESP32 boards, and the language model only issues high-level goals ("survey area B"). It
never drives the motors directly and never decides what is safe. So if the main computer is busy,
restarting, or has stopped a process to free memory, the robot still stops on its own.

## Hardware design

![Arm exploded view](images/arm_exploded.png)

- **Parametric CAD in OpenSCAD.** 12 numbered arm parts and 33 chassis parts, each exportable
  by name, printed on a hobby FDM printer.
- **Detector first.** The PDS-GO sits inside the nose cradle at a fixed height, with its USB cable
  routed inside the deck — no cable crosses a moving joint.
- **Arm (rev. r6.8).** Yaw and shoulder on MG996R servos, elbow and wrist on MG90S through 2:1 and
  1.5:1 printed spur gears, roll and gripper on 28BYJ-48 steppers; elastic-band gravity compensation
  at shoulder and elbow. A 6806 bearing carries the yaw moment.
- **Chassis (rev. r6).** Four independently steered corners (continuous-rotation wheel servo +
  MG90S steering servo on a king-pin bushing), parallelogram suspension driven by two STS3215
  servos for ride-height control, triangular-truss lightened plates.
- **Electronics.** Development boards and modules, no custom PCB. A 2S LiPo feeds the 7.4 V
  suspension bus directly and a 6 V BEC rail (star-split into chassis and arm branches) for the
  other servos; the three boards share one 5 V rail fed from a USB power bank. Full rationale and bring-up checklist in
  [`docs/ELECTRICAL_V5.md`](docs/ELECTRICAL_V5.md).

![Arm part sheet](images/arm_parts.png)

| chassis before integration | assembled chassis (top) | printed truss deck (close-up) | printed plates |
|---|---|---|---|
| ![](images/photo_chassis_assembled_front.jpg) | ![](images/photo_chassis_assembled_top.jpg) | ![](images/photo_deck_truss_closeup.jpg) | ![](images/photo_printed_plates.jpg) |

## Software architecture

**Firmware** ([details](firmware/README.md)) is modular: each board runs a list of independent
modules on a small event bus. SENSE implements its own CP210x USB-host driver for the detector dock,
sends only read commands from a whitelist (it cannot change instrument settings), and signs every
telemetry line with HMAC-SHA256. MOVE accepts only signed commands and gates them through a timeout
and the local radiation inhibit. Keys and Wi-Fi credentials are entered at runtime and stored in NVS.

**Mapping** ([details](software/README.md)), Python standard library only:

- readings bound to the pose a few seconds earlier, to undo instrument lag;
- each cell holds a Gamma/Poisson **upper bound** plus a 20 % energy-response term, not a mean;
- explicit saturation / fold-back detection;
- inflated keep-out zones and breadcrumb retreat;
- adaptive dwell: stop and integrate while the reading is still changing, move on when it is not;
- source localisation by inversion, with a residual Gaussian Markov random field;
- a simulator (lag, noise, saturation, walls, moving sources) and a seeded multi-scenario benchmark.

## Radiation measurement and results

### Measured (hardware)

| experiment | result | data |
|---|---|---|
| End-to-end acquisition, indoor background, static | 593 readings over 10 min, all valid; instrument dose rate mean 0.041 µSv/h (SD 0.007); no alarms or faults | [`data/experiments/bg_indoor/`](data/experiments/bg_indoor/) |

This shows the detector → SENSE → host chain working. It is **not** a calibrated measurement: the
values are the instrument's own display, no reference instrument was used, and no source was present.

Bench observations from building the hardware. No data files exist for these; each is recorded in the design document linked:

| observation | value | where |
|---|---|---|
| Printed M2 pivot holes (Ø2.3 nominal): best fit as printed | 2.25–2.35 mm | [`docs/RADBOT_V5.md`](docs/RADBOT_V5.md) (M2 table notes) |
| 6 V chassis rail, running current (previous chassis, V4) | 1.28 A | [`docs/ELECTRICAL_V5.md`](docs/ELECTRICAL_V5.md) §1.1 |
| 400 kHz I2C drops packets when the wheels start (V4) | observed, not quantified | [`docs/ELECTRICAL_V5.md`](docs/ELECTRICAL_V5.md) |

### Simulated (software only)

Benchmark, 20 seeds per scenario, 20 m × 16 m area, 0.5 m cells. *False-safe* = mapped cells
reported below 60 µSv/h whose true dose rate is ≥ 100 µSv/h, averaged over seeds
([full table](software/radmap/bench/results.md)).

| scenario | naive mapping | guarded (`guard_ub`) | guarded + adaptive dwell |
|---|---|---|---|
| S0 single source | 5.70 | 0.00 | 0.00 |
| S1 source behind a wall | 11.85 | 0.00 | 0.00 |
| S2 weak source | 0.00 | 0.00 | 0.00 |
| S3 strong + weak source | 0.00 | 0.00 | 0.00 |
| S3b strong source masking a weak one | 6.95 | 0.00 | 0.00 |
| **S4 source moves mid-run** | **39.00** | **49.40** | **10.40** |

The guarded modes remove false-safe cells in every static scenario. **They do not solve S4**: a
source that moves after its area was mapped leaves stale "safe" cells, and adaptive dwell only
reduces the damage. The price of the guard is coverage — cells inside keep-out zones are never
measured, which the table's "missed source" columns record. These are simulation results with a
model of the instrument, not field data.

## Development status

| area | state |
|---|---|
| CAD: chassis r6, arm r6.8 | complete for this revision; several chassis and arm parts printed and test-fitted |
| SENSE firmware: detector over USB, signed telemetry | working on hardware |
| VISION firmware: USB camera → Wi-Fi | working on hardware |
| MOVE firmware: commands, failsafe, IMU, display | working on hardware |
| MOVE drive layer (steering + wheel output) | **not implemented** |
| Mapping, guard, mission, simulator | implemented; 236 unit tests pass |
| RTK positioning | planned; not integrated |
| Chassis mechanical assembly (steer towers, wheels, deck) | done (December 2026) |
| Full-vehicle integration | in progress: core system and arm mounted on the chassis (December 2026); detector, GNSS antenna and power not installed |
| Autonomous survey | **not done** |
| Field test with a check source | **not done** |
| On-board computer (Orange Pi 4 Pro): core layout redesigned | assembled, power-on test passed; software not installed |
| On-board detection on ESP32-S31 | planned |

**Known limitations.** Count rate is not converted to dose rate (spectrum unknown); the safety
logic has only been exercised in simulation; the published CAD (chassis r6, arm r6.8) is a snapshot that lags
the working design (r8) and predates the redesigned core layout; the moving-source case (S4) is unsolved; design notes and code comments are in Chinese.

**Next.** Bring up the Orange Pi (ROS 2, local model) and ESP32-S31 detection; drive layer for the four steer towers; RTK integration; full assembly; a survey with a
sealed check source under appropriate supervision; publishing the next CAD revision.

## Verification

Run on the author's machine for this release (2026-12-05):

| check | result |
|---|---|
| `software/radmap` unit tests (Python 3.14.7) | 236 passed |
| SENSE and MOVE compile (arduino-cli, esp32 core 3.3.12) | pass |
| VISION compile (ESP-IDF 5.3.6, esp32s2) | pass |
| `tools/check_repo.py --release` (structure, licences, leak scan, no placeholders) | pass |
| CAD export, all parts (OpenSCAD 2026.10) | 49 parts non-empty; interference check `vclash` empty |
| `firmware/move/tools` unit tests | 44 passed |

CI (`.github/workflows/ci.yml`) repeats these on every push.

## How this was built

RadBot is the author's own project: the goals, the hardware, the safety requirements and the
decisions about what to build and keep are the author's. Much of the code, the tests and the
documentation was written with AI coding assistants under the author's direction, then reviewed,
run and tested by the author. Comments in `software/radmap/` that mention "Gary", "Atlas" or
"Logos" refer to AI agents in that workflow. Treat the code as you would any prototype: check it
against the tests and the hardware before relying on it.

## Repository layout

```
hardware/   cad/ (OpenSCAD) · electronics/ (wiring)
firmware/   sense/ · move/ · vision/
software/   radmap/ (mapping, tests, benchmark) · receiver/
data/       experiments/
docs/       design notes (Chinese)
images/     drawings and photos used here
tools/      repository checks
```

## Licensing

| material | licence |
|---|---|
| `hardware/` — CAD and wiring diagrams | [CERN-OHL-P-2.0](LICENSES/CERN-OHL-P-2.0.txt) |
| `software/`, `firmware/`, `tools/`, scripts | [MIT](LICENSES/MIT.txt) |
| `docs/`, `images/`, `data/`, this README | [CC BY 4.0](LICENSES/CC-BY-4.0.txt) |
| `firmware/vision/main/main.c` (derived from an Espressif example) | [Apache-2.0](LICENSES/Apache-2.0.txt) |

Per-file assignments are in [`REUSE.toml`](REUSE.toml). The root `LICENSE-*` files are copies of
the same texts so GitHub can display them; `LICENSES/` is authoritative. Third-party components and every change
made while preparing this repository are listed in [`PROVENANCE.md`](PROVENANCE.md).
"PDS-GO" is used only to identify the instrument; this project is not affiliated with its maker.

## Citing and contributing

Cite using [`CITATION.cff`](CITATION.cff). Issues and questions are welcome; this is a personal
portfolio project, so pull requests may not be merged. Please do not use any part of this
repository as a radiation-safety procedure.
