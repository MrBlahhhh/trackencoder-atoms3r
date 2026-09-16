// BMI270 -> VTP/1 IMU stream (§7).
//
// M5Unified brings the BMI270 up (it owns the 8 KB config-file upload and
// the AtomS3R's internal I2C bus). After that this file talks to the chip's
// registers directly: performance mode, one ODR for accel and gyro, and the
// hardware FIFO in headerless mode, drained every VTP_IMU_DRAIN_MS.
//
// Timestamps. §7 wants t_base to be the acquisition time of sample 0, not the
// readout time. A device draining a FIFO knows its own sampling schedule, so
// sample k is placed at anchor + (k - k_anchor) * period, where period is the
// sensor's measured interval (the BMI270 runs on its own oscillator) and the
// anchor is tracked from the earliest-arriving reads: every drain gives an
// upper bound on when the newest sample was taken, and the minimum of those
// bounds over a two-second window sits on the true schedule plus the fixed
// FIFO_LENGTH read latency. The residual is that latency, about 60 us,
// plus the sensor's own filter group delay, which this does not remove.
//
// Frame layout, headerless, accel + gyro enabled, no aux: 12 bytes, gyro x/y/z
// then accel x/y/z, int16 little-endian. A boot self-check confirms the order
// from gravity and swaps if the chip disagrees with that reading.

#include "vtp_imu.h"
#include "vtp_ble.h"

#include <M5Unified.h>
#include <Preferences.h>
#include <math.h>
#include <string.h>

