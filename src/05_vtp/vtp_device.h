// Shared state for the VTP/1 device: capabilities, rates, per-stream
// bookkeeping, and the one clock everything is stamped against.
//
// Spec: https://github.com/Lapsmith-app/VTP at the commit below. Every
// section number in comments across src/05_vtp refers to that SPEC.md.

#pragma once

#include <Arduino.h>
#include <stdint.h>
#include <stddef.h>
#include "esp_timer.h"

#include "vtp1.h"
#include "vtp1_encode.h"

#define VTP_SCHEMA_COMMIT "57b08f734007d5d6d0ded61198545cc8333c9c66"
#define VTP_FW_BUILD      "05_vtp b13 vtp-main"
#define VTP_DEVICE_NAME   "VTP-Atom"     // 8 chars: fits the advertisement beside a 128-bit UUID

// ---------------------------------------------------------------------------
// Rates and sizes
// ---------------------------------------------------------------------------

// IMU: the BMI270's ceiling where accel and gyro share one ODR. Both run at
// the same rate because the FIFO is headerless and the spec wants one period
// per batch. IMU_SET_RATE accepts the chip's discrete ODR set (vtp_imu.cpp).
#define VTP_IMU_MAX_HZ       1600
#define VTP_IMU_DEFAULT_HZ   1600

// Flush an IMU batch when it fills to the MTU, or when the oldest sample in
// it is this old. Only matters at low rates: at 1600 Hz an 18-sample batch
// fills in 11 ms.
#define VTP_IMU_BATCH_MAX_AGE_US  40000

// The log stream (b9, device extension, not in VTP/1): CAN, IMU and GPS as records in one
// raw-deflate stream on one characteristic, the format the R53 and F56 boards use (logstream.h).
// A client enables notify on it, sends VTP_OP_LOG_STREAM start, and leaves the three stream
// CCCDs off. In the LS3 on 2026-11-27 the link carried one notification per connection event,
// 66 a second, and three separate streams needed more than that; one deflated stream needs
// about 43 to 55 at IMU 400 Hz and GPS 25 Hz (NOTES.md, b9).
#define VTP_CHAR_LOG_UUID    "56544340-5f05-5b56-af87-dcab2baf2522"
#define VTP_OP_LOG_STREAM    0x40   // [op:u8] 4 start, 0 stop (SL_CMD_LOG's values)
#define VTP_LOG_START        4
#define VTP_LOG_STOP         0
// A packet no notify buffer takes for this long is given up on and the stream restarts,
// so the client reads on from the next packet. The carrier's value.
#define VTP_LOG_GIVE_UP_MS   250

// How often the FIFO is drained. The BMI270 FIFO holds 170 frames (106 ms at
// 1600 Hz); 8 ms keeps each drain to ~13 frames, about 4 ms of I2C at 400 kHz.
#define VTP_IMU_DRAIN_MS     8

// CAN: what this device can forward, not what the bus can carry. To be
// measured in the bench verdict; until then this is the ring-buffer design
// point, and shedding covers the rest (§9.3).
//
// The bit rate is the bus's, not a choice, and it is per car. A receiver at
// the wrong rate hears nothing at all: listen-only means it will not even
// raise error frames while it fails to, so the symptom is a dead bus and the
// cause is this line.
//
//   R53 Mini, 500 kbit/s. The default, because that is the car this rig is
//   going into. Its powertrain pair does not reach OBD2 from the factory and
//   was wired to pins 6 and 14; an AEM gauge sits on the same pair carrying
//   RPM and lambda on 0x180-0x18F. Source: R53_Mini_Kline_Canbus_Logger_
//   Shiftlight/docs/HARDWARE.md, which is a bridge already running on the car.
//
//   Haltech Rebel LS, 1000 kbit/s. What PLAN.md's airtime decisions of
//   2026-09-01 were sized for, and a different car.
//
// Override per build rather than editing this: -D VTP_CAN_BITRATE_KBPS=1000.
#ifndef VTP_CAN_BITRATE_KBPS
#define VTP_CAN_BITRATE_KBPS 500
#endif
#define VTP_CAN_SLOTS        16
#define VTP_CAN_MAX_FPS      2000
#define VTP_CAN_RX_QUEUE     128       // TWAI driver queue: 64 ms at the 2000 f/s claim
#define VTP_CAN_PSTATE       64        // (subscription, identifier) periodic-mode entries

