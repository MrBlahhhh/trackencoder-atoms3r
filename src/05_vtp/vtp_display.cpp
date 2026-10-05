#include <M5Unified.h>
#include "vtp_display.h"
#include "vtp_display_ui.h"
#include "vtp_device.h"
#include "vtp_ble.h"
#include "vtp_can.h"
#include "vtp_gps.h"
#include "vtp_imu.h"
#include "vtp_shift.h"

namespace {
M5Canvas g_canvas(&M5.Display);
bool g_enabled = false;
m5::Button_Class g_button;
bool g_mount_view = false, g_splash_pending = true;
uint32_t g_ready_ms = 0;
float g_level_accel[3] = {};
bool g_level_primed = false;
vtp_screen::MountState g_mount;
uint32_t g_last_draw_ms = 0, g_last_rate_ms = 0;
uint32_t g_prev_can_rx = 0, g_can_fps = 0;
uint32_t g_prev_imu_frames = 0, g_imu_seen_ms = 0;

struct Surface {
  void fillRect(int x, int y, int w, int h, uint16_t c) { g_canvas.fillRect(x, y, w, h, c); }
  void fillRoundRect(int x, int y, int w, int h, int r, uint16_t c) {
    g_canvas.fillRoundRect(x, y, w, h, r, c);
  }
  void drawLine(int x, int y, int x2, int y2, uint16_t c) { g_canvas.drawLine(x, y, x2, y2, c); }
  void drawCircle(int x, int y, int r, uint16_t c) { g_canvas.drawCircle(x, y, r, c); }
  void fillCircle(int x, int y, int r, uint16_t c) { g_canvas.fillCircle(x, y, r, c); }
  void pushImage(int x, int y, int w, int h, const uint16_t* p) { g_canvas.pushImage(x, y, w, h, p); }
  void text(int x, int y, const char* str, int scale, uint16_t c) {
    g_canvas.setTextSize(scale);
    g_canvas.setTextColor(c);
    g_canvas.drawString(str, x, y);
  }
} g_surface;
}  // namespace

void vtp_display_begin() {
  if (M5.getBoard() != m5::board_t::board_M5AtomS3R) return;
  g_dev.model = "AtomS3R VTP rig";
  // The LP5562 backlight shares the BMI270's I2C bus. Set it only here,
  // before the drain task owns that bus. Rendering after this is SPI only;
  // no M5.update(), Imu.update(), sleep/wake or brightness changes in loop().
  g_canvas.setColorDepth(16);
  if (!g_canvas.createSprite(128, 128)) {
    M5.Display.setBrightness(0);
    M5.Display.sleep();
    Serial.println("[lcd] sprite allocation failed; telemetry continues with LCD off");
    return;
  }
  g_canvas.setFont(&fonts::Font0);
  g_canvas.setTextDatum(lgfx::textdatum_t::top_left);
  g_canvas.setTextWrap(false);
  // Arrays contain native RGB565 words, not byte-swapped SPI data.
  // M5GFX's uint16_t image overload selects rgb565_t when this is true.
  g_canvas.setSwapBytes(true);
  M5.Display.setBrightness(160);
  g_button.setDebounceThresh(30);
  g_enabled = true;
  vtp_display_boot_stage("STARTING LOGGER");
  Serial.println("[lcd] Ryan Racing 128x128, brightness fixed, SPI status at 4Hz");
}

void vtp_display_boot_stage(const char* stage) {
  if (!g_enabled) return;
  vtp_screen::boot(g_surface, stage);
  g_canvas.pushSprite(0, 0);
}

void vtp_display_ready() {
  if (!g_enabled) return;
  g_ready_ms = millis();
  vtp_display_boot_stage("LOGGER READY");
  Serial.println("[lcd] ready logo for 2000ms; telemetry already running");
}

