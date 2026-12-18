// The shift light's own GATT service: config, telemetry, a CAN sniffer stream,
// a command channel and the legacy handshake, exactly as the Android app expects
// them. Config and command writes are accepted from any connected client
// (sl_proto.h).
//
// A second service on the same NimBLE server the VTP device already runs. The
// VTP attribute table is not touched and does not know this exists; the two
// share a connection and nothing else. That arrangement is not new here, it is
// what esp32-shift-light-R53-mini has been doing on the car.

#pragma once

#include <stdint.h>

class NimBLEServer;

// Adds the service to an existing server. Must be called before advertising
// starts, and after vtp_shift_begin(), whose config it publishes.
void vtp_shiftble_begin(NimBLEServer* srv);

// Connection lifecycle, driven from vtp_ble.cpp's server callbacks rather than
// registering a second set: NimBLE has one callbacks object per server.
void vtp_shiftble_on_connect(uint16_t conn_handle);
void vtp_shiftble_on_disconnect(uint16_t conn_handle);
void vtp_shiftble_set_mtu(uint16_t mtu);

// From loop(): deferred callback work, telemetry, and one frame batch a pass.
void vtp_shiftble_poll();

bool vtp_shiftble_connected();
bool vtp_shiftble_subscribed();   // telemetry or CAN notifications on, for the link watchdog
