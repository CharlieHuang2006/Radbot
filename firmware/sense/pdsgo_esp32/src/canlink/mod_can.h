// mod_can.h — CAN 总线积木（TWAI，500 kbit/s，GPIO4/5）
//
// 它做什么（一句话）：把这块板接到三块 S3 共用的 CAN 总线上 —— 每秒广播一次自己的
// 心跳，同时盯着对端的心跳；帧的字节布局和"多久算掉线"在 ../core/can_frame.{h,c}
// 里（纯 C，host 上测过 41 项），这里只做 TWAI 那一层搬运。
//
// 为什么先做它：v5 里所有新东西都排在它后面 ——
//   * hazard 要从 UART1 挪走（UART1 让给 STS3215 臂的单线总线），挪到哪就是这里；
//   * 臂、转向、编码器状态都要跨板，串口不够用；
//   * 三块板的看门狗需要一个共同的时间基准，"谁的 1 Hz 心跳停了"。
//
// 硬件没接时不干活、也不阻塞：驱动装不上就置 ok=false 直接返回，整机照常跑。
// 注意：twai_start() 成功**不代表总线通** —— 没接收发器时它照样会成功，只是每帧
// 都发不出去（err 计数涨、对端表全空）。所以 status 里给的是"发/收/错"三个计数，
// 不是一句"就绪"。
//
// 包含顺序：board.h / core_bus.h 由 sketch 先包含（和 trimatrix 一样，本文件在 src/
// 下面，不能反过来 include sketch 根目录的头）。有 CAN_HAS_DRIVE_STATE 的板
// （MOVE）还要先包含 drive_types.h，因为心跳状态位要读 g_hazard / g_drive。
#pragma once
#include <driver/twai.h>

#include <string.h>

#include "can_frame.h"

