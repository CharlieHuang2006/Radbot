# Hardware

## `cad/` — parametric CAD (OpenSCAD)

Every printed part is code. One file per assembly, parts selected with `-D part="…"`:

```bash
openscad -o upper_r5.stl -D 'part="upper_r5"' hardware/cad/arm/arm_parts.scad
openscad -o beam_v5.stl  -D 'part="beam_v5"'  hardware/cad/chassis/chassis_parts.scad
```

| folder | contents | design revision |
|---|---|---|
| `arm/` | 6-axis tool arm: 12 numbered printed parts, pins, washers, and the detector cradle it sits on | r6.8 |
| `chassis/` | 33 chassis parts: deck, mezzanine, RTK mast, parallelogram suspension, 4 steer towers + knuckles, wheels | r6 |

`chassis_parts.scad` includes `../arm/arm_parts.scad` for shared constants and helpers
(`slab`, `tri_truss`, `horn_seat` …), so keep both folders together. `export_all.sh` in each folder
exports every part to STL and renders the drawings in `images/` (needs `openscad`, plus Python with
numpy, opencv and Pillow; set `SCAD=` to use another OpenSCAD binary). `*_en.py` are the
English-label renderers used for the README drawings.

Design rules used throughout: FDM-printable without support where possible, all fasteners M2,
triangular truss lightening, servo horns seated in pockets rather than screwed to bolt circles.
The folder READMEs (Chinese) list every `part` name.

**Revision note.** These files are a 2026-11-30 snapshot. The author's working model has moved on
(e.g. the two 28BYJ-48 steppers in the arm are being replaced by MG90S servos); those later
revisions are not published here.

## `electronics/` — wiring

| file | contents |
|---|---|
| `V5_wiring_full.html` | full vehicle wiring: three ESP32 boards, PCA9685, servos, STS3215 bus, power tree (open in a browser) |
| `V5_system.svg` | system block diagram |
| `V5_arm_r5.svg` | arm concept r5 (predecessor of the r6.8 CAD) |

There is no custom PCB; the design uses development boards and modules. The full electrical
design rationale (power budget, bus allocation, bring-up checklist) is in
[`docs/ELECTRICAL_V5.md`](../docs/ELECTRICAL_V5.md). Diagram labels are in Chinese.
