// TWAI listen-only -> VTP/1 CAN stream (§6) with the subscription table (§9.1).
//
// Listen-only because the install is receive-only off a bus the car already
// terminates at both ends (rig README §6, T5): this node never acknowledges,
// never sends an error frame, never terminates. On the bench that means two
// talkers, not one.
//
// Timestamps. §6.7 wants end-of-frame bus arrival; the TWAI controller has no
// hardware timestamp, so a frame is stamped when the receive task takes it
// from the driver queue. The error is ISR-to-task latency plus whatever the
// task was doing (a flush is the worst case, a few hundred microseconds).
// Measure it in the bench verdict and write the number down.
//
// Buffering. Received frames go into a ring and stay there until the radio
// takes them, because a refused notification means BLE is stalled for a few
// connection intervals, not that the data is worthless. Only when the ring
// itself fills is anything discarded, oldest first, and that is the one
// condition the shedding flag reports (§6.3). The receive task owns the ring
// end to end, so it needs no lock; the subscription table is shared with the
// control plane and does.

#include "vtp_can.h"
#include "vtp_ble.h"
#include "vtp_shift.h"
#include "logstream.h"
#include "pins.h"

#include "driver/twai.h"
#include <Preferences.h>
#include <string.h>

namespace {

constexpr uint32_t ID_BITS = 0x3FFFFFFFu;   // arbitration id + the format bit (§9.1)
constexpr int      MAX_BATCH = 16;
constexpr uint64_t DT_WINDOW_US = 650000;   // §6.1: dt is u16 x 10 us

struct Sub {
  bool     used;
  uint32_t id, mask;
  uint8_t  mode;
  uint16_t arg;
  uint32_t order;
};

// Periodic-mode state, per (subscription, identifier) pair (§6.8)
struct PState {
  bool     used;
  uint8_t  sub;
  uint32_t id;
  uint64_t next_us;
};

struct Frame {
  uint64_t t;
  uint32_t id29;
  uint8_t  rtr;
  uint8_t  len;
  uint8_t  data[8];
};

Sub      g_subs[VTP_CAN_SLOTS];
PState   g_ps[VTP_CAN_PSTATE];
uint32_t g_order = 0;
portMUX_TYPE g_mux = portMUX_INITIALIZER_UNLOCKED;

bool         g_driver_ok = false;
TaskHandle_t g_task = nullptr;

// Bus speed (opcode 0x06). The build's VTP_CAN_BITRATE_KBPS is only the
// first-boot default; a client sets the car's rate and NVS keeps it, so moving
// the logger from the R53 (500 kbit/s) to a Haltech (1 Mbit/s) is a setting,
// not a reflash. can_task does the change: it owns twai_receive, so stopping
// and reinstalling the driver there cannot race a receive in flight.
uint16_t     g_kbps = VTP_CAN_BITRATE_KBPS;
portMUX_TYPE g_rate_mux = portMUX_INITIALIZER_UNLOCKED;
bool         g_rate_pending = false;   // under g_rate_mux
uint16_t     g_rate_req = 0;           // under g_rate_mux
uint32_t     g_rate_ticket = 0;        // under g_rate_mux
bool         g_rate_save = false;     // under g_rate_mux: loop() persists it
uint16_t     g_rate_save_kbps = 0;     // under g_rate_mux

// The ring (§6.3). Written and read only by can_task.
Frame    g_ring[VTP_CAN_RING];
uint16_t g_head = 0;          // next slot to write
uint16_t g_tail = 0;          // oldest frame not yet handed to the transport
uint16_t g_held = 0;          // frames in the ring
bool     g_shed = false;      // the ring overflowed since the last notification went out
uint32_t g_ring_max = 0;      // high-water mark of g_held, for the console

uint8_t  g_tx[VTP_CAN_HEADER_SIZE + MAX_BATCH * (VTP_CAN_RECORD_SIZE + 8)];

struct {
  uint32_t rx, fwd, batches, bus_err, err_pass, bus_off, rx_missed, rx_overrun, arb_lost;
  bool bus_ok;
} g_st;

// ---- table ----------------------------------------------------------------

bool any_subscription() {
  bool any = false;
  portENTER_CRITICAL(&g_mux);
  for (int i = 0; i < VTP_CAN_SLOTS && !any; i++) any = g_subs[i].used;
  portEXIT_CRITICAL(&g_mux);
  return any;
}

int find_sub(uint32_t id, uint32_t mask) {
  for (int i = 0; i < VTP_CAN_SLOTS; i++)
    if (g_subs[i].used && g_subs[i].id == id && g_subs[i].mask == mask) return i;
  return -1;
}

// §9.2: the most specific match, then the earliest installed.
int governing(uint32_t id29) {
  int best = -1, best_bits = -1;
  uint32_t best_order = 0;
  for (int i = 0; i < VTP_CAN_SLOTS; i++) {
    const Sub& s = g_subs[i];
    if (!s.used) continue;
    if (((id29 ^ s.id) & s.mask) != 0) continue;
    const int bits = __builtin_popcount(s.mask);
    if (bits > best_bits || (bits == best_bits && s.order < best_order)) {
      best = i; best_bits = bits; best_order = s.order;
    }
  }
  return best;
}

void clear_pstate_for(int sub) {
  for (int j = 0; j < VTP_CAN_PSTATE; j++)
    if (g_ps[j].used && g_ps[j].sub == sub) g_ps[j].used = false;
}

// Decides whether a frame is forwarded. Runs inside g_mux. `shed` is set
// when the frame was accepted and could not be scheduled (§6.8).
bool select_frame(uint32_t id29, uint64_t now, bool* shed) {
  const int g = governing(id29);
  if (g < 0) return false;                       // matched nothing: never accepted (§8.3)
  const Sub& s = g_subs[g];
  if (s.mode == VTP_SUB_MODE_EVERY_FRAME) return true;

  const uint64_t interval = (uint64_t)s.arg * 1000;
  int free = -1;
  for (int j = 0; j < VTP_CAN_PSTATE; j++) {
    PState& p = g_ps[j];
    if (!p.used) { if (free < 0) free = j; continue; }
    if (p.sub == g && p.id == id29) {
      if (now >= p.next_us) { p.next_us = now + interval; return true; }
      return false;                              // filtered as instructed: not a drop
    }
  }
  if (free < 0) {
    // Bound reached: reclaim state whose subscription no longer governs its
    // identifier before shedding anything (§6.8).
    for (int j = 0; j < VTP_CAN_PSTATE; j++)
      if (governing(g_ps[j].id) != (int)g_ps[j].sub) { free = j; break; }
  }
  if (free < 0) { *shed = true; return false; }
  g_ps[free].used = true;
  g_ps[free].sub = (uint8_t)g;
  g_ps[free].id = id29;
  g_ps[free].next_us = now + interval;
  return true;                                   // the first matching frame is always forwarded (§6.8)
}

// ---- the ring ---------------------------------------------------------------

inline uint16_t ring_next(uint16_t i) { return (uint16_t)((i + 1) % VTP_CAN_RING); }

// Discards the oldest frame to make room. §8.3: it was accepted by the
// subscription table and then thrown away, so it counts in `dropped`, and it
// is the one thing §6.3 calls shedding.
void ring_evict_oldest() {
  g_tail = ring_next(g_tail);
  g_held--;
  g_dev.can.add_dropped(1);
  g_shed = true;
}

void ring_push(uint64_t t, uint32_t id29, bool rtr, uint8_t len, const uint8_t* data) {
  if (g_held == VTP_CAN_RING) ring_evict_oldest();
  Frame& f = g_ring[g_head];
  f.t = t;
  f.id29 = id29;
  f.rtr = rtr ? 1 : 0;
  f.len = len > 8 ? 8 : len;
  memcpy(f.data, data, 8);
  g_head = ring_next(g_head);
  g_held++;
  if (g_held > g_ring_max) g_ring_max = g_held;
}

// Throws the whole ring away, for the window between a subscription being
// installed and the client enabling the CCCD. Frames matched a subscription
// and have nowhere to go, which is a drop, not a filter.
void ring_discard_all() {
  if (!g_held) return;
  g_dev.can.add_dropped(g_held);
  g_shed = true;
  g_tail = g_head;
  g_held = 0;
}

// ---- batching ---------------------------------------------------------------

// Sized for the worst case, an 8-byte payload on every record.
size_t batch_cap() {
  const size_t p = vtp_payload_cap();
  if (p < VTP_CAN_HEADER_SIZE + VTP_CAN_RECORD_SIZE + 8) return 0;
  const size_t c = (p - VTP_CAN_HEADER_SIZE) / (VTP_CAN_RECORD_SIZE + 8);
  return c > (size_t)MAX_BATCH ? (size_t)MAX_BATCH : c;
}

// Builds one notification from the tail of the ring and hands it to the
// transport. Frames leave the ring only when the transport takes them, so a
// refused notification costs latency and nothing else. Returns true when
// something went out, which is also "there may be more, call me again".
bool try_send() {
  if (!g_held) return false;

  VtpStream& s = g_dev.can;
  if (!g_dev.connected || !s.subscribed) { ring_discard_all(); return false; }

  const size_t cap = batch_cap();
  if (cap == 0) { ring_discard_all(); return false; }   // MTU under the §2 minimum

  // How many frames this batch carries: what fits the MTU, what is there, and
  // what dt can still express. A long stall can leave frames in the ring more
  // than 655 ms apart, and dt is u16 x 10 us, so the span closes a batch too.
  const uint64_t t_base = g_ring[g_tail].t;
  size_t n = 0;
  uint16_t i = g_tail;
  while (n < cap && n < g_held) {
    if (g_ring[i].t - t_base > DT_WINDOW_US) break;
    i = ring_next(i);
    n++;
  }
  if (!n) return false;

  vtp_can_header_t h;
  memset(&h, 0, sizeof h);
  h.seq = s.seq;
  h.dropped = s.take_dropped();
  h.t_base = t_base;
  h.count = (uint8_t)n;
  h.flags = g_shed ? VTP_CAN_FLAGS_SHEDDING : 0;   // §6.3: the condition is current when the count is
  h.reserved = 0;

  vtp_can_frame_t fr[MAX_BATCH];
  i = g_tail;
  for (size_t k = 0; k < n; k++, i = ring_next(i)) {
    const Frame& f = g_ring[i];
    fr[k].dt = (uint16_t)((f.t - t_base) / 10);
    fr[k].id = f.id29 & 0x1FFFFFFFu;
    fr[k].extended = (f.id29 >> 29) & 1;
    fr[k].fd = 0;
    fr[k].rtr = f.rtr;
    fr[k].len = f.rtr ? 0 : f.len;
    fr[k].payload = f.data;
    fr[k].t_device = f.t;
  }

  const int len = vtp_encode_can_batch(&h, fr, g_tx, sizeof g_tx);
  if (len < 0) {
    // Unreachable for what this file builds. Drop the batch rather than wedge
    // the ring behind frames that will never encode.
    g_tail = i;
    g_held -= n;
    s.add_dropped((uint32_t)n);
    s.put_back_dropped(h.dropped);
    Serial.printf("[can] encoder refused a batch of %u\n", (unsigned)n);
    return false;
  }
  if (!vtp_stream_send(s, g_tx, (size_t)len)) {
    s.put_back_dropped(h.dropped);   // the frames themselves stay
    return false;
  }
  g_tail = i;
  g_held -= n;
  g_shed = false;               // reported on the batch that went out
  g_st.batches++;
  return true;
}

// Drains the ring for as long as the transport keeps taking notifications.
// Bounded so a deep backlog cannot starve the receive path of the same task.
void pump() {
  for (int i = 0; i < 8 && try_send(); i++) {}
}

void handle_alerts(uint32_t a) {
  if (a & TWAI_ALERT_BUS_ERROR)       g_st.bus_err++;
  // Error-passive is the normal state here, not a fault: the SDK starts a listen-only controller with its
  // receive error counter at 128 and frozen (CONFIG_TWAI_ERRATA_FIX_LISTEN_ONLY_DOM, twai_hal_start), so this
  // alert fires once per start on a healthy bus. Through b13 it cleared bus_ok and the screen read CAN OFFLINE.
  if (a & TWAI_ALERT_ERR_PASS)        g_st.err_pass++;
  if (a & TWAI_ALERT_ARB_LOST)        g_st.arb_lost++;
  if (a & TWAI_ALERT_BUS_OFF)         { g_st.bus_off++; g_st.bus_ok = false; twai_initiate_recovery(); }
  if (a & TWAI_ALERT_BUS_RECOVERED)   { g_st.bus_ok = true; twai_start(); }
  if (a & (TWAI_ALERT_RX_QUEUE_FULL | TWAI_ALERT_RX_FIFO_OVERRUN)) {
    // counted from the status deltas below, this just marks it loudly once a second
  }
}

// One frame through the subscription table and into the ring. The TWAI path
// and, on a bench build, the synthetic generator both come through here, so
// from this line on they are the same code.
void accept_frame(uint64_t now, uint32_t id29, bool rtr, uint8_t len, const uint8_t* data) {
  g_st.rx++;
  bool shed = false, take;
  portENTER_CRITICAL(&g_mux);
  take = select_frame(id29, now, &shed);
  portEXIT_CRITICAL(&g_mux);
  if (shed) { g_dev.can.add_dropped(1); g_shed = true; }
  if (take) {
    if (g_dev.connected && logStreamOn()) {
      // The log stream (b9): the R53 carrier's CAN record, so one decoder reads both boards.
      const uint8_t dlc = rtr ? 0 : (len > 8 ? 8 : len);
      const uint32_t id = (id29 & 0x1FFFFFFFu) | (((id29 >> 29) & 1u) ? 0x80000000u : 0u);
      uint8_t pay[13];
      memcpy(pay, &id, 4);
      pay[4] = dlc;
      if (dlc) memcpy(pay + 5, data, dlc);
      logStreamRecord(LOG_REC_CAN, (uint32_t)(now / 1000ULL), pay, uint16_t(5 + dlc));
      g_st.fwd++;
      return;
    }
    ring_push(now, id29, rtr, len, data);
    g_st.fwd++;
  }
}

#if VTP_CAN_SYNTH
// Bench only, and absent from the production build. Fabricates frames on the
// Haltech identifiers the car's map subscribes to, at a rate typed on the
// console (`s 1450`, `s 0`), so the whole path from subscription table to
// phone can be loaded without a bus. Payloads sweep so decoded channels move
// on the HUD. Counted in rx= like real frames, and shown as synth= so nobody
// mistakes a bench number for a bus.
volatile uint32_t g_synth_fps = 0;
uint64_t g_synth_next = 0;
uint32_t g_synth_n = 0;
constexpr uint16_t SYNTH_IDS[] = {0x360, 0x361, 0x362, 0x36A, 0x36B, 0x36C, 0x36E,
                                  0x3E0, 0x3E3, 0x3E5, 0x3E9, 0x3EB, 0x470};
constexpr int SYNTH_N = sizeof SYNTH_IDS / sizeof SYNTH_IDS[0];

void synth_tick(uint64_t now) {
  const uint32_t fps = g_synth_fps;
  if (!fps) { g_synth_next = 0; return; }
  const uint64_t period = 1000000ULL / fps;
  if (!g_synth_next) g_synth_next = now;
  // Bounded catch-up. A stall in this task must not turn into a burst that
  // says more about the task than about the link.
  for (int n = 0; now >= g_synth_next && n < 64; n++) {
    g_synth_next += period;
    const uint32_t id = SYNTH_IDS[g_synth_n % SYNTH_N];
    // One 0..2047 sweep in every 16-bit field: RPM 0..2047, wheels 0..127 mph.
    // Nonsense as data, fine as motion, and inside every sanitize rule.
    const uint16_t v = (uint16_t)((g_synth_n / SYNTH_N) & 0x07FF);
    uint8_t d[8];
    for (int i = 0; i < 8; i += 2) { d[i] = (uint8_t)(v >> 8); d[i + 1] = (uint8_t)v; }
    g_synth_n++;
    accept_frame(now, id, false, 8, d);
  }
}
#endif

constexpr size_t VTP_CAN_CENSUS_MAX = 40;

struct CensusRow {
  uint32_t id;
  uint32_t count;
  uint64_t last_us;
  uint8_t  dlc;
  uint8_t  data[8];
};

// ---------------------------------------------------------------------------
// ID census
// ---------------------------------------------------------------------------
//
// Setting up a decoder row means knowing which ids this car actually sends,
// and the honest source for that is the bus, not a forum table. Two of the
// three public R53 sources disagree about 0x153 alone.
//
// So: every id seen, how often, and the most recent payload. The app reads
// this to offer real ids to pick from instead of a text box, and the console
// prints it for anyone with a cable.
//
// Fixed table, no allocation, and it silently stops learning new ids when
// full rather than evicting - a census that forgets is worse than one that
// admits it is full, because the missing id looks like an absent one.

CensusRow g_census[VTP_CAN_CENSUS_MAX];
size_t    g_census_n = 0;
bool      g_census_full = false;
uint64_t  g_census_t0 = 0;

void census_note(uint64_t now, uint32_t id29, uint8_t dlc, const uint8_t* data) {
  if (g_census_t0 == 0) g_census_t0 = now;
  for (size_t i = 0; i < g_census_n; i++) {
    if (g_census[i].id == id29) {
      g_census[i].count++;
      g_census[i].last_us = now;
      g_census[i].dlc = dlc;
      for (int b = 0; b < dlc && b < 8; b++) g_census[i].data[b] = data[b];
      return;
    }
  }
  if (g_census_n >= VTP_CAN_CENSUS_MAX) { g_census_full = true; return; }
  CensusRow& r = g_census[g_census_n++];
  r.id = id29;
  r.count = 1;
  r.last_us = now;
  r.dlc = dlc;
  for (int b = 0; b < 8; b++) r.data[b] = (b < dlc) ? data[b] : 0;
}

}  // namespace

