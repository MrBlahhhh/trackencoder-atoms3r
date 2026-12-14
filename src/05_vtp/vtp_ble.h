// NimBLE GATT server for VTP/1: the fixed seven-characteristic attribute
// table (§4.1), advertising (§3.3), Info (§4), and the Control plane (§9).
#pragma once

#include "vtp_device.h"

void vtp_ble_begin();          // call after g_dev.caps is final
void vtp_ble_tick();           // from loop(): deferred connection-parameter request

// A capability bit went on after vtp_ble_begin() (b13: a GPS that came up late).
// The connected client, if any, is dropped from the next tick so it reads Info
// again. Safe from any task.
void vtp_ble_caps_changed();

// Evidence that the central at the other end is alive, from anything that is
// not VTP. The link watchdog in vtp_ble.cpp drops a connection with nothing to
// show for 20 seconds, and it was written when VTP was the only protocol on
// this server: every one of its own stamps is a VTP read, write or CCCD.
//
// A shift-light client is not like a VTP client. It subscribes once and then
// listens, so after the MTU exchange it would go permanently quiet by that
// measure and be hung up on mid-session. Call this from the other service on
// anything that shows the peer is still there.
void vtp_ble_note_peer();

// Notify one stream. Returns true once the transport accepted the buffer;
// increments seq only then (§8.2). Caller owns the dropped accounting.
bool vtp_stream_send(VtpStream& s, const uint8_t* buf, size_t len);

// Answers a rate request the sensor task has now carried out, with the ticket
// it was handed. The response is owed until then (§9), so Control answers
// busy in between and no second request can overwrite the first. A ticket from
// before a disconnect is ignored: that response has nowhere to go.
void vtp_ctrl_complete(uint32_t ticket, uint8_t status);

// Log stream packets the transport took, since boot. For the console's log field.
uint32_t vtp_log_packets();

// Fewest bytes the vtp_log task's stack has had free since boot (FreeRTOS high-water mark).
uint32_t vtp_log_stack_free();

struct VtpBleStats {
  bool     connected;
  uint16_t mtu;
  uint32_t ctrl_requests, ctrl_busy, ctrl_discarded, ctrl_sent, ctrl_failed;
  uint32_t inert_writes;       // monitor_values + aiding writes, all ignored
};
void vtp_ble_get_stats(VtpBleStats* out);
