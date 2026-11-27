#ifdef SL_LOG_STREAM

#include "logstream.h"
#include <Arduino.h>
#include <esp_heap_caps.h>
#include <freertos/FreeRTOS.h>
#include <string.h>
#include <new>
#include <miniz.h>   // the ROM's tdefl (esp_rom/include, S3 and C3), so no deflate code in flash

// One compress at a time takes whole records; CAN records are 12 to 20 bytes.
#define LOG_PLAIN_BYTES  4608
// A stored block of LOG_PLAIN_BYTES is 5 bytes more; deflated is never bigger than that.
#define LOG_PACKED_BYTES 8192
// Compress early once this much is waiting, rather than wait out the flush interval.
#define LOG_EAGER_BYTES  2048
// Greedy parsing and 16 probes: frames repeat their layout every 10 ms, which a short search finds.
#define LOG_DEFLATE_FLAGS (TDEFL_GREEDY_PARSING_FLAG | 16)
// Internal RAM the compressor must leave free: NimBLE, TWAI and the LED driver allocate as they go.
#define LOG_HEAP_RESERVE (48 * 1024)

struct LogBuffers {
  uint8_t plain[LOG_PLAIN_BYTES];
  uint8_t packed[LOG_PACKED_BYTES];
  uint8_t ring[];   // s_ringBytes
};
static LogBuffers*        s_b = nullptr;
static tdefl_compressor*  s_deflate = nullptr;   // null: stored blocks
static uint32_t           s_ringBytes = 0;

// The ring has producers on more than one task.
static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;
static volatile bool s_on = false;
static uint32_t s_head = 0, s_tail = 0, s_used = 0;
static LogStats s_stats{};

// Twins task only.
static size_t   s_packedLen = 0, s_packedSent = 0;
static bool     s_fresh = true, s_startPending = false;
static uint8_t  s_seq = 0;
static uint32_t s_streamAt = 0, s_flushAt = 0, s_statsAt = 0;

