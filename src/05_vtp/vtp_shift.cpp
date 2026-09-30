#include "vtp_shift.h"
#include "vtp_device.h"
#include "pins.h"

#define FASTLED_INTERNAL   // the version banner is a compile-time pragma, not news
#include <FastLED.h>
#include <Preferences.h>
#include <Arduino.h>
#include <string.h>
#include <stdlib.h>

ConfigBlob cfg;

namespace {

// ---------------------------------------------------------------------------
// Car profiles
// ---------------------------------------------------------------------------
// `verified` is the field that matters. It says whether the decode below was
// read off that car's own bus or copied out of a table, and only one of these
// three has been. An unverified profile will still light the strip; it will
// light it from whatever 16 bits happen to sit at that offset, which on a
// wrong guess tracks road speed or coolant temperature convincingly enough to
// waste an afternoon. Confirm with `w <id>` before trusting one, then set
// verified here and say where the number came from.
//
// The bit rate is the bus's, not a choice, and a listen-only node at the wrong
// rate hears nothing while raising no error. All three of these are 500, which
// is why VTP_CAN_BITRATE_KBPS still holds it; vtp_shift_begin() shouts if a
// profile ever disagrees with the build.

const ShiftCar CARS[] = {
  // R53 Mini Cooper S, Siemens EMS2000. VERIFIED: this is the decode the
  // K-line/CAN bridge has been running on the car, in
  // R53_Mini_Kline_Canbus_Logger_Shiftlight (canbus.cpp, cfg.canRpmId 0x316,
  // raw = d[3]<<8 | d[2], rpm = raw / 6.4). 0x316 is the BMW DME1 frame and
  // the Mini inherits it.
  { "r53", "R53 Mini Cooper S", 500, 0x316, 2, 2, SL_RPM_LE, 64,
    3500, 6000, 7100, 7100, true },

  // Toyota GT86 / Subaru BRZ, FA20, ZN6/ZC6 powertrain CAN. UNVERIFIED:
  // 0x140 is the frame every public table names for engine data, with RPM as
  // a 1 rpm/bit pair, but the byte offset is exactly the sort of thing those
  // tables get wrong. Run `w 140` and rev it before believing the bar.
  // Fuel cut is 7400-7500.
  { "gt86", "GT86 / BRZ FA20", 500, 0x140, 4, 2, SL_RPM_LE, 10,
    4500, 6500, 7400, 7400, false },

  // BMW 135i, E82, N54/N55 on PT-CAN. UNVERIFIED: 0x0AA is the DME broadcast
  // the E8x/E9x community uses and the quarter-rpm scaling is consistent
  // across those write-ups, but it has not been read off this car. Same
  // treatment: `w aa`, then rev it.
  { "e82", "BMW 135i E82 N54", 500, 0x0AA, 4, 2, SL_RPM_LE, 40,
    4000, 6000, 6800, 6800, false },
};
constexpr uint8_t CAR_COUNT = sizeof(CARS) / sizeof(CARS[0]);

// Which profile a fresh device boots into. -D VTP_SHIFT_CAR=1 to change it
// without editing; NVS overrides both once anything has been saved.
#ifndef VTP_SHIFT_CAR
#define VTP_SHIFT_CAR 0
#endif

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

ConfigBlob  saved;                          // what NVS holds, for SL_TLM_UNSAVED
CRGB        g_leds[SL_MAX_LEDS];
CRGB        g_shadow[SL_MAX_LEDS];          // what was last clocked out
uint8_t     g_shadow_bright = 0xFF;
bool        g_shadow_valid = false;

// Written by the TWAI receive task, read by loop(). Both are single 32-bit
// aligned words, so each store lands whole and no lock is needed. They are
// written a few instructions apart, so a reader can in principle catch a new
// rpm against the previous stamp; the cost of that is one render using a
// staleness that is out by microseconds, which is nothing.
volatile uint16_t g_rpm = 0;
volatile uint32_t g_rpm_ms = 0;
volatile uint32_t g_hits = 0;

// Which decode the cached rpm was read under. Bumped when the id or field
// changes, so a reading from the old decode is stale at once instead of
// driving the strip for the rest of its 500 ms. The receive task reads the
// generation before the fields, so a frame decoded across an edit carries the
// old one and is never taken as current.
volatile uint32_t g_decode_gen = 0;
volatile uint32_t g_rpm_gen = 0;
ConfigBlob        g_decode_of;   // loop() only: the fields g_decode_gen stands for

uint8_t  g_level = 0;
uint32_t g_shows = 0;
uint32_t g_last_render = 0;

// Whole-bus rate, for the phone's status row. Counted in the receive task and
// latched once a second there, so loop() only ever reads a settled value.
volatile uint32_t g_frame_count = 0;
volatile uint16_t g_fps = 0;
uint32_t g_fps_window_ms = 0;

// --- The phone's sniffer ----------------------------------------------------
// Its own ring, deliberately not the VTP one. Different protocol, different
// client, and a phone watching the strip must not be able to stall the VTP
// stream or the other way round. The receive task fills it and loop() drains
// it, so unlike the RPM words this is 17 bytes at a time and needs the lock.
CanFrameRec  g_ring[VTP_SHIFT_FRAME_RING];
uint16_t     g_ring_head = 0, g_ring_tail = 0, g_ring_held = 0;
uint32_t     g_ring_dropped = 0;
uint32_t     g_ring_popped = 0;   // records gone from the tail since boot, sent or dropped
portMUX_TYPE g_ring_mux = portMUX_INITIALIZER_UNLOCKED;

volatile uint8_t g_stream = SL_STREAM_OFF;
uint32_t         g_filter[SL_MAX_FILTER];
volatile uint8_t g_filter_n = 0;

// `w <id>`: the tool for putting an unverified profile on a real car. The
// receive task parks the latest payload for one id here and the console prints
// every 16-bit field in it, both byte orders, as raw and as rpm under the
// configured divisor. Rev the engine, watch which column tracks.
//
// A payload is eight bytes and the reader is on another task, so this one
// needs a lock too: a torn row would print a byte pair that never existed on
// the bus, during the one procedure whose entire job is to tell a real field
// from a coincidence.
volatile uint32_t g_watch_id = 0xFFFFFFFFu;   // sentinel: off
volatile bool     g_watch_have = false;
uint8_t           g_watch_data[8];
uint8_t           g_watch_dlc = 0;
uint32_t          g_watch_last_print = 0;
portMUX_TYPE      g_watch_mux = portMUX_INITIALIZER_UNLOCKED;

Preferences g_prefs;

// Bumped on every change to cfg, from any path, so vtp_shiftble_poll() can
// republish the config characteristic. Console edits never reached it: the
// phone read the boot-time blob, wrote it back with one field changed, and
// undid whatever the console had set.
volatile uint32_t g_cfg_gen = 0;

bool same_decode(const ConfigBlob& a, const ConfigBlob& b) {
  return a.canRpmId == b.canRpmId && a.rpmOffset == b.rpmOffset && a.rpmLen == b.rpmLen &&
         a.rpmEndian == b.rpmEndian && a.rpmScaleX10 == b.rpmScaleX10;
}

void cfg_changed() {
  g_shadow_valid = false;   // thresholds or flags moved, so the last frame proves nothing
  g_cfg_gen = g_cfg_gen + 1;
  // Strip-only edits keep a good reading; a new id or field does not.
  if (!same_decode(cfg, g_decode_of)) {
    g_decode_of = cfg;
    __sync_synchronize();   // cfg is not volatile; the write to it lands before the bump
    g_decode_gen = g_decode_gen + 1;
  }
}

// Fresh means recent and read under the decode in force.
bool rpm_current() {
  return g_rpm_ms != 0 && g_rpm_gen == g_decode_gen && (millis() - g_rpm_ms) < SL_RPM_STALE_MS;
}

// The sweep is live only. Saving it meant the next key cycle booted into a
// 1000-9000 ramp that ignores the bus, on the car, while driving.
ConfigBlob without_sweep(const ConfigBlob& c) {
  ConfigBlob out = c;
  out.flags &= ~SL_FLAG_SIMULATE;
  return out;
}

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------

// Overwrites the car-specific half of a config and leaves the strip half
// alone: switching cars should not forget how many LEDs are fitted.
void load_car(ConfigBlob& c, uint8_t idx) {
  const ShiftCar& s = CARS[idx];
  c.car           = idx;
  c.canRpmId      = s.rpm_id;
  c.rpmOffset     = s.rpm_off;
  c.rpmLen        = s.rpm_len;
  c.rpmEndian     = s.rpm_endian;
  c.rpmScaleX10   = s.rpm_div_x10;
  c.rpmStart      = s.start;
  c.rpmMid        = s.mid;
  c.rpmRedline    = s.redline;
  c.rpmBlink      = s.blink;
}

// The `car` field is a label, not an input: it is whatever profile the decode
// currently matches, or SL_CAR_CUSTOM. Recomputed on every adopted config so a
// phone cannot claim "this is a GT86" while writing R53 numbers, and so the
// console's `(edited)` marker and the app's preset dropdown agree without
// either of them having to be told.
void retag_car(ConfigBlob& c) {
  for (uint8_t i = 0; i < CAR_COUNT; i++) {
    const ShiftCar& s = CARS[i];
    if (c.canRpmId == s.rpm_id && c.rpmOffset == s.rpm_off && c.rpmLen == s.rpm_len &&
        c.rpmEndian == s.rpm_endian && c.rpmScaleX10 == s.rpm_div_x10) {
      c.car = i;
      return;
    }
  }
  c.car = SL_CAR_CUSTOM;
}

void defaults_into(ConfigBlob& c) {
  memset(&c, 0, sizeof c);
  c.version       = SL_PROTO_VERSION;
  c.numLeds       = 8;
  c.brightness    = 75;
  c.flags         = SL_FLAG_ENABLED | SL_FLAG_MIRRORED;
  c.blinkPeriodMs = 200;
  c.colorLow[0]   = 0;   c.colorLow[1]   = 255; c.colorLow[2]   = 0;
  c.colorMid[0]   = 0;   c.colorMid[1]   = 255; c.colorMid[2]   = 0;
  c.colorHigh[0]  = 255; c.colorHigh[1]  = 0;   c.colorHigh[2]  = 0;
  c.colorBlink[0] = 255; c.colorBlink[1] = 0;   c.colorBlink[2] = 0;
  load_car(c, VTP_SHIFT_CAR);
}

// Rejects rather than clamps, for the same reason settingsApply() does in the
// R53 firmware: a blob that fails these did not come from something that
// agrees with this build, and quietly repairing it hides the mismatch until
// the strip does something surprising at 7000 rpm.
bool valid(const ConfigBlob& c) {
  if (c.version != SL_PROTO_VERSION)                return false;
  if (c.numLeds == 0 || c.numLeds > SL_MAX_LEDS)    return false;
  if (c.rpmLen != 1 && c.rpmLen != 2)               return false;
  if (c.rpmOffset + c.rpmLen > 8)                   return false;
  if (c.rpmEndian > SL_RPM_BE)                      return false;
  if (c.rpmScaleX10 == 0)                           return false;
  // Monotonic, else the colour ramp divides by a negative span and the bar
  // fills backwards.
  if (!(c.rpmStart < c.rpmMid && c.rpmMid < c.rpmRedline)) return false;
  if (c.rpmBlink < c.rpmMid)                        return false;
  if (c.blinkPeriodMs < 40 || c.blinkPeriodMs > 5000) return false;
  return true;
}

// ---------------------------------------------------------------------------
// Decode
// ---------------------------------------------------------------------------

// Takes the field description by value, never off cfg. The console and the
// phone both edit cfg from loop() while the receive task is inside this path,
// so reading the offset to bounds-check it and reading it again to index with
// is a check against one value and an access with another. Snapshot once,
// validate the snapshot, use the snapshot.
inline uint16_t decode_raw(const uint8_t* d, uint8_t off, uint8_t len, uint8_t endian) {
  if (len == 1) return d[off];
  const uint8_t a = d[off], b = d[off + 1];
  return (endian == SL_RPM_LE) ? (uint16_t)(a | (b << 8))
                               : (uint16_t)((a << 8) | b);
}

uint16_t rpm_now() {
  if (cfg.flags & SL_FLAG_SIMULATE) {
    // 1000 -> 9000 over ten seconds. Deliberately overshoots every profile's
    // redline so the blink phase gets exercised on the bench.
    const uint32_t t = millis() % 10000u;
    return (uint16_t)(1000 + (t * 8000UL) / 10000u);
  }
  return rpm_current() ? g_rpm : 0;
}

// ---------------------------------------------------------------------------
// Render
// ---------------------------------------------------------------------------

inline CRGB rgb(const uint8_t c[3]) { return CRGB(c[0], c[1], c[2]); }

inline CRGB ramp(const uint8_t a[3], const uint8_t b[3], uint8_t t) {
  return CRGB(a[0] + (((int)b[0] - a[0]) * t) / 255,
              a[1] + (((int)b[1] - a[1]) * t) / 255,
              a[2] + (((int)b[2] - a[2]) * t) / 255);
}

void render(uint16_t rpm) {
  const uint8_t n = cfg.numLeds > SL_MAX_LEDS ? SL_MAX_LEDS : cfg.numLeds;
  // In mirrored mode a slot is a pair lit from both ends inward, so an odd
  // length leaves the middle pixel permanently dark rather than lighting half
  // a pair.
  const bool    mirrored = cfg.flags & SL_FLAG_MIRRORED;
  const uint8_t slots = mirrored ? (n / 2) : n;

  fill_solid(g_leds, SL_MAX_LEDS, CRGB::Black);

  if (!(cfg.flags & SL_FLAG_ENABLED) || slots == 0 || rpm < cfg.rpmStart) {
    g_level = 0;
  } else if (rpm >= cfg.rpmBlink) {
    // Phase taken from the clock rather than a toggled flag. At 20 Hz beside
    // an IMU at 1600 Hz and a radio near its ceiling there will be missed
    // renders, and a toggle turns each one into an inverted blink from there
    // on instead of one skipped frame.
    const bool on = ((millis() / (cfg.blinkPeriodMs / 2)) & 1) == 0;
    if (on) fill_solid(g_leds, n, rgb(cfg.colorBlink));
    g_level = slots;
  } else {
    const uint16_t span = cfg.rpmRedline - cfg.rpmStart;   // valid() guarantees > 0
    uint8_t level = 1 + (uint8_t)(((uint32_t)(rpm - cfg.rpmStart) * (slots - 1)) / span);
    if (level > slots) level = slots;

    CRGB col;
    if (rpm < cfg.rpmMid) {
      col = rgb(cfg.colorLow);
    } else {
      const uint16_t cspan = cfg.rpmRedline - cfg.rpmMid;  // valid() guarantees > 0
      uint32_t t = ((uint32_t)(rpm - cfg.rpmMid) * 255) / cspan;
      col = ramp(cfg.colorMid, cfg.colorHigh, t > 255 ? 255 : (uint8_t)t);
    }

    for (uint8_t i = 0; i < level; i++) {
      g_leds[i] = col;
      if (mirrored) g_leds[n - 1 - i] = col;
    }
    g_level = level;
  }

  // WS2812B latches, so a frame identical to the last one does not need
  // sending. Idling below rpmStart is the common case in traffic and it costs
  // nothing at all this way. It also keeps the RMT channel quiet, which is the
  // thing this rig is here to find out whether NimBLE minds.
  if (g_shadow_valid && g_shadow_bright == cfg.brightness &&
      memcmp(g_shadow, g_leds, sizeof g_leds) == 0) {
    return;
  }
  memcpy(g_shadow, g_leds, sizeof g_leds);
  g_shadow_bright = cfg.brightness;
  g_shadow_valid = true;

  FastLED.setBrightness(cfg.brightness);
  FastLED.show();
  g_shows++;
}

// ---------------------------------------------------------------------------
// Console
// ---------------------------------------------------------------------------

const char* car_key(uint8_t idx) { return idx < CAR_COUNT ? CARS[idx].key : "custom"; }

void print_cfg() {
  const bool known = cfg.car < CAR_COUNT;
  Serial.printf("[shift] car %s (%s)%s\n",
                car_key(cfg.car), known ? CARS[cfg.car].name : "edited decode",
                (known && !CARS[cfg.car].verified) ? "  DECODE UNVERIFIED" : "");
  Serial.printf("[shift] rpm id %03lX byte %u len %u %s div %.1f\n",
                (unsigned long)cfg.canRpmId, cfg.rpmOffset, cfg.rpmLen,
                cfg.rpmEndian == SL_RPM_LE ? "le" : "be", cfg.rpmScaleX10 / 10.0);
  Serial.printf("[shift] start %u mid %u red %u blink %u every %u ms\n",
                cfg.rpmStart, cfg.rpmMid, cfg.rpmRedline, cfg.rpmBlink, cfg.blinkPeriodMs);
  Serial.printf("[shift] %u led on G%d, brightness %u, %s, %s%s%s\n",
                cfg.numLeds, PIN_SHIFT_LED, cfg.brightness,
                (cfg.flags & SL_FLAG_MIRRORED) ? "mirrored" : "linear",
                (cfg.flags & SL_FLAG_ENABLED) ? "on" : "off",
                (cfg.flags & SL_FLAG_SIMULATE) ? ", SWEEPING" : "",
                vtp_shift_unsaved() ? ", unsaved" : "");
  Serial.printf("[shift] hits %lu, rpm %u%s\n",
                (unsigned long)g_hits, g_rpm, rpm_current() ? "" : " (stale)");
}

void print_help() {
  Serial.println("[shift] l                      show config");
  Serial.println("[shift] l car <r53|gt86|e82>   load a profile, discarding edits");
  Serial.println("[shift] l id <hex>             rpm frame id");
  Serial.println("[shift] l at <off> <1|2> <le|be> <divx10>");
  Serial.println("[shift] l rpm <start> <mid> <red> <blink>");
  Serial.println("[shift] l led <n> <brightness> <0|1 mirrored>");
  Serial.println("[shift] l on | l off | l sweep | l save | l default");
  Serial.println("[shift] w <hex> | w off        watch one id, every field, both orders");
}

// Applies `next` only if it validates, so a bad line leaves the running config
// untouched and says so.
bool commit(ConfigBlob& next, const char* what) {
  retag_car(next);
  if (!valid(next)) {
    Serial.printf("[shift] rejected: %s would make the config invalid\n", what);
    return false;
  }
  cfg = next;
  cfg_changed();
  print_cfg();
  return true;
}

// sscanf's %u reads 32 bits and these fields are 8 or 16, so each number is
// checked against its field before the cast. Cast first and `l led 264` was
// 8 LEDs, which valid() then passed.
bool fits(unsigned v, unsigned max, const char* what) {
  if (v <= max) return true;
  Serial.printf("[shift] rejected: %s %u is out of range (max %u)\n", what, v, max);
  return false;
}

void watch_print() {
  uint8_t d[8];
  portENTER_CRITICAL(&g_watch_mux);
  const uint8_t dlc = g_watch_dlc;
  memcpy(d, g_watch_data, sizeof d);
  portEXIT_CRITICAL(&g_watch_mux);

  char line[160];
  int n = snprintf(line, sizeof line, "[watch] %03lX [%u]",
                   (unsigned long)g_watch_id, dlc);
  for (int b = 0; b < dlc && b < 8; b++)
    n += snprintf(line + n, sizeof line - n, " %02X", d[b]);
  Serial.println(line);

  // Every adjacent pair, both orders, raw and scaled by the divisor in force.
  // One of these columns is the tachometer and the rest are not; revving the
  // engine settles it in about five seconds.
  for (int b = 0; b + 1 < dlc && b + 1 < 8; b++) {
    const uint16_t le = (uint16_t)(d[b] | (d[b + 1] << 8));
    const uint16_t be = (uint16_t)((d[b] << 8) | d[b + 1]);
    Serial.printf("[watch]   byte %d-%d  le %5u -> %5lu    be %5u -> %5lu\n",
                  b, b + 1, le, (unsigned long)((uint32_t)le * 10 / cfg.rpmScaleX10),
                  be, (unsigned long)((uint32_t)be * 10 / cfg.rpmScaleX10));
  }
}

}  // namespace