void vtp_can_census_reset() {
  g_census_n = 0;
  g_census_full = false;
  g_census_t0 = 0;
}

void vtp_can_census_print() {
  const uint64_t now = vtp_now_us();
  const double secs = g_census_t0 ? (now - g_census_t0) / 1e6 : 0.0;
  Serial.printf("[can] census: %u id(s) over %.1fs%s" "\n",
                (unsigned)g_census_n, secs, g_census_full ? " (TABLE FULL)" : "");
  if (g_census_n == 0) {
    Serial.println("[can]   nothing on the bus - check ground, then the 120 ohm");
    return;
  }
  for (size_t i = 0; i < g_census_n; i++) {
    const CensusRow& r = g_census[i];
    char line[96];
    int n = snprintf(line, sizeof(line), "[can]   %03lX  %6.1f/s  [%u]",
                     (unsigned long)(r.id & 0x1FFFFFFFu),
                     secs > 0.2 ? r.count / secs : 0.0, (unsigned)r.dlc);
    for (int b = 0; b < r.dlc && b < 8 && n < (int)sizeof(line) - 4; b++)
      n += snprintf(line + n, sizeof(line) - n, " %02X", r.data[b]);
    Serial.println(line);
  }
}

namespace {


bool timing_for(uint16_t kbps, twai_timing_config_t* t) {
  switch (kbps) {
  case 1000: *t = TWAI_TIMING_CONFIG_1MBITS();   return true;
  case 500:  *t = TWAI_TIMING_CONFIG_500KBITS(); return true;
  case 250:  *t = TWAI_TIMING_CONFIG_250KBITS(); return true;
  case 125:  *t = TWAI_TIMING_CONFIG_125KBITS(); return true;
  default:   return false;
  }
}

// Installs and starts the driver listen-only at `kbps`. False leaves it uninstalled.
bool driver_start(uint16_t kbps) {
  twai_general_config_t g = TWAI_GENERAL_CONFIG_DEFAULT((gpio_num_t)PIN_CAN1_TX, (gpio_num_t)PIN_CAN1_RX,
                                                        TWAI_MODE_LISTEN_ONLY);
  g.rx_queue_len = VTP_CAN_RX_QUEUE;
  g.alerts_enabled = TWAI_ALERT_BUS_ERROR | TWAI_ALERT_ERR_PASS | TWAI_ALERT_ERR_ACTIVE |
                     TWAI_ALERT_BUS_OFF | TWAI_ALERT_BUS_RECOVERED | TWAI_ALERT_ARB_LOST |
                     TWAI_ALERT_RX_QUEUE_FULL | TWAI_ALERT_RX_FIFO_OVERRUN;
  twai_timing_config_t t;
  if (!timing_for(kbps, &t)) return false;
  twai_filter_config_t f = TWAI_FILTER_CONFIG_ACCEPT_ALL();

  esp_err_t e = twai_driver_install(&g, &t, &f);
  if (e != ESP_OK) {
    Serial.printf("[can] twai_driver_install at %u kbps failed (%d)\n", kbps, (int)e);
    return false;
  }
  e = twai_start();
  if (e != ESP_OK) {
    Serial.printf("[can] twai_start at %u kbps failed (%d)\n", kbps, (int)e);
    twai_driver_uninstall();
    return false;
  }
  return true;
}

void kbps_save(uint16_t kbps) {
  Preferences p;
  if (!p.begin("vtpcan", false)) {
    Serial.println("[can] could not open NVS; the bus speed holds until reboot only");
    return;
  }
  p.putUShort("kbps", kbps);
  p.end();
}

// Runs in can_task. The table and the ring stay: subscriptions are by id, not
// by speed, and frames already received were received correctly.
uint8_t apply_bitrate(uint16_t kbps, bool* reinstalled) {
  *reinstalled = false;
  if (kbps == g_kbps && g_driver_ok) return VTP_STATUS_OK;
  if (g_driver_ok) {
    twai_stop();
    twai_driver_uninstall();
    g_driver_ok = false;
  }
  if (driver_start(kbps)) {
    Serial.printf("[can] bus speed %u -> %u kbps\n", g_kbps, kbps);
    g_kbps = kbps;
    g_driver_ok = true;
    *reinstalled = true;
    g_st.bus_ok = true;
    portENTER_CRITICAL(&g_rate_mux);
    g_rate_save_kbps = kbps;
    g_rate_save = true;
    portEXIT_CRITICAL(&g_rate_mux);
    return VTP_STATUS_OK;
  }
  // Not adopted, so not ok: back to the speed it had.
  g_driver_ok = driver_start(g_kbps);
  g_st.bus_ok = g_driver_ok;
  *reinstalled = g_driver_ok;
  Serial.printf("[can] could not change to %u kbps; %s at %u\n", kbps,
                g_st.bus_ok ? "back" : "driver down, was", g_kbps);
  return VTP_STATUS_BAD_PARAMS;
}

void can_task(void*) {
  twai_message_t m;
  uint32_t alerts = 0;
  uint64_t last_status = 0;
  uint32_t prev_missed = 0, prev_overrun = 0;
  uint64_t retry_at = 0;

  for (;;) {
    bool rate_req = false;
    uint16_t rate = 0;
    uint32_t rate_ticket = 0;
    portENTER_CRITICAL(&g_rate_mux);
    if (g_rate_pending) {
      rate_req = true;
      rate = g_rate_req;
      rate_ticket = g_rate_ticket;
      g_rate_pending = false;
    }
    portEXIT_CRITICAL(&g_rate_mux);
    if (rate_req) {
      bool reinstalled;
      const uint8_t st = apply_bitrate(rate, &reinstalled);
      if (reinstalled) {
        // Only a new driver instance counts from zero; a same-speed retry
        // must keep its loss baselines and the existing ID census.
        prev_missed = prev_overrun = 0;
        vtp_can_census_reset();
      }
      retry_at = vtp_now_us() + 250000ULL;
      vtp_ctrl_complete(rate_ticket, st);
    }

    if (!g_driver_ok && vtp_now_us() >= retry_at) {
      retry_at = vtp_now_us() + 250000ULL;
      g_driver_ok = driver_start(g_kbps);  // last successfully adopted speed
      g_st.bus_ok = g_driver_ok;
      if (g_driver_ok) {
        prev_missed = prev_overrun = 0;
        vtp_can_census_reset();
        Serial.printf("[can] driver recovered at %u kbps\n", g_kbps);
      }
    }

    // Taken here rather than at batch-build time, because the ring outlives a
    // connection and the batch does not: whatever is held when a new
    // connection starts was received under the old one, belongs to no seq
    // sequence (§8.2), and is not the new connection's to report as dropped.
    // Two milliseconds after connect at the latest, and always before the
    // client can have installed a subscription for anything new to arrive.
    if (g_dev.can.apply_reset()) {
      g_tail = g_head;
      g_held = 0;
      g_shed = false;
    }

    // A missing driver returns immediately, so supply the wait ourselves.
    // Continue serving Control and queued notifications while retrying.
    esp_err_t r = ESP_FAIL;
    if (g_driver_ok) r = twai_receive(&m, pdMS_TO_TICKS(2));
    else vTaskDelay(pdMS_TO_TICKS(10));
    const uint64_t now = vtp_now_us();   // the compromise named at the top of this file

    if (r == ESP_OK) {
      const uint32_t id29 = (m.identifier & 0x1FFFFFFFu) | (m.extd ? (1u << 29) : 0u);
      // An RTR frame's DLC is the length it asks for; it carries no data, so
      // the census and the RPM decode get a length of 0 rather than stale bytes.
      const uint8_t data_len = m.rtr ? 0 : m.data_length_code;
      census_note(now, id29, data_len, m.data);
      // The shift light taps here rather than downstream of accept_frame,
      // because the strip must keep working when no client is connected and
      // no subscription exists. It is two comparisons on the vast majority of
      // frames and it must stay that cheap: this is the receive task.
      vtp_shift_can_frame(id29, data_len, m.data);
      accept_frame(now, id29, m.rtr, m.data_length_code, m.data);
    }
#if VTP_CAN_SYNTH
    synth_tick(now);
#endif

    // A full batch goes now; a partial one waits for the flush window, and
    // anything the transport already refused is retried on every pass (§6.1).
    size_t cap = batch_cap();
    if (cap == 0) cap = (size_t)MAX_BATCH;
    if (g_held >= cap || (g_held && now - g_ring[g_tail].t >= VTP_CAN_FLUSH_US)) pump();

    if (g_driver_ok && twai_read_alerts(&alerts, 0) == ESP_OK && alerts) handle_alerts(alerts);

    if (now - last_status >= 100000ULL) {
      last_status = now;
      twai_status_info_t st;
      if (g_driver_ok && twai_get_status_info(&st) == ESP_OK) {
        // Frames the driver lost before this task could look at them. They
        // were never matched, so strictly never accepted; counted anyway while
        // a client is streaming against a table, because a client watching
        // `dropped` should see a queue overflow. With no subscription none of
        // them could have been accepted, and §6.3 forbids counting those, so
        // then they go only to the console's miss= figure.
        const uint32_t dm = st.rx_missed_count - prev_missed;
        const uint32_t dov = st.rx_overrun_count - prev_overrun;
        prev_missed = st.rx_missed_count;
        prev_overrun = st.rx_overrun_count;
        g_st.rx_missed += dm;
        g_st.rx_overrun += dov;
        if ((dm + dov) && g_dev.connected && g_dev.can.subscribed && any_subscription())
          g_dev.can.add_dropped(dm + dov);
      }
    }
  }
}

}  // namespace