// Frames held between the receive task and the radio (§6.3). A notification
// the stack refuses is a stall of a few connection intervals, not a reason to
// lose data, so frames wait here until the transport takes them. 256 is 128 ms
// at the 2000 f/s claim. Past that the oldest frame goes, because on a live
// bus the newest frame is the one worth having, and the shedding flag is
// raised on the batch that reports it.
#define VTP_CAN_RING         256

// Send a batch when it fills, or when the oldest frame in it is this old.
// §6.1 recommends once per connection interval, which would be 10 ms here.
// But below about 1500 f/s the timer, not the batch size, sets the
// notification rate: 500 f/s on a 10 ms timer is 100 notifications a second
// carrying five frames each, where 33 carrying fifteen would do the same work
// and leave the radio to the IMU. Waiting costs 20 ms of age on the oldest
// frame in a batch and nothing else, because every frame carries its own dt.
#define VTP_CAN_FLUSH_US     20000

// ---------------------------------------------------------------------------
// The clock (§8.1): esp_timer, microseconds since boot, 64-bit, monotonic,
// unaffected by BLE connections. Never disciplined to GNSS here; if a GPS
// with PPS lands, it maps UTC onto this clock rather than steering it.
// ---------------------------------------------------------------------------

static inline uint64_t vtp_now_us() { return (uint64_t)esp_timer_get_time(); }

// ---------------------------------------------------------------------------
// Per-stream bookkeeping (§8.2, §8.3)
// ---------------------------------------------------------------------------

struct VtpStream {
  const char* name;
  volatile bool subscribed;      // CCCD notify enabled by the client
  volatile bool reset_pending;   // set at connect; first notification carries seq 0
  uint16_t seq;                  // next seq to put on the wire
  uint32_t dropped;              // accepted then discarded since the previous notification
  bool     shedding;             // CAN only: dropping right now (§6.3)
  uint32_t total_tx, total_fail, total_dropped, tx_window;

  explicit VtpStream(const char* n)
    : name(n), subscribed(false), reset_pending(false), seq(0), dropped(0),
      shedding(false), total_tx(0), total_fail(0), total_dropped(0), tx_window(0) {}

  void begin_connection() { reset_pending = true; }

  // Called by the owning task right before it builds a notification. Returns
  // true on the pass that actually reset, so a stream holding buffered data
  // can throw away what belongs to the previous connection.
  bool apply_reset() {
    if (!reset_pending) return false;
    reset_pending = false;
    seq = 0;
    dropped = 0;
    shedding = false;
    return true;
  }

  void add_dropped(uint32_t n) {
    total_dropped += n;
    dropped = (dropped > 0xFFFFFFFFu - n) ? 0xFFFFFFFFu : dropped + n;
  }

  // Returns a count taken with take_dropped() for a notification that then did
  // not go out. It went into total_dropped when the drop happened, so it does
  // not go in again: add_dropped() here re-counted it on every refused retry.
  void put_back_dropped(uint32_t n) {
    dropped = (dropped > 0xFFFFFFFFu - n) ? 0xFFFFFFFFu : dropped + n;
  }

  // Saturates on the wire, never wraps (§8.3).
  uint16_t take_dropped() {
    uint32_t d = dropped;
    dropped = 0;
    return d > 65535u ? 65535u : (uint16_t)d;
  }
};

// ---------------------------------------------------------------------------
// Device state
// ---------------------------------------------------------------------------

struct VtpDevice {
  volatile bool     connected = false;
  volatile uint16_t conn_handle = 0xFFFF;
  volatile uint16_t att_mtu = 23;

  uint32_t caps = 0;                       // VTP_CAPABILITIES_* bits. Set at boot; gps alone may go on later (b13)
  volatile uint16_t imu_rate_hz = 0;       // rate in effect, 0 = stopped (§9.6)
  uint16_t imu_max_rate_hz = 0;
  volatile uint16_t gps_rate_hz = 0;       // likewise. 25 is the M10's ceiling
  uint16_t gps_max_rate_hz = 0;
  uint16_t can_slots = 0;
  uint32_t can_max_fps = 0;
  uint8_t  clock_flags = VTP_CLOCK_FLAGS_SURVIVES_RECONNECT;
  const char* model = "AtomS3R Ext VTP rig";   // DIS model string; setup() names the board it found

  VtpStream gps{"gps"};
  VtpStream can{"can"};
  VtpStream imu{"imu"};
};

extern VtpDevice g_dev;

// Largest notification payload right now (§2): ATT MTU less the 3-byte
// notification header. Every batch is sized from this at build time.
static inline size_t vtp_payload_cap() {
  uint16_t m = g_dev.att_mtu;
  return m > 3 ? (size_t)(m - 3) : 0;
}