// ---------------------------------------------------------------------------
// Public
// ---------------------------------------------------------------------------

void vtp_shift_defaults() {
  defaults_into(cfg);
  cfg_changed();
}

// A running sweep is not an unsaved change: counting it as one showed the app
// an Unsaved badge that invited exactly the save that used to persist it.
bool vtp_shift_unsaved() {
  const ConfigBlob live = without_sweep(cfg);
  return memcmp(&live, &saved, sizeof live) != 0;
}

bool vtp_shift_save() {
  const ConfigBlob to_store = without_sweep(cfg);
  g_prefs.begin("vtpshift", false);
  const size_t n = g_prefs.putBytes("cfg", &to_store, sizeof to_store);
  g_prefs.end();
  if (n == sizeof to_store) { saved = to_store; return true; }
  return false;
}

uint32_t vtp_shift_config_gen() { return g_cfg_gen; }

// Accepts a v1 blob as well as a v2 one. See the header of sl_proto.h: a v1
// write is 32 bytes and leaves this device's decode fields exactly as they
// were, which is what lets the same app drive the R53 board still running v1.
bool vtp_shift_apply(const uint8_t* data, size_t len) {
  ConfigBlob next = cfg;

  if (len == SL_CONFIG_SIZE_V2) {
    memcpy(&next, data, SL_CONFIG_SIZE_V2);
    if (next.version != SL_PROTO_VERSION) return false;
  } else if (len == SL_CONFIG_SIZE_V1) {
    // Bytes 32..35 stay as they are: a v1 client does not know they exist and
    // must not be able to zero them by omission.
    memcpy(&next, data, SL_CONFIG_SIZE_V1);
    if (next.version != SL_PROTO_VERSION_1) return false;
    next.version = SL_PROTO_VERSION;
  } else {
    return false;
  }

  retag_car(next);
  if (!valid(next)) return false;
  cfg = next;
  cfg_changed();
  return true;
}