// ---------------------------------------------------------------------------
// Public
// ---------------------------------------------------------------------------

void vtp_can_clear_table() {
  portENTER_CRITICAL(&g_mux);
  memset(g_subs, 0, sizeof g_subs);
  memset(g_ps, 0, sizeof g_ps);
  g_order = 0;
  portEXIT_CRITICAL(&g_mux);
}

#if VTP_CAN_SYNTH
void vtp_can_set_synth(uint32_t fps) { g_synth_fps = fps > 20000 ? 20000 : fps; }
#endif

uint8_t vtp_can_reset() {
  vtp_can_clear_table();
  return VTP_STATUS_OK;
}

uint8_t vtp_can_subscribe(uint32_t id, uint32_t mask, uint8_t mode, uint16_t arg) {
  if (mode > VTP_SUB_MODE_PERIODIC) return VTP_STATUS_BAD_PARAMS;   // §6.8: modes 2 and 3 are unassigned
  id &= ID_BITS;     // bits 30 and 31 take no part in identity (§9.1)
  mask &= ID_BITS;

  uint8_t st = VTP_STATUS_OK;
  portENTER_CRITICAL(&g_mux);
  const int i = find_sub(id, mask);
  if (i >= 0) {
    // §9.1: update in place, keep the installation order, never a second slot.
    // §6.8: a re-install that changes nothing leaves the schedule alone.
    if (g_subs[i].mode != mode || g_subs[i].arg != arg) {
      g_subs[i].mode = mode;
      g_subs[i].arg = arg;
      clear_pstate_for(i);   // re-arm the first frame for every identifier it matches
    }
  } else {
    int free = -1;
    for (int j = 0; j < VTP_CAN_SLOTS; j++) if (!g_subs[j].used) { free = j; break; }
    if (free < 0) {
      st = VTP_STATUS_TABLE_FULL;
    } else {
      g_subs[free].used = true;
      g_subs[free].id = id;
      g_subs[free].mask = mask;
      g_subs[free].mode = mode;
      g_subs[free].arg = arg;
      g_subs[free].order = g_order++;
    }
  }
  portEXIT_CRITICAL(&g_mux);
  return st;
}

