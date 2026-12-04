// can_frame.h — CAN 帧布局与心跳表（纯 C，不依赖 Arduino / ESP-IDF）
//
// 为什么单独一层：TWAI 那层只会"搬 8 个字节"，会错的是布局和断线判定。
// 这两样做成纯函数，就能在 Mac 上用 cc 跑回归（test/run.sh），不等收发器到货。
//
// 11 位标准帧，ID = 0x100 | (node << 4) | msg，payload ≤ 8 B：
//   node 1 = MOVE (quad_n8r8)   2 = SENSE (pdsgo_esp32)   3 = 预留给第三块 S3
//   msg 见 can_msg_t，**数值越小优先级越高** —— 标准帧按 ID 数值仲裁，
//   急停必须压过任何数据帧，所以 CANMSG_STOP = 0，心跳排最后。
// 选 0x100 段而不是从 0 开始：给将来的"更高优先级告警"留出 0x000–0x0FF。
//
// 数值约定：**不用 float**。电压存 mV（uint16，够 65.535 V），
// float32 在 12.67 V 这种值上编解码会掉最后一位，而告警阈值恰好卡在那种值附近。
// 字节序一律大端（CAN 上 motorola，抓包器默认按这个显示）。
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {   // .c 由 Arduino 当 C 编译，这里是 C++ 调用方，不加会链接不到（名字修饰不同）
#endif

#define CAN_DLC_MAX 8u

typedef enum {
    CANMSG_STOP = 0,      // 急停：谁都能发，收到就停车（优先级最高）
    CANMSG_CMD = 1,       // 走：v/w 意图
    CANMSG_CRAB = 2,      // 横移
    CANMSG_ARM = 3,       // 臂姿态（stow/look/reach/press）
    CANMSG_TOOL = 4,      // 工具动作（clamp/release/wipe/mark）
    CANMSG_ARRIVED = 5,   // MOVE → 全：动作完成（Mac 靠它起计时，不靠猜）
    CANMSG_POS = 6,       // 位置（int32 定点 1e-7°，不用 float）
    CANMSG_RAD = 7,       // 剂量率
    CANMSG_BATT = 8,      // 电池电压 / 百分比
    CANMSG_BATT_LOW = 9,  // 低电事件
    CANMSG_LIGHT = 10,    // 灯
    CANMSG_CAM = 11,      // 相机
    CANMSG_HB = 12,       // 心跳：最低优先级（丢了只是少一个"还活着"的证据）
    CANMSG_POS2 = 13,     // pos 的第二半：σ(mm) · fix · seq（11 B 装不进 8 B，只能拆）
    CANMSG__COUNT = 14    // 上限 16（node<<4 给每个 node 16 个槽）
} can_msg_t;

#define CAN_ID_BASE 0x100u
#define CAN_NODE_MOVE 1u
#define CAN_NODE_SENSE 2u
#define CAN_NODE_MAX 3u
#define CAN_NODES 4u  // 表的大小，下标 1..3 有效，0 不用

uint32_t can_id(uint8_t node, can_msg_t msg);
bool can_id_parse(uint32_t id, uint8_t *node, can_msg_t *msg);

/* hb: node | state | mv(be16) | up_s(be32) = 8 B */
#define CAN_HB_LEN 8u
typedef struct {
    uint8_t node;
    uint8_t state;
    uint16_t mv;     // 电池电压，毫伏
    uint32_t up_s;   // 开机秒数
} can_hb_t;

/* rad v2: seq | cps(be32) | flags | dose_c(be16) = 8 B
 * seq 每次发送 +1，Mac 侧按它去重（重传 / 超时不能被当成两帧新数据）。
 *
 * 为什么带剂量率：cps → µSv/h 的系数随能谱变（本底 ~349，Cs-137 ~110 cps/(µSv/h)），
 * 接收方自己换算会在"源不是预想的那种"时错 3 倍，而且错在偏安全那边。
 * 所以剂量率由 SENSE（仪器给的值）直接上总线；cps 只给泊松计数用。
 * dose_c 单位 0.01 µSv/h，向上取整，65535 = 满量程或未知（看 CLIP / has_dose）。
 * 旧 6 B 帧照样能解：has_dose=false、dose_c=65535 —— 没有数据绝不读成 0。 */
#define CAN_RAD_LEN 8u
#define CAN_RAD_LEN_V1 6u
#define CAN_RAD_OK 0x01u        // 窗口内每条读数都 ok:true 且无仪器故障
#define CAN_RAD_OVER 0x02u      // 用户报警阈值超限（over_threshold），不是仪器过载
#define CAN_RAD_FAULT 0x04u     // LowCounts / BiasFail：读数无效（无数据，不是无辐射）
#define CAN_RAD_OVERLOAD 0x08u  // 仪器 OverLoad：fold-back 证人，读数可能被"回落"压低
#define CAN_RAD_CLIP 0x10u      // dose_c 饱和或未知（真值 ≥ 655.35 µSv/h 或 NaN）
#define CAN_RAD_DOSE_MAX 0xFFFFu
typedef struct {
    uint8_t seq;
    uint32_t cps;
    uint8_t flags;
    uint16_t dose_c;   // 0.01 µSv/h
    bool has_dose;     // false = 旧帧，dose_c 无意义（已置满量程）
} can_rad_t;

/* µSv/h → 0.01 µSv/h，向上取整；<0 → 0；NaN / 超量程 → 65535 且 *clip=true */
uint16_t can_rad_dose_q(double usv_h, bool *clip);
/* PDS-GO status 字节 + 用户阈值超限 → CAN_RAD_* 标志 */
uint8_t can_rad_flags_from_status(uint8_t status, bool over_threshold);

/* 1 Hz 发送窗口：窗口内 cps / dose 取最大，标志取并，OK 取交 */
typedef struct {
    uint32_t cps;
    uint16_t dose_c;
    uint8_t flags_or;
    uint8_t ok_and;
    uint16_t n;
} can_rad_acc_t;
void can_rad_acc_reset(can_rad_acc_t *a);
void can_rad_acc_push(can_rad_acc_t *a, uint32_t cps, uint16_t dose_c, uint8_t flags);
/* 窗口为空返回 false；否则写 out 并清空窗口 */
bool can_rad_acc_take(can_rad_acc_t *a, uint8_t seq, can_rad_t *out);

/* arrived: what | ms(be16) = 3 B */
#define CAN_ARRIVED_LEN 3u
#define CAN_ARRIVED_WALK 0u
#define CAN_ARRIVED_CRAB 1u
#define CAN_ARRIVED_ARM 2u
typedef struct {
    uint8_t what;
    uint16_t ms;   // 这次动作实际用了多久
} can_arrived_t;

size_t can_enc_hb(const can_hb_t *v, uint8_t out[CAN_DLC_MAX]);
bool can_dec_hb(const uint8_t *b, uint8_t len, can_hb_t *out);
size_t can_enc_rad(const can_rad_t *v, uint8_t out[CAN_DLC_MAX]);
bool can_dec_rad(const uint8_t *b, uint8_t len, can_rad_t *out);
size_t can_enc_arrived(const can_arrived_t *v, uint8_t out[CAN_DLC_MAX]);
bool can_dec_arrived(const uint8_t *b, uint8_t len, can_arrived_t *out);

/* 心跳表：谁在线、断了几次。
 * 判据是"多久没收到"，不是"有没有收到过" —— 对板死机时不能再当它在线。
 * 3 s = 3 个心跳周期，丢两帧不误报，真断线 3 s 内必报。 */
#define CAN_HB_TIMEOUT_MS 3000u
typedef struct {
    uint32_t last_ms[CAN_NODES];
    uint16_t rejoin[CAN_NODES];
    uint8_t seen;   // bit n = 收到过 node n 的帧（millis() 可能恰好为 0，不能拿 last_ms==0 当"没见过"）
} can_peers_t;

void can_peers_init(can_peers_t *p);
/* 返回 true = 值得打一行日志的事件（首次出现，或断线后恢复），rejoin 计数已 +1 */
bool can_peer_update(can_peers_t *p, uint8_t node, uint32_t now_ms, uint32_t timeout_ms);
bool can_peer_alive(const can_peers_t *p, uint8_t node, uint32_t now_ms, uint32_t timeout_ms);
uint16_t can_peer_rejoins(const can_peers_t *p, uint8_t node);

#ifdef __cplusplus
}   // extern "C"
#endif
