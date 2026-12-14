// u-blox M10 -> VTP/1 gps characteristic (§5).
//
// The UBX framing, the CFG-VALSET block and the PPS anchor are lifted from
// src/02_gps/main.cpp, which is where they were proven against the hardware
// on 2026-09-13. Read logs/gps-2026-09-13.md before changing any of it; the
// numbers that justify the anchor are in there. That file is local, `logs/`
// being ignored, and the decisive ones are repeated in PLAN.md.
//
// Timestamps. §5.6 says t_device is the solution epoch when the
// solution-epoch flag is set, and the instant the fix reached the device when
// it is not. NAV-PVT arrives 22.9 ms after the epoch it describes, p90 within
// 0.9 ms of that, so arrival stamping is over half an epoch late at 25 Hz and
// is the fallback, not the plan. The plan is the PPS anchor below.
//
// The clock is never disciplined. esp_timer free-runs, UTC is mapped onto it,
// and gnss_disciplined stays clear in Info.

#include <Arduino.h>
#include <string.h>

#include "vtp_gps.h"
#include "vtp_ble.h"
#include "logstream.h"
#include "pins.h"

namespace {

// ---------------------------------------------------------------------------
// Configuration, RAM layer only
// ---------------------------------------------------------------------------
// Verified key by key against a real MAX-M10S by CFG-VALGET readback,
// 2026-09-13. RAM only, so a power cycle returns the module to stock and a
// swapped module configures itself on the next boot.

struct CfgKv {
  uint32_t    key;
  uint64_t    val;
  const char* name;
};

const CfgKv kCfg[] = {
  { 0x10740002UL, 0,  "CFG-UART1OUTPROT-NMEA"        },
  { 0x10740001UL, 1,  "CFG-UART1OUTPROT-UBX"         },
  { 0x20910007UL, 1,  "CFG-MSGOUT-UBX_NAV_PVT_UART1" },
  { 0x30210001UL, 40, "CFG-RATE-MEAS"                },
  { 0x30210002UL, 1,  "CFG-RATE-NAV"                 },
  { 0x1031001FUL, 1,  "CFG-SIGNAL-GPS_ENA"           },
  { 0x10310025UL, 0,  "CFG-SIGNAL-GLO_ENA"           },
  { 0x10310021UL, 0,  "CFG-SIGNAL-GAL_ENA"           },
  { 0x10310022UL, 0,  "CFG-SIGNAL-BDS_ENA"           },
};

const uint32_t kKeyBaud   = 0x40520001UL;   // CFG-UART1-BAUDRATE, U4
// CFG-NAVSPG-DYNMODEL, E1. 4 is automotive: passenger-car dynamics, low vertical
// acceleration assumed, sanity limits 100 m/s (224 mph) horizontal, 15 m/s
// vertical and 6000 m. The module's default is 0, portable. Sent on its own
// after the main block, RAM only, so a module that refuses it still streams.
const uint32_t kKeyDynModel = 0x20110021UL;
const uint8_t  kDynAutomotive = 4;
const uint32_t kKeyMeas   = 0x30210001UL;   // CFG-RATE-MEAS, U2, ms
const uint32_t kKeyMsgout = 0x20910007UL;   // CFG-MSGOUT-UBX_NAV_PVT_UART1, U1

uint8_t key_size(uint32_t key) {
  switch ((key >> 28) & 0x7) {
    case 0x1: return 1;
    case 0x2: return 1;
    case 0x3: return 2;
    case 0x4: return 4;
    case 0x5: return 8;
    default:  return 0;
  }
}

// ---------------------------------------------------------------------------
// UBX framing
// ---------------------------------------------------------------------------

const uint8_t  UBX_SYNC1 = 0xB5, UBX_SYNC2 = 0x62;
const uint16_t RX_MAX    = 512;   // NAV-PVT is 92; MON-VER with extensions is the large one

uint8_t  g_buf[RX_MAX];
uint8_t  g_cls, g_id;
uint16_t g_len, g_have;
uint8_t  g_ck_a, g_ck_b;
int      g_state;

struct Stats {
  uint32_t epochs, sent, ck_fail, framing, nmea, oversize, unanchored;
} g_st;

void ck_add(uint8_t b) { g_ck_a += b; g_ck_b += g_ck_a; }

bool ubx_feed(uint8_t b) {
  switch (g_state) {
    case 0:
      if (b == UBX_SYNC1) { g_state = 1; }
      else { g_st.framing++; if (b == '$') g_st.nmea++; }
      return false;
    case 1:
      if (b == UBX_SYNC2) { g_state = 2; g_ck_a = 0; g_ck_b = 0; }
      else { g_st.framing += 2; g_state = (b == UBX_SYNC1) ? 1 : 0; }
      return false;
    case 2: g_cls = b; ck_add(b); g_state = 3; return false;
    case 3: g_id  = b; ck_add(b); g_state = 4; return false;
    case 4: g_len = b; ck_add(b); g_state = 5; return false;
    case 5:
      g_len |= (uint16_t)b << 8;
      ck_add(b);
      if (g_len > RX_MAX) { g_st.oversize++; g_state = 0; return false; }
      g_have = 0;
      g_state = g_len ? 6 : 7;
      return false;
    case 6:
      g_buf[g_have++] = b;
      ck_add(b);
      if (g_have >= g_len) g_state = 7;
      return false;
    case 7:
      if (b != g_ck_a) { g_st.ck_fail++; g_state = 0; return false; }
      g_state = 8;
      return false;
    case 8:
      g_state = 0;
      if (b != g_ck_b) { g_st.ck_fail++; return false; }
      return true;
    default:
      g_state = 0;
      return false;
  }
}

void ubx_send(uint8_t cls, uint8_t id, const uint8_t* p, uint16_t n) {
  uint8_t h[6] = { UBX_SYNC1, UBX_SYNC2, cls, id, (uint8_t)(n & 0xFF), (uint8_t)(n >> 8) };
  uint8_t a = 0, b = 0;
  for (int i = 2; i < 6; i++) { a += h[i]; b += a; }
  for (uint16_t i = 0; i < n; i++) { a += p[i]; b += a; }
  Serial1.write(h, 6);
  if (n) Serial1.write(p, n);
  const uint8_t ck[2] = { a, b };
  Serial1.write(ck, 2);
  Serial1.flush();
}

bool ubx_wait(uint8_t cls, uint8_t id, uint32_t timeout_ms) {
  const uint32_t t0 = millis();
  while (millis() - t0 < timeout_ms) {
    while (Serial1.available()) {
      if (ubx_feed((uint8_t)Serial1.read()) && g_cls == cls && g_id == id) return true;
    }
    vTaskDelay(1);
  }
  return false;
}

void build_and_queue(const uint8_t* p, uint64_t t_rx);

// A NAV-PVT that arrives while waiting for an ACK is still a fix: a rate
// change at runtime happens with the stream running, and dropping the epochs
// in between would put a gap in it for nothing.
bool ubx_wait_ack(uint8_t cls, uint8_t id, uint32_t timeout_ms) {
  const uint32_t t0 = millis();
  while (millis() - t0 < timeout_ms) {
    while (Serial1.available()) {
      if (!ubx_feed((uint8_t)Serial1.read())) continue;
      if (g_cls == 0x05 && g_len >= 2 && g_buf[0] == cls && g_buf[1] == id) return g_id == 0x01;
      if (g_cls == 0x01 && g_id == 0x07 && g_len >= 92) build_and_queue(g_buf, (uint64_t)esp_timer_get_time());
    }
    vTaskDelay(1);
  }
  return false;
}

bool valset(const CfgKv* kv, size_t n) {
  uint8_t p[256];
  size_t  o = 0;
  p[o++] = 0x00;   // version
  p[o++] = 0x01;   // layers: RAM
  p[o++] = 0x00;
  p[o++] = 0x00;
  for (size_t i = 0; i < n; i++) {
    const uint8_t sz = key_size(kv[i].key);
    if (sz == 0 || o + 4 + sz > sizeof(p)) return false;
    p[o++] = (uint8_t)(kv[i].key);
    p[o++] = (uint8_t)(kv[i].key >> 8);
    p[o++] = (uint8_t)(kv[i].key >> 16);
    p[o++] = (uint8_t)(kv[i].key >> 24);
    for (uint8_t b = 0; b < sz; b++) p[o++] = (uint8_t)(kv[i].val >> (8 * b));
  }
  ubx_send(0x06, 0x8A, p, (uint16_t)o);
  return ubx_wait_ack(0x06, 0x8A, 1500);
}

// ---------------------------------------------------------------------------
// PPS anchor
// ---------------------------------------------------------------------------
// The edge is the top of a GPS second and does not say which second. The
// first epoch after it does: its iTOW floored to 1000 ms. From that pair,
// every epoch has a true device time of edge + (iTOW - anchor_itow), which
// is what goes in t_device with the solution-epoch flag set.
//
// Measured over 2000 epochs on 2026-09-13: never once unanchored, and the
// latency it exposes is 22.9 ms median with p90 at 23.8.

volatile uint64_t g_pps_us;
volatile uint32_t g_pps_count;
uint64_t          g_pps_prev_us;   // the last edge of any kind, ISR only

// Only an edge one second after the previous one is a pulse. With PPS unwired
// or a module that has none (GPS_ON_GROVE), ignition noise lands edges on the
// pin at random, and each one used to become an anchor that stamped fixes as
// solution-epoch times up to hundreds of ms out. A real pulse train passes
// from its second edge on; a noise edge costs at most the next real one.
constexpr uint64_t PPS_PERIOD_US    = 1000000;
constexpr uint64_t PPS_TOLERANCE_US = 10000;

void IRAM_ATTR pps_isr() {
  const uint64_t now = (uint64_t)esp_timer_get_time();
  const uint64_t gap = now - g_pps_prev_us;
  g_pps_prev_us = now;
  if (gap < PPS_PERIOD_US - PPS_TOLERANCE_US || gap > PPS_PERIOD_US + PPS_TOLERANCE_US) return;
  g_pps_us = now;
  g_pps_count++;
}

uint64_t g_anchor_us;
uint32_t g_anchor_itow;
uint32_t g_anchor_seen;
bool     g_anchor_valid;
double   g_last_latency_ms;

// Device time of the epoch itself, or 0 when there is no usable anchor and
// the caller must fall back to arrival.
uint64_t epoch_time_us(uint32_t iTOW, uint64_t t_rx) {
  const uint32_t count = g_pps_count;
  const uint64_t edge  = g_pps_us;

  if (count != g_anchor_seen && t_rx > edge) {
    g_anchor_seen  = count;
    g_anchor_us    = edge;
    g_anchor_itow  = (iTOW / 1000) * 1000;
    g_anchor_valid = true;
  }
  if (!g_anchor_valid || iTOW < g_anchor_itow) return 0;

  const uint32_t dt_ms = iTOW - g_anchor_itow;
  if (dt_ms >= 2000) { g_anchor_valid = false; return 0; }   // the pulse stopped

  const uint64_t t = g_anchor_us + (uint64_t)dt_ms * 1000;
  if (t > t_rx) return 0;            // an anchor that puts the epoch after its own arrival is wrong
  g_last_latency_ms = (double)(t_rx - t) / 1000.0;
  return t;
}

// ---------------------------------------------------------------------------
// NAV-PVT
// ---------------------------------------------------------------------------

inline uint16_t u16(const uint8_t* p, int o) { return (uint16_t)p[o] | ((uint16_t)p[o + 1] << 8); }

inline uint32_t u32(const uint8_t* p, int o) {
  return (uint32_t)p[o] | ((uint32_t)p[o + 1] << 8) |
         ((uint32_t)p[o + 2] << 16) | ((uint32_t)p[o + 3] << 24);
}

inline int32_t i32(const uint8_t* p, int o) { return (int32_t)u32(p, o); }

// Days from 1970-01-01 for a civil date. Howard Hinnant's days_from_civil,
// which is exact over the whole range and has no table.
int64_t days_from_civil(int y, unsigned m, unsigned d) {
  y -= m <= 2;
  const int64_t era = (y >= 0 ? y : y - 399) / 400;
  const unsigned yoe = (unsigned)(y - era * 400);
  const unsigned doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
  const unsigned doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
  return era * 146097 + (int64_t)doe - 719468;
}

// Below this the module still reports head_mot and it is noise: the rig sat
// still on a windowsill on 2026-09-13 and the heading wandered between 129
// and 274 degrees. §5.1 says a field whose validity bit is clear is absent,
// and absent is the honest answer for a heading of motion with no motion.
const int32_t HEAD_MOT_MIN_MM_S = 500;   // 1.8 km/h

uint16_t g_rate_hz = 25;
uint8_t  g_fix_type, g_num_sv;
volatile bool g_fix_ok = false;
volatile uint32_t g_last_epoch_ms = 0;

// Ground speed off the last fix with a position, for vtp_gps_moving(). Written
// here, read by IMU_ZERO on the host task; single aligned words, so no lock.
volatile int32_t  g_speed_mm_s = 0;
volatile uint32_t g_speed_at_ms = 0;     // 0 until the first such fix

// One fix, encoded and ready for the radio.
struct Pending {
  uint8_t bytes[VTP_GPS_FIX_SIZE];
  size_t  len;
};

// A fix waits on the radio rather than dying on it, same rule as CAN (§6.3),
// but the depth is small on purpose: at 25 Hz a fix more than a few epochs
// old is of no use to a HUD, and the position it describes has moved.
const int RING_N = 8;

Pending  g_ring[RING_N];
int      g_head, g_tail, g_held;

void build_and_queue(const uint8_t* p, uint64_t t_rx) {
  const uint32_t iTOW    = u32(p, 0);
  const uint8_t  valid   = p[11];
  const int32_t  nano    = i32(p, 16);
  const uint8_t  fixType = p[20];
  const uint8_t  flags   = p[21];
  const uint8_t  numSV   = p[23];
  const int32_t  gSpeed  = i32(p, 60);
  const int32_t  headRaw = i32(p, 64);

  g_st.epochs++;
  g_fix_type = fixType;
  g_num_sv   = numSV;

  const bool ok = (flags & 0x01) != 0;   // gnssFixOK

  vtp_gps_fix_t f;
  memset(&f, 0, sizeof f);

  const uint64_t t_epoch = epoch_time_us(iTOW, t_rx);
  if (t_epoch) {
    f.t_device  = t_epoch;
    f.fix_flags = VTP_FIX_FLAGS_SOLUTION_EPOCH;
  } else {
    f.t_device = t_rx;      // §5.6: no flag, so a client reads this as arrival
    g_st.unanchored++;
  }

  // carrSoln, bits 6-7 of flags. An M10 has no RTK and will report 0; the
  // mapping is here so a part that does cannot silently report nothing.
  if (flags & 0x02) f.fix_flags |= VTP_FIX_FLAGS_DIFFERENTIAL;
  switch ((flags >> 6) & 0x3) {
    case 1: f.fix_flags |= VTP_FIX_FLAGS_RTK_FLOAT; break;
    case 2: f.fix_flags |= VTP_FIX_FLAGS_RTK_FIXED; break;
    default: break;
  }

  f.fix_type = fixType;     // the UBX enum and VTP's agree value for value
  // §5.2 (VTP 57b08f7): num_sv counts the satellites in the solution fix_type
  // names, so it rides on every solution, time-only included, and never on
  // none. p_dop describes a position, so it goes on below with the position bit.
  if (fixType != VTP_FIX_TYPE_NONE) {
    f.num_sv    = numSV;
    f.validity |= VTP_GPS_VALIDITY_NUM_SV;
  }

  // 2D, 3D and GNSS+DR carry a position. 5 is time only (§5.2), and passing
  // `fixType >= 2` put the position and velocity bits on it.
  const bool has_pos = ok && (fixType == 2 || fixType == 3 || fixType == 4);
  const bool has_alt = ok && (fixType == 3 || fixType == 4);
  g_fix_ok = has_pos;
  g_last_epoch_ms = millis();

  if (has_pos) {
    g_speed_mm_s  = gSpeed;
    g_speed_at_ms = millis();

    f.lat = i32(p, 28);
    f.lon = i32(p, 24);
    f.validity |= VTP_GPS_VALIDITY_POSITION;

    f.p_dop = u16(p, 76);
    f.validity |= VTP_GPS_VALIDITY_P_DOP;

    f.vel_n = i32(p, 48);
    f.vel_e = i32(p, 52);
    f.vel_d = i32(p, 56);
    f.validity |= VTP_GPS_VALIDITY_VELOCITY;

    f.h_acc = u32(p, 40);
    f.s_acc = u32(p, 68);
    f.validity |= VTP_GPS_VALIDITY_H_ACC | VTP_GPS_VALIDITY_S_ACC;

    if (gSpeed >= HEAD_MOT_MIN_MM_S) {
      // UBX is -180..180 in 1e-5 deg, VTP is 0..360. A client rejects a fix
      // outside that range as a device defect, so the wrap is not optional.
      f.head_mot = headRaw < 0 ? headRaw + 36000000 : headRaw;
      f.validity |= VTP_GPS_VALIDITY_HEAD_MOT;
    }
  }

  if (has_alt) {
    f.alt_msl       = i32(p, 36);
    f.alt_ellipsoid = i32(p, 32);
    f.v_acc         = u32(p, 44);
    f.validity |= VTP_GPS_VALIDITY_ALT_MSL | VTP_GPS_VALIDITY_ALT_ELLIPSOID |
                  VTP_GPS_VALIDITY_V_ACC;
  }

  // validDate | validTime, and fullyResolved for the second bit.
  if ((valid & 0x03) == 0x03) {
    const int64_t days = days_from_civil((int)u16(p, 4), p[6], p[7]);
    const int64_t secs = days * 86400 + (int64_t)p[8] * 3600 + (int64_t)p[9] * 60 + (int64_t)p[10];
    f.t_utc = secs * 1000 + nano / 1000000;
    f.validity |= VTP_GPS_VALIDITY_T_UTC;
    if (valid & 0x04) f.validity |= VTP_GPS_VALIDITY_T_UTC_RESOLVED;
  }

  // Rate 0 is stopped here, not only in the module: a module that refused
  // to turn NAV-PVT off still sends it, and none of it may go out (§9.6).
  VtpStream& s = g_dev.gps;
  if (g_rate_hz != 0 && g_dev.connected && logStreamOn()) {
    // The log stream (b9): the fix as its VTP/1 notification, seq and dropped stamped now,
    // since a record goes in the order it was made.
    f.seq = s.seq;
    f.dropped = (uint16_t)s.take_dropped();
    f.ext_count = 0;
    uint8_t buf[sizeof g_ring[0].bytes];
    const int n = vtp_encode_gps_fix(&f, nullptr, 0, buf, sizeof buf);
    if (n < 0) { Serial.println("[gps] encoder refused a fix"); return; }
    logStreamRecord(LOG_REC_VTP_GPS, (uint32_t)(vtp_now_us() / 1000ULL), buf, (uint16_t)n);
    s.seq++;
    s.total_tx++;
    s.tx_window++;
    g_st.sent++;
    return;
  }
  if (g_rate_hz == 0 || !g_dev.connected || !s.subscribed) return;

  f.seq     = s.seq;
  f.dropped = 0;      // filled at send: a fix that waits may yet be dropped
  f.ext_count = 0;

  Pending& slot = g_ring[g_head];
  const int n = vtp_encode_gps_fix(&f, nullptr, 0, slot.bytes, sizeof slot.bytes);
  if (n < 0) {
    Serial.println("[gps] encoder refused a fix");
    return;
  }
  slot.len = (size_t)n;
  g_head = (g_head + 1) % RING_N;
  if (g_held == RING_N) {
    g_tail = (g_tail + 1) % RING_N;   // oldest goes; the newest fix is the useful one
    s.add_dropped(1);
  } else {
    g_held++;
  }
}

// seq and dropped are written into the buffer at send time, not at build
// time: a fix that waited may have had others dropped behind it, and §8.2
// wants seq to be the order it went out in.
void stamp(Pending& s, uint16_t seq, uint16_t dropped) {
  s.bytes[VTP_GPS_FIX_OFF_SEQ]         = (uint8_t)(seq & 0xFF);
  s.bytes[VTP_GPS_FIX_OFF_SEQ + 1]     = (uint8_t)(seq >> 8);
  s.bytes[VTP_GPS_FIX_OFF_DROPPED]     = (uint8_t)(dropped & 0xFF);
  s.bytes[VTP_GPS_FIX_OFF_DROPPED + 1] = (uint8_t)(dropped >> 8);
}

void pump() {
  VtpStream& s = g_dev.gps;
  if (s.apply_reset()) { g_head = g_tail = g_held = 0; }

  while (g_held) {
    if (!g_dev.connected || !s.subscribed) {
      // Notifications off on a live link: these fixes were accepted, so they
      // count (§8.3). After a disconnect the new connection's reset clears it.
      if (g_dev.connected) s.add_dropped((uint32_t)g_held);
      g_head = g_tail = g_held = 0;
      return;
    }

    Pending& p = g_ring[g_tail];
    const uint16_t dropped = s.take_dropped();
    stamp(p, s.seq, dropped);
    if (!vtp_stream_send(s, p.bytes, p.len)) {
      s.put_back_dropped(dropped);   // the fix itself keeps its place
      return;
    }
    g_tail = (g_tail + 1) % RING_N;
    g_held--;
    g_st.sent++;
  }
}

// ---------------------------------------------------------------------------
// Bring-up and the task
// ---------------------------------------------------------------------------

const uint32_t kBauds[] = { 115200, 38400, 9600 };
const uint32_t kGpsProbeUntilMs = 12000;   // boot probe keeps trying until this uptime

bool mon_ver(char* sw, size_t cap) {
  ubx_send(0x0A, 0x04, nullptr, 0);
  if (!ubx_wait(0x0A, 0x04, 1200)) return false;
  if (g_len < 40) return false;
  snprintf(sw, cap, "%.30s", (const char*)&g_buf[0]);
  return true;
}

// The M10's "high performance" update rates (25 Hz on one constellation, where
// the default CPU clock is specified to 18 Hz at a 98 % fix rate) need the high
// CPU clock, and that is set only in the module's one-time-programmable memory:
// permanent, 18 of its 64 bytes, not revertible (integration manual UBX-20053088
// R05, 2.1.7). This firmware never writes it. It only reads the four clock items
// back with the manual's own CFG-VALGET, so the console says which clock the
// fitted module has. 1 high, 0 default, -1 no answer.
int cpu_clock_high() {
  static const uint8_t q[] = { 0x00, 0x04, 0x00, 0x00,
                               0x01, 0x00, 0xA4, 0x40, 0x03, 0x00, 0xA4, 0x40,
                               0x05, 0x00, 0xA4, 0x40, 0x0A, 0x00, 0xA4, 0x40 };
  // key, value with the high clock programmed (manual, step 5)
  static const uint32_t want[][2] = { { 0x40A40001UL, 0x0B71B000UL }, { 0x40A40003UL, 0x0B71B000UL },
                                      { 0x40A40005UL, 0x0B71B000UL }, { 0x40A4000AUL, 0x05B8D800UL } };
  ubx_send(0x06, 0x8B, q, sizeof q);
  const uint32_t t0 = millis();
  while (millis() - t0 < 1500) {
    while (Serial1.available()) {
      if (!ubx_feed((uint8_t)Serial1.read())) continue;
      if (g_cls == 0x05 && g_id == 0x00 && g_len >= 2 && g_buf[0] == 0x06 && g_buf[1] == 0x8B) return 0;   // NAK: nothing stored
      if (g_cls != 0x06 || g_id != 0x8B) continue;
      size_t found = 0;
      for (size_t o = 4; o + 8 <= g_len; o += 8) {
        const uint32_t key = (uint32_t)g_buf[o] | (uint32_t)g_buf[o + 1] << 8 | (uint32_t)g_buf[o + 2] << 16 | (uint32_t)g_buf[o + 3] << 24;
        const uint32_t val = (uint32_t)g_buf[o + 4] | (uint32_t)g_buf[o + 5] << 8 | (uint32_t)g_buf[o + 6] << 16 | (uint32_t)g_buf[o + 7] << 24;
        for (size_t k = 0; k < 4; k++) if (key == want[k][0] && val == want[k][1]) found++;
      }
      return found == 4 ? 1 : 0;
    }
    vTaskDelay(1);
  }
  return -1;
}

uint32_t probe(char* sw, size_t cap) {
  for (size_t i = 0; i < sizeof(kBauds) / sizeof(kBauds[0]); i++) {
    Serial1.end();
    Serial1.begin(kBauds[i], SERIAL_8N1, PIN_GPS_RX, PIN_GPS_TX);
    vTaskDelay(pdMS_TO_TICKS(150));
    while (Serial1.available()) Serial1.read();
    g_state = 0;
    if (mon_ver(sw, cap)) return kBauds[i];
  }
  return 0;
}

TaskHandle_t g_task;

// GPS_SET_RATE, parked for gps_task. The request arrives on the NimBLE host
// task, and running valset() there meant two tasks reading Serial1 through one
// parser: gps_task ate the ACK, the host task timed out after 1.5 s and left
// g_rate_hz wrong, and the parser state was shared by both. Control owes the
// response until gps_task answers it, so there is never a second one waiting.
portMUX_TYPE g_req_mux = portMUX_INITIALIZER_UNLOCKED;
bool         g_req_pending = false;
uint16_t     g_req_hz = 0;
uint32_t     g_req_ticket = 0;

// Fixes queued at the old rate. Whatever the radio takes now goes out ahead of
// the ok, which §9.6 allows; the rest may not follow it, and they were
// accepted, so they count (§8.3).
void retire_backlog() {
  pump();
  if (g_held) g_dev.gps.add_dropped((uint32_t)g_held);
  g_head = g_tail = g_held = 0;
}

// The Control status for a rate request, returned once it is in effect.
uint8_t apply_rate(uint16_t hz) {
  if (hz == g_rate_hz) return VTP_STATUS_OK;   // §9.6: changes nothing, the PPS anchor included

  if (hz == 0) {
    // Stopped by build_and_queue() at rate 0 whatever the module does, so a
    // refusal here costs UART bandwidth and nothing a client can see.
    g_rate_hz = 0;
    g_dev.gps_rate_hz = 0;
    retire_backlog();
    const CfgKv off = { kKeyMsgout, 0, "CFG-MSGOUT-UBX_NAV_PVT_UART1" };
    if (!valset(&off, 1)) Serial.println("[gps] the module refused to stop NAV-PVT; stopped here instead");
    return VTP_STATUS_OK;
  }
  const CfgKv on[2] = {
    { kKeyMsgout, 1,          "CFG-MSGOUT-UBX_NAV_PVT_UART1" },
    { kKeyMeas,   1000u / hz, "CFG-RATE-MEAS"                },
  };
  if (!valset(on, 2)) {
    // Not adopted, and ok would say it was (§9.6). The old rate stands. The
    // status set has no "device failed", and bad_params is the one that tells
    // the client this rate did not happen.
    Serial.printf("[gps] the module refused %u Hz; still %u Hz\n", hz, g_rate_hz);
    return VTP_STATUS_BAD_PARAMS;
  }
  g_rate_hz = hz;
  g_dev.gps_rate_hz = hz;
  g_anchor_valid = false;   // the cadence changed; re-anchor on the next pulse
  retire_backlog();         // including what arrived during the ACK wait
  return VTP_STATUS_OK;
}

void gps_task(void*) {
  for (;;) {
    bool     req = false;
    uint16_t hz = 0;
    uint32_t ticket = 0;
    portENTER_CRITICAL(&g_req_mux);
    if (g_req_pending) {
      req = true;
      hz = g_req_hz;
      ticket = g_req_ticket;
      g_req_pending = false;
    }
    portEXIT_CRITICAL(&g_req_mux);
    if (req) vtp_ctrl_complete(ticket, apply_rate(hz));

    bool any = false;
    while (Serial1.available()) {
      if (!ubx_feed((uint8_t)Serial1.read())) continue;
      const uint64_t t_rx = (uint64_t)esp_timer_get_time();
      if (g_cls == 0x01 && g_id == 0x07 && g_len >= 92) { build_and_queue(g_buf, t_rx); any = true; }
    }
    pump();
    vTaskDelay(any ? 1 : pdMS_TO_TICKS(4));
  }
}

// One attempt at finding the module and giving it the configuration. True with
// Serial1 at the live baud and NAV-PVT arriving at 25 Hz. False changes nothing
// the next attempt depends on: every step starts from the probe again. `quiet`
// drops the "nothing answered" line, which a rig with no module would print for ever.
bool bring_up(bool quiet) {
  char sw[40] = { 0 };
  const uint32_t baud = probe(sw, sizeof sw);
  if (!baud) {
    if (!quiet) Serial.printf("[gps] nothing answered UBX on G%d/G%d (%lu ms after boot)\n",
                              PIN_GPS_TX, PIN_GPS_RX, (unsigned long)millis());
    return false;
  }
  Serial.printf("[gps] %s at %lu, %lu ms after boot\n", sw, (unsigned long)baud, (unsigned long)millis());
  if (!strstr(sw, "SPG")) {
    Serial.println("[gps] WARNING: not an SPG build. A real M10 reports SPG 5.x.");
  }

  // The capability goes on only once the module has taken the configuration.
  // One that refuses it twice is in a state Info cannot describe, so GPS stays
  // off for this attempt rather than advertise a 25 Hz it may not send.
  const size_t n_cfg = sizeof(kCfg) / sizeof(kCfg[0]);
  if (!valset(kCfg, n_cfg) && !valset(kCfg, n_cfg)) {
    Serial.println("[gps] CFG-VALSET refused twice; the module is in an unknown state.");
    return false;
  }

  uint32_t live_baud = baud;
  if (baud != GPS_BAUD) {
    // The ACK comes back at the old rate. Whatever it says, MON-VER at the new
    // rate is what proves the move, and a module left at the old rate is
    // found there again instead of being lost behind a port that moved alone.
    const CfgKv b = { kKeyBaud, GPS_BAUD, "CFG-UART1-BAUDRATE" };
    if (!valset(&b, 1)) Serial.println("[gps] baud change not acknowledged; checking both rates");
    vTaskDelay(pdMS_TO_TICKS(150));
    Serial1.updateBaudRate(GPS_BAUD);
    vTaskDelay(pdMS_TO_TICKS(150));
    g_state = 0;
    live_baud = GPS_BAUD;
    if (!mon_ver(sw, sizeof sw)) {
      Serial1.updateBaudRate(baud);
      vTaskDelay(pdMS_TO_TICKS(150));
      g_state = 0;
      live_baud = mon_ver(sw, sizeof sw) ? baud : 0;
    }
  }
  // NAV-PVT is 100 bytes on the wire, so 25 Hz is 25 kbit/s: 38400 carries
  // it, 9600 would drop most epochs while Info claimed all of them.
  if (live_baud < 38400) {
    if (live_baud) Serial.printf("[gps] module stuck at %lu, too slow for 25 Hz.\n", (unsigned long)live_baud);
    else Serial.println("[gps] module lost after the baud change.");
    return false;
  }
  if (live_baud != GPS_BAUD) Serial.printf("[gps] staying at %lu\n", (unsigned long)live_baud);

  // Automotive dynamic model. Not fatal: the stream is already configured.
  const CfgKv dyn = { kKeyDynModel, kDynAutomotive, "CFG-NAVSPG-DYNMODEL" };
  if (valset(&dyn, 1)) Serial.println("[gps] dynamic model: automotive");
  else Serial.println("[gps] dynamic model: the module refused automotive; staying on its default (portable)");

  switch (cpu_clock_high()) {
    case 1:  Serial.println("[gps] CPU clock: high. 25 Hz on one constellation is inside the data sheet."); break;
    case 0:  Serial.println("[gps] CPU clock: default. The data sheet gives 18 Hz at a 98 % fix rate on one constellation; "
                            "25 Hz is past that. The high clock is a one-time OTP setting this firmware does not write."); break;
    default: Serial.println("[gps] CPU clock: no answer to the readback."); break;
  }
  return true;
}

// The module is configured: the capability, the rates, the pulse and the read task.
// Once, from setup() or from retry_task; nothing else reads Serial1 after this.
void go_live() {
  attachInterrupt(digitalPinToInterrupt(PIN_GPS_PPS), pps_isr, RISING);
  g_rate_hz = 25;
  g_dev.gps_rate_hz     = g_rate_hz;
  g_dev.gps_max_rate_hz = 25;   // the M10 ceiling, and only on one constellation
  g_dev.caps |= VTP_CAPABILITIES_GPS;

  xTaskCreatePinnedToCore(gps_task, "vtp_gps", 4096, nullptr, 5, &g_task, 1);
  Serial.printf("[gps] %u Hz, TX G%d RX G%d PPS G%d\n",
                g_rate_hz, PIN_GPS_TX, PIN_GPS_RX, PIN_GPS_PPS);
}

// b13: the boot attempts all failed. Every 3 s for the first two minutes, which is
// where a module still starting after a supply dip turns up, then every 15 s so a
// rig with no module costs next to nothing. A client that connected meanwhile read
// an Info without gps, so it is dropped once and reads the new one on reconnect.
void retry_task(void*) {
  uint32_t tries = 0;
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(tries < 40 ? 3000 : 15000));
    tries++;
    if (!bring_up(tries % 20 != 1)) continue;
    go_live();
    Serial.printf("[gps] up on background try %lu, %lu ms after boot\n",
                  (unsigned long)tries, (unsigned long)millis());
    vtp_ble_caps_changed();
    vTaskDelete(nullptr);
  }
}

}  // namespace

