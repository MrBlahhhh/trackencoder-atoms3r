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

#include "vtp_can.h"
#include "vtp_ble.h"
#include "pins.h"

#include "driver/twai.h"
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

Frame    g_batch[MAX_BATCH];
int      g_n = 0;
uint8_t  g_tx[VTP_CAN_HEADER_SIZE + MAX_BATCH * (VTP_CAN_RECORD_SIZE + 8)];

struct {
  uint32_t rx, fwd, batches, bus_err, err_pass, bus_off, rx_missed, rx_overrun, arb_lost;
  bool bus_ok;
} g_st;

// ---- table ----------------------------------------------------------------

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

// ---- batching ---------------------------------------------------------------

// Sized for the worst case, an 8-byte payload on every record.
size_t batch_cap() {
  const size_t p = vtp_payload_cap();
  if (p < VTP_CAN_HEADER_SIZE + VTP_CAN_RECORD_SIZE + 8) return 0;
  const size_t c = (p - VTP_CAN_HEADER_SIZE) / (VTP_CAN_RECORD_SIZE + 8);
  return c > (size_t)MAX_BATCH ? (size_t)MAX_BATCH : c;
}

void flush() {
  const int n = g_n;
  if (n <= 0) return;
  g_n = 0;

  VtpStream& s = g_dev.can;
  s.apply_reset();
  if (!g_dev.connected) return;
  if (!s.subscribed) { s.add_dropped((uint32_t)n); return; }   // accepted by a subscription, nowhere to go

  const size_t cap = batch_cap();
  if (cap == 0 || (size_t)n > cap) { s.add_dropped((uint32_t)n); return; }

  vtp_can_header_t h;
  memset(&h, 0, sizeof h);
  h.seq = s.seq;
  h.dropped = s.take_dropped();
  h.t_base = g_batch[0].t;
  h.count = (uint8_t)n;
  h.flags = h.dropped ? VTP_CAN_FLAGS_SHEDDING : 0;   // §6.3: the condition is current when the count is
  h.reserved = 0;

  vtp_can_frame_t fr[MAX_BATCH];
  for (int i = 0; i < n; i++) {
    const Frame& f = g_batch[i];
    fr[i].dt = (uint16_t)((f.t - g_batch[0].t) / 10);
    fr[i].id = f.id29 & 0x1FFFFFFFu;
    fr[i].extended = (f.id29 >> 29) & 1;
    fr[i].fd = 0;
    fr[i].rtr = f.rtr;
    fr[i].len = f.rtr ? 0 : f.len;
    fr[i].payload = f.data;
    fr[i].t_device = f.t;
  }

  const int len = vtp_encode_can_batch(&h, fr, g_tx, sizeof g_tx);
  if (len < 0) {
    s.add_dropped((uint32_t)n + h.dropped);
    Serial.printf("[can] encoder refused a batch of %d\n", n);
    return;
  }
  if (vtp_stream_send(s, g_tx, (size_t)len)) g_st.batches++;
  else s.add_dropped((uint32_t)n + h.dropped);
}

void handle_alerts(uint32_t a) {
  if (a & TWAI_ALERT_BUS_ERROR)       g_st.bus_err++;
  if (a & TWAI_ALERT_ERR_PASS)        { g_st.err_pass++; g_st.bus_ok = false; }
  if (a & TWAI_ALERT_ERR_ACTIVE)      g_st.bus_ok = true;
  if (a & TWAI_ALERT_ARB_LOST)        g_st.arb_lost++;
  if (a & TWAI_ALERT_BUS_OFF)         { g_st.bus_off++; g_st.bus_ok = false; twai_initiate_recovery(); }
  if (a & TWAI_ALERT_BUS_RECOVERED)   { g_st.bus_ok = true; twai_start(); }
  if (a & (TWAI_ALERT_RX_QUEUE_FULL | TWAI_ALERT_RX_FIFO_OVERRUN)) {
    // counted from the status deltas below, this just marks it loudly once a second
  }
}

