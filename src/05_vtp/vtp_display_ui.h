// One renderer for the LCD and the host pixel preview. No hardware access.
#pragma once
#include <stdint.h>
#include <stdio.h>
#include "display_logo.h"

namespace vtp_screen {
constexpr uint16_t bg = 0x0862, panel = 0x10c4, edge = 0x2147;
constexpr uint16_t white = 0xef5d, muted = 0x7c30, blue = 0x449f;
constexpr uint16_t gold = 0xee48, green = 0x5ed2, red = 0xf987;

struct State {
  bool connected = false;
  bool gps_present = false, gps_fresh = false, gps_valid = false;
  uint8_t satellites = 0;
  bool imu_present = false, imu_fault = false, imu_stale = false;
  uint16_t imu_hz = 0;
  bool can_present = false, can_ok = false;
  uint32_t can_fps = 0;
  uint16_t can_kbps = 500;
  const char* car = "R53";
  bool rpm_fresh = false, sweeping = false;
  uint16_t rpm = 0;
};

// Surface: fillRect, fillRoundRect, drawLine, fillCircle, pushImage and
// text(x, y, string, integer scale, RGB565 colour). All text is top-left.
template<class Surface> void background(Surface& s) {
  s.fillRect(0, 0, 128, 128, bg);
  for (int n = 0; n < 5; ++n)
    s.drawLine(88 + n * 9, 0, 127, 39 - n * 8, panel);
  s.fillRect(0, 0, 84, 2, blue);
  s.fillRect(84, 0, 44, 2, gold);
}

template<class Surface> void boot(Surface& s, const char* stage) {
  background(s);
  s.text(22, 7, "RYAN RACING", 1, white);
  s.pushImage(16, 22, 96, 86, boot_logo);
  s.fillRect(8, 113, 112, 1, edge);
  // The startup stage is evidence of initialization, not a fake progress bar.
  s.text(10, 119, stage, 1, gold);
}

template<class Surface> void status(Surface& s, const State& v) {
  background(s);
  s.pushImage(5, 5, 40, 36, status_logo);
  s.text(51, 8, "RYAN", 2, white);
  s.text(52, 27, "RACING / VTP", 1, gold);

  s.fillRoundRect(5, 45, 118, 15, 4, panel);
  s.fillCircle(13, 52, 2, v.connected ? green : gold);
  s.text(21, 49, v.connected ? "PHONE LINKED" : "PAIR WITH PHONE",
         1, v.connected ? green : white);

  s.fillRoundRect(5, 65, 57, 36, 4, panel);
  s.fillRoundRect(66, 65, 57, 36, 4, panel);
  s.text(10, 69, "GPS SV", 1, muted);
  s.text(71, 69, "IMU Hz", 1, muted);
  char value[12];
  if (!v.gps_present) snprintf(value, sizeof value, "--");
  else if (!v.gps_fresh) snprintf(value, sizeof value, "..");
  else snprintf(value, sizeof value, "%02u", v.satellites);
  s.text(11, 81, value, 2,
         !v.gps_present ? muted : (v.gps_valid && v.gps_fresh ? green : gold));
  if (!v.imu_present) snprintf(value, sizeof value, "--");
  else if (v.imu_fault || v.imu_stale) snprintf(value, sizeof value, "ERR");
  else snprintf(value, sizeof value, "%u", v.imu_hz);
  s.text(71, 81, value, 2,
         !v.imu_present ? muted : (v.imu_fault || v.imu_stale ? red : white));

  s.fillRect(5, 105, 118, 1, edge);
  char line[22];
  if (!v.can_present || !v.can_ok) snprintf(line, sizeof line, "CAN OFFLINE");
  else if (v.can_fps > 9999) snprintf(line, sizeof line, "CAN %uk  >9999/s", v.can_kbps);
  else snprintf(line, sizeof line, "CAN %uk  %lu/s", v.can_kbps, (unsigned long)v.can_fps);
  s.text(6, 109, line, 1, v.can_present && v.can_ok ? white : red);
  s.fillCircle(118, 112, 2,
               v.can_present && v.can_ok ? (v.can_fps ? green : muted) : red);

  if (v.imu_fault || v.imu_stale) snprintf(line, sizeof line, "IMU: CHECK SENSOR");
  else if (v.sweeping) snprintf(line, sizeof line, "%.5s  LED TEST", v.car);
  else if (v.rpm_fresh) snprintf(line, sizeof line, "%.5s  %u RPM", v.car, v.rpm);
  else if (v.gps_present && !v.gps_fresh) snprintf(line, sizeof line, "GPS: NO UPDATES");
  else if (v.gps_present && !v.gps_valid) snprintf(line, sizeof line, "GPS: SEEKING FIX");
  else snprintf(line, sizeof line, "%.5s  WAITING FOR RPM", v.car);
  s.text(6, 120, line, 1, v.imu_fault || v.imu_stale ? red : gold);
}
}  // namespace vtp_screen