bool logStreamBegin() {
  if (s_b) return true;
  // 16 KB of ring in PSRAM; 8 KB internal, where a C3 has about 300 KB in all.
  const bool psram = heap_caps_get_free_size(MALLOC_CAP_SPIRAM) > 0;
  s_ringBytes = psram ? 16384 : 8192;
  const uint32_t caps = psram ? (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) : MALLOC_CAP_8BIT;
  void* mem = heap_caps_malloc(sizeof(LogBuffers) + s_ringBytes, caps);
  if (!mem) { Serial.println("log: no memory for the log stream"); return false; }
  s_b = new (mem) LogBuffers();
  void* d = nullptr;
  if (psram) {
    d = heap_caps_malloc(sizeof(tdefl_compressor), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  } else if (heap_caps_get_largest_free_block(MALLOC_CAP_8BIT) > sizeof(tdefl_compressor) + LOG_HEAP_RESERVE &&
             heap_caps_get_free_size(MALLOC_CAP_8BIT) > sizeof(tdefl_compressor) + LOG_HEAP_RESERVE) {
    d = heap_caps_malloc(sizeof(tdefl_compressor), MALLOC_CAP_8BIT);
  }
  if (d) s_deflate = new (d) tdefl_compressor();
  Serial.printf("log: stream ready, %s, %u B ring, %u B heap free\n",
                s_deflate ? "deflate" : "stored blocks (no room for the compressor)",
                (unsigned)s_ringBytes, (unsigned)heap_caps_get_free_size(MALLOC_CAP_8BIT));
  return true;
}

bool logStreamOn() { return s_on; }
bool logStreamCompressed() { return s_deflate != nullptr; }

void logStreamStart(uint32_t nowMs) {
  if (!logStreamBegin()) return;
  portENTER_CRITICAL(&s_lock);
  s_head = s_tail = s_used = 0;
  s_stats = LogStats{};
  s_on = true;
  portEXIT_CRITICAL(&s_lock);
  s_packedLen = s_packedSent = 0;
  s_fresh = true; s_startPending = false;
  s_flushAt = s_statsAt = nowMs;
}

void logStreamStop() {
  portENTER_CRITICAL(&s_lock);
  s_on = false;
  s_head = s_tail = s_used = 0;
  portEXIT_CRITICAL(&s_lock);
  s_packedLen = s_packedSent = 0;
}

// Under s_lock.
static void ringPut(const uint8_t* d, uint32_t n) {
  uint32_t first = s_ringBytes - s_head;
  if (first > n) first = n;
  memcpy(s_b->ring + s_head, d, first);
  memcpy(s_b->ring, d + first, n - first);
  s_head = (s_head + n) % s_ringBytes;
  s_used += n;
}
static void ringGet(uint8_t* d, uint32_t at, uint32_t n) {
  uint32_t first = s_ringBytes - at;
  if (first > n) first = n;
  memcpy(d, s_b->ring + at, first);
  memcpy(d + first, s_b->ring, n - first);
}

void logStreamRecord(uint8_t type, uint32_t tsMs, const uint8_t* a, uint16_t na, const uint8_t* b, uint16_t nb) {
  if (!s_on || !s_b) return;
  const uint32_t len = uint32_t(na) + nb;
  if (len > LOG_PLAIN_BYTES - 7) return;
  const uint8_t head[7] = {type, uint8_t(len), uint8_t(len >> 8),
                           uint8_t(tsMs), uint8_t(tsMs >> 8), uint8_t(tsMs >> 16), uint8_t(tsMs >> 24)};
  portENTER_CRITICAL(&s_lock);
  if (!s_on || 7 + len > s_ringBytes - s_used) {
    s_stats.recordsDropped++;
    portEXIT_CRITICAL(&s_lock);
    return;
  }
  ringPut(head, 7);
  if (na) ringPut(a, na);
  if (nb) ringPut(b, nb);
  if (s_used > s_stats.ringHighWater) s_stats.ringHighWater = uint16_t(s_used > 0xFFFF ? 0xFFFF : s_used);
  portEXIT_CRITICAL(&s_lock);
}

// Whole records only, so a fresh deflate stream always starts on a record.
static size_t takeRecords(uint8_t* out, size_t max) {
  size_t n = 0;
  portENTER_CRITICAL(&s_lock);
  while (s_used >= 7) {
    uint8_t head[3];
    ringGet(head, s_tail, 3);
    const uint32_t total = 7u + (head[1] | (uint32_t(head[2]) << 8));
    if (n + total > max) break;
    ringGet(out + n, s_tail, total);
    s_tail = (s_tail + total) % s_ringBytes;
    s_used -= total;
    n += total;
  }
  portEXIT_CRITICAL(&s_lock);
  return n;
}

static bool compress(size_t plainLen) {
  s_packedLen = s_packedSent = 0;
  if (!s_deflate) {
    // A stored block (BFINAL 0, BTYPE 00): byte-aligned, so every chunk is one whole block.
    const uint16_t n = uint16_t(plainLen);
    uint8_t* o = s_b->packed;
    o[0] = 0x00;
    o[1] = uint8_t(n); o[2] = uint8_t(n >> 8);
    o[3] = uint8_t(~n); o[4] = uint8_t(uint16_t(~n) >> 8);
    memcpy(o + 5, s_b->plain, plainLen);
    s_packedLen = 5 + plainLen;
    return true;
  }
  const uint8_t* in = s_b->plain;
  size_t inLeft = plainLen;
  for (;;) {
    size_t inN = inLeft, outN = LOG_PACKED_BYTES - s_packedLen;
    tdefl_status st = tdefl_compress(s_deflate, in, &inN, s_b->packed + s_packedLen, &outN, TDEFL_SYNC_FLUSH);
    in += inN; inLeft -= inN; s_packedLen += outN;
    if (st < 0) return false;
    if (!inLeft && !s_deflate->m_output_flush_remaining) return true;
    // 4.6 KB in can't make 8 KB out, even stored; anything else is the compressor going wrong.
    if (s_packedLen >= LOG_PACKED_BYTES) return false;
  }
}

size_t logStreamPacket(uint8_t* pkt, size_t max, uint32_t nowMs) {
  if (!s_on || !s_b || max < 2) return 0;
  if (s_packedSent >= s_packedLen) {
    if (nowMs - s_statsAt >= 1000) {
      s_statsAt = nowMs;
      LogStats copy;
      portENTER_CRITICAL(&s_lock); copy = s_stats; portEXIT_CRITICAL(&s_lock);
      logStreamRecord(LOG_REC_STATS, nowMs, reinterpret_cast<const uint8_t*>(&copy), sizeof copy);
    }
    portENTER_CRITICAL(&s_lock); const uint32_t waiting = s_used; portEXIT_CRITICAL(&s_lock);
    if (!waiting) return 0;
    if (nowMs - s_flushAt < LOG_FLUSH_MS && waiting < LOG_EAGER_BYTES) return 0;
    const size_t plainLen = takeRecords(s_b->plain, LOG_PLAIN_BYTES);
    if (!plainLen) return 0;
    if (s_fresh || nowMs - s_streamAt >= LOG_RESTART_MS) {
      if (s_deflate) tdefl_init(s_deflate, nullptr, nullptr, LOG_DEFLATE_FLAGS);
      s_fresh = false; s_streamAt = nowMs; s_startPending = true;
      portENTER_CRITICAL(&s_lock); s_stats.restarts++; portEXIT_CRITICAL(&s_lock);
    }
    s_flushAt = nowMs;
    if (!compress(plainLen)) {
      // Those records are gone; the next ones open a fresh stream the client can read.
      s_packedLen = s_packedSent = 0; s_fresh = true;
      portENTER_CRITICAL(&s_lock); s_stats.recordsDropped++; portEXIT_CRITICAL(&s_lock);
      return 0;
    }
    portENTER_CRITICAL(&s_lock); s_stats.plainBytes += plainLen; s_stats.packedBytes += s_packedLen; portEXIT_CRITICAL(&s_lock);
  }
  size_t n = s_packedLen - s_packedSent;
  if (n > max - 1) n = max - 1;
  pkt[0] = uint8_t(LOG_PKT_MARK | (s_startPending ? LOG_PKT_START : 0) | (s_seq & 0x3F));
  memcpy(pkt + 1, s_b->packed + s_packedSent, n);
  return n + 1;
}

void logStreamSent(size_t len) {
  if (len < 1) return;
  s_packedSent += len - 1;
  s_startPending = false;
  s_seq++;
}

void logStreamGetStats(LogStats* out) {
  portENTER_CRITICAL(&s_lock);
  *out = s_stats;
  portEXIT_CRITICAL(&s_lock);
}

void logStreamLost() {
  // The rest of this chunk can't be read without what was lost: open a fresh stream next.
  s_packedLen = s_packedSent = 0;
  s_fresh = true; s_startPending = false;
  s_seq++;
  portENTER_CRITICAL(&s_lock); s_stats.packetsLost++; portEXIT_CRITICAL(&s_lock);
}

#endif  // SL_LOG_STREAM
