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
uint32_t g_last_draw_ms = 0, g_last_rate_ms = 0;
uint32_t g_prev_can_rx = 0, g_can_fps = 0;
uint32_t g_prev_imu_frames = 0, g_imu_seen_ms = 0;

struct Surface {
  void fillRect(int x, int y, int w, int h, uint16_t c) { g_canvas.fillRect(x, y, w, h, c); }
  void fillRoundRect(int x, int y, int w, int h, int r, uint16_t c) {
    g_canvas.fillRoundRect(x, y, w, h, r, c);
  }
  void drawLine(int x, int y, int x2, int y2, uint16_t c) { g_canvas.drawLine(x, y, x2, y2, c); }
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
  g_enabled = true;
  vtp_display_boot_stage("STARTING LOGGER");
  Serial.println("[lcd] Ryan Racing 128x128, brightness fixed, SPI status at 4Hz");
}

void vtp_display_boot_stage(const char* stage) {
  if (!g_enabled) return;
  vtp_screen::boot(g_surface, stage);
  g_canvas.pushSprite(0, 0);
}

void vtp_display_tick() {
  if (!g_enabled) return;
  const uint32_t now = millis();
  if (now - g_last_draw_ms < 250) return;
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
  vtp_screen::status(g_surface, v);
  g_canvas.pushSprite(0, 0);
}