namespace {

// BMI270 registers
constexpr uint8_t REG_CHIP_ID       = 0x00;
constexpr uint8_t REG_FIFO_LENGTH_0 = 0x24;
constexpr uint8_t REG_FIFO_DATA     = 0x26;
constexpr uint8_t REG_ACC_CONF      = 0x40;
constexpr uint8_t REG_ACC_RANGE     = 0x41;
constexpr uint8_t REG_GYR_CONF      = 0x42;
constexpr uint8_t REG_GYR_RANGE     = 0x43;
constexpr uint8_t REG_FIFO_DOWNS    = 0x45;
constexpr uint8_t REG_FIFO_CONFIG_0 = 0x48;
constexpr uint8_t REG_FIFO_CONFIG_1 = 0x49;
constexpr uint8_t REG_PWR_CONF      = 0x7C;
constexpr uint8_t REG_PWR_CTRL      = 0x7D;
constexpr uint8_t REG_CMD           = 0x7E;
constexpr uint8_t CMD_FIFO_FLUSH    = 0xB0;

constexpr uint8_t ACC_RANGE_8G   = 0x02;   // 1 LSB = 8000 / 32768 mg
constexpr uint8_t GYR_RANGE_1000 = 0x01;   // 1 LSB = 1000 / 32768 deg/s

constexpr size_t  FRAME      = 12;
constexpr size_t  FIFO_BYTES = 2048;
constexpr size_t  MAX_FRAMES = FIFO_BYTES / FRAME;   // 170
constexpr size_t  I2C_CHUNK  = 240;                  // 20 frames per transaction
constexpr int64_t READ_LATENCY_US = 60;              // FIFO_LENGTH read at 400 kHz
constexpr uint64_t WINDOW_US = 2000000;
constexpr int     MAX_BATCH  = 64;

m5::IMU_Base* g_bmi  = nullptr;
TaskHandle_t  g_task = nullptr;

volatile uint16_t g_req_rate    = VTP_IMU_DEFAULT_HZ;
volatile bool     g_rate_change = false;
uint16_t g_rate   = 0;
double   g_period = 1e6 / VTP_IMU_DEFAULT_HZ;   // us, measured after the first window
bool     g_order_swapped = false;
int32_t  g_rest_mg = -1;

// ---- Gyro zero (opcode 0x21) ----------------------------------------------
//
// A BMI270's gyro carries a bias of a few tenths of a deg/s that moves with
// temperature, and yaw is the integral of it: half a deg/s is thirty degrees
// of invented rotation a minute. RaceCapture zeroes this on demand for the
// same reason.
//
// It must not block. handle_request() runs inside the NimBLE GATT write
// callback, so averaging a second of samples there would stall the host task
// and the connection with it. So the drain task keeps a completed window of
// gyro statistics available at all times and the request just reads it: O(1)
// memory, no waiting, and a real answer instead of "accepted, ask later".
//
// The same window says whether the car is moving. A bias is a *constant*
// offset and rotation is a varying one, so the test is peak-to-peak inside
// the window rather than the size of the mean. Testing the mean would refuse
// a perfectly good zeroing on a sensor with a large honest bias, and accept
// one on a trailer turning at a steady rate - baking that rate in forever.
constexpr uint32_t ZERO_WIN_N    = 800;    // 0.5 s at 1600 Hz
constexpr int32_t  ZERO_MAX_P2P  = 655;    // ~20 deg/s peak-to-peak: it is moving
constexpr int32_t  ZERO_MAX_BIAS = 1638;   // ~50 deg/s mean: that is not a bias

struct GyroWin {
  int64_t  sum[3];
  int32_t  lo[3], hi[3];
  uint32_t n;
};
GyroWin g_win_acc = {};                 // the window filling now
volatile bool g_win_valid = false;      // a completed window exists to read
int32_t g_win_mean[3] = {0, 0, 0};      // from the last completed window
int32_t g_win_p2p[3]  = {0, 0, 0};
int32_t g_gyr_bias[3] = {0, 0, 0};      // raw LSB, subtracted from every sample

void win_reset() {
  for (int i = 0; i < 3; i++) {
    g_win_acc.sum[i] = 0;
    g_win_acc.lo[i]  = INT32_MAX;
    g_win_acc.hi[i]  = INT32_MIN;
  }
  g_win_acc.n = 0;
}

inline void win_feed(int16_t gx, int16_t gy, int16_t gz) {
  const int32_t v[3] = { gx, gy, gz };
  for (int i = 0; i < 3; i++) {
    g_win_acc.sum[i] += v[i];
    if (v[i] < g_win_acc.lo[i]) g_win_acc.lo[i] = v[i];
    if (v[i] > g_win_acc.hi[i]) g_win_acc.hi[i] = v[i];
  }
  if (++g_win_acc.n >= ZERO_WIN_N) {
    for (int i = 0; i < 3; i++) {
      g_win_mean[i] = (int32_t)(g_win_acc.sum[i] / (int64_t)g_win_acc.n);
      g_win_p2p[i]  = g_win_acc.hi[i] - g_win_acc.lo[i];
    }
    g_win_valid = true;
    win_reset();
  }
}

// Sampling schedule (§7). The period is the slope of the longest baseline the
// schedule has, from the first window's envelope point to the latest one's.
// Each end carries at most a sample interval of read jitter, so the error
// shrinks as 1/elapsed and there is nothing to converge. The anchor is the
// latest envelope point, so phase error is bounded by one window's jitter.
struct Sched {
  bool     valid;
  uint64_t anchor;      // acquisition time of sample k_anchor: the latest envelope point
  uint64_t k_anchor;
  bool     have_base;
  uint64_t base_t;      // the first envelope point, where the baseline starts
  uint64_t base_k;
  int64_t  win_min;     // smallest (observation - estimate) this window
  uint64_t k_win_min;
  int64_t  t_win_min;   // the observation that produced it
  uint64_t win_start;
  uint32_t windows;     // closed since the schedule started
} g_s;

uint64_t g_k_total = 0;          // samples taken since the schedule last restarted
uint64_t g_last_drain_us = 0;

struct Batch {
  int16_t  v[MAX_BATCH][6];      // ax ay az gx gy gz, wire units
  int      n;
  uint64_t k_first;
  uint64_t wall_first;
  bool     saturated;
} g_b;

uint8_t g_fifo[FIFO_BYTES + FRAME];
uint8_t g_tx[VTP_IMU_HEADER_SIZE + MAX_BATCH * VTP_IMU_SAMPLE_SIZE];

struct { uint32_t frames, batches, i2c_errors, overflows, fifo_max; } g_st;

int odr_code(uint16_t hz) {
  switch (hz) {
  case 25:   return 0x06;
  case 50:   return 0x07;
  case 100:  return 0x08;
  case 200:  return 0x09;
  case 400:  return 0x0A;
  case 800:  return 0x0B;
  case 1600: return 0x0C;
  default:   return -1;
  }
}

bool wr(uint8_t reg, uint8_t val) {
  const bool ok = g_bmi->writeRegister8(reg, val);
  if (!ok) g_st.i2c_errors++;
  delayMicroseconds(500);
  return ok;
}

bool configure(uint16_t hz) {
  const int code = odr_code(hz);
  if (code < 0) return false;
  const uint8_t acc_conf = (uint8_t)(0xA0 | code);   // acc_filter_perf | bwp normal | odr
  const uint8_t gyr_conf = (uint8_t)(0xE0 | code);   // gyr_filter_perf | noise_perf | bwp normal | odr
  bool ok = true;
  ok = wr(REG_PWR_CONF, 0x00) && ok;       // advanced power save off: required above 100 Hz
  delay(1);
  ok = wr(REG_ACC_CONF, acc_conf) && ok;
  ok = wr(REG_ACC_RANGE, ACC_RANGE_8G) && ok;
  ok = wr(REG_GYR_CONF, gyr_conf) && ok;
  ok = wr(REG_GYR_RANGE, GYR_RANGE_1000) && ok;
  ok = wr(REG_FIFO_DOWNS, 0x88) && ok;     // filtered data into the FIFO, no downsampling
  ok = wr(REG_FIFO_CONFIG_0, 0x00) && ok;  // overwrite when full, no sensortime frame
  ok = wr(REG_FIFO_CONFIG_1, 0xC0) && ok;  // accel + gyro, headerless, no aux
  ok = wr(REG_PWR_CTRL, 0x06) && ok;       // acc_en | gyr_en; aux and temp off
  ok = wr(REG_CMD, CMD_FIFO_FLUSH) && ok;
  const uint8_t a = g_bmi->readRegister8(REG_ACC_CONF);
  const uint8_t g = g_bmi->readRegister8(REG_GYR_CONF);
  Serial.printf("[imu] %u Hz: acc_conf 0x%02x gyr_conf 0x%02x (wanted 0x%02x 0x%02x)\n",
                hz, a, g, acc_conf, gyr_conf);
  return ok && a == acc_conf && g == gyr_conf;
}

void stop_stream() {
  wr(REG_FIFO_CONFIG_1, 0x00);
  wr(REG_CMD, CMD_FIFO_FLUSH);
}

void sched_invalidate() { g_s.valid = false; }

uint64_t sched_time_of(uint64_t k) {
  const int64_t dk = (int64_t)(k - g_s.k_anchor);
  return (uint64_t)((int64_t)g_s.anchor + llround((double)dk * g_period));
}

// One observation per drain: this read happened after sample k_last was taken.
void sched_observe(uint64_t t_read, uint64_t k_last) {
  const int64_t t_obs = (int64_t)t_read - READ_LATENCY_US;
  if (!g_s.valid) {
    g_s.valid = true;
    g_s.anchor = (uint64_t)t_obs;
    g_s.k_anchor = k_last;
    g_s.have_base = false;
    g_s.win_min = INT64_MAX;
    g_s.win_start = t_read;
    g_s.windows = 0;
    return;
  }
  const int64_t err = t_obs - (int64_t)sched_time_of(k_last);
  if (err < g_s.win_min) { g_s.win_min = err; g_s.k_win_min = k_last; g_s.t_win_min = t_obs; }
  if (t_read - g_s.win_start < WINDOW_US) return;

  // Window closed. Its minimum is the read that happened soonest after its
  // sample, which is the closest thing to the sample's own time this side of
  // the I2C bus can see.
  if (g_s.win_min != INT64_MAX) {
    if (!g_s.have_base) {
      g_s.base_t = (uint64_t)g_s.t_win_min;
      g_s.base_k = g_s.k_win_min;
      g_s.have_base = true;
    } else if (g_s.k_win_min > g_s.base_k) {
      // The period is the baseline's slope, end to end. The first version of
      // this took half of each window's residual slope; it converged to the
      // same 622.5 us this does, and was replaced anyway because a ratio over
      // the whole run has no gain to tune and nothing to stall in. (The bench
      // note that it had "stalled" was a misread console: see main.cpp.)
      const double p = (double)(g_s.t_win_min - (int64_t)g_s.base_t) / (double)(g_s.k_win_min - g_s.base_k);
      if (p > 0.5 * g_period && p < 2.0 * g_period) g_period = p;   // else a discontinuity slipped past
    }
    g_s.anchor = (uint64_t)g_s.t_win_min;   // phase from the latest point, period from the baseline
    g_s.k_anchor = g_s.k_win_min;
    g_s.windows++;
  }
  g_s.win_min = INT64_MAX;
  g_s.win_start = t_read;
}

size_t batch_cap() {
  const size_t p = vtp_payload_cap();
  if (p < VTP_IMU_HEADER_SIZE + VTP_IMU_SAMPLE_SIZE) return 0;
  const size_t c = (p - VTP_IMU_HEADER_SIZE) / VTP_IMU_SAMPLE_SIZE;
  return c > (size_t)MAX_BATCH ? (size_t)MAX_BATCH : c;
}

// Batches wait here for the radio (§8.3). A refused notification is a stall
// of a connection interval or two, not a reason to lose eighteen samples. On
// the bench (2026-09-02) CAN at 3000 f/s cost this stream 4 % of its samples
// exactly that way while CAN itself, which had a ring, lost none. Eight
// batches is 90 ms at 1600 Hz; past that the oldest goes, and it counts.
//
// t_base and the period are fixed when a batch is queued, not when it is
// sent, so a schedule restart between the two cannot re-stamp it against an
// anchor it never belonged to. seq and dropped are stamped at send time,
// because that is what they count (§8.2, §8.3).
constexpr int TX_RING = 8;
struct TxBatch {
  int16_t  v[MAX_BATCH][6];
  int      n;
  uint64_t t_base;
  uint32_t period;
  bool     saturated;
};
TxBatch  g_txr[TX_RING];
int      g_txr_head = 0, g_txr_tail = 0, g_txr_held = 0;
uint32_t g_txr_max = 0;

void tx_ring_purge() { g_txr_head = g_txr_tail = g_txr_held = 0; }
inline void tx_ring_pop() { g_txr_tail = (g_txr_tail + 1) % TX_RING; g_txr_held--; }

// Encodes and sends the oldest queued batch. True when it went out, which is
// also "there may be more".
bool try_send() {
  if (!g_txr_held) return false;
  VtpStream& s = g_dev.imu;
  if (!g_dev.connected || !s.subscribed) { tx_ring_purge(); return false; }   // nothing accepted for a link

  TxBatch& b = g_txr[g_txr_tail];
  const int n = b.n;
  const size_t cap = batch_cap();
  if (cap == 0 || (size_t)n > cap) {               // MTU under the §2 minimum, or it shrank
    s.add_dropped((uint32_t)n);
    tx_ring_pop();
    return false;
  }

  vtp_imu_header_t h;
  memset(&h, 0, sizeof h);
  h.seq = s.seq;
  h.dropped = s.take_dropped();
  h.t_base = b.t_base;
  h.period = b.period;
  h.count = (uint8_t)n;
  h.flags = VTP_IMU_FLAGS_ACCEL | VTP_IMU_FLAGS_GYRO | (b.saturated ? VTP_IMU_FLAGS_SATURATED : 0);
  h.reserved = 0;

  vtp_imu_sample_t smp[MAX_BATCH];
  for (int i = 0; i < n; i++) {
    smp[i].ax = b.v[i][0]; smp[i].ay = b.v[i][1]; smp[i].az = b.v[i][2];
    smp[i].gx = b.v[i][3]; smp[i].gy = b.v[i][4]; smp[i].gz = b.v[i][5];
    smp[i].t_device = 0;
  }

  const int len = vtp_encode_imu_batch(&h, smp, g_tx, sizeof g_tx);
  if (len < 0) {
    s.add_dropped((uint32_t)n + h.dropped);
    tx_ring_pop();
    Serial.printf("[imu] encoder refused a batch (count %d, period %lu)\n", n, (unsigned long)h.period);
    return false;
  }
  if (!vtp_stream_send(s, g_tx, (size_t)len)) {
    s.add_dropped(h.dropped);   // put the count back; the batch itself stays queued
    return false;
  }
  tx_ring_pop();
  g_st.batches++;
  return true;
}

void pump() {
  for (int i = 0; i < TX_RING && try_send(); i++) {}
}

// Closes the batch being filled and queues it. Sends whatever the radio will
// take right now; the rest waits.
void end_batch() {
  const int n = g_b.n;
  if (n <= 0) return;
  g_b.n = 0;
  if (!g_dev.connected || !g_dev.imu.subscribed) return;   // nobody streaming: nothing was accepted for a link

  if (g_txr_held == TX_RING) {                     // full: the oldest goes, and it counts (§8.3)
    g_dev.imu.add_dropped((uint32_t)g_txr[g_txr_tail].n);
    tx_ring_pop();
  }
  TxBatch& b = g_txr[g_txr_head];
  memcpy(b.v, g_b.v, sizeof(int16_t) * 6 * (size_t)n);
  b.n = n;
  b.t_base = sched_time_of(g_b.k_first);
  b.period = (uint32_t)llround(g_period);
  b.saturated = g_b.saturated;
  g_txr_head = (g_txr_head + 1) % TX_RING;
  g_txr_held++;
  if ((uint32_t)g_txr_held > g_txr_max) g_txr_max = g_txr_held;
  pump();
}

inline int16_t le16(const uint8_t* p) { return (int16_t)(uint16_t)(p[0] | (p[1] << 8)); }

// mg: raw * 8000 / 32768 = raw * 1000 / 4096, rounded to nearest
inline int16_t acc_mg(int16_t raw) {
  const int32_t x = (int32_t)raw * 1000;
  return (int16_t)((x + (x >= 0 ? 2048 : -2048)) / 4096);
}
// 0.05 deg/s units: raw * (1000 / 32768) / 0.05 = raw * 625 / 1024
inline int16_t gyr_u(int16_t raw) {
  const int32_t x = (int32_t)raw * 625;
  return (int16_t)((x + (x >= 0 ? 512 : -512)) / 1024);
}

void push_frame(const uint8_t* f, uint64_t k) {
  const uint8_t* gp = g_order_swapped ? f + 6 : f;
  const uint8_t* ap = g_order_swapped ? f : f + 6;
  const int16_t gx = le16(gp), gy = le16(gp + 2), gz = le16(gp + 4);
  const int16_t ax = le16(ap), ay = le16(ap + 2), az = le16(ap + 4);

  const bool sat = ax == 32767 || ax == -32768 || ay == 32767 || ay == -32768 || az == 32767 || az == -32768 ||
                   gx == 32767 || gx == -32768 || gy == 32767 || gy == -32768 || gz == 32767 || gz == -32768;

  if (g_b.n == 0) {
    g_b.k_first = k;
    g_b.wall_first = vtp_now_us();
    g_b.saturated = false;
  }
  // The window sees the sensor as it is, before the bias is taken off, so a
  // second zeroing measures the residual rather than re-measuring a number it
  // has already applied.
  win_feed(gx, gy, gz);

  // Bias is removed in raw LSB, not in the 0.05 deg/s wire units, so the
  // correction does not inherit the rounding of the unit conversion.
  const int16_t bx = (int16_t)(gx - g_gyr_bias[0]);
  const int16_t by = (int16_t)(gy - g_gyr_bias[1]);
  const int16_t bz = (int16_t)(gz - g_gyr_bias[2]);

  int16_t* v = g_b.v[g_b.n];
  v[0] = acc_mg(ax); v[1] = acc_mg(ay); v[2] = acc_mg(az);
  v[3] = gyr_u(bx);  v[4] = gyr_u(by);  v[5] = gyr_u(bz);
  if (sat) g_b.saturated = true;   // §7.2: a lower bound, not a measurement
  g_b.n++;

  size_t cap = batch_cap();
  if (cap == 0) cap = (size_t)MAX_BATCH;
  if ((size_t)g_b.n >= cap) end_batch();
}

// Ends the batch at a discontinuity (§7) and restarts the schedule.
void discontinuity() {
  end_batch();
  sched_invalidate();
}

void drain() {
  const uint64_t t_read = vtp_now_us();
  uint8_t l[2];
  if (!g_bmi->readRegister(REG_FIFO_LENGTH_0, l, 2)) {
    g_st.i2c_errors++;
    discontinuity();
    return;
  }
  const size_t avail = (size_t)l[0] | ((size_t)(l[1] & 0x3F) << 8);
  if (avail > g_st.fifo_max) g_st.fifo_max = avail;

  if (avail >= FIFO_BYTES - FRAME) {
    // The FIFO wrapped. What is in it is the newest 170 frames; how many were
    // lost before them is a guess from the schedule, reported as a guess.
    uint32_t lost = 0;
    if (g_last_drain_us && g_period > 0) {
      const double expect = (double)(t_read - g_last_drain_us) / g_period;
      if (expect > (double)MAX_FRAMES) lost = (uint32_t)(expect - (double)MAX_FRAMES + 0.5);
    }
    g_st.overflows++;
    discontinuity();
    g_dev.imu.add_dropped(lost);
    wr(REG_CMD, CMD_FIFO_FLUSH);
    g_last_drain_us = t_read;
    return;
  }

  size_t nbytes = (avail / FRAME) * FRAME;
  if (nbytes > MAX_FRAMES * FRAME) nbytes = MAX_FRAMES * FRAME;
  size_t got = 0;
  bool short_read = false;
  while (got < nbytes) {
    size_t chunk = nbytes - got;
    if (chunk > I2C_CHUNK) chunk = I2C_CHUNK;
    if (!g_bmi->readRegister(REG_FIFO_DATA, g_fifo + got, chunk)) {
      g_st.i2c_errors++;
      short_read = true;
      break;
    }
    got += chunk;
  }
  const size_t frames = got / FRAME;

  if (frames) {
    const uint64_t k_first = g_k_total;
    g_k_total += frames;
    sched_observe(t_read, g_k_total - 1);
    for (size_t i = 0; i < frames; i++) push_frame(g_fifo + i * FRAME, k_first + i);
    g_st.frames += frames;
  }
  if (short_read) {
    discontinuity();
    wr(REG_CMD, CMD_FIFO_FLUSH);
  }
  g_last_drain_us = t_read;
}

// Reads a burst at rest and decides which half of a frame is the accelerometer
// from where gravity shows up. Only meaningful on a bench.
void self_check() {
  delay(120);
  uint8_t l[2];
  if (!g_bmi->readRegister(REG_FIFO_LENGTH_0, l, 2)) return;
  size_t avail = (size_t)l[0] | ((size_t)(l[1] & 0x3F) << 8);
  size_t nbytes = (avail / FRAME) * FRAME;
  if (nbytes > 40 * FRAME) nbytes = 40 * FRAME;
  if (nbytes < 8 * FRAME) { Serial.printf("[imu] self-check: only %u bytes in the FIFO after 120 ms\n", (unsigned)avail); return; }
  if (!g_bmi->readRegister(REG_FIFO_DATA, g_fifo, nbytes)) return;

  double m_first = 0, m_second = 0;
  const size_t frames = nbytes / FRAME;
  for (size_t i = 0; i < frames; i++) {
    const uint8_t* f = g_fifo + i * FRAME;
    const double x0 = le16(f), y0 = le16(f + 2), z0 = le16(f + 4);
    const double x1 = le16(f + 6), y1 = le16(f + 8), z1 = le16(f + 10);
    m_first  += sqrt(x0 * x0 + y0 * y0 + z0 * z0);
    m_second += sqrt(x1 * x1 + y1 * y1 + z1 * z1);
  }
  m_first /= frames;
  m_second /= frames;
  // 1 g at +-8 g range is 4096 LSB. The gyro half at rest is near zero.
  const bool second_is_g = m_second > 2500 && m_second < 6000 && m_first < 1500;
  const bool first_is_g  = m_first > 2500 && m_first < 6000 && m_second < 1500;
  if (second_is_g) {
    g_order_swapped = false;
    g_rest_mg = (int32_t)(m_second * 1000.0 / 4096.0);
    Serial.printf("[imu] self-check: gyro then accel, |a| = %ld mg at rest\n", (long)g_rest_mg);
  } else if (first_is_g) {
    g_order_swapped = true;
    g_rest_mg = (int32_t)(m_first * 1000.0 / 4096.0);
    Serial.printf("[imu] self-check: FRAME ORDER SWAPPED (accel first). |a| = %ld mg. Check the datasheet reading.\n",
                  (long)g_rest_mg);
  } else {
    Serial.printf("[imu] self-check: inconclusive (halves %.0f / %.0f LSB). Was the board moving? Keeping gyro-then-accel.\n",
                  m_first, m_second);
  }
  wr(REG_CMD, CMD_FIFO_FLUSH);
}

void imu_task(void*) {
  for (;;) {
    if (g_rate_change) {
      g_rate_change = false;
      const uint16_t r = g_req_rate;
      end_batch();            // §9.6: never reuse a batch across the change
      sched_invalidate();
      if (r == 0) {
        stop_stream();
        g_rate = 0;
      } else if (configure(r)) {
        g_rate = r;
        g_period = 1e6 / r;
      } else {
        stop_stream();
        g_rate = 0;
        Serial.printf("[imu] configure(%u) failed, stream stopped\n", r);
      }
      g_dev.imu_rate_hz = g_rate;
      g_last_drain_us = 0;
      g_k_total = 0;
    }
    // A new connection restarts seq (§8.2); whatever is queued belongs to the
    // old one and is not the new one's to report as dropped.
    if (g_dev.imu.apply_reset()) tx_ring_purge();
    pump();                       // anything the transport refused last pass
    if (g_rate) {
      drain();
      if (g_b.n && vtp_now_us() - g_b.wall_first >= VTP_IMU_BATCH_MAX_AGE_US) end_batch();
    }
    vTaskDelay(pdMS_TO_TICKS(VTP_IMU_DRAIN_MS));
  }
}

}  // namespace