uint16_t vtp_shift_rpm()       { return rpm_now(); }
uint8_t  vtp_shift_level()     { return g_level; }
// g_fps is only latched when a frame arrives, so a bus that went quiet would
// keep reporting its last rate. Past two windows with no latch, it is 0.
uint16_t vtp_shift_frames_per_sec() {
  return (millis() - g_fps_window_ms) >= 2000u ? 0 : g_fps;
}
uint8_t  vtp_shift_car_count() { return CAR_COUNT; }
const ShiftCar* vtp_shift_car(uint8_t idx) { return idx < CAR_COUNT ? &CARS[idx] : nullptr; }

bool vtp_shift_rpm_fresh() {
  if (cfg.flags & SL_FLAG_SIMULATE) return true;
  return rpm_current();
}

void vtp_shift_identify() {
  const uint8_t n = cfg.numLeds > SL_MAX_LEDS ? SL_MAX_LEDS : cfg.numLeds;
  for (int flash = 0; flash < 3; flash++) {
    fill_solid(g_leds, n, CRGB::White);
    FastLED.show();
    delay(120);
    fill_solid(g_leds, SL_MAX_LEDS, CRGB::Black);
    FastLED.show();
    delay(120);
  }
  g_shows += 6;
  g_shadow_valid = false;   // the strip is black and the shadow says otherwise
}

