#!/bin/sh
# 导出全部底盘件 STL 到 stl/，再出整车分层爆炸图到 png/
cd "$(dirname "$0")"; mkdir -p stl groups png
S=${SCAD:-openscad}
for p in $(grep -o 'part=="[a-z0-9_]*"' chassis_parts.scad | sed 's/part=="//;s/"//'); do
  $S -o stl/$p.stl -D "part=\"$p\"" chassis_parts.scad &
done
for g in arm adeck mezz nose mast deck smount susp beam crank tower knuckle wheel dummy spacer; do
  $S -o groups/$g.stl -D "which=\"$g\"" vehicle_explode.scad &
done
wait
PY=${PY:-python3}
PYTHONPATH=../arm $PY vehicle_explode.py groups png/vehicle_exploded.png