uint8_t vtp_can_unsubscribe(uint32_t id, uint32_t mask) {
  id &= ID_BITS;
  mask &= ID_BITS;
  uint8_t st = VTP_STATUS_OK;
  portENTER_CRITICAL(&g_mux);
  const int i = find_sub(id, mask);
  if (i < 0) {
    st = VTP_STATUS_UNKNOWN_SUBSCRIPTION;
  } else {
    g_subs[i].used = false;
    clear_pstate_for(i);
  }
  portEXIT_CRITICAL(&g_mux);
  return st;
}

void vtp_can_begin() {
  memset(&g_st, 0, sizeof g_st);   // bus_ok false until twai_start() succeeds
  vtp_can_clear_table();

  // The bus decides the speed, not us. A Haltech Rebel LS broadcasts at
  // 1 Mbit/s; at any other rate a listen-only node sits there hearing nothing
  // and raising no error, which reads exactly like a dead bus. The build's
  // VTP_CAN_BITRATE_KBPS is the first-boot default; opcode 0x06 sets the car's
  // and NVS keeps it.
#if VTP_CAN_BITRATE_KBPS != 1000 && VTP_CAN_BITRATE_KBPS != 500 && VTP_CAN_BITRATE_KBPS != 250 && VTP_CAN_BITRATE_KBPS != 125
#error "VTP_CAN_BITRATE_KBPS must be 125, 250, 500 or 1000"
#endif
  {
    Preferences p;
    if (p.begin("vtpcan", true)) {
      const uint16_t k = p.getUShort("kbps", VTP_CAN_BITRATE_KBPS);
      p.end();
      twai_timing_config_t t;
      g_kbps = timing_for(k, &t) ? k : VTP_CAN_BITRATE_KBPS;
    }
  }
  if (!driver_start(g_kbps)) {
    Serial.printf("[can] CAN capability off\n");
    return;
  }
  g_driver_ok = true;
  g_st.bus_ok = true;
  g_dev.caps |= VTP_CAPABILITIES_CAN | VTP_CAPABILITIES_MASKED_SUBSCRIPTIONS;
  g_dev.can_slots = VTP_CAN_SLOTS;
  g_dev.can_max_fps = VTP_CAN_MAX_FPS;

  xTaskCreatePinnedToCore(can_task, "vtp_can", 6144, nullptr, 6, &g_task, 1);
  Serial.printf("[can] TWAI listen-only, %u kbps, TX G%d RX G%d, %d slots, %d-frame ring\n",
                g_kbps, PIN_CAN1_TX, PIN_CAN1_RX, VTP_CAN_SLOTS, VTP_CAN_RING);
}