void vtp_shift_set_stream(uint8_t mode) {
  if (mode > SL_STREAM_FILTERED) return;
  g_stream = mode;
  if (mode == SL_STREAM_OFF) {
    // Drop what is held rather than hand the next client a backlog from
    // someone else's session.
    portENTER_CRITICAL(&g_ring_mux);
    g_ring_popped += g_ring_held;
    g_ring_head = g_ring_tail = g_ring_held = 0;
    portEXIT_CRITICAL(&g_ring_mux);
  }
}

void vtp_shift_set_filter(const uint32_t* ids, size_t n) {
  if (n > SL_MAX_FILTER) n = SL_MAX_FILTER;
  portENTER_CRITICAL(&g_ring_mux);
  for (size_t i = 0; i < n; i++) g_filter[i] = ids[i];
  g_filter_n = (uint8_t)n;
  portEXIT_CRITICAL(&g_ring_mux);
}

size_t vtp_shift_peek_frames(CanFrameRec* out, size_t max, uint32_t* first) {
  size_t n = 0;
  portENTER_CRITICAL(&g_ring_mux);
  *first = g_ring_popped;
  uint16_t i = g_ring_tail;
  while (n < max && n < g_ring_held) {
    out[n++] = g_ring[i];
    i = (i + 1) % VTP_SHIFT_FRAME_RING;
  }
  portEXIT_CRITICAL(&g_ring_mux);
  return n;
}

