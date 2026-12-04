# RadBot r6 底盘：建模源码

这份源码是 2026-11-30 从 `chassis_v5/v5_parts.scad` 里抽出来的，只含当前底盘件和整车装配。

- **共用部分不在本文件里**：常量和工具模块（`slab`、`tri_truss`、`horn_seat` 等）放在 `../arm/arm_parts.scad`，本文件开头 `include` 进来，所以两个文件夹要一起放，不能拆开。
- **旧版件没带**：r1 到 r4 的历史臂和件（`shoulder_a`、`assembly_b`、`finger` 等）都已作废。要看可以去原文件找。

## 零件 → `part` 名

| 组 | 零件（`part`） | 数量 |
|---|---|---|
| 车体 | `deck_v5` 主底板 · `mezz_v5` 夹层 · `rtk_mast` 桅杆 | 各 1 |
| 悬挂座 | `sts_mount` · `susp_stop` · `idler_mount` | 各 2 |
| 悬挂连杆 | `lever_v5` · `idler5` · `carrier5` | 各 2 |
| 横梁联动 | `beam_v5` ×2 · `crank5` ×2 · `crosslink5` ×1 · `crank_spacer` ×2 | |
| 转向角 | `steer_tower` · `knuckle` · `kingpin` · `kp_bush` · `kp_disc` | 各 4 |
| 轮 | `mars_wheel` 前 ×2 · `claw_hub` / `claw_hub_m` 后左右 · `claw_seg` / `claw_seg_m` 各 ×3 | |
| 装配 | `claw_wheel` / `claw_wheel_open` · `vehicle_r5`（车高 70）/ `vehicle_r5_90` · `vclash`（干涉检查） | |
| 打印朝向 | `steer_tower_print` · `knuckle_print` · `kingpin_print` · `claw_hub_print` · `claw_hub_m_print` | |

`vehicle_explode.scad` 是整车分层爆炸图，包括机械臂，按 `which` 分组导出。

## 用法

```bash
openscad -o beam.stl -D 'part="beam_v5"' chassis_parts.scad
```

```bash
PY=/path/to/python-with-numpy-cv2-pillow ./export_all.sh
```

环境和机械臂一样，见 `../arm/README.md`。
