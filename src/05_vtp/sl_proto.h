// Shift-light BLE wire format, version 2.
//
// Lifted from esp32-shift-light-R53-mini/src/proto.h, which the Android app
// mirrors field for field. Change a struct here and you have changed the app's
// parser too, and the app is the thing in someone's hand at a track day.
//
// ---------------------------------------------------------------------------
// What version 2 adds, and why the first 32 bytes did not move
// ---------------------------------------------------------------------------
// v1 could name the identifier carrying RPM (`canRpmId`) and its divisor
// (`rpmScaleX10`) and nothing else. That is enough for one car, because the
// field position was a constant in the firmware. Three cars is a different
// problem: the R53 puts RPM at byte 2 little-endian over 6.4, and neither the
// GT86 nor the E82 does. So v2 adds the offset, the width and the byte order,
// plus the index of the car profile they came from.
//
// The four new bytes are appended, and bytes 0..31 are byte-for-byte v1. That
// is deliberate and it buys two things:
//
//   A v2 device accepts a 32-byte v1 write, keeping its own decode fields, so
//   the app can talk to the R53 board already in the car, which runs v1 and is
//   not going to be reflashed to suit a bench rig.
//
//   A v1 device rejects a 36-byte write on length, loudly and immediately,
//   rather than parsing 32 bytes of it and running on a truncated tail. The
//   app is version-aware and sends 32 to a v1 device, but that rejection is
//   the backstop if it ever gets that wrong.
//
// Everything is little-endian and byte-packed. A blob of unexpected length is
// rejected rather than parsed as far as it goes: a short read means the app
// and the firmware disagree, and guessing at the missing tail is how you write
// a redline into a colour field.

#pragma once
#include <stdint.h>

#define SL_PROTO_VERSION   2
#define SL_PROTO_VERSION_1 1   // still accepted on the wire, see above

#define SL_SERVICE_UUID   "6d5f0001-9c2b-4a7e-b8d3-5a1f2c4e8b70"
#define SL_CONFIG_UUID    "6d5f0002-9c2b-4a7e-b8d3-5a1f2c4e8b70"  // read/write
#define SL_TELEMETRY_UUID "6d5f0003-9c2b-4a7e-b8d3-5a1f2c4e8b70"  // notify
#define SL_CANFRAME_UUID  "6d5f0004-9c2b-4a7e-b8d3-5a1f2c4e8b70"  // notify
#define SL_COMMAND_UUID   "6d5f0005-9c2b-4a7e-b8d3-5a1f2c4e8b70"  // write
#define SL_AUTH_UUID      "6d5f0006-9c2b-4a7e-b8d3-5a1f2c4e8b70"  // read challenge, write response

// No device name here on purpose. This board advertises under VTP_DEVICE_NAME
// ("VTP-Atom"), set in vtp_device.h, because the VTP harness and the lab app
// both look for it and there is only one GAP name to go round.
//
// That is also what tells the boards apart. Both this and the R53 board in the
// car advertise SL_SERVICE_UUID, and the app connects to the first match it
// sees, so if the two are ever powered up together the name in the scan result
// ("VTP-Atom" against "R53-Shift") is the only way to know which one answered.

// --- Config -----------------------------------------------------------------
// Written whole, never field by field: a partial write would leave the strip
// running a mix of old and new thresholds, which looks like a firmware bug and
// is not one.

struct __attribute__((packed)) ConfigBlob {
  uint8_t  version;        // SL_PROTO_VERSION, or 1 on a v1 write
  uint8_t  numLeds;        // logical strip length, 1..SL_MAX_LEDS
  uint8_t  brightness;     // FastLED master brightness, 0..255
  uint8_t  flags;          // SL_FLAG_*
  uint16_t rpmStart;       // first LED lights here
  uint16_t rpmMid;         // colour starts crossing from mid toward high
  uint16_t rpmRedline;     // bar full, colour fully at high
  uint16_t rpmBlink;       // whole strip blinks at and above this
  uint16_t blinkPeriodMs;  // full on+off cycle, so 200 is a 5 Hz blink
  uint8_t  colorLow[3];    // R,G,B below rpmMid
  uint8_t  colorMid[3];    // R,G,B at rpmMid
  uint8_t  colorHigh[3];   // R,G,B at rpmRedline
  uint8_t  colorBlink[3];  // R,G,B while blinking
  uint32_t canRpmId;       // identifier carrying RPM (0x316 on the R53)
  uint16_t rpmScaleX10;    // rpm = raw * 10 / rpmScaleX10. 64 => raw / 6.4
  // --- v1 ends here, at 32 bytes. Everything below is v2. ---
  uint8_t  car;            // index into the profile table, SL_CAR_CUSTOM if edited
  uint8_t  rpmOffset;      // index of the field's first byte in the payload
  uint8_t  rpmLen;         // 1 or 2
  uint8_t  rpmEndian;      // SL_RPM_LE / SL_RPM_BE, the order on the wire
};
static_assert(sizeof(ConfigBlob) == 36, "ConfigBlob v2 must stay 36 bytes");

#define SL_CONFIG_SIZE_V1 32
#define SL_CONFIG_SIZE_V2 36
static_assert(SL_CONFIG_SIZE_V2 == sizeof(ConfigBlob), "v2 size must match the struct");