// The receive task may have pushed some of the peeked records out as oldest
// in the meantime; they are already gone and counted, so only the rest move.
// (One that was sent and then pushed out counts as a drop it was not. That
// window is one notify call long.)
void vtp_shift_commit_frames(uint32_t first, size_t n) {
  portENTER_CRITICAL(&g_ring_mux);
  const int32_t ahead = (int32_t)(first + (uint32_t)n - g_ring_popped);
  uint32_t k = ahead > 0 ? (uint32_t)ahead : 0;
  if (k > g_ring_held) k = g_ring_held;
  g_ring_tail = (uint16_t)((g_ring_tail + k) % VTP_SHIFT_FRAME_RING);
  g_ring_held = (uint16_t)(g_ring_held - k);
  g_ring_popped += k;
  portEXIT_CRITICAL(&g_ring_mux);
}

void vtp_shift_begin() {
  defaults_into(cfg);
  memset(&saved, 0, sizeof saved);   // nothing committed yet, so `unsaved` is true

  g_prefs.begin("vtpshift", true);
  ConfigBlob stored;
  const size_t n = g_prefs.getBytes("cfg", &stored, sizeof stored);
  g_prefs.end();
  if (n == sizeof stored && valid(stored)) {
    // Firmware before b2 could save the sweep. A board carrying one boots on
    // the bus instead.
    if (stored.flags & SL_FLAG_SIMULATE) Serial.println("[shift] stored config had the sweep on; ignored");
    stored = without_sweep(stored);
    cfg = stored;
    saved = stored;
    Serial.println("[shift] config from NVS");
  } else {
    // Leave `saved` zeroed so the app is offered a Save: defaults are running
    // but are not committed, and saying otherwise loses the first edit on the
    // next power cycle.
    Serial.printf("[shift] defaults (stored %u bytes)\n", (unsigned)n);
  }
  g_decode_of = cfg;   // generation 0 is this decode

  FastLED.addLeds<WS2812B, PIN_SHIFT_LED, GRB>(g_leds, SL_MAX_LEDS);
  fill_solid(g_leds, SL_MAX_LEDS, CRGB::Black);
  FastLED.setBrightness(cfg.brightness);
  FastLED.show();
  memcpy(g_shadow, g_leds, sizeof g_leds);
  g_shadow_bright = cfg.brightness;
  g_shadow_valid = true;
  g_shows++;

  if (cfg.car < CAR_COUNT) {
    const ShiftCar& c = CARS[cfg.car];
    if (c.can_kbps != VTP_CAN_BITRATE_KBPS) {
      // Worth a shout, because the symptom is indistinguishable from a dead
      // bus: listen-only at the wrong rate hears nothing and raises no error
      // frame while it fails to.
      Serial.printf("[shift] *** %s is a %u kbit bus and this build is %u. "
                    "Rebuild with -D VTP_CAN_BITRATE_KBPS=%u ***\n",
                    c.name, c.can_kbps, (unsigned)VTP_CAN_BITRATE_KBPS, c.can_kbps);
    }
    if (!c.verified) {
      Serial.printf("[shift] %s decode is UNVERIFIED. Confirm with `w %lX` "
                    "on the car before trusting the bar.\n",
                    c.name, (unsigned long)cfg.canRpmId);
    }
  }
  print_cfg();
}