// ---------------------------------------------------------------------------
// Public
// ---------------------------------------------------------------------------

bool vtp_imu_rate_supported(uint16_t hz) { return odr_code(hz) >= 0; }

void vtp_imu_request_rate(uint16_t hz) {
  g_req_rate = hz;
  g_rate_change = true;
}

// Defined below, next to the zeroing they serve.
void bias_load();
void bias_save();

void vtp_imu_begin() {
  win_reset();
  bias_load();
  memset(&g_s, 0, sizeof g_s);
  memset(&g_b, 0, sizeof g_b);
  memset(&g_st, 0, sizeof g_st);

  if (M5.Imu.getType() != m5::imu_t::imu_bmi270) {
    Serial.printf("[imu] no BMI270 (M5Unified imu type %d): IMU capability off\n", (int)M5.Imu.getType());
    return;
  }
  g_bmi = M5.Imu.getImuInstancePtr(0);
  if (!g_bmi) {
    Serial.printf("[imu] M5Unified has no IMU instance: IMU capability off\n");
    return;
  }
  const uint8_t id = g_bmi->readRegister8(REG_CHIP_ID);
  Serial.printf("[imu] BMI270 at 0x%02x, chip id 0x%02x\n", g_bmi->getAddress(), id);
  if (id != 0x24) {
    Serial.printf("[imu] wrong chip id: IMU capability off\n");
    g_bmi = nullptr;
    return;
  }
  if (!configure(VTP_IMU_DEFAULT_HZ)) {
    Serial.printf("[imu] configure failed: IMU capability off\n");
    g_bmi = nullptr;
    return;
  }
  g_rate = VTP_IMU_DEFAULT_HZ;
  g_period = 1e6 / g_rate;
  self_check();

  g_dev.caps |= VTP_CAPABILITIES_IMU;
  g_dev.imu_rate_hz = g_rate;
  g_dev.imu_max_rate_hz = VTP_IMU_MAX_HZ;
  xTaskCreatePinnedToCore(imu_task, "vtp_imu", 8192, nullptr, 5, &g_task, 1);
  Serial.printf("[imu] streaming at %u Hz, +-8 g, +-1000 deg/s, FIFO drained every %d ms\n",
                g_rate, VTP_IMU_DRAIN_MS);
}