// ---------------------------------------------------------------------------

void vtp_gps_begin() {
  memset(&g_st, 0, sizeof g_st);

  // Pulled down so an unwired pin sits low instead of floating. The M10's
  // timepulse is a push-pull output, so the pull costs a wired one nothing.
  pinMode(PIN_GPS_PPS, INPUT_PULLDOWN);

  // Keep asking until 12 s after boot, not one pass (BUG-278 in TrackEncoder): at VIR on
  // 2026-11-28 the Atom rebooted as the car cranked, one pass (about 4 s over the three
  // bauds) found nothing, and a whole session ran without GPS. The module shares the
  // supply, so after a dip it can still be starting. This runs before vtp_ble_begin(),
  // so a rig with no module at all advertises about 8 s later than it used to.
  int pass = 0;
  bool up = false;
  do {
    pass++;
    up = bring_up(pass > 1);
  } while (!up && millis() < kGpsProbeUntilMs);
  if (up) {
    go_live();
    return;
  }

  // b13. At VIR on 2026-12-12 the supply went, the Atom came back up on it about 3 s
  // later and was advertising within 6 s: the module had answered, a later step failed,
  // and b12 left GPS off until the next reboot, which was after the session. So a
  // failed boot is no longer final. Bluetooth starts without the gps bit and this
  // keeps trying.
  Serial.printf("[gps] not up after %d passes (%lu ms). Starting without it and trying again in the background.\n",
                pass, (unsigned long)millis());
  xTaskCreatePinnedToCore(retry_task, "vtp_gps_retry", 4096, nullptr, 2, nullptr, 1);
}