void vtp_shift_can_frame(uint32_t id29, uint8_t dlc, const uint8_t* data) {
  const uint32_t now_ms = millis();
  g_frame_count = g_frame_count + 1;
  if (now_ms - g_fps_window_ms >= 1000u) {
    g_fps = g_frame_count > 0xFFFFu ? 0xFFFFu : (uint16_t)g_frame_count;
    g_frame_count = 0;
    g_fps_window_ms = now_ms;
  }

  // Matched on the bare 29-bit id. Bit 29 marks an extended frame in id29, but
  // everything that sets these ids (`l id`, `w`, the phone's sniffer list) has
  // the bare id, so comparing id29 whole never matched an extended frame.
  const uint32_t id = id29 & 0x1FFFFFFFu;

  if (id == g_watch_id && dlc) {
    const uint8_t k = dlc > 8 ? 8 : dlc;
    portENTER_CRITICAL(&g_watch_mux);
    memcpy(g_watch_data, data, k);
    g_watch_dlc = k;
    portEXIT_CRITICAL(&g_watch_mux);
    g_watch_have = true;
  }

  // The phone's sniffer.
  const uint8_t stream = g_stream;
  if (stream != SL_STREAM_OFF) {
    bool want = (stream == SL_STREAM_ALL);
    if (!want) {
      const uint8_t fn = g_filter_n;
      for (uint8_t i = 0; i < fn; i++) {
        if (g_filter[i] == id) { want = true; break; }
      }
    }
    if (want) {
      CanFrameRec r;
      r.tsMs     = now_ms;
      r.id       = id;
      r.dlcFlags = (uint8_t)((dlc & 0x0F) | ((id29 & (1u << 29)) ? SL_FRAME_EXT : 0));
      memset(r.data, 0, sizeof r.data);
      memcpy(r.data, data, dlc > 8 ? 8 : dlc);

      portENTER_CRITICAL(&g_ring_mux);
      if (g_ring_held == VTP_SHIFT_FRAME_RING) {
        // Oldest goes. On a live bus the newest frame is the one worth having,
        // and a sniffer that stalls the receive task to keep a stale one would
        // be a worse trade than a gap in the phone's list.
        g_ring_tail = (g_ring_tail + 1) % VTP_SHIFT_FRAME_RING;
        g_ring_held--;
        g_ring_dropped++;
        g_ring_popped++;
      }
      g_ring[g_ring_head] = r;
      g_ring_head = (g_ring_head + 1) % VTP_SHIFT_FRAME_RING;
      g_ring_held++;
      portEXIT_CRITICAL(&g_ring_mux);
    }
  }

  // Before the fields: cfg_changed() bumps it after cfg is written, so a frame
  // decoded under a half-written or replaced decode carries the old number.
  const uint32_t gen = g_decode_gen;
  __sync_synchronize();   // cfg is not volatile; keep its reads after this one
  if (id != cfg.canRpmId) return;

  const uint8_t  off = cfg.rpmOffset, len = cfg.rpmLen, end = cfg.rpmEndian;
  const uint16_t div = cfg.rpmScaleX10;
  // valid() enforces all of these before any of it reaches cfg, so this is here
  // purely to cover the instant during an edit when the four fields above are
  // not yet each other's.
  if (div == 0 || (len != 1 && len != 2) || off + len > dlc || off + len > 8) return;

  const uint32_t rpm = (uint32_t)decode_raw(data, off, len, end) * 10u / div;
  g_rpm = rpm > 0xFFFFu ? 0xFFFFu : (uint16_t)rpm;
  g_rpm_gen = gen;
  g_rpm_ms = now_ms;
  g_hits = g_hits + 1;   // one writer, so read-modify-write is safe; ++ on a volatile is not
}

