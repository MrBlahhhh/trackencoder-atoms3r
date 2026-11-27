// AtomS3R Ext, or the AtomS3R with the screen, as a VTP/1 device: Info,
// Control, IMU and CAN live; GPS inert until the MAX-M10S is on the bench.
//
// Everything a client sees is on BLE. This serial console is for the person
// at the bench: one status line a second, and the boot self-checks.

#include <M5Unified.h>

#include "vtp_device.h"
#include "vtp_ble.h"
#include "vtp_imu.h"
#include "vtp_can.h"
#include "vtp_gps.h"
#include "vtp_shift.h"
#include "vtp_shiftble.h"
#include "vtp_display.h"
#include "logstream.h"

VtpDevice g_dev;

namespace {

uint64_t g_last_status = 0;
uint32_t g_prev_can_rx = 0, g_prev_can_fwd = 0, g_prev_imu_frames = 0;
uint32_t g_prev_gps_epochs = 0;
uint32_t g_prev_shift_shows = 0;

// The shift-light section. `show=/s` is the one number worth watching beside
// the IMU counters: it is how often the RMT channel actually ran, which is
// what could plausibly interfere with NimBLE or the 1600 Hz I2C drain. Below
// rpm_start it should read 0, because an unchanged frame is not re-sent.
const char* shift_field() {
  static char s[128];
  VtpShiftStats sh; vtp_shift_get_stats(&sh);
  const uint32_t shows = sh.shows - g_prev_shift_shows;
  g_prev_shift_shows = sh.shows;
  snprintf(s, sizeof s, " | shift %s rpm=%u%s lvl=%u/%u hits=%lu show=%lu sniffdrop=%lu",
           sh.car, sh.rpm, sh.sweeping ? "*" : (sh.fresh ? "" : "?"),
           sh.level, sh.slots, (unsigned long)sh.hits, (unsigned long)shows,
           (unsigned long)sh.sniff_dropped);
  return s;
}

// The log stream, when it is on: plain and sent kB/s, packets/s, and the three ways it loses
// data (records that found the ring full, packets given up on, deflate restarts are normal).
const char* log_field(double win_s) {
  static char s[160];
  static uint32_t prev_plain = 0, prev_packed = 0, prev_pk = 0;
  LogStats st; logStreamGetStats(&st);
  const uint32_t pk = vtp_log_packets();
  if (!logStreamOn()) { s[0] = '\0'; prev_plain = prev_packed = 0; prev_pk = pk; return s; }
  const uint32_t plain = st.plainBytes - prev_plain, packed = st.packedBytes - prev_packed, pks = pk - prev_pk;
  prev_plain = st.plainBytes; prev_packed = st.packedBytes; prev_pk = pk;
  snprintf(s, sizeof s, " | log %s %.1fk>%.1fk/s pk=%lu/s drop=%lu lost=%lu ring<=%u restarts=%u stk=%lu",
           logStreamCompressed() ? "deflate" : "stored",
           plain / win_s / 1000.0, packed / win_s / 1000.0, (unsigned long)llround(pks / win_s),
           (unsigned long)st.recordsDropped, (unsigned long)st.packetsLost, st.ringHighWater, st.restarts,
           (unsigned long)vtp_log_stack_free());
  return s;
}

// The gps section of the status line, empty when no module answered at boot
// so a CAN-and-IMU rig reads exactly as it did before. `lat` is the arrival
// latency against the PPS-anchored epoch, which is what t_device is corrected
// by: 22.9 ms median on the bench. `unanch` counts epochs that had to be
// stamped on arrival instead, and wants to be 0 once the module is locked.
const char* gps_field(const VtpGpsStats& g, double win_s) {
  static char s[160];
  if (!g.present) { s[0] = '\0'; return s; }
  const uint32_t eps = g.epochs - g_prev_gps_epochs;
  g_prev_gps_epochs = g.epochs;
  snprintf(s, sizeof s,
           " | gps %uHz epoch=%lu/s fix=%u sv=%u tx=%lu drop=%lu lat=%.1fms unanch=%lu pps=%lu"
           " ck=%lu fr=%lu nmea=%lu",
           g.rate_hz, (unsigned long)llround((double)eps / win_s),
           g.fix_type, g.num_sv,
           (unsigned long)g.sent, (unsigned long)g.dropped,
           g.latency_ms, (unsigned long)g.unanchored, (unsigned long)g.pps,
           (unsigned long)g.ck_fail, (unsigned long)g.framing, (unsigned long)g.nmea);
  return s;
}

void status_line() {
  const uint64_t now = vtp_now_us();
  VtpBleStats b; vtp_ble_get_stats(&b);
  VtpImuStats i; vtp_imu_get_stats(&i);
  VtpCanStats c; vtp_can_get_stats(&c);
  VtpGpsStats gp; vtp_gps_get_stats(&gp);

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
                "%s%s%s"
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
                gps_field(gp, win_s), shift_field(), log_field(win_s),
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
  vtp_display_begin();  // all backlight I2C before the IMU task starts
  delay(300);

  Serial.printf("\n[vtp] %s, VTP/1 schema %s\n", VTP_FW_BUILD, VTP_SCHEMA_COMMIT);
  Serial.printf("[vtp] M5Unified board id %d (%s), psram %lu bytes, heap %lu\n",
                (int)M5.getBoard(), g_dev.model, (unsigned long)ESP.getPsramSize(), (unsigned long)ESP.getFreeHeap());

  g_dev.caps = VTP_CAPABILITIES_CONTROL;
  vtp_display_boot_stage("STARTING IMU");
  vtp_imu_begin();   // adds the imu bit if the BMI270 answers
  // Strictly before vtp_can_begin(): that call starts the receive task, and
  // the first frame it takes reaches vtp_shift_can_frame(), which divides by
  // a divisor this sets. Nothing in the shift light touches g_dev.caps.
  vtp_shift_begin();
  vtp_display_boot_stage("STARTING CAN");
  vtp_can_begin();   // adds can + masked_subscriptions if TWAI comes up
  vtp_display_boot_stage("LOOKING FOR GPS");
  vtp_gps_begin();   // adds the gps bit if a u-blox part answers on the UART
  vtp_display_boot_stage("STARTING BLUETOOTH");
  vtp_ble_begin();   // reads g_dev.caps: must be last

  Serial.printf("[vtp] ready. caps 0x%08lx: gps %d imu %d can %d control %d masked %d\n",
                (unsigned long)g_dev.caps,
                !!(g_dev.caps & VTP_CAPABILITIES_GPS), !!(g_dev.caps & VTP_CAPABILITIES_IMU),
                !!(g_dev.caps & VTP_CAPABILITIES_CAN), !!(g_dev.caps & VTP_CAPABILITIES_CONTROL),
                !!(g_dev.caps & VTP_CAPABILITIES_MASKED_SUBSCRIPTIONS));
  vtp_display_ready();
}

// Bench console, in every build and not just the stress one. Line based since
// the shift light needs arguments; the bare letters still work, they just want
// an Enter after them now.
//
//   i            the CAN id census - what this car actually sends
//   r            reset it and start counting again
//   d            LCD view and read-only level/gyro diagnostic
//   l ...        shift light: profile, decode, thresholds, strip (`l` to show)
//   w <hex>      watch one id, every field, both byte orders
//   s <fps>      stress build only: synthetic CAN rate, 0 stops
//
// Added because picking a decoder row from a forum table is guesswork, and
// the bus settles it in five seconds.
void console_line(const char* line) {
  if (line[0] == '\0') return;
  if (strcmp(line, "i") == 0)      { vtp_can_census_print(); return; }
  if (strcmp(line, "r") == 0)      { vtp_can_census_reset(); Serial.println("[can] census reset"); return; }
  if (strcmp(line, "d") == 0)      { vtp_display_print(); return; }
#if VTP_CAN_SYNTH
  if (line[0] == 's' && line[1] == ' ') {
    const uint32_t fps = (uint32_t)strtoul(line + 2, nullptr, 10);
    vtp_can_set_synth(fps);
    Serial.printf("[synth] %lu frames/s\n", (unsigned long)fps);
    return;
  }
#endif
  if (vtp_shift_console(line)) return;
  Serial.println("[vtp] i census | r reset | d display | l shift light | w watch id");
}

void console_tick() {
  static char buf[48];
  static size_t n = 0;
  while (Serial.available()) {
    const char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      buf[n] = '\0';
      console_line(buf);
      n = 0;
    } else if (n < sizeof buf - 1) {
      buf[n++] = c;
    }
    // A line longer than the buffer keeps its first 47 characters and drops
    // the rest, rather than wrapping into a second bogus command.
  }
}

void loop() {
  vtp_ble_tick();
  console_tick();
  vtp_shift_tick();     // self-gates to VTP_SHIFT_HZ
  vtp_shiftble_poll();  // telemetry, one frame batch, deferred callback work
  vtp_imu_poll();       // a gyro zero's NVS write and its console line
  vtp_can_poll();       // persist bus speed outside the CAN receive task
  vtp_display_tick();   // LCD only, SPI sprite at 4 Hz; no I2C
  const uint64_t now = vtp_now_us();
  if (now - g_last_status >= 1000000ULL) {
    g_last_status = now;
    status_line();
  }
  delay(10);
}