bool vtp_can_bitrate_supported(uint16_t kbps) {
  twai_timing_config_t t;
  return timing_for(kbps, &t);
}

void vtp_can_request_bitrate(uint16_t kbps, uint32_t ticket) {
  portENTER_CRITICAL(&g_rate_mux);
  g_rate_req = kbps;
  g_rate_ticket = ticket;
  g_rate_pending = true;
  portEXIT_CRITICAL(&g_rate_mux);
}

uint16_t vtp_can_bitrate() { return g_kbps; }

void vtp_can_poll() {
  portENTER_CRITICAL(&g_rate_mux);
  const bool save = g_rate_save;
  const uint16_t kbps = g_rate_save_kbps;
  g_rate_save = false;
  portEXIT_CRITICAL(&g_rate_mux);
  if (save) kbps_save(kbps);  // no flash write on the receive task
}

void vtp_can_get_stats(VtpCanStats* o) {
  o->rx_frames = g_st.rx;
  o->forwarded = g_st.fwd;
  o->batches = g_st.batches;
  o->dropped = g_dev.can.total_dropped;
  o->bus_errors = g_st.bus_err;
  o->err_passive = g_st.err_pass;
  o->bus_off = g_st.bus_off;
  o->rx_missed = g_st.rx_missed;
  o->rx_overrun = g_st.rx_overrun;
  o->arb_lost = g_st.arb_lost;
  o->ring_held = g_held;
  o->ring_max = g_ring_max;
#if VTP_CAN_SYNTH
  o->synth_fps = g_synth_fps;
#else
  o->synth_fps = 0;
#endif
  uint8_t n = 0;
  for (int i = 0; i < VTP_CAN_SLOTS; i++) if (g_subs[i].used) n++;
  o->subs_installed = n;
  o->bus_ok = g_st.bus_ok;
}
