// AtomS3R Ext as a VTP/1 device: Info, Control, IMU and CAN live; GPS inert
// until the MAX-M10S is on the bench.
//
// Everything a client sees is on BLE. This serial console is for the person
// at the bench: one status line a second, and the boot self-checks.

#include <M5Unified.h>

#include "vtp_device.h"
#include "vtp_ble.h"
#include "vtp_imu.h"
#include "vtp_can.h"

VtpDevice g_dev;

namespace {

uint64_t g_last_status = 0;
uint32_t g_prev_can_rx = 0, g_prev_can_fwd = 0, g_prev_imu_frames = 0;

void status_line() {
  const uint64_t now = vtp_now_us();
  VtpBleStats b; vtp_ble_get_stats(&b);
  VtpImuStats i; vtp_imu_get_stats(&i);
  VtpCanStats c; vtp_can_get_stats(&c);

  const uint32_t imu_tx = g_dev.imu.tx_window; g_dev.imu.tx_window = 0;
  const uint32_t can_tx = g_dev.can.tx_window; g_dev.can.tx_window = 0;
  const uint32_t imu_fps = i.frames - g_prev_imu_frames; g_prev_imu_frames = i.frames;
  const uint32_t can_rx = c.rx_frames - g_prev_can_rx;   g_prev_can_rx = c.rx_frames;
  const uint32_t can_fwd = c.forwarded - g_prev_can_fwd; g_prev_can_fwd = c.forwarded;

  // Per-second figures over the window that actually elapsed. loop() sleeps
  // 10 ms between checks, so the window is 1.00 to 1.01 s, and dividing by
  // one second over-read every rate here by up to 1 %. That sent the first
  // bench evening (2026-09-02) chasing a BMI270 "1.2 % fast" that is 0.45 %
  // fast, and rewriting a period estimator that had it right all along.
  static uint64_t prev_now = 0;
  const double win_s = prev_now ? (double)(now - prev_now) / 1e6 : 1.0;
  prev_now = now;
  #define PER_S(x) ((unsigned long)llround((double)(x) / win_s))

  Serial.printf("[vtp] t=%lu.%01lus conn=%d mtu=%u"
                " | imu %uHz smp=%lu/s per=%.2fus/%lus seq=%u tx=%lu/s q=%lu<=%lu drop=%lu fifo<=%lu i2cerr=%lu ovf=%lu"
                " | can rx=%lu/s fwd=%lu/s tx=%lu/s drop=%lu ring=%u<=%lu subs=%u err=%lu pass=%lu off=%lu miss=%lu%s synth=%lu"
                " | ctrl req=%lu busy=%lu sent=%lu fail=%lu inert=%lu"
                " | heap %lu min %lu\n",
                (unsigned long)(now / 1000000ULL), (unsigned long)((now / 100000ULL) % 10),
                b.connected ? 1 : 0, b.mtu,
                i.rate_hz, PER_S(imu_fps), i.period_us, (unsigned long)i.baseline_s, g_dev.imu.seq, PER_S(imu_tx), (unsigned long)i.tx_ring_held, (unsigned long)i.tx_ring_max,
                (unsigned long)i.dropped, (unsigned long)i.fifo_max_bytes, (unsigned long)i.i2c_errors,
                (unsigned long)i.overflows,
                PER_S(can_rx), PER_S(can_fwd), PER_S(can_tx), (unsigned long)c.dropped,
                c.ring_held, (unsigned long)c.ring_max,
                c.subs_installed, (unsigned long)c.bus_errors, (unsigned long)c.err_passive,
                (unsigned long)c.bus_off, (unsigned long)(c.rx_missed + c.rx_overrun),
                c.bus_ok ? "" : " BUS-NOT-OK", (unsigned long)c.synth_fps,
                (unsigned long)b.ctrl_requests, (unsigned long)b.ctrl_busy, (unsigned long)b.ctrl_sent,
                (unsigned long)b.ctrl_failed, (unsigned long)b.inert_writes,
                (unsigned long)ESP.getFreeHeap(), (unsigned long)ESP.getMinFreeHeap());
}

}  // namespace

void setup() {
  auto cfg = M5.config();
  cfg.internal_imu = true;
  cfg.serial_baudrate = 115200;
  M5.begin(cfg);
  delay(300);

  Serial.printf("\n[vtp] %s, VTP/1 schema %s\n", VTP_FW_BUILD, VTP_SCHEMA_COMMIT);
  Serial.printf("[vtp] M5Unified board id %d, psram %lu bytes, heap %lu\n",
                (int)M5.getBoard(), (unsigned long)ESP.getPsramSize(), (unsigned long)ESP.getFreeHeap());

  g_dev.caps = VTP_CAPABILITIES_CONTROL;
  vtp_imu_begin();   // adds the imu bit if the BMI270 answers
  vtp_can_begin();   // adds can + masked_subscriptions if TWAI comes up
  vtp_ble_begin();   // reads g_dev.caps: must be last

  Serial.printf("[vtp] ready. caps 0x%08lx: gps %d imu %d can %d control %d masked %d\n",
                (unsigned long)g_dev.caps,
                !!(g_dev.caps & VTP_CAPABILITIES_GPS), !!(g_dev.caps & VTP_CAPABILITIES_IMU),
                !!(g_dev.caps & VTP_CAPABILITIES_CAN), !!(g_dev.caps & VTP_CAPABILITIES_CONTROL),
                !!(g_dev.caps & VTP_CAPABILITIES_MASKED_SUBSCRIPTIONS));
}

void loop() {
  vtp_ble_tick();
#if VTP_CAN_SYNTH
  // Bench console, stress build only: `s <fps>` sets the synthetic CAN rate,
  // `s 0` stops it. Nothing reads the console in the production build.
  static String line;
  while (Serial.available()) {
    const char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (line.startsWith("s ")) {
        const uint32_t fps = (uint32_t)line.substring(2).toInt();
        vtp_can_set_synth(fps);
        Serial.printf("[synth] %lu frames/s\n", (unsigned long)fps);
      }
      line = "";
    } else if (line.length() < 32) {
      line += c;
    }
  }
#endif
  const uint64_t now = vtp_now_us();
  if (now - g_last_status >= 1000000ULL) {
    g_last_status = now;
    status_line();
  }
  delay(10);
}
