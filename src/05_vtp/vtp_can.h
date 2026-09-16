// TWAI listen-only receive -> VTP/1 CAN characteristic (§6), with the
// subscription table the Control plane edits (§9.1, §9.2, §6.8).
#pragma once

#include "vtp_device.h"

// Installs the TWAI driver in listen-only mode and starts the receive task.
// Sets the CAN and masked_subscriptions capability bits and capacities in
// g_dev when the driver came up; leaves them clear when it did not.
void vtp_can_begin();

// The table does not survive a connection (§9.1). Called on connect and on
// disconnect.
void vtp_can_clear_table();

// Control-plane entry points. Each returns a vtp_status_t.
uint8_t vtp_can_reset();
uint8_t vtp_can_subscribe(uint32_t id, uint32_t mask, uint8_t mode, uint16_t arg);
uint8_t vtp_can_unsubscribe(uint32_t id, uint32_t mask);

struct VtpCanStats {
  uint32_t rx_frames, forwarded, batches, dropped;
  uint32_t bus_errors, err_passive, bus_off, rx_missed, rx_overrun, arb_lost;
  uint16_t ring_held;      // frames waiting on the radio right now
  uint32_t ring_max;       // high-water mark since boot: how close the ring came to shedding
  uint32_t synth_fps;      // bench build only: fabricated frames/s, else 0
  uint8_t  subs_installed;
  bool     bus_ok;
};
void vtp_can_get_stats(VtpCanStats* out);

// Every id seen since the last reset, with rate and the most recent payload.
// Setting up a decoder row means knowing what this car actually sends, and
// the bus is the only source that cannot be wrong - two of the three public
// R53 tables disagree about 0x153 alone.
void vtp_can_census_print();
void vtp_can_census_reset();

#if VTP_CAN_SYNTH
// Bench build only (`pio run -e vtp-stress`): fabricate frames at this rate
// through the same path real ones take. 0 stops it.
void vtp_can_set_synth(uint32_t fps);
#endif