void vtp_shift_tick() {
  const uint32_t now = millis();

  if (g_watch_id != 0xFFFFFFFFu && g_watch_have && now - g_watch_last_print >= 250) {
    g_watch_last_print = now;
    g_watch_have = false;
    watch_print();
  }

  if (now - g_last_render < (1000u / VTP_SHIFT_HZ)) return;
  g_last_render = now;
  render(rpm_now());
}

bool vtp_shift_console(const char* line) {
  if (line[0] == 'w' && (line[1] == '\0' || line[1] == ' ')) {
    const char* a = line[1] ? line + 2 : "";
    while (*a == ' ') a++;
    if (*a == '\0') { print_help(); return true; }
    if (strcmp(a, "off") == 0) {
      g_watch_id = 0xFFFFFFFFu;
      Serial.println("[watch] off");
      return true;
    }
    g_watch_id = (uint32_t)strtoul(a, nullptr, 16);
    g_watch_have = false;
    Serial.printf("[watch] %03lX, every field both orders, 4/s. `w off` to stop.\n",
                  (unsigned long)g_watch_id);
    return true;
  }

  if (line[0] != 'l' || (line[1] != '\0' && line[1] != ' ')) return false;

  const char* a = line[1] ? line + 2 : "";
  while (*a == ' ') a++;
  if (*a == '\0') { print_cfg(); return true; }

  ConfigBlob next = cfg;
  char w1[16] = {0}, w2[16] = {0};
  unsigned v1 = 0, v2 = 0, v3 = 0, v4 = 0;

  if (sscanf(a, "car %15s", w1) == 1) {
    for (uint8_t i = 0; i < CAR_COUNT; i++) {
      if (strcmp(w1, CARS[i].key) == 0) {
        load_car(next, i);
        if (commit(next, "that profile") && !CARS[i].verified) {
          Serial.printf("[shift] %s decode is UNVERIFIED. `w %lX` on the car first.\n",
                        CARS[i].name, (unsigned long)next.canRpmId);
        }
        return true;
      }
    }
    Serial.printf("[shift] no car `%s`. Known:", w1);
    for (uint8_t i = 0; i < CAR_COUNT; i++) Serial.printf(" %s", CARS[i].key);
    Serial.println();
    return true;
  }
  if (sscanf(a, "id %x", &v1) == 1) {
    if (!fits(v1, 0x1FFFFFFFu, "id")) return true;
    next.canRpmId = v1;
    commit(next, "that id");
    return true;
  }
  if (sscanf(a, "at %u %u %15s %u", &v1, &v2, w2, &v3) == 4) {
    if (strcmp(w2, "le") != 0 && strcmp(w2, "be") != 0) {
      Serial.println("[shift] byte order must be le or be");
      return true;
    }
    if (!fits(v1, 7, "offset") || !fits(v2, 2, "length") || !fits(v3, 0xFFFF, "divisor")) return true;
    next.rpmOffset   = (uint8_t)v1;
    next.rpmLen      = (uint8_t)v2;
    next.rpmEndian   = strcmp(w2, "be") == 0 ? SL_RPM_BE : SL_RPM_LE;
    next.rpmScaleX10 = (uint16_t)v3;
    commit(next, "that field");
    return true;
  }
  if (sscanf(a, "rpm %u %u %u %u", &v1, &v2, &v3, &v4) == 4) {
    if (!fits(v1, 0xFFFF, "start") || !fits(v2, 0xFFFF, "mid") ||
        !fits(v3, 0xFFFF, "redline") || !fits(v4, 0xFFFF, "blink")) return true;
    next.rpmStart = (uint16_t)v1; next.rpmMid = (uint16_t)v2;
    next.rpmRedline = (uint16_t)v3; next.rpmBlink = (uint16_t)v4;
    commit(next, "those thresholds");
    return true;
  }
  if (sscanf(a, "led %u %u %u", &v1, &v2, &v3) == 3) {
    if (!fits(v1, SL_MAX_LEDS, "led count") || !fits(v2, 255, "brightness")) return true;
    next.numLeds    = (uint8_t)v1;
    next.brightness = (uint8_t)v2;
    next.flags = v3 ? (next.flags | SL_FLAG_MIRRORED) : (next.flags & ~SL_FLAG_MIRRORED);
    commit(next, "that strip");
    return true;
  }
  if (strcmp(a, "on") == 0 || strcmp(a, "off") == 0) {
    if (a[1] == 'n') cfg.flags |= SL_FLAG_ENABLED; else cfg.flags &= ~SL_FLAG_ENABLED;
    cfg_changed();
    Serial.printf("[shift] %s\n", (cfg.flags & SL_FLAG_ENABLED) ? "on" : "off");
    return true;
  }
  if (strcmp(a, "sweep") == 0) {
    cfg.flags ^= SL_FLAG_SIMULATE;
    cfg_changed();
    Serial.printf("[shift] sweep %s (never saved)\n",
                  (cfg.flags & SL_FLAG_SIMULATE) ? "on, 1000-9000 over 10 s" : "off");
    return true;
  }
  if (strcmp(a, "save") == 0) {
    Serial.println(vtp_shift_save() ? "[shift] saved" : "[shift] SAVE FAILED");
    return true;
  }
  if (strcmp(a, "default") == 0) { vtp_shift_defaults(); print_cfg(); return true; }

  print_help();
  return true;
}

void vtp_shift_get_stats(VtpShiftStats* out) {
  out->rpm      = rpm_now();
  out->fresh    = vtp_shift_rpm_fresh();
  out->level    = g_level;
  out->slots    = (cfg.flags & SL_FLAG_MIRRORED) ? (cfg.numLeds / 2) : cfg.numLeds;
  out->hits     = g_hits;
  out->shows    = g_shows;
  out->sweeping = (cfg.flags & SL_FLAG_SIMULATE) != 0;
  out->car      = car_key(cfg.car);
  portENTER_CRITICAL(&g_ring_mux);
  out->sniff_dropped = g_ring_dropped;
  portEXIT_CRITICAL(&g_ring_mux);
}