// CFG-RATE-MEAS is a period in whole milliseconds, so a rate is supported
// when it divides 1000 and is inside the M10's ceiling.
bool vtp_gps_rate_supported(uint16_t hz) {
  return hz && hz <= 25 && (1000 % hz) == 0;
}

// Applied by gps_task within a few ms, or 1.5 s at worst waiting on the ACK.
// Info reports the rate in effect, and the ok is only sent once it is (§9.6).
void vtp_gps_request_rate(uint16_t hz, uint32_t ticket) {
  portENTER_CRITICAL(&g_req_mux);
  g_req_hz = hz;
  g_req_ticket = ticket;
  g_req_pending = true;
  portEXIT_CRITICAL(&g_req_mux);
}

// 1.8 km/h, the same floor heading uses: below it, speed at rest is noise.
// A fix older than 1.5 s is not current, which is "don't know".
bool vtp_gps_moving() {
  const uint32_t at = g_speed_at_ms;
  if (at == 0 || millis() - at > 1500) return false;
  return g_speed_mm_s >= HEAD_MOT_MIN_MM_S;
}

void vtp_gps_get_stats(VtpGpsStats* o) {
  o->epochs     = g_st.epochs;
  o->sent       = g_st.sent;
  o->dropped    = g_dev.gps.total_dropped;
  o->ck_fail    = g_st.ck_fail;
  o->framing    = g_st.framing;
  o->nmea       = g_st.nmea;
  o->oversize   = g_st.oversize;
  o->pps        = g_pps_count;
  o->unanchored = g_st.unanchored;
  o->latency_ms = g_last_latency_ms;
  o->rate_hz    = g_rate_hz;
  o->fix_type   = g_fix_type;
  o->num_sv     = g_num_sv;
  o->present    = (g_dev.caps & VTP_CAPABILITIES_GPS) != 0;
  o->fix_ok     = g_fix_ok;
  o->epoch_age_ms = millis() - g_last_epoch_ms;
}