// Persisted, because the driver zeroes in the paddock and then shuts the car
// off. A zero that evaporates on the next key cycle is a zero nobody trusts.
void bias_load() {
  Preferences p;
  if (!p.begin("vtpimu", true)) return;
  g_gyr_bias[0] = p.getInt("bx", 0);
  g_gyr_bias[1] = p.getInt("by", 0);
  g_gyr_bias[2] = p.getInt("bz", 0);
  p.end();
  if (g_gyr_bias[0] || g_gyr_bias[1] || g_gyr_bias[2])
    Serial.printf("[imu] gyro zero restored: %ld %ld %ld LSB (%.2f %.2f %.2f deg/s)\n",
                  (long)g_gyr_bias[0], (long)g_gyr_bias[1], (long)g_gyr_bias[2],
                  g_gyr_bias[0] * 1000.0 / 32768.0,
                  g_gyr_bias[1] * 1000.0 / 32768.0,
                  g_gyr_bias[2] * 1000.0 / 32768.0);
}

void bias_save() {
  Preferences p;
  if (!p.begin("vtpimu", false)) {
    Serial.println("[imu] could not open NVS; the zero holds until reboot only");
    return;
  }
  p.putInt("bx", g_gyr_bias[0]);
  p.putInt("by", g_gyr_bias[1]);
  p.putInt("bz", g_gyr_bias[2]);
  p.end();
}