#define SL_FLAG_ENABLED   0x01  // strip off entirely when clear
#define SL_FLAG_MIRRORED  0x02  // fill in pairs from both ends inward
#define SL_FLAG_SIMULATE  0x04  // sweep RPM instead of reading the bus

#define SL_RPM_LE 0
#define SL_RPM_BE 1

// `car` when the decode no longer matches any profile. Kept out of the low
// indices so adding a fourth car never collides with it.
#define SL_CAR_CUSTOM 0xFF

// --- Telemetry --------------------------------------------------------------
// Pushed at a fixed rate whether or not anything changed. A display that stops
// updating is then unambiguously a dropped link, not a quiet bus.

struct __attribute__((packed)) TelemetryBlob {
  uint16_t rpm;
  uint8_t  flags;         // SL_TLM_*
  uint8_t  ledLevel;      // lit LEDs, or pairs when mirrored, for the app's mimic
  uint16_t framesPerSec;  // whole-bus rate, not just the RPM id
  uint16_t rxMissed;      // driver-side overruns since boot, saturating
  uint32_t uptimeSec;
};
static_assert(sizeof(TelemetryBlob) == 12, "TelemetryBlob must stay 12 bytes");

#define SL_TLM_CAN_UP     0x01  // TWAI running, not bus-off or stopped
#define SL_TLM_RPM_FRESH  0x02  // an RPM frame arrived inside SL_RPM_STALE_MS
#define SL_TLM_SIMULATING 0x04  // rpm is synthetic. Never log this as real
#define SL_TLM_UNSAVED    0x08  // live config differs from what is in NVS

// --- CAN frames -------------------------------------------------------------
// Batched, because one notify per frame cannot keep up: a quiet R53 bus is
// already ~150 frames/s and BLE will not carry that as 150 separate packets.

struct __attribute__((packed)) CanFrameRec {
  uint32_t tsMs;      // millis() at capture; wraps every ~49 days
  uint32_t id;
  uint8_t  dlcFlags;  // low nibble = dlc, 0x80 = extended id
  uint8_t  data[8];
};
static_assert(sizeof(CanFrameRec) == 17, "CanFrameRec must stay 17 bytes");

#define SL_FRAME_EXT 0x80

// Upper bound on a batch, not the batch size. Each packet is capped to what the
// negotiated ATT MTU will actually carry, because a notify larger than that is
// truncated rather than fragmented: the count byte then describes more records
// than arrived and the client throws the whole packet away. Android asks for
// MTU 247 and gets all 13; iOS negotiates 185 and gets 10. Both are correct,
// because pkt[0] carries the real count and every client sizes off it.
#define SL_FRAMES_PER_PKT 13   // 1 + 13*17 = 222 bytes, inside a 244-byte MTU

// --- Commands ---------------------------------------------------------------

#define SL_CMD_SAVE        1  // commit live config to NVS
#define SL_CMD_DEFAULTS    2  // reset live config only; the app must still save
#define SL_CMD_STREAM      3  // payload[1]: 0 off, 1 all ids, 2 filtered
#define SL_CMD_FILTER      4  // payload[1..]: up to SL_MAX_FILTER u32 ids
#define SL_CMD_REBOOT      5
#define SL_CMD_IDENTIFY    6  // flash the strip, to tell two boards apart

#define SL_STREAM_OFF      0
#define SL_STREAM_ALL      1
#define SL_STREAM_FILTERED 2

#define SL_MAX_LEDS     32
#define SL_MAX_FILTER   16
#define SL_TELEMETRY_HZ 10

// --- App verification ---------------------------------------------------------
// The R53 firmware's handshake, byte for byte, so the same apps verify here.
// Config and command writes count only from a connection that has answered this
// board's challenge; from any other they are ignored. Per connection:
//   1. Read SL_AUTH_UUID: 16 random bytes, fresh for every connection.
//   2. Write back the first 16 bytes of HMAC-SHA256(key = SHIFTLIGHT_APP_KEY
//      in appkey.h, message = "SLv1" || challenge).
//   3. Read SL_AUTH_UUID again: one byte, SL_AUTH_VERIFIED, once the answer was
//      right; the challenge again if it was not.
// A 16-byte write succeeds at the ATT level, right or wrong: NimBLE-Arduino
// gives a write callback no way to return an error, so step 3 is how an app
// learns the outcome. Nothing is stored; it all ends with the connection.
// Reads, telemetry and the whole VTP service stay open.

#define SL_AUTH_PREFIX        "SLv1"
#define SL_AUTH_PREFIX_LEN    4
#define SL_AUTH_CHALLENGE_LEN 16
#define SL_AUTH_RESPONSE_LEN  16
#define SL_AUTH_VERIFIED      0x01
// Wrong answers a connection gets before the board stops checking them. A
// guess is a 1 in 2^128 shot, so this only keeps a script from filling the log.
#define SL_AUTH_MAX_ATTEMPTS  5

// An RPM reading older than this is reported as no reading. The strip goes dark
// when the bus goes quiet rather than freezing at whatever the engine happened
// to be doing when the wire fell off, which is the one failure that is
// invisible from the driver's seat.
#define SL_RPM_STALE_MS 500
