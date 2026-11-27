#pragma once
#include <stdint.h>
#include <stddef.h>

// The log stream (build flag SL_LOG_STREAM): one compressed stream to a logger app that carries
// every frame a log row needs, so a log doesn't depend on frame batches keeping up over Bluetooth.
// Ported from the methanol board's (pwm_controller-fw-rev-e, lib/twins/logstream.*), same packets
// and records, so one decoder reads both. The R53 Logger starts it with SL_CMD_LOG (proto.h).
//
// The VTP-Atom copy (05_vtp, b9) is the R53 carrier's file with three changes: LOG_FLUSH_MS can
// be set from the build, two record types for the VTP IMU and GPS streams, and a stats getter
// for the console. TrackEncoder starts it with the VTP control opcode 0x40 and reads it on its
// own characteristic (vtp_device.h). Keep the rest identical to the carrier's.
//
// Records go into a ring as frames arrive off the filter. The Twins task deflates the ring on the
// fly, raw deflate with a sync flush at least every LOG_FLUSH_MS, and notifies it on the CAN frame
// characteristic. A packet's first byte is LOG_PKT_MARK | (LOG_PKT_START on the first packet of a
// fresh deflate stream) | a 6-bit sequence; a frame batch's first byte is its count (1-13), so a
// client tells the two apart. The stream starts afresh every LOG_RESTART_MS and after any packet
// it gave up on, so a client that missed a packet is back within that.
//
// A C3 has no PSRAM. When the compressor doesn't fit beside NimBLE the stream is stored deflate
// blocks: still raw deflate, so the client's inflater reads it the same way, just bigger.
//
// Inflated, the stream is records back to back, little endian:
//   type u8, length u16 (payload bytes), board ms u32, payload
#define LOG_PKT_MARK  0x80
#define LOG_PKT_START 0x40
// 10 ms, one packet per 100 Hz row (Matt, 2026-11-02). It was 40, which landed four rows per
// packet; each flush costs a few bytes of deflate framing, nothing that matters at this rate.
#ifndef LOG_FLUSH_MS
#define LOG_FLUSH_MS   10
#endif
#define LOG_RESTART_MS 2000

enum LogRecord : uint8_t {
  // id u32 (bit 31 extended), dlc u8, data[dlc]
  LOG_REC_CAN = 1,
  // The R53 carrier: one reply from the board's own K-line rotation. block u8 (the lid read,
  // F0 for DDLI, FF when the request wasn't a block read), status u8 (the K-line reply status,
  // 0 OK), then the reply bytes as the K-line characteristic carries them. On the methanol board
  // the same type is a module's reply to its UDS log program.
  LOG_REC_UDS = 2,
  // The R53 carrier, 100 Hz: version u8 (1), AEM lambda f32 (0 when there's no fresh reading),
  // AEM flags u8 (bit 0 lambda valid, bit 1 sensor fault), AEM supply volts f32.
  LOG_REC_HOST = 3,
  // once a second: LogStats
  LOG_REC_STATS = 4,
  // The VTP-Atom: one VTP/1 IMU notification, byte for byte as it would have gone out on its own
  // characteristic (SPEC.md §7), seq and dropped included, so a VTP decoder reads it unchanged.
  LOG_REC_VTP_IMU = 5,
  // The VTP-Atom: one VTP/1 GPS fix notification, byte for byte (SPEC.md §5).
  LOG_REC_VTP_GPS = 6,
};

struct __attribute__((packed)) LogStats {
  uint32_t recordsDropped;   // records that found the ring full, since the stream started
  uint32_t plainBytes, packedBytes;
  uint32_t packetsLost;      // packets no client took within the give-up time
  uint16_t ringHighWater;    // most bytes the ring held
  uint16_t restarts;
};

// Allocates the ring, and the compressor (about 165 KB) when it fits: PSRAM first, then internal
// RAM with room left for the BLE stack. False only when even the ring doesn't fit.
bool logStreamBegin();
bool logStreamOn();
// True when the stream is deflated, false when it's stored blocks.
bool logStreamCompressed();
// Any task. Starts a fresh deflate stream and clears the ring.
void logStreamStart(uint32_t nowMs);
void logStreamStop();
// Any task. Dropped (and counted) when the ring is full.
void logStreamRecord(uint8_t type, uint32_t tsMs, const uint8_t* a, uint16_t na,
                     const uint8_t* b = nullptr, uint16_t nb = 0);
// Twins task: compresses what's due and fills `pkt` (up to `max` bytes) with the next packet.
// Returns its length, 0 when there is nothing to send yet.
size_t logStreamPacket(uint8_t* pkt, size_t max, uint32_t nowMs);
// After notifying the packet logStreamPacket gave: sent, or given up on.
void logStreamSent(size_t len);
void logStreamLost();
// The counters LOG_REC_STATS carries, for a console line.
void logStreamGetStats(LogStats* out);
