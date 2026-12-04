"""第 10 轮基准场景定义（Atlas，10-01）。

所有场景参数集中在这里，别处只引用（_通用.md 边界）。S0–S4 都是真值剂量场：
- S0 现状：单点源无遮挡
- S1 遮挡强源：强源被一段墙挡住，衰减 exp(-mu·L)
- S2 弱源：1 m 处剂量只有本底几倍（能被本底淹没）
- S3 多源：一强一弱，弱源远离强源
- S4 时变：源在运行中途从 A 移到 B（测读数时效）
"""
from config import BG
from source import Scenario

# --- S0 现状：单点源无遮挡（现有默认源位置） ---
S0 = (11.0, 8.2, 2000.0)

# --- S1 遮挡强源：强源被一段 0.5 m 厚的墙挡住 ---
S1_SRC = (11.0, 8.2, 5000.0)
S1_WALL = (12.0, 7.0, 12.5, 9.5)   # 源在 x=11，墙在 x∈[12,12.5]（源在墙左）
S1_MU = 4.0                          # 1/m；穿墙 0.5 m → 衰减 exp(-2)≈0.14

# --- S2 弱源：1 m 处剂量 ≈ BG + k/1.01 ---
# 取 k=0.4 → 1 m 处 ≈ 0.2 + 0.4/1.01 ≈ 0.596 µSv/h ≈ 3× 本底（BG=0.2），
# 计数噪声（±1σ 相对本底）足以把它淹没，见 source.PDSGO 的噪声模型。
S2_SRC = (12.0, 8.0, 0.4)

# --- S3 多源：一强一弱，两源对角相距 ~17.2 m。强源 k=100（不饱和）在弱源处的尾巴 ≈0.34 µSv/h
# < DETECT_USVH，故弱源可单独分辨（不拿 k=2000，否则 1/d² 尾巴 ≈29 µSv/h 把弱源彻底淹没）。
# 强源放 (17,3) 而非 (3,2)：避开机器人起点旁，防止 adaptive 模式的近距强源早停（见工单尾注）。 ---
S3_STRONG = (17.0, 3.0, 100.0)   # 1 m 处 ~100 µSv/h（500× 本底），不超 SAT
S3_WEAK = (3.0, 13.0, 5.0)       # 1 m 处 ~4.95 µSv/h（25× 本底），落在强源尾巴 0.34 之上

# --- S4 时变：源在 t=1000 从 A 移到 B（运行中途；各模式 ~1858–2093 s 收工，切换必然发生） ---
S4_A = (11.0, 8.2, 2000.0)
S4_B = (5.0, 5.0, 2000.0)
S4_T = 1000.0


def scenario_s0():
    return Scenario("S0", [S0 + (None, None)])


def scenario_s1():
    return Scenario("S1", [S1_SRC + (None, None)], mu=S1_MU, obstacles=[S1_WALL])


def scenario_s2():
    return Scenario("S2", [S2_SRC + (None, None)])


def scenario_s3():
    return Scenario("S3", [S3_STRONG + (None, None), S3_WEAK + (None, None)])


def scenario_s4():
    return Scenario("S4", [S4_A + (None, S4_T), S4_B + (S4_T, None)])


# --- S3b 强源遮掩弱源（Gary 10-08 追加，几何已定不许改） ---
# 强源 k=2000 放 (8,8)、弱源 k=5 放 (8,15)，相距 7.0 m ≤ 8 m。
# 强源在弱源处的尾巴 ≈ 2000/49 ≈ 40.8 µSv/h，远高于弱源自己 1 m 处的 5 µSv/h
# → 弱源在读数里完全不可分辨（这正是用户说的"被别的物体遮住的强源"最坏情形）。
S3B_STRONG = (8.0, 8.0, 2000.0)
S3B_WEAK = (8.0, 15.0, 5.0)


def scenario_s3b():
    return Scenario("S3b", [S3B_STRONG + (None, None), S3B_WEAK + (None, None)])


SCENARIOS = [scenario_s0(), scenario_s1(), scenario_s2(), scenario_s3(), scenario_s3b(), scenario_s4()]

# --- 基准跑法参数 ---
MODES = ["naive", "guard", "guard_ub", "guard_ub_adaptive", "guard_post", "guard_post_path"]
SEEDS = list(range(20))      # ≥20 个种子（_通用.md 验收）
LOC = "rtk"
# 高/低剂量判定：格值 ≥ DETECT_USVH 视为"高于本底显著"（0.5 = 2.5×BG）。
# 取 0.5 而非 1.0，是因为 S2 弱源 1 m 处峰值仅 ≈0.6 µSv/h，用 1.0 会"按定义必漏检"；
# 且 S3 强源在弱源处的尾巴 ≈0.32 < 0.5，不会把弱源误判成"已检出"。
DETECT_USVH = 0.5
DETECT_RADIUS = 1.0          # 漏检判定：真源 1 m 内