// mode 0: take the zero from the last completed window. mode 1: clear it.
//
// Returns BUSY rather than a bespoke status when the car is moving, because
// the status set is fixed by the VTP schema and BUSY already means "not now,
// ask again" - which is exactly the advice. The console line says why.
uint8_t vtp_imu_zero(uint8_t mode) {
  if (mode == 1) {
    g_gyr_bias[0] = g_gyr_bias[1] = g_gyr_bias[2] = 0;
    bias_save();
    Serial.println("[imu] gyro zero cleared; raw sensor bias is back");
    return VTP_STATUS_OK;
  }
  if (mode != 0) return VTP_STATUS_BAD_PARAMS;

  if (!g_win_valid) {
    Serial.println("[imu] gyro zero refused: no complete window yet, try again in a second");
    return VTP_STATUS_BUSY;
  }
  for (int i = 0; i < 3; i++) {
    if (g_win_p2p[i] > ZERO_MAX_P2P) {
      Serial.printf("[imu] gyro zero refused: axis %d moving, %.1f deg/s peak-to-peak "
                    "over %u samples. Stop the car and repeat.\n",
                    i, g_win_p2p[i] * 1000.0 / 32768.0, (unsigned)ZERO_WIN_N);
      return VTP_STATUS_BUSY;
    }
    if (g_win_mean[i] > ZERO_MAX_BIAS || g_win_mean[i] < -ZERO_MAX_BIAS) {
      Serial.printf("[imu] gyro zero refused: axis %d reads %.1f deg/s, too large to be "
                    "a bias. Check the mount, not the sensor.\n",
                    i, g_win_mean[i] * 1000.0 / 32768.0);
      return VTP_STATUS_BUSY;
    }
  }
  for (int i = 0; i < 3; i++) g_gyr_bias[i] = g_win_mean[i];
  bias_save();
  Serial.printf("[imu] gyro zeroed: %.3f %.3f %.3f deg/s removed "
                "(p2p %.2f %.2f %.2f over %u samples)\n",
                g_gyr_bias[0] * 1000.0 / 32768.0,
                g_gyr_bias[1] * 1000.0 / 32768.0,
                g_gyr_bias[2] * 1000.0 / 32768.0,
                g_win_p2p[0] * 1000.0 / 32768.0,
                g_win_p2p[1] * 1000.0 / 32768.0,
                g_win_p2p[2] * 1000.0 / 32768.0,
                (unsigned)ZERO_WIN_N);
  return VTP_STATUS_OK;
}

void vtp_imu_get_stats(VtpImuStats* o) {
  o->frames = g_st.frames;
  o->batches = g_st.batches;
  o->dropped = g_dev.imu.total_dropped;
  o->i2c_errors = g_st.i2c_errors;
  o->overflows = g_st.overflows;
  o->fifo_max_bytes = g_st.fifo_max;
  o->period_us = g_period;
  o->tx_ring_held = (uint32_t)g_txr_held;
  o->tx_ring_max = g_txr_max;
  o->baseline_s = (g_s.valid && g_s.have_base) ? (uint32_t)((g_s.anchor - g_s.base_t) / 1000000ULL) : 0;
  o->rate_hz = g_rate;
  o->order_swapped = g_order_swapped;
  o->rest_mg = g_rest_mg;
  o->gyr_bias[0] = g_gyr_bias[0];
  o->gyr_bias[1] = g_gyr_bias[1];
  o->gyr_bias[2] = g_gyr_bias[2];
}