void vtp_display_tick() {
  if (!g_enabled) return;
  const uint32_t now = millis();
  // GPIO41 is the LCD board's screen button (M5Unified's pinned board map).
  // Poll only this GPIO, never M5.update(), which can access other I2C devices.
  g_button.setRawState(now, digitalRead(41) == LOW);
  const bool clicked = g_button.wasClicked();
  if (clicked) {
    g_mount_view = !g_mount_view;
    g_splash_pending = false;
    Serial.printf("[lcd] view: %s\n", g_mount_view ? "mount guide" : "status");
  }
  if (g_splash_pending && now - g_ready_ms < 2000) return;
  g_splash_pending = false;
  if (!clicked && now - g_last_draw_ms < 250) return;
  const uint32_t elapsed = now - g_last_draw_ms;
  g_last_draw_ms = now;
  VtpBleStats b; vtp_ble_get_stats(&b);
  VtpImuStats i; vtp_imu_get_stats(&i);
  VtpCanStats c; vtp_can_get_stats(&c);
  VtpGpsStats gp; vtp_gps_get_stats(&gp);
  VtpShiftStats sh; vtp_shift_get_stats(&sh);
  if (i.frames != g_prev_imu_frames) {
    g_prev_imu_frames = i.frames;
    g_imu_seen_ms = now;
  }
  if (!g_last_rate_ms) {
    g_last_rate_ms = now;
    g_prev_can_rx = c.rx_frames;
  } else if (now - g_last_rate_ms >= 1000) {
    const uint64_t frames = (uint32_t)(c.rx_frames - g_prev_can_rx);
    g_can_fps = (uint32_t)(frames * 1000 / (now - g_last_rate_ms));
    g_prev_can_rx = c.rx_frames;
    g_last_rate_ms = now;
  }
  vtp_screen::State v;
  v.connected = b.connected;
  v.gps_present = gp.present;
  v.gps_fresh = gp.epochs && gp.epoch_age_ms <= 1500;
  v.gps_valid = gp.fix_ok;
  v.satellites = gp.num_sv;
  v.imu_present = (g_dev.caps & VTP_CAPABILITIES_IMU) != 0;
  v.imu_hz = i.rate_hz;
  v.imu_fault = i.i2c_errors || i.overflows;
  v.imu_stale = v.imu_present && i.rate_hz && now - g_imu_seen_ms > 1500;
  v.can_present = (g_dev.caps & VTP_CAPABILITIES_CAN) != 0;
  v.can_ok = c.bus_ok;
  v.can_fps = g_can_fps;
  v.can_kbps = vtp_can_bitrate();
  v.car = sh.car;
  v.rpm_fresh = sh.fresh;
  v.sweeping = sh.sweeping;
  v.rpm = sh.rpm;
  VtpImuReading reading; vtp_imu_get_latest(&reading);
  const bool fresh = reading.valid && reading.age_ms <= 500 && v.imu_present;
  if (!fresh || reading.saturated) g_level_primed = false;
  if (fresh && !reading.saturated) {
    const float alpha = g_level_primed ? (float)elapsed / (elapsed + 200.0f) : 1.0f;
    for (int axis = 0; axis < 3; ++axis) {
      const float value = reading.accel_mg[axis] / 1000.0f;
      g_level_accel[axis] += alpha * (value - g_level_accel[axis]);
    }
    g_level_primed = true;
  }
  const float gx = reading.gyro_u[0] * 0.05f, gy = reading.gyro_u[1] * 0.05f,
              gz = reading.gyro_u[2] * 0.05f;
  // Match M5Unified's AtomS3R board frame: board X = sensor Y, Y = -sensor X.
  // Display-only; VTP telemetry and the phone's mounting solve remain sensor-frame.
  g_mount = vtp_screen::mount_state(g_level_accel[1], -g_level_accel[0], g_level_accel[2],
              std::sqrt(gx * gx + gy * gy + gz * gz), fresh, reading.saturated, vtp_gps_moving());
  if (g_mount_view) vtp_screen::mount(g_surface, g_mount);
  else vtp_screen::status(g_surface, v);
  g_canvas.pushSprite(0, 0);
}

void vtp_display_print() {
  if (!g_enabled) { Serial.println("[lcd] not fitted or disabled"); return; }
  Serial.printf("[lcd] view=%s splash=%d valid=%d clipped=%d moving=%d face_down=%d X=%.1f Y=%.1f gyro=%.2f d/s\n",
      g_mount_view ? "mount guide" : "status", g_splash_pending, g_mount.valid,
      g_mount.saturated, g_mount.moving, g_mount.face_down,
      g_mount.x_deg, g_mount.y_deg, g_mount.gyro_dps);
}
