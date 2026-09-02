// BMI270 FIFO stream -> VTP/1 IMU characteristic (§7).
#pragma once

#include "vtp_device.h"

// Probes the BMI270 M5Unified brought up, takes over its configuration, and
// starts the drain task. Sets the IMU capability bit and rates in g_dev when
// the sensor is there; leaves them clear when it is not.
void vtp_imu_begin();

bool vtp_imu_rate_supported(uint16_t hz);     // the chip's discrete ODR set
void vtp_imu_request_rate(uint16_t hz);       // 0 stops the stream (§9.6)

struct VtpImuStats {
  uint32_t frames, batches, dropped, i2c_errors, overflows, fifo_max_bytes;
  double   period_us;        // measured, what goes on the wire after rounding
  uint32_t tx_ring_held, tx_ring_max;   // batches waiting on the radio now, and the high-water mark
  uint32_t baseline_s;       // how long the period has been measured over; its error is ~1 ms / this
  uint16_t rate_hz;
  bool     order_swapped;    // FIFO frame order differed from the datasheet reading
  int32_t  rest_mg;          // |accel| seen during the boot self-check
};
void vtp_imu_get_stats(VtpImuStats* out);
