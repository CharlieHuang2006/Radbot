#!/bin/sh
# 导出全部臂件 STL 到 stl/，再出爆炸图和零件图到 png/
cd "$(dirname "$0")"; mkdir -p stl groups png
for p in arm_deck yaw_base yaw_cap shoulder_r5 upper_r5 elbow_guard_r5 pinion_e gear24_r5 pinion_r5 \
         fore_r5 wrist_r5 hand_r5 jaw_r5 pin_elbow pin_wrist byj_washer nose_r5; do
  ${SCAD:-openscad} -o stl/$p.stl -D "part=\"$p\"" arm_parts.scad &
done
for g in adeck fore g24 guard hand jaws m2 m3 m4 m5 m6 nose pine pinr pinw shoulder srv upper wrist ybase ycap; do
  ${SCAD:-openscad} -o groups/$g.stl -D "which=\"$g\"" arm_explode.scad &
done
wait
PY=${PY:-python3}
$PY arm_explode.py groups png/arm_exploded.png
$PY arm_parts_sheet.py groups png/arm_parts.png
