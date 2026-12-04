// can_frame.c — CAN 帧编解码与心跳表。纯 C99，不依赖 Arduino / ESP-IDF。
//
// 只有两件事：把结构体摊成 8 字节以内的大端字节流，以及判断"对板还活着吗"。
// 布局的权威说明在 can_frame.h，这里只实现；改布局必须同时改 test/。
#include "can_frame.h"

#include <string.h>

/* ---------------------------------------------------------------- 大端读写 */
static void put16(uint8_t *b, uint16_t v)
{
    b[0] = (uint8_t)(v >> 8);
    b[1] = (uint8_t)v;
}

static uint16_t get16(const uint8_t *b)
{
    return (uint16_t)(((uint16_t)b[0] << 8) | b[1]);
}

static void put32(uint8_t *b, uint32_t v)
{
    b[0] = (uint8_t)(v >> 24);
    b[1] = (uint8_t)(v >> 16);
    b[2] = (uint8_t)(v >> 8);
    b[3] = (uint8_t)v;
}

static uint32_t get32(const uint8_t *b)
{
    return ((uint32_t)b[0] << 24) | ((uint32_t)b[1] << 16) | ((uint32_t)b[2] << 8) |
           (uint32_t)b[3];
}

/* ---------------------------------------------------------------- ID */
uint32_t can_id(uint8_t node, can_msg_t msg)
{
    if (node < 1 || node > CAN_NODE_MAX) return 0;
    if ((unsigned)msg >= (unsigned)CANMSG__COUNT) return 0;
    return CAN_ID_BASE | ((uint32_t)node << 4) | (uint32_t)msg;
}

bool can_id_parse(uint32_t id, uint8_t *node, can_msg_t *msg)
{
    if (id > 0x7FFu) return false;  // 扩展帧不属于本系统
    if ((id & 0xF00u) != CAN_ID_BASE) return false;
    const uint8_t n = (uint8_t)((id >> 4) & 0x0Fu);
    const uint8_t m = (uint8_t)(id & 0x0Fu);
    if (n < 1 || n > CAN_NODE_MAX) return false;
    if (m >= (uint8_t)CANMSG__COUNT) return false;
    *node = n;
    *msg = (can_msg_t)m;
    return true;
}

/* ---------------------------------------------------------------- hb */
size_t can_enc_hb(const can_hb_t *v, uint8_t out[CAN_DLC_MAX])
{
    out[0] = v->node;
    out[1] = v->state;
    put16(out + 2, v->mv);
    put32(out + 4, v->up_s);
    return CAN_HB_LEN;
}

bool can_dec_hb(const uint8_t *b, uint8_t len, can_hb_t *out)
{
    if (len < CAN_HB_LEN) return false;  // 短帧：out 一个字节都不碰
    can_hb_t t;
    t.node = b[0];
    t.state = b[1];
    t.mv = get16(b + 2);
    t.up_s = get32(b + 4);
    *out = t;
    return true;
}

/* ---------------------------------------------------------------- rad */
size_t can_enc_rad(const can_rad_t *v, uint8_t out[CAN_DLC_MAX])
{
    out[0] = v->seq;
    put32(out + 1, v->cps);
    out[5] = v->flags;
    put16(out + 6, v->has_dose ? v->dose_c : (uint16_t)CAN_RAD_DOSE_MAX);
    return CAN_RAD_LEN;
}

bool can_dec_rad(const uint8_t *b, uint8_t len, can_rad_t *out)
{
    /* 只认 6 B（v1）或 ≥8 B（v2）：7 B 是半帧，不能拿一个字节当剂量率 */
    if (len < CAN_RAD_LEN_V1 || len == CAN_RAD_LEN_V1 + 1u) return false;
    can_rad_t t;
    t.seq = b[0];
    t.cps = get32(b + 1);
    t.flags = b[5];
    if (len >= CAN_RAD_LEN) {
        t.dose_c = get16(b + 6);
        t.has_dose = true;
    } else {
        t.dose_c = CAN_RAD_DOSE_MAX;
        t.has_dose = false;
    }
    *out = t;
    return true;
}

