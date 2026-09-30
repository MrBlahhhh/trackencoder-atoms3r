// Shift light: a WS2812B strip driven from an RPM field decoded out of the
// same TWAI receive path that feeds the VTP CAN stream (§6).
//
// This sits beside VTP rather than inside it. The VTP attribute table is
// untouched: no extra characteristic, no capability bit, no Control opcode, so
// it stays exactly the fixed seven the spec pins at VTP_SCHEMA_COMMIT. The
// shift light's own GATT service is a second, independent service on the same
// server, in vtp_shiftble.cpp, and the R53 firmware has been running that
// arrangement on the car for months.
//
// Three cars, one binary. The decode is not a constant because 0x316 at byte 2
// over 6.4 is one car's answer; the profile table carries a car's identifier,
// field position, width, byte order and divisor, and every one of those is
// editable from the console or from the phone, and persisted to NVS. That
// matters more than it sounds: picking a decoder row out of a forum table is
// guesswork, two of the three public R53 tables disagree about 0x153 alone,
// and the only source that cannot be wrong is the bus. `w <id>` on the console
// exists to read it off the car.

#pragma once

#include <stdint.h>
#include <stddef.h>
#include "sl_proto.h"

#define VTP_SHIFT_MAX_LEDS SL_MAX_LEDS

// Render rate. Fast enough that the bar tracks a throttle blip, slow enough
// that the RMT channel is busy for well under a percent of wall clock.
#define VTP_SHIFT_HZ 20

// Frames held for the phone's sniffer. Separate from the VTP ring on purpose:
// they are different protocols with different clients, and a phone that is
// only watching the strip should not be able to stall the VTP stream or the
// other way round. 256 records is 4.3 KB.
#define VTP_SHIFT_FRAME_RING 256

// A car. Everything here is a starting point the phone or the console can
// override; `verified` says whether the decode was read off that car's own bus
// or copied out of a table.
struct ShiftCar {
  const char* key;          // what you type after `l car`
  const char* name;
  uint16_t    can_kbps;
  uint32_t    rpm_id;
  uint8_t     rpm_off, rpm_len, rpm_endian;
  uint16_t    rpm_div_x10;
  uint16_t    start, mid, redline, blink;
  bool        verified;
};

// The live config, in the exact layout the phone reads and writes.
extern ConfigBlob cfg;

void vtp_shift_begin();

// From the TWAI receive task, on every frame the driver hands over. Cheap: one
// comparison against the configured id for the overwhelming majority.
void vtp_shift_can_frame(uint32_t id29, uint8_t dlc, const uint8_t* data);

// From loop(). Self-gates to VTP_SHIFT_HZ, so calling it every pass is right.
void vtp_shift_tick();

// A console line with the leading command letter still on it. Returns true if
// this module owned the line.
bool vtp_shift_console(const char* line);

// --- What the BLE service needs ---------------------------------------------

bool     vtp_shift_apply(const uint8_t* data, size_t len);  // validate then adopt
void     vtp_shift_defaults();                              // live copy only
bool     vtp_shift_save();                                  // commit to NVS, never the sweep
bool     vtp_shift_unsaved();                               // live differs from NVS, sweep aside
uint32_t vtp_shift_config_gen();                            // changes whenever cfg does
uint16_t vtp_shift_rpm();          // 0 when stale, which is how the strip reads it
bool     vtp_shift_rpm_fresh();
uint8_t  vtp_shift_level();
uint16_t vtp_shift_frames_per_sec();
void     vtp_shift_identify();     // blocking flash, main task only
uint8_t  vtp_shift_car_count();
const ShiftCar* vtp_shift_car(uint8_t idx);

// Sniffer plumbing for the phone's CAN screen. Records leave the ring only
// once the transport has taken them: peek, send, then commit what was sent.
void   vtp_shift_set_stream(uint8_t mode);                 // SL_STREAM_*
void   vtp_shift_set_filter(const uint32_t* ids, size_t n);
size_t vtp_shift_peek_frames(CanFrameRec* out, size_t max, uint32_t* first);
void   vtp_shift_commit_frames(uint32_t first, size_t n);

struct VtpShiftStats {
  uint16_t    rpm;
  bool        fresh;
  uint8_t     level;
  uint8_t     slots;
  uint32_t    hits;      // frames matching the configured id since boot
  uint32_t    shows;     // FastLED.show() calls: what the RMT channel actually cost
  bool        sweeping;
  const char* car;
  // Sniffer records the ring pushed out as oldest since boot. Telemetry's
  // rxMissed is the driver's overruns by protocol, so this is console only.
  uint32_t    sniff_dropped;
};
void vtp_shift_get_stats(VtpShiftStats* out);
