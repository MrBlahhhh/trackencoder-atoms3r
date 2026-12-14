// u-blox M10 (UBX-NAV-PVT) -> VTP/1 gps characteristic (§5).
#pragma once

#include "vtp_device.h"

// Probes the module, configures it, and starts the read task. Sets the GPS
// capability bit and the rates in g_dev when a u-blox part answered and took
// the configuration. When it did not, by 12 s after boot, the bit stays clear
// and a background task keeps trying (b13); it sets the bit when the module
// comes up and has vtp_ble drop the client so it reads Info again.
void vtp_gps_begin();

bool vtp_gps_rate_supported(uint16_t hz);   // what CFG-RATE-MEAS can divide to

// 0 stops the stream (§9.6). Applied by the read task, which answers the
// Control request under `ticket` once the module has taken it.
void vtp_gps_request_rate(uint16_t hz, uint32_t ticket);

// True when a current fix says the car is moving. False with no fix, which
// means "don't know", so it can only ever refuse a gyro zero, never allow one.
bool vtp_gps_moving();

struct VtpGpsStats {
  uint32_t epochs, sent, dropped;
  uint32_t ck_fail, framing, nmea, oversize;
  uint32_t pps;              // PPS pulses since boot: edges one second after the last
  uint32_t unanchored;       // epochs stamped on arrival, no usable PPS anchor
  double   latency_ms;       // last arrival latency against the anchored epoch
  uint16_t rate_hz;
  uint8_t  fix_type, num_sv;
  bool     present;
  bool     fix_ok;           // gnssFixOK with a usable position fix
  uint32_t epoch_age_ms;     // arrival age; stale stats must not look locked
};
void vtp_gps_get_stats(VtpGpsStats* out);
