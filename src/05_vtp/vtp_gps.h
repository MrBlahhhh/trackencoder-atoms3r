// u-blox M10 (UBX-NAV-PVT) -> VTP/1 gps characteristic (§5).
#pragma once

#include "vtp_device.h"

// Probes the module, configures it, and starts the read task. Sets the GPS
// capability bit and the rates in g_dev when a u-blox part answered; leaves
// them clear when it did not, which keeps the characteristic inert exactly as
// it was before this file existed.
void vtp_gps_begin();

bool vtp_gps_rate_supported(uint16_t hz);   // what CFG-RATE-MEAS can divide to
void vtp_gps_request_rate(uint16_t hz);     // 0 stops the stream (§9.6); applied by the read task

struct VtpGpsStats {
  uint32_t epochs, sent, dropped;
  uint32_t ck_fail, framing, nmea, oversize;
  uint32_t pps;              // PPS pulses since boot: edges one second after the last
  uint32_t unanchored;       // epochs stamped on arrival, no usable PPS anchor
  double   latency_ms;       // last arrival latency against the anchored epoch
  uint16_t rate_hz;
  uint8_t  fix_type, num_sv;
  bool     present;
};
void vtp_gps_get_stats(VtpGpsStats* out);
