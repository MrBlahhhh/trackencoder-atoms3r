// 02_gps - MAX-M10S bring-up on the AtomS3R Ext.
//
// One job: find out whether the module holds a 25 Hz UBX-NAV-PVT epoch on
// this wiring, and produce numbers for T2 and T3 in README section 6. Nothing
// here speaks BLE and nothing here is VTP. The parser is written to lift out
// of this file into src/05_vtp/vtp_gps.cpp unchanged.
//
// Wiring is include/pins.h. Default is a MAX-M10S breakout on the bottom
// header at 3V3: G38 -> module RX, G8 <- module TX, G7 <- module PPS. Set
// GPS_ON_GROVE to 1 in pins.h for a Matek M10Q-5883 on the Grove port
// instead; it is a 4-9 V part and Grove is the 5 V connector.
//
// Console is USB CDC at 115200. CSV goes to the same console, so pipe it:
//   pio device monitor -b 115200 | tee run.csv

#include <Arduino.h>
#include <string.h>

#include "pins.h"
#include "esp_timer.h"

namespace {

inline uint64_t now_us() { return (uint64_t)esp_timer_get_time(); }

// ---------------------------------------------------------------------------
// Configuration pushed at boot (README section 5)
// ---------------------------------------------------------------------------
// RAM layer only. A power cycle puts the module back to whatever it shipped
// with, which is what you want on a bench: the state after boot is this table
// and nothing else, whichever module is plugged in.
//
// The value size is not in this table. It is bits 28-30 of the key itself,
// which is how the module reads it too, so a mistyped key that still has a
// plausible size nibble is the only transcription error that survives to the
// wire. Those are transcribed from the M10 configuration interface: check
// them against the interface description before trusting a run. A key the
// module does not know is NAK'd, and the whole VALSET fails with it.

struct CfgKv {
  uint32_t    key;
  uint64_t    val;
  const char* name;
};

const CfgKv kCfg[] = {
  { 0x10740002UL, 0,  "CFG-UART1OUTPROT-NMEA"        },  // L : off, will not fit at 25 Hz
  { 0x10740001UL, 1,  "CFG-UART1OUTPROT-UBX"         },  // L
  { 0x20910007UL, 1,  "CFG-MSGOUT-UBX_NAV_PVT_UART1" },  // U1: every epoch
  { 0x30210001UL, 40, "CFG-RATE-MEAS"                },  // U2: ms, so 25 Hz
  { 0x30210002UL, 1,  "CFG-RATE-NAV"                 },  // U2
  { 0x1031001FUL, 1,  "CFG-SIGNAL-GPS_ENA"           },  // L
  { 0x10310025UL, 0,  "CFG-SIGNAL-GLO_ENA"           },  // L : 25 Hz is single-constellation
  { 0x10310021UL, 0,  "CFG-SIGNAL-GAL_ENA"           },  // L
  { 0x10310022UL, 0,  "CFG-SIGNAL-BDS_ENA"           },  // L
};

const uint32_t kKeyBaud = 0x40520001UL;   // CFG-UART1-BAUDRATE, U4

// Storage size in bytes, from bits 28-30 of the key.
uint8_t key_size(uint32_t key) {
  switch ((key >> 28) & 0x7) {
    case 0x1: return 1;   // one bit, one byte on the wire
    case 0x2: return 1;
    case 0x3: return 2;
    case 0x4: return 4;
    case 0x5: return 8;
    default:  return 0;   // not a size this interface defines
  }
}

// ---------------------------------------------------------------------------
// UBX framing
// ---------------------------------------------------------------------------

const uint8_t  UBX_SYNC1 = 0xB5, UBX_SYNC2 = 0x62;
const uint16_t RX_MAX    = 1024;

struct Stats {
  uint32_t pvt;        // NAV-PVT accepted
  uint32_t ck_fail;    // checksum rejected, frame discarded
  uint32_t framing;    // bytes thrown away outside a frame
  uint32_t nmea;       // dollar signs seen: NMEA is still on somewhere
  uint32_t oversize;   // length field past RX_MAX
  uint32_t console_skipped;  // CSV rows dropped rather than block the read loop
};

Stats    g_st;
uint8_t  g_buf[RX_MAX];
uint8_t  g_cls, g_id;
uint16_t g_len, g_have;
uint8_t  g_ck_a, g_ck_b;
int      g_state;
uint32_t g_baud;

void ck_add(uint8_t b) { g_ck_a += b; g_ck_b += g_ck_a; }

// Feeds one byte. True when a whole, checksum-clean message sits in g_buf.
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

// Reads until (cls,id) arrives or the timeout runs out. Anything else is fed
// through the parser and dropped, which is what polling needs: NAV-PVT may
// already be streaming while you wait.
bool ubx_wait(uint8_t cls, uint8_t id, uint32_t timeout_ms) {
  const uint32_t t0 = millis();
  while (millis() - t0 < timeout_ms) {
    while (Serial1.available()) {
      if (ubx_feed((uint8_t)Serial1.read()) && g_cls == cls && g_id == id) return true;
    }
    delay(1);
  }
  return false;
}

// ACK-ACK (0x05 0x01) or ACK-NAK (0x05 0x00) for the class/id just sent.
bool ubx_wait_ack(uint8_t cls, uint8_t id, uint32_t timeout_ms) {
  const uint32_t t0 = millis();
  while (millis() - t0 < timeout_ms) {
    while (Serial1.available()) {
      if (!ubx_feed((uint8_t)Serial1.read())) continue;
      if (g_cls == 0x05 && g_len >= 2 && g_buf[0] == cls && g_buf[1] == id) {
        if (g_id == 0x00) Serial.println("[gps] NAK");
        return g_id == 0x01;
      }
    }
    delay(1);
  }
  Serial.println("[gps] no ACK inside the timeout");
  return false;
}

// ---------------------------------------------------------------------------
// CFG-VALSET / CFG-VALGET
// ---------------------------------------------------------------------------

bool valset(const CfgKv* kv, size_t n) {
  uint8_t p[256];
  size_t  o = 0;
  p[o++] = 0x00;   // version
  p[o++] = 0x01;   // layers: RAM only
  p[o++] = 0x00;
  p[o++] = 0x00;
  for (size_t i = 0; i < n; i++) {
    const uint8_t sz = key_size(kv[i].key);
    if (sz == 0) {
      Serial.printf("[gps] key 0x%08lX (%s) has no size nibble, refusing to send it\n",
                    (unsigned long)kv[i].key, kv[i].name);
      return false;
    }
    if (o + 4 + sz > sizeof(p)) { Serial.println("[gps] VALSET payload too big"); return false; }
    p[o++] = (uint8_t)(kv[i].key);
    p[o++] = (uint8_t)(kv[i].key >> 8);
    p[o++] = (uint8_t)(kv[i].key >> 16);
    p[o++] = (uint8_t)(kv[i].key >> 24);
    for (uint8_t b = 0; b < sz; b++) p[o++] = (uint8_t)(kv[i].val >> (8 * b));
  }
  ubx_send(0x06, 0x8A, p, (uint16_t)o);
  return ubx_wait_ack(0x06, 0x8A, 1500);
}

// Reads the keys back out of RAM and prints what the module says it holds. A
// VALSET that is ACK'd still has to be confirmed: the ACK says the message
// parsed, not that every key took the value you meant.
void valget_report(const CfgKv* kv, size_t n) {
  uint8_t p[128];
  size_t  o = 0;
  p[o++] = 0x00;   // version
  p[o++] = 0x00;   // layer: RAM
  p[o++] = 0x00;   // position
  p[o++] = 0x00;
  for (size_t i = 0; i < n; i++) {
    p[o++] = (uint8_t)(kv[i].key);
    p[o++] = (uint8_t)(kv[i].key >> 8);
    p[o++] = (uint8_t)(kv[i].key >> 16);
    p[o++] = (uint8_t)(kv[i].key >> 24);
  }
  ubx_send(0x06, 0x8B, p, (uint16_t)o);
  if (!ubx_wait(0x06, 0x8B, 1500)) { Serial.println("[gps] VALGET did not answer"); return; }

  size_t q = 4;   // past version, layer, position
  while (q + 4 <= g_len) {
    const uint32_t key = (uint32_t)g_buf[q] | ((uint32_t)g_buf[q + 1] << 8) |
                         ((uint32_t)g_buf[q + 2] << 16) | ((uint32_t)g_buf[q + 3] << 24);
    q += 4;
    const uint8_t sz = key_size(key);
    if (sz == 0 || q + sz > g_len) break;
    uint64_t v = 0;
    for (uint8_t b = 0; b < sz; b++) v |= (uint64_t)g_buf[q + b] << (8 * b);
    q += sz;

    const char* name  = "?";
    uint64_t    want  = 0;
    bool        known = false;
    for (size_t i = 0; i < n; i++) {
      if (kv[i].key == key) { name = kv[i].name; want = kv[i].val; known = true; break; }
    }
    Serial.printf("[cfg] %-30s 0x%08lX = %llu%s\n",
                  name, (unsigned long)key, (unsigned long long)v,
                  (known && v != want) ? "   <-- NOT what was set" : "");
  }
}

// ---------------------------------------------------------------------------
// MON-VER: the identity check that settles what is actually plugged in
// ---------------------------------------------------------------------------
// A real M10 reports SPG 5.x. Anything answering with another software string,
// or not answering UBX at all, is one of the ATGM/AT6558/TAU parts, and every
// line below this one is wasted on it (README section 2).

bool mon_ver(char* sw, size_t sw_cap, char* hw, size_t hw_cap) {
  ubx_send(0x0A, 0x04, nullptr, 0);
  if (!ubx_wait(0x0A, 0x04, 1200)) return false;
  if (g_len < 40) return false;
  snprintf(sw, sw_cap, "%.30s", (const char*)&g_buf[0]);
  snprintf(hw, hw_cap, "%.10s", (const char*)&g_buf[30]);
  for (uint16_t e = 40; e + 30 <= g_len; e += 30) {
    Serial.printf("[gps] ext: %.30s\n", (const char*)&g_buf[e]);
  }
  return true;
}

// ---------------------------------------------------------------------------
// Baud probe
// ---------------------------------------------------------------------------
// The module ships configured for a flight controller, so its rate is not
// known until it answers. 115200 first because that is what this rig sets it
// to, so the second run finds it immediately.

const uint32_t kBauds[] = { 115200, 38400, 9600 };

uint32_t probe_baud(char* sw, size_t sw_cap, char* hw, size_t hw_cap) {
  for (size_t i = 0; i < sizeof(kBauds) / sizeof(kBauds[0]); i++) {
    Serial1.end();
    Serial1.begin(kBauds[i], SERIAL_8N1, PIN_GPS_RX, PIN_GPS_TX);
    delay(150);
    while (Serial1.available()) Serial1.read();
    g_state = 0;
    Serial.printf("[gps] probing %lu ...\n", (unsigned long)kBauds[i]);
    if (mon_ver(sw, sw_cap, hw, hw_cap)) return kBauds[i];
  }
  return 0;
}

// ---------------------------------------------------------------------------
// PPS
// ---------------------------------------------------------------------------
// Not needed for T2 or T3. It is here because the VTP device has to stamp the
// solution epoch off this edge, and the number that decides how is the offset
// between the edge and the arrival of the epoch sharing its second.
// Measuring it costs one ISR.

volatile uint64_t g_pps_us;
volatile uint32_t g_pps_count;

void IRAM_ATTR pps_isr() {
  g_pps_us = (uint64_t)esp_timer_get_time();
  g_pps_count++;
}

// The edge is the top of a GPS second. Which second is not in the pulse, so
// the first epoch after an edge names it: its iTOW floored to 1000 ms is the
// second that edge began. Anchor the two together and every epoch after it
// has a true epoch time, edge + (iTOW - anchor) ms, without waiting for the
// 1-in-25 epoch that lands on a whole second.
//
// That is the measurement plan step 4 turns on: arrival latency per epoch,
// against GNSS time rather than against the previous arrival.

uint64_t g_anchor_us;      // device time of the edge
uint32_t g_anchor_itow;    // the GPS second that edge started, ms
uint32_t g_anchor_seen;    // g_pps_count when the anchor was taken
bool     g_anchor_valid;

// Returns arrival latency in ms against the PPS-anchored epoch time, or -1
// when there is no usable anchor.
double pps_latency_ms(uint32_t iTOW, uint64_t t_rx) {
  const uint32_t count = g_pps_count;
  const uint64_t edge  = g_pps_us;

  // A fresh edge: the epoch in hand names its second.
  if (count != g_anchor_seen && t_rx > edge) {
    g_anchor_seen  = count;
    g_anchor_us    = edge;
    g_anchor_itow  = (iTOW / 1000) * 1000;
    g_anchor_valid = true;
  }
  if (!g_anchor_valid || iTOW < g_anchor_itow) return -1.0;

  const uint32_t dt_ms = iTOW - g_anchor_itow;
  if (dt_ms >= 2000) { g_anchor_valid = false; return -1.0; }   // stale, PPS stopped

  const int64_t expected = (int64_t)g_anchor_us + (int64_t)dt_ms * 1000;
  return (double)((int64_t)t_rx - expected) / 1000.0;
}

// Latency histogram, 0.1 ms buckets over 0 to 60 ms. A negative latency means
// the anchor is wrong, not that a fix arrived before its epoch.
const int LAT_N = 600;

uint32_t g_lat_hist[LAT_N];
uint32_t g_lat_neg, g_lat_over;

void lat_add(double ms) {
  if (ms < 0) { g_lat_neg++; return; }
  const int b = (int)(ms * 10.0);
  if (b >= LAT_N) g_lat_over++; else g_lat_hist[b]++;
}

double lat_pct(double pct) {
  uint64_t total = g_lat_over;
  for (int i = 0; i < LAT_N; i++) total += g_lat_hist[i];
  if (!total) return 0.0;
  const uint64_t want = (uint64_t)((double)total * pct);
  uint64_t seen = 0;
  for (int i = 0; i < LAT_N; i++) {
    seen += g_lat_hist[i];
    if (seen >= want) return i / 10.0 + 0.05;
  }
  return -1.0;
}

// ---------------------------------------------------------------------------
// Epoch cadence histogram (T2)
// ---------------------------------------------------------------------------
// 0.1 ms buckets to 120 ms. Anything slower lands in the overflow count and
// is a missed epoch, which is the thing worth seeing.

const int HIST_N = 1200;

uint32_t g_hist[HIST_N];
uint32_t g_hist_over;
uint64_t g_prev_epoch_us;
uint32_t g_dt_min = 0xFFFFFFFFUL;
uint32_t g_dt_max;

void hist_add(uint32_t dt_us) {
  const int b = (int)(dt_us / 100);
  if (b >= HIST_N) g_hist_over++; else g_hist[b]++;
  if (dt_us < g_dt_min) g_dt_min = dt_us;
  if (dt_us > g_dt_max) g_dt_max = dt_us;
}

// Bucket midpoint at the requested percentile, in microseconds.
uint32_t hist_pct(double pct) {
  uint64_t total = g_hist_over;
  for (int i = 0; i < HIST_N; i++) total += g_hist[i];
  if (!total) return 0;
  const uint64_t want = (uint64_t)((double)total * pct);
  uint64_t seen = 0;
  for (int i = 0; i < HIST_N; i++) {
    seen += g_hist[i];
    if (seen >= want) return (uint32_t)(i * 100 + 50);
  }
  return 0xFFFFFFFFUL;
}

// ---------------------------------------------------------------------------
// NAV-PVT (0x01 0x07), 92 bytes
// ---------------------------------------------------------------------------

inline uint16_t u16(const uint8_t* p, int o) { return (uint16_t)p[o] | ((uint16_t)p[o + 1] << 8); }

inline uint32_t u32(const uint8_t* p, int o) {
  return (uint32_t)p[o] | ((uint32_t)p[o + 1] << 8) |
         ((uint32_t)p[o + 2] << 16) | ((uint32_t)p[o + 3] << 24);
}

inline int32_t i32(const uint8_t* p, int o) { return (int32_t)u32(p, o); }

uint64_t g_t_config_done;
bool     g_ttff_printed;

void on_pvt(const uint8_t* p, uint64_t t_rx) {
  const uint32_t iTOW    = u32(p, 0);
  const uint8_t  fixType = p[20];
  const uint8_t  flags   = p[21];
  const uint8_t  numSV   = p[23];
  const int32_t  lon     = i32(p, 24);
  const int32_t  lat     = i32(p, 28);
  const int32_t  hMSL    = i32(p, 36);
  const int32_t  gSpeed  = i32(p, 60);
  const int32_t  headMot = i32(p, 64);
  const uint16_t pDOP    = u16(p, 76);

  g_st.pvt++;

  if (g_prev_epoch_us) hist_add((uint32_t)(t_rx - g_prev_epoch_us));
  g_prev_epoch_us = t_rx;

  if (!g_ttff_printed && fixType >= 3 && (flags & 0x01)) {
    g_ttff_printed = true;
    Serial.printf("# TTFF %.1f s from the end of configuration, %u sats\n",
                  (double)(t_rx - g_t_config_done) / 1e6, numSV);
  }

  // Arrival latency against GNSS time, every epoch, from the PPS anchor.
  const double pps_dt_ms = g_pps_count ? pps_latency_ms(iTOW, t_rx) : -1.0;
  if (g_pps_count) lat_add(pps_dt_ms);

  // The console must never set the cadence it is measuring. A CDC write with
  // no host draining it blocks, the next epoch is read late, and the pair
  // shows up as one long interval and one short one summing to 80 ms. That
  // is what the first run on 2026-09-13 measured: p99 48 ms, min 28, max 52.
  // So a row is written only when the buffer can take it whole, and a row
  // that cannot go is counted instead. The histogram above is already
  // stamped and is unaffected either way.
  if (Serial.availableForWrite() >= 110) {
    Serial.printf("%llu,%lu,%u,%u,%.2f,%ld,%ld,%ld,%ld,%ld,%.3f\n",
                  (unsigned long long)t_rx,
                  (unsigned long)iTOW,
                  fixType, numSV,
                  pDOP * 0.01,
                  (long)lat, (long)lon, (long)hMSL,
                  (long)gSpeed, (long)headMot,
                  pps_dt_ms);
  } else {
    g_st.console_skipped++;
  }
}

// ---------------------------------------------------------------------------
// Ten-second report
// ---------------------------------------------------------------------------

uint64_t g_last_report;
uint32_t g_prev_pvt;

void report() {
  const uint32_t n = g_st.pvt - g_prev_pvt;
  g_prev_pvt = g_st.pvt;
  Serial.printf("# pvt=%lu (%.1f/s) dt min/p50/p99/max = %.1f/%.1f/%.1f/%.1f ms over=%lu"
                " | ck_fail=%lu framing=%lu nmea=%lu oversize=%lu skipped=%lu | pps=%lu\n",
                (unsigned long)g_st.pvt, n / 10.0,
                g_dt_min == 0xFFFFFFFFUL ? 0.0 : g_dt_min / 1000.0,
                hist_pct(0.50) / 1000.0,
                hist_pct(0.99) / 1000.0,
                g_dt_max / 1000.0,
                (unsigned long)g_hist_over,
                (unsigned long)g_st.ck_fail, (unsigned long)g_st.framing,
                (unsigned long)g_st.nmea, (unsigned long)g_st.oversize,
                (unsigned long)g_st.console_skipped,
                (unsigned long)g_pps_count);

  if (g_pps_count) {
    Serial.printf("# pps latency p50/p90/p99 = %.1f/%.1f/%.1f ms, unanchored=%lu over60=%lu\n",
                  lat_pct(0.50), lat_pct(0.90), lat_pct(0.99),
                  (unsigned long)g_lat_neg, (unsigned long)g_lat_over);
  }
}

}  // namespace

