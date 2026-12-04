# RadBot r6.8 机械臂：建模环境和源码

这份源码是 2026-11-28 从 `chassis_v5/v5_parts.scad` 里抽出来的，只含机械臂零件。抽取方式是按依赖关系追，取到每个臂件实际用到的常量和工具模块为止；底盘件一律没带。抽完逐件导出 STL，和原文件导出的**逐字节相同**（17 件全部通过）。

结构计算工具不在这个仓库里。

## 环境

| 用途 | 工具 | 本机版本 |
|---|---|---|
| 建模 / 导出 STL | OpenSCAD（CSG，纯代码建模） | 2026.10.11（Homebrew） |
| 出图（无 GL 时） | Python + numpy + opencv + Pillow | 3.12.15 / 1.26.4 / 5.0.0 / 13.0.0 |
| 中文字体 | Hiragino Sans GB（macOS 自带） | — |
| 切片 | OrcaSlicer CLI，Elegoo PLA+ 220/60 | — |
| 打印 | Ender-3 V3 SE | — |

- 公开版没有带 `scad` 包装脚本（它只适用于作者的机器）；直接用 `openscad`。`export_all.sh` 默认调用 `openscad`，可用环境变量 `SCAD` 换成别的可执行文件。
- 无 GL 环境下 OpenSCAD 出不了 PNG，所以出图用 `stl_render.py` 自己做 z-buffer 光栅化。
- 单位是 mm，螺丝全部用 M2。

## 文件

| 文件 | 内容 |
|---|---|
| `arm_parts.scad` | 全部臂件的源码，末尾是 `part` 零件开关 |
| `arm_explode.scad` | 臂的爆炸装配（臂平伸，偏航 0），按 `which` 分组导出 |
| `arm_explode.py` / `arm_parts_sheet.py` | 渲染爆炸图和零件图 |
| `stl_render.py` | STL 转 PNG（z-buffer） |
| `export_all.sh` | 一键导出全部 STL 和两张图 |

## 零件 → `part` 名

| 编号 | 零件 | `part` | 电机 |
|---|---|---|---|
| 01 | ARM_DECK 桥板 | `arm_deck` | — |
| 02 | YAW_BASE 偏航座 | `yaw_base` | ① MG996R |
| 03 | YAW_CAP 盖（压 6806） | `yaw_cap` | — |
| 04 | SHOULDER_R5 转台 | `shoulder_r5` | ② MG996R |
| 05 | UPPER_R5 大臂 120 | `upper_r5` | ③ MG90S |
| 06 | ELBOW_GUARD 齿轮罩 | `elbow_guard_r5` | — |
| 07 | PINION_E 12T ×2（肘、腕各一） | `pinion_e` | — |
| 08 | GEAR24 24T | `gear24_r5` | — |
| 08 | PINION_R5 开合小齿轮 | `pinion_r5` | — |
| 09 | FORE_R5 小臂 70 | `fore_r5` | ④ MG90S |
| 10 | WRIST_R5 腕节 + 18T | `wrist_r5` | ⑤ 28BYJ-48 |
| 11 | HAND_R5 手掌 | `hand_r5` | ⑥ 28BYJ-48 |
| 12 | JAW_R5 宽爪 ×2 | `jaw_r5` | — |
| — | 肘轴销 / 腕轴销 | `pin_elbow` / `pin_wrist` | — |
| — | 28BYJ 垫圈 | `byj_washer` | — |
| 接口 | NOSE_R5 车头探头托（臂座骑在上面） | `nose_r5` | — |

## 用法

```bash
openscad -o upper_r5.stl -D 'part="upper_r5"' arm_parts.scad
```

```bash
PY=/path/to/python-with-numpy-cv2-pillow ./export_all.sh
```

导出的是装配姿态，切片前要按打印朝向转一下。原文件里的打印朝向变体（`*_print`）只给了底盘件，臂件没有。