namespace canbus {
static bool ok = false;
static can_peers_t peers;
static can_hb_t peer_hb[CAN_NODES];       // 对端最后一次心跳（telemetry / 调试用）
static can_rad_t last_rad;                // 对端最后一次剂量率（P2 才会拿它做保险）
static uint8_t last_rad_node = 0;         // 谁发的：0 = 还没收到过
static uint32_t t_rad = 0;                // 收到时刻，用来判"这条读数有多旧"
static bool peer_was[CAN_NODES];          // 上一轮是否在线：用来抓"掉线"这个沿
static uint32_t rx_n = 0, tx_n = 0, err_n = 0;
static uint32_t t_hb = 0, t_chk = 0, t_rec = 0;
static uint16_t busoff_n = 0;

// 本机状态位（hb 的 state 字节）。这是**协议**位定义，不是"本机现在能测什么"：
// MOVE 目前只有 bit0/bit1 有来源，bit2 等 P5 加了分压电阻才会置位。
#define CANST_HAZARD 0x01u   // 辐射保险正在禁止前进
#define CANST_MOVING 0x02u   // 正在动（g_drive 非零）
#define CANST_LOWBATT 0x04u  // 低电（mv != 0 且低于阈值；mv == 0 表示"没测"）—— P5 才实现

static uint8_t self_state()
{
    uint8_t s = 0;
#ifdef CAN_HAS_DRIVE_STATE   // 只有 MOVE 有 g_hazard / g_drive（SENSE 的 board.h 不定义这个）
    if (g_hazard.inhibit) s |= CANST_HAZARD;
    if (g_drive.v != 0 || g_drive.w != 0) s |= CANST_MOVING;
#endif
    return s;
}

// 发一帧。队列满 / 无 ACK 时只计错，不阻塞主循环（2 ms 超时）
static void send_msg(uint8_t node, can_msg_t kind, const uint8_t *b, uint8_t len)
{
    if (!ok) return;
    twai_message_t m;
    memset(&m, 0, sizeof m);
    m.identifier = can_id(node, kind);
    if (len > CAN_DLC_MAX) len = CAN_DLC_MAX;   // 先夹再赋长度：DLC>8 驱动会直接拒收
    m.data_length_code = len;
    memcpy(m.data, b, len);
    if (twai_transmit(&m, pdMS_TO_TICKS(2)) == ESP_OK) tx_n++;
    else err_n++;
}

// 对外接口：别的积木要发帧就调这个（P1 起 mod_walk 发 arrived 会用到）
static void send(uint8_t node, can_msg_t kind, const uint8_t *b, uint8_t len)
{
    send_msg(node, kind, b, len);
}

static void send_hb()
{
    can_hb_t v;
    uint8_t b[CAN_DLC_MAX];
    v.node = CAN_SELF;
    v.state = self_state();
    v.mv = 0;                       // MOVE 还没有分压电阻：0 = 未测，不是"没电"
    v.up_s = (uint32_t)(millis() / 1000);
    can_enc_hb(&v, b);
    send_msg(CAN_SELF, CANMSG_HB, b, (uint8_t)CAN_HB_LEN);
}

// SENSE 侧上报剂量率。每条读数 rad_push() 进窗口，rad_flush() 1 Hz 发一帧：
// 窗口内取最大（cps、剂量率）、标志取并 —— 发"最新那条"会丢掉窗口里的峰值。
// 剂量率用仪器给的 µSv/h，不让接收方拿 cps 自己换算（系数随能谱差 3 倍）。
// 注意这不是安全通道：MOVE 的辐射保险仍在本机算（P2 才会让 CAN 参与）。
static uint8_t rad_seq = 0;
static can_rad_acc_t rad_acc = {0, 0, 0, CAN_RAD_OK, 0};
static void rad_push(uint32_t cps, double usv_h, uint8_t status, bool over_threshold)
{
    bool clip = false;
    const uint16_t q = can_rad_dose_q(usv_h, &clip);
    uint8_t f = can_rad_flags_from_status(status, over_threshold);
    if (clip) f |= CAN_RAD_CLIP;
    can_rad_acc_push(&rad_acc, cps, q, f);
}
static void rad_flush()
{
    can_rad_t v;
    if (!can_rad_acc_take(&rad_acc, rad_seq, &v)) return;   // 窗口空：不发，接收方靠年龄判陈旧
    rad_seq++;
    uint8_t b[CAN_DLC_MAX];
    can_enc_rad(&v, b);
    send_msg(CAN_SELF, CANMSG_RAD, b, (uint8_t)CAN_RAD_LEN);
}

static void on_rx(const twai_message_t &m)
{
    uint8_t node = 0;
    can_msg_t kind = CANMSG_HB;
    if (!can_id_parse(m.identifier, &node, &kind)) return;

    switch (kind) {
    case CANMSG_HB: {
        can_hb_t v;
        if (!can_dec_hb(m.data, m.data_length_code, &v)) return;
        peer_hb[node] = v;
        const uint32_t now = millis();
        if (can_peer_update(&peers, node, now, CAN_HB_TIMEOUT_MS))
            logf("CAN 对端 %u 上线：state 0x%02X，%u mV，开机 %lus，累计恢复 %u 次", (unsigned)node,
                 (unsigned)v.state, (unsigned)v.mv, (unsigned long)v.up_s,
                 (unsigned)can_peer_rejoins(&peers, node));
        break;
    }
    case CANMSG_RAD: {
        can_rad_t v;
        if (!can_dec_rad(m.data, m.data_length_code, &v)) return;
        last_rad = v;   // P0：只存着给人看；拿它改 g_hazard 是 P2 的事
        last_rad_node = node;
        t_rad = millis();
        break;
    }
    case CANMSG_ARRIVED: {
        can_arrived_t v;
        if (!can_dec_arrived(m.data, m.data_length_code, &v)) return;
        logf("CAN 到位通知：动作 %u，用时 %u ms", (unsigned)v.what, (unsigned)v.ms);
        break;
    }
    default:
        break;   // stop / cmd / pos / arm 由后面的积木消费
    }
    rx_n++;
}


static void loop()
{
    if (!ok) return;

    // 一轮最多取 8 帧：不接到总线上的洪水就不会饿死别的积木
    for (int i = 0; i < 8; i++) {
        twai_message_t m;
        if (twai_receive(&m, 0) != ESP_OK) break;
        on_rx(m);
    }

    const uint32_t now = millis();
    if (now - t_hb >= 1000) {
        t_hb = now;
        send_hb();
    }

    // 掉线是一个"沿"，只报一次；恢复由 can_peer_update 报
    for (uint8_t n = 1; n <= CAN_NODE_MAX; n++) {
        const bool a = can_peer_alive(&peers, n, now, CAN_HB_TIMEOUT_MS);
        if (peer_was[n] && !a)
            logf("CAN 对端 %u 掉线（>%u ms 无心跳）", (unsigned)n, (unsigned)CAN_HB_TIMEOUT_MS);
        peer_was[n] = a;
    }

    // 总线状态：BUS-OFF 后必须手动恢复，否则这个节点静默地死掉
    if (now - t_chk >= 1000) {
        t_chk = now;
        twai_status_info_t st;
        if (twai_get_status_info(&st) == ESP_OK) {
            if (st.state == TWAI_STATE_BUS_OFF) {
                busoff_n++;
                // 只连一块板时总会走到这里（没有第二个节点 ACK），别每 3 秒刷一行
                if (busoff_n <= 3 || busoff_n % 20 == 0)
                    logf("CAN BUS-OFF（第 %u 次，tx_err %lu）：单板无 ACK 也会这样，开始恢复",
                         (unsigned)busoff_n, (unsigned long)st.tx_error_counter);
                twai_initiate_recovery();
                t_rec = now;
            } else if (st.state == TWAI_STATE_STOPPED && t_rec && now - t_rec > 3000) {
                twai_start();
                logf("CAN 恢复完成，重新上线");
                t_rec = 0;
            }
        }
    }
}

static void setup()
{
    can_peers_init(&peers);
    memset(peer_hb, 0, sizeof peer_hb);
    memset(peer_was, 0, sizeof peer_was);

    twai_general_config_t g =
        TWAI_GENERAL_CONFIG_DEFAULT((gpio_num_t)CAN_TX, (gpio_num_t)CAN_RX, TWAI_MODE_NORMAL);
    twai_timing_config_t t = TWAI_TIMING_CONFIG_500KBITS();
    twai_filter_config_t f = TWAI_FILTER_CONFIG_ACCEPT_ALL();

    if (twai_driver_install(&g, &t, &f) != ESP_OK) {
        logf("CAN 驱动装不上（没收发器也装得上，装不上多半是引脚被占），本积木停用");
        return;
    }
    if (twai_start() != ESP_OK) {
        logf("CAN 启动失败，本积木停用");
        twai_driver_uninstall();
        return;
    }
    ok = true;
    logf("CAN 驱动就绪：%d kbit/s，TX=GPIO%d RX=GPIO%d，本机 node %u（总线通不通看 status）",
         (int)(CAN_BITRATE / 1000), CAN_TX, CAN_RX, (unsigned)CAN_SELF);
}

static void status()
{
    if (!ok) {
        logf("CAN: 未启用");
        return;
    }
    logf("CAN: 发 %lu 收 %lu 错 %lu | 本机 node %u，state 0x%02X", (unsigned long)tx_n,
         (unsigned long)rx_n, (unsigned long)err_n, (unsigned)CAN_SELF,
         (unsigned)self_state());
    const uint32_t now = millis();
    for (uint8_t n = 1; n <= CAN_NODE_MAX; n++) {
        if (!(peers.seen & (uint8_t)(1u << n))) {
            logf("  对端 %u: 从未收到", (unsigned)n);
            continue;
        }
        logf("  对端 %u: %s，%u mV，state 0x%02X，恢复 %u 次", (unsigned)n,
             can_peer_alive(&peers, n, now, CAN_HB_TIMEOUT_MS) ? "在线" : "掉线",
             (unsigned)peer_hb[n].mv, (unsigned)peer_hb[n].state,
             (unsigned)can_peer_rejoins(&peers, n));
    }
    if (!last_rad_node) {
        logf("  最近剂量率: 未收到");
    } else {
        // 陈旧的读数比"没读数"更危险：它看起来像当前值。所以把年龄一起打出来。
        const uint32_t age = now - t_rad;
        char dose[40];
        if (!last_rad.has_dose) snprintf(dose, sizeof dose, "剂量率未知（旧帧）");
        else if (last_rad.flags & CAN_RAD_CLIP) snprintf(dose, sizeof dose, "≥655.35 µSv/h");
        else snprintf(dose, sizeof dose, "%.2f µSv/h", last_rad.dose_c / 100.0);
        logf("  最近剂量率: node %u，seq %u，%s，%lu cps，flags 0x%02X，%lu ms 前%s", (unsigned)last_rad_node,
             (unsigned)last_rad.seq, dose, (unsigned long)last_rad.cps, (unsigned)last_rad.flags,
             (unsigned long)age, age > 3000 ? "（已陈旧）" : "");
    }
}

static bool on_command(const String &cmd, String &args)
{
    (void)args;
    if (cmd == "can") {
        status();
        return true;
    }
    if (cmd == "canhb") {
        send_hb();
        logf("已发一帧心跳（node %u）", (unsigned)CAN_SELF);
        return true;
    }
    return false;
}

static void help()
{
    logf("  can                    CAN 总线状态（收发计数、对端心跳）");
    logf("  canhb                  立刻发一帧心跳");
}
}  // namespace canbus

static Module mod_can = {"can",   canbus::setup,  canbus::loop,    nullptr,
                         canbus::on_command, canbus::status, canbus::help};
