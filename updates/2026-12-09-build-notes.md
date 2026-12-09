# RadBot build notes — December 2026

*Written by the author on 2026-12-09. Latest update; newest notes go in this folder.*

## Photos

| overview | side | front | powered on |
|---|---|---|---|
| ![](../images/photo_v6_overview.jpg) | ![](../images/photo_v6_side.jpg) | ![](../images/photo_v6_front.jpg) | ![](../images/photo_v6_powered_on.jpg) |

| core stack with detector | core stack (rear) | core stack (right) |
|---|---|---|
| ![](../images/photo_v6_core_detector.jpg) | ![](../images/photo_v6_core_rear.jpg) | ![](../images/photo_v6_core_right.jpg) |

*The detector's serial-number label is blurred.*

## Notes

RadBot is aimed at future small modular reactors (SMRs): radiation mapping for routine
monitoring and emergency response, working as an operational assistant at the site.

### What is on the robot now

- **Detector.** The PDS-GO is attached.
- **Mast.** A USB camera is on the mast. The RTK module and a GPS module will be mounted on top
  of the camera.
- **Positioning and arm board.** One ESP32-S3 will read the RTK and GPS modules. The same board
  will also drive the upcoming three-axis MG90S robot arm.
- **Arm camera.** A small camera attached to the VisionBoard will be mounted on that arm.
- **Servo and power arm.** A structure holds the servo driver and the power system. It reaches
  out from the core system and can move, so the servo cables from all four moving corners reach
  the driver.

### Cooling

- **Top fan.** It cools the MoveBoard (the black ESP32-S3 N8R8). The air passes through the
  board, flows down through the structure and reaches the Orange Pi at the bottom.
- **Rear fan.** It cools the SenseBoard (the red ESP32-S3). The structure turns this airflow
  downward too, so it also cools the Orange Pi.
- **Heat sink.** At the very bottom sit two layers of steel plate. The upper plate is the heat
  sink, attached to the Orange Pi's CPU from below with thermal tape. It radiates the CPU's
  heat, and the air from both fans cools it as well.

### Core system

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

### Open question: power

 The battery pack and battery-protection design are not settled yet.
Suggestions are welcome; please open an issue.