uint16_t can_rad_dose_q(double usv_h, bool *clip)
{
    bool c = false;
    uint16_t q;
    if (!(usv_h == usv_h)) {              /* NaN：不知道 = 当热 */
        c = true;
        q = CAN_RAD_DOSE_MAX;
    } else if (usv_h <= 0.0) {
        q = 0;
    } else {
        /* 减 1e-6 再取整：0.07*100 = 7.000000000000001 不该进成 8；
         * 真正的 0.0700001 也只差 1e-5 个单位，往下错不了一档 */
        const double x = usv_h * 100.0 - 1e-6;
        if (x >= (double)CAN_RAD_DOSE_MAX) {
            c = true;
            q = CAN_RAD_DOSE_MAX;
        } else {
            uint32_t i = (uint32_t)x;
            if ((double)i < x) i++;       /* ceil，不引 libm */
            q = (uint16_t)i;
        }
    }
    if (clip) *clip = c;
    return q;
}

uint8_t can_rad_flags_from_status(uint8_t status, bool over_threshold)
{
    uint8_t f = 0;
    if (status & 0x06u) f |= CAN_RAD_FAULT;      /* LowCounts | BiasFail */
    else f |= CAN_RAD_OK;
    if (status & 0x20u) f |= CAN_RAD_OVERLOAD;   /* OverLoad */
    if (over_threshold) f |= CAN_RAD_OVER;
    return f;
}

void can_rad_acc_reset(can_rad_acc_t *a)
{
    a->cps = 0;
    a->dose_c = 0;
    a->flags_or = 0;
    a->ok_and = CAN_RAD_OK;
    a->n = 0;
}

void can_rad_acc_push(can_rad_acc_t *a, uint32_t cps, uint16_t dose_c, uint8_t flags)
{
    if (cps > a->cps) a->cps = cps;
    if (dose_c > a->dose_c) a->dose_c = dose_c;
    a->flags_or |= (uint8_t)(flags & ~CAN_RAD_OK);
    a->ok_and &= (uint8_t)(flags & CAN_RAD_OK);
    if (a->n < 0xFFFFu) a->n++;
}

bool can_rad_acc_take(can_rad_acc_t *a, uint8_t seq, can_rad_t *out)
{
    if (a->n == 0) return false;
    can_rad_t t;
    t.seq = seq;
    t.cps = a->cps;
    t.flags = (uint8_t)(a->flags_or | a->ok_and);
    t.dose_c = a->dose_c;
    t.has_dose = true;
    *out = t;
    can_rad_acc_reset(a);
    return true;
}

/* ---------------------------------------------------------------- arrived */
size_t can_enc_arrived(const can_arrived_t *v, uint8_t out[CAN_DLC_MAX])
{
    out[0] = v->what;
    put16(out + 1, v->ms);
    return CAN_ARRIVED_LEN;
}

bool can_dec_arrived(const uint8_t *b, uint8_t len, can_arrived_t *out)
{
    if (len < CAN_ARRIVED_LEN) return false;
    can_arrived_t t;
    t.what = b[0];
    t.ms = get16(b + 1);
    *out = t;
    return true;
}

/* ---------------------------------------------------------------- 心跳表 */
static bool node_ok(uint8_t n)
{
    return n >= 1 && n <= CAN_NODE_MAX;
}

void can_peers_init(can_peers_t *p)
{
    memset(p, 0, sizeof *p);
}

bool can_peer_alive(const can_peers_t *p, uint8_t node, uint32_t now_ms, uint32_t timeout_ms)
{
    if (!node_ok(node)) return false;
    if (!(p->seen & (uint8_t)(1u << node))) return false;
    // 无符号减法天然处理 millis() 约 49 天的回绕，不需要额外判断
    return (uint32_t)(now_ms - p->last_ms[node]) <= timeout_ms;
}

bool can_peer_update(can_peers_t *p, uint8_t node, uint32_t now_ms, uint32_t timeout_ms)
{
    if (!node_ok(node)) return false;
    const uint8_t bit = (uint8_t)(1u << node);
    const bool was_alive = can_peer_alive(p, node, now_ms, timeout_ms);
    const bool first = !(p->seen & bit);
    p->seen |= bit;
    p->last_ms[node] = now_ms;
    if (first) return true;      // 第一次出现：报一次，rejoin 不计（那不是"恢复"）
    if (was_alive) return false; // 正常心跳：安静
    p->rejoin[node]++;           // 断线后回来了
    return true;
}

uint16_t can_peer_rejoins(const can_peers_t *p, uint8_t node)
{
    if (!node_ok(node)) return 0;
    return p->rejoin[node];
}
