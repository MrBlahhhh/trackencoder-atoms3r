// NimBLE GATT server for VTP/1: the fixed seven-characteristic attribute
// table (§4.1), advertising (§3.3), Info (§4), and the Control plane (§9).
#pragma once

#include "vtp_device.h"

void vtp_ble_begin();          // call after g_dev.caps is final
void vtp_ble_tick();           // from loop(): deferred connection-parameter request

// Notify one stream. Returns true once the transport accepted the buffer;
// increments seq only then (§8.2). Caller owns the dropped accounting.
bool vtp_stream_send(VtpStream& s, const uint8_t* buf, size_t len);

struct VtpBleStats {
  bool     connected;
  uint16_t mtu;
  uint32_t ctrl_requests, ctrl_busy, ctrl_discarded, ctrl_sent, ctrl_failed;
  uint32_t inert_writes;       // monitor_values + aiding writes, all ignored
};
void vtp_ble_get_stats(VtpBleStats* out);