void can_task(void*) {
  twai_message_t m;
  uint32_t alerts = 0;
  uint64_t last_status = 0;
  uint32_t prev_missed = 0, prev_overrun = 0;

  for (;;) {
    const esp_err_t r = twai_receive(&m, pdMS_TO_TICKS(2));
    const uint64_t now = vtp_now_us();   // the compromise named at the top of this file

    if (r == ESP_OK) {
      g_st.rx++;
      const uint32_t id29 = (m.identifier & 0x1FFFFFFFu) | (m.extd ? (1u << 29) : 0u);
      bool shed = false, take;
      portENTER_CRITICAL(&g_mux);
      take = select_frame(id29, now, &shed);
      portEXIT_CRITICAL(&g_mux);
      if (shed) g_dev.can.add_dropped(1);

      if (take) {
        size_t cap = batch_cap();
        if (cap == 0) cap = (size_t)MAX_BATCH;
        if (g_n > 0 && now - g_batch[0].t > DT_WINDOW_US) flush();   // §6.1
        if ((size_t)g_n >= cap) flush();
        Frame& f = g_batch[g_n];
        f.t = now;
        f.id29 = id29;
        f.rtr = m.rtr ? 1 : 0;
        f.len = m.data_length_code > 8 ? 8 : m.data_length_code;
        memcpy(f.data, m.data, 8);
        g_n++;
        g_st.fwd++;
        if ((size_t)g_n >= cap) flush();
      }
    }

    if (g_n > 0 && now - g_batch[0].t >= VTP_CAN_FLUSH_US) flush();   // §6.1: at least once per interval

    if (twai_read_alerts(&alerts, 0) == ESP_OK && alerts) handle_alerts(alerts);

    if (now - last_status >= 100000ULL) {
      last_status = now;
      twai_status_info_t st;
      if (twai_get_status_info(&st) == ESP_OK) {
        // Frames the driver lost before this task could look at them. They
        // were never matched, so strictly never accepted; counted anyway,
        // because a client watching `dropped` should see a queue overflow.
        const uint32_t dm = st.rx_missed_count - prev_missed;
        const uint32_t dov = st.rx_overrun_count - prev_overrun;
        prev_missed = st.rx_missed_count;
        prev_overrun = st.rx_overrun_count;
        g_st.rx_missed += dm;
        g_st.rx_overrun += dov;
        if (dm + dov) g_dev.can.add_dropped(dm + dov);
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
  memset(&g_st, 0, sizeof g_st);
  g_st.bus_ok = true;
  vtp_can_clear_table();

  twai_general_config_t g = TWAI_GENERAL_CONFIG_DEFAULT((gpio_num_t)PIN_CAN1_TX, (gpio_num_t)PIN_CAN1_RX,
                                                        TWAI_MODE_LISTEN_ONLY);
  g.rx_queue_len = 64;
  g.alerts_enabled = TWAI_ALERT_BUS_ERROR | TWAI_ALERT_ERR_PASS | TWAI_ALERT_ERR_ACTIVE |
                     TWAI_ALERT_BUS_OFF | TWAI_ALERT_BUS_RECOVERED | TWAI_ALERT_ARB_LOST |
                     TWAI_ALERT_RX_QUEUE_FULL | TWAI_ALERT_RX_FIFO_OVERRUN;
  twai_timing_config_t t = TWAI_TIMING_CONFIG_500KBITS();
  twai_filter_config_t f = TWAI_FILTER_CONFIG_ACCEPT_ALL();

  esp_err_t e = twai_driver_install(&g, &t, &f);
  if (e != ESP_OK) {
    Serial.printf("[can] twai_driver_install failed (%d): CAN capability off\n", (int)e);
    return;
  }
  e = twai_start();
  if (e != ESP_OK) {
    Serial.printf("[can] twai_start failed (%d): CAN capability off\n", (int)e);
    twai_driver_uninstall();
    return;
  }
  g_driver_ok = true;
  g_dev.caps |= VTP_CAPABILITIES_CAN | VTP_CAPABILITIES_MASKED_SUBSCRIPTIONS;
  g_dev.can_slots = VTP_CAN_SLOTS;
  g_dev.can_max_fps = VTP_CAN_MAX_FPS;

  xTaskCreatePinnedToCore(can_task, "vtp_can", 6144, nullptr, 6, &g_task, 1);
  Serial.printf("[can] TWAI listen-only, 500 kbps, TX G%d RX G%d, %d subscription slots\n",
                PIN_CAN1_TX, PIN_CAN1_RX, VTP_CAN_SLOTS);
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
  uint8_t n = 0;
  for (int i = 0; i < VTP_CAN_SLOTS; i++) if (g_subs[i].used) n++;
  o->subs_installed = n;
  o->bus_ok = g_st.bus_ok;
}