// ---------------------------------------------------------------------------

void setup() {
  Serial.begin(115200);
  delay(600);
  Serial.println("\n[gps] 02_gps bring-up");
#if GPS_ON_GROVE
  Serial.printf("[gps] Grove: TX G%d -> module RX, RX G%d <- module TX\n",
                PIN_GPS_TX, PIN_GPS_RX);
#else
  Serial.printf("[gps] bottom header: TX G%d -> module RX, RX G%d <- module TX, PPS G%d\n",
                PIN_GPS_TX, PIN_GPS_RX, PIN_GPS_PPS);
#endif

  pinMode(PIN_GPS_PPS, INPUT);
  attachInterrupt(digitalPinToInterrupt(PIN_GPS_PPS), pps_isr, RISING);

  char sw[40] = { 0 }, hw[16] = { 0 };
  while (!(g_baud = probe_baud(sw, sizeof(sw), hw, sizeof(hw)))) {
    Serial.println("[gps] nothing answered UBX at 115200, 38400 or 9600.");
    Serial.println("[gps] check TX and RX are crossed, that the module has 3V3, and that it is u-blox.");
    delay(4000);
  }
  Serial.printf("[gps] answered at %lu: sw=\"%s\" hw=\"%s\"\n", (unsigned long)g_baud, sw, hw);
  if (!strstr(sw, "SPG")) {
    Serial.println("[gps] WARNING: that is not an SPG software string. A real M10 reports SPG 5.x.");
  }

  // Everything except the baud rate, so the link stays up while it applies.
  if (!valset(kCfg, sizeof(kCfg) / sizeof(kCfg[0]))) {
    Serial.println("[gps] VALSET was not accepted. Doubt the key IDs first (README section 5).");
  }

  // Then the baud on its own. The ACK comes back at the old rate, so it is
  // read before the local port moves.
  if (g_baud != GPS_BAUD) {
    const CfgKv b = { kKeyBaud, GPS_BAUD, "CFG-UART1-BAUDRATE" };
    valset(&b, 1);
    delay(150);
    Serial1.updateBaudRate(GPS_BAUD);
    Serial.printf("[gps] local port moved to %lu\n", (unsigned long)GPS_BAUD);
    delay(150);
    g_state = 0;
  }

  valget_report(kCfg, sizeof(kCfg) / sizeof(kCfg[0]));

  g_t_config_done = now_us();
  g_last_report   = g_t_config_done;
  Serial.println("# t_device_us,iTOW_ms,fixType,numSV,pDOP,lat_1e7,lon_1e7,hMSL_mm,"
                 "gSpeed_mm_s,headMot_1e5,pps_to_epoch_ms");
}

void loop() {
  while (Serial1.available()) {
    if (!ubx_feed((uint8_t)Serial1.read())) continue;
    const uint64_t t_rx = now_us();
    if (g_cls == 0x01 && g_id == 0x07 && g_len >= 92) on_pvt(g_buf, t_rx);
  }

  const uint64_t now = now_us();
  if (now - g_last_report >= 10000000ULL) {
    g_last_report = now;
    report();
  }
}
