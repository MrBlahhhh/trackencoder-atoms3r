// BMI270 FIFO stream -> VTP/1 IMU characteristic (§7).
#pragma once

#include "vtp_device.h"

// Probes the BMI270 M5Unified brought up, takes over its configuration, and
// starts the drain task. Sets the IMU capability bit and rates in g_dev when
// the sensor is there; leaves them clear when it is not.
void vtp_imu_begin();

bool vtp_imu_rate_supported(uint16_t hz);     // the chip's discrete ODR set

// 0 stops the stream (§9.6). Applied by the drain task, which answers the
// Control request under `ticket` once the chip has taken it.
void vtp_imu_request_rate(uint16_t hz, uint32_t ticket);

// Gyro zero (opcode 0x21). mode 0 takes the bias from the most recent
// half-second window, mode 1 clears it. Returns a VTP_STATUS_*: BUSY when
// the car is moving or no window has completed yet, which means try again
// rather than something is broken. Safe from the GATT write callback: it only
// decides, and vtp_imu_poll() does the NVS write and the console report.
uint8_t vtp_imu_zero(uint8_t mode);

// Smoothing (opcode 0x22, a device extension like 0x21): a first-order
// low-pass on all six axes with time constant `ms`, 0 = raw, applied after
// the gyro zero. Returns BAD_PARAMS above 1000 ms. Kept in NVS, so it holds
// across power cycles as a queryable preference. A connection's samples stay
// raw until it sets this opcode. Safe from the GATT write callback:
// vtp_imu_poll() does the NVS write.
uint8_t  vtp_imu_set_filter(uint16_t ms);
uint16_t vtp_imu_filter_ms();   // saved/requested preference, not implicit activation
void     vtp_imu_begin_connection(); // forget the previous client's filter opt-in

// From loop(): persists a zero set or cleared since the last pass, and prints
// what the last IMU_ZERO request did. Persists a changed smoothing too.
void vtp_imu_poll();

struct VtpImuStats {
  uint32_t frames, batches, dropped, i2c_errors, overflows, fifo_max_bytes;
  double   period_us;        // measured, what goes on the wire after rounding
  uint32_t tx_ring_held, tx_ring_max;   // batches waiting on the radio now, and the high-water mark
  uint32_t baseline_s;       // how long the period has been measured over; its error is ~1 ms / this
  uint16_t rate_hz;
  bool     order_swapped;    // FIFO frame order differed from the datasheet reading
  int32_t  rest_mg;          // |accel| seen during the boot self-check
  int32_t  gyr_bias[3];      // raw LSB being subtracted from every gyro sample
};
void vtp_imu_get_stats(VtpImuStats* out);

// Latest sensor-frame sample, published once per FIFO drain. Read-only copy;
// this never polls I2C or takes over the sensor. Gyro bias has been removed,
// but the telemetry smoothing setting is not applied to this display input.
struct VtpImuReading {
  int16_t accel_mg[3] = {};
  int16_t gyro_u[3] = {};     // 0.05 deg/s, matching VTP wire units
  uint32_t age_ms = 0;
  bool valid = false, saturated = false;
};
void vtp_imu_get_latest(VtpImuReading* out);
