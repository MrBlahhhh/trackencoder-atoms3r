// NimBLE GATT server for VTP/1.
//
// The attribute table is fixed (§4.1): all seven characteristics exist
// whatever the capability bits say. A characteristic without its capability
// bit is inert: its CCCD accepts a write and nothing is ever sent on it. gps
// is inert only when no module answered at boot. monitor_values rejects
// writes, aiding discards them, and neither has a capability bit here.
//
// One deviation, stated: NimBLE-Arduino 2.x gives an onWrite callback no way
// to return an ATT error, so monitor_values is declared write-with-encryption.
// An unencrypted write gets the ATT "insufficient encryption" error the spec
// asks for; a bonded, encrypted client's write is accepted and ignored.

#include "vtp_ble.h"
#include "vtp_imu.h"
#include "vtp_can.h"
#include "vtp_shiftble.h"
#include "sl_proto.h"
#include "vtp_gps.h"
#include "logstream.h"

#include <NimBLEDevice.h>
#include <string.h>

namespace {

NimBLEServer*         g_srv      = nullptr;
NimBLECharacteristic* g_info_chr = nullptr;
NimBLECharacteristic* g_gps_chr  = nullptr;
NimBLECharacteristic* g_can_chr  = nullptr;
NimBLECharacteristic* g_imu_chr  = nullptr;
NimBLECharacteristic* g_ctrl_chr = nullptr;
NimBLECharacteristic* g_mon_chr  = nullptr;
NimBLECharacteristic* g_aid_chr  = nullptr;
NimBLECharacteristic* g_log_chr  = nullptr;
volatile bool         g_log_subscribed = false;
// Start and stop are carried out by log_task, the only task that compresses and sends, as the
// carrier does them on the task that sends. 0xFF: nothing asked.
volatile uint8_t      g_log_req = 0xFF;

TaskHandle_t g_ctrl_task = nullptr;

/*
 * When the central was last provably there.
 *
 * A peripheral can be left holding a connection that no longer exists. Seen
 * on 2026-09-16: the Atom reported conn=1 with mtu=23 and no subscriptions
 * *after* the phone's Bluetooth adapter had been disabled and re-enabled,
 * which no live link can survive. onDisconnect never ran, so g_dev.connected
 * stayed true, and the advertising watchdog below could not help because it
 * only acts when that flag is false. The radio was then unreachable until
 * someone reset the board over USB - which at a track means nobody.
 *
 * So: anything that could only have come from a central alive at the other
 * end stamps this. A link with nothing to show for VTP_BLE_DEAD_US is
 * dropped, which lets onDisconnect run, which lets advertising restart.
 */
volatile uint64_t g_last_peer_us = 0;

// Generous against the gap between connecting and subscribing - the phone
// reads Info, runs five TIME_SYNC rounds and installs CAN subscriptions
// before the first notification - and far short of a session.
constexpr uint64_t VTP_BLE_DEAD_US = 20000000ULL;
portMUX_TYPE g_ctrl_mux  = portMUX_INITIALIZER_UNLOCKED;

uint32_t g_inert_writes    = 0;
volatile bool g_caps_changed = false;   // vtp_ble_caps_changed(), taken by the tick
uint64_t g_conn_params_due = 0;
uint64_t g_phy_due         = 0;

// ---------------------------------------------------------------------------
// Control plane state (§9)
// ---------------------------------------------------------------------------

struct CtrlSlot {
  volatile bool pending;
  uint8_t  buf[VTP_CONTROL_RESPONSE_SIZE + VTP_TIME_SYNC_SIZE];
  uint8_t  len;
  uint64_t since;
};

struct Ctrl {
  volatile bool ind_enabled;    // client enabled indications on Control (§9.4)
  volatile bool owed;           // a response is owed: request accepted, not yet handed to the transport
  volatile bool ind_inflight;   // an indication is out and unconfirmed; the link carries one at a time
  volatile bool held;           // the transport refused a pending response; every stream waits behind it (§9.4)
  uint64_t inflight_since;
  CtrlSlot main_slot;           // the response to the accepted request
  CtrlSlot busy_slot;           // the one `busy` refusal we can hold (§9)
  // A rate request is answered by the sensor task once the change has
  // happened, not here when it is parked: an ok sent at parking time let the
  // next request overwrite the first before it ran. Under g_ctrl_mux.
  uint8_t  op, tag;             // of the request being answered
  uint32_t ticket;              // bumped per deferred request
  bool     deferred;            // the sensor task has it; vtp_ctrl_complete() answers
  uint32_t requests, busy, discarded, sent, failed;
} g_ctrl;

// Never on the wire: handle_request() returns it when the answer comes later.
constexpr uint8_t STATUS_DEFERRED = 0xFF;

void ctrl_reset() {
  portENTER_CRITICAL(&g_ctrl_mux);
  g_ctrl.main_slot.pending = false;
  g_ctrl.busy_slot.pending = false;
  g_ctrl.deferred = false;       // a late completion finds nothing to answer
  portEXIT_CRITICAL(&g_ctrl_mux);
  g_ctrl.owed = false;
  g_ctrl.ind_enabled = false;
  g_ctrl.ind_inflight = false;
  g_ctrl.held = false;
}

// Composes a response into a slot. Called inside g_ctrl_mux.
void slot_fill(CtrlSlot& s, uint8_t op, uint8_t tag, uint8_t status,
               const uint8_t* detail, size_t dlen) {
  vtp_control_response_t r;
  r.opcode = op;
  r.tag = tag;
  r.status = status;
  r.detail = detail;
  r.detail_len = dlen;
  int n = vtp_encode_control_response(&r, s.buf, sizeof s.buf);
  if (n < 0) {
    // Unreachable for what this file passes; refuse rather than send garbage.
    s.buf[0] = op; s.buf[1] = tag; s.buf[2] = VTP_STATUS_BAD_PARAMS;
    n = VTP_CONTROL_RESPONSE_SIZE;
  }
  s.len = (uint8_t)n;
  s.since = vtp_now_us();
  s.pending = true;
}

// Hands the owed response to a sensor task. Set before the task can see the
// request, since it runs on the other core and may finish first.
uint32_t ctrl_defer() {
  portENTER_CRITICAL(&g_ctrl_mux);
  const uint32_t t = ++g_ctrl.ticket;
  g_ctrl.deferred = true;
  portEXIT_CRITICAL(&g_ctrl_mux);
  return t;
}

inline uint16_t rd16(const uint8_t* p) { return (uint16_t)(p[0] | (p[1] << 8)); }
inline uint32_t rd32(const uint8_t* p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

// Dispatches one request. The owning capability is checked before a single
// parameter byte is looked at (§9): a malformed request for a role this
// device lacks is unsupported_opcode, never bad_params.
uint8_t handle_request(uint8_t op, const uint8_t* prm, size_t n, uint64_t t_rx,
                       uint8_t* detail, size_t* dlen) {
  *dlen = 0;
  const uint32_t caps = g_dev.caps;

  switch (op) {
  case 0x01:  // CAN_RESET
    if (!(caps & VTP_CAPABILITIES_CAN)) return VTP_STATUS_UNSUPPORTED_OPCODE;
    if (n != 0) return VTP_STATUS_BAD_PARAMS;   // no parameters are defined; extra bytes are malformed (harness, 2026-09-02)
    return vtp_can_reset();

  case 0x02:  // CAN_SUBSCRIBE  id:u32 mode:u8 arg:u16
    if (!(caps & VTP_CAPABILITIES_CAN)) return VTP_STATUS_UNSUPPORTED_OPCODE;
    if (n != 7) return VTP_STATUS_BAD_PARAMS;
    return vtp_can_subscribe(rd32(prm), 0x3FFFFFFFu, prm[4], rd16(prm + 5));

  case 0x03:  // CAN_SUBSCRIBE_MASK  id:u32 mask:u32 mode:u8 arg:u16
    if (!(caps & VTP_CAPABILITIES_MASKED_SUBSCRIPTIONS)) return VTP_STATUS_UNSUPPORTED_OPCODE;
    if (n != 11) return VTP_STATUS_BAD_PARAMS;
    return vtp_can_subscribe(rd32(prm), rd32(prm + 4), prm[8], rd16(prm + 9));

  case 0x04:  // CAN_UNSUBSCRIBE  id:u32 mask:u32
    if (!(caps & VTP_CAPABILITIES_CAN)) return VTP_STATUS_UNSUPPORTED_OPCODE;
    if (n != 8) return VTP_STATUS_BAD_PARAMS;
    return vtp_can_unsubscribe(rd32(prm), rd32(prm + 4));

  case 0x06: {  // CAN_SET_BITRATE  [kbps:u16]   device extension beside the CAN opcodes
    // No parameters asks for the speed in force (answered at once, kbps:u16 in
    // the detail); kbps sets it, answered by the receive task once the driver
    // runs at that speed. 0x05 is skipped: SPEC.md keeps it unassigned.
    if (!(caps & VTP_CAPABILITIES_CAN)) return VTP_STATUS_UNSUPPORTED_OPCODE;
    if (n == 0) {
      const uint16_t k = vtp_can_bitrate();
      detail[0] = (uint8_t)(k & 0xFF);
      detail[1] = (uint8_t)(k >> 8);
      *dlen = 2;
      return VTP_STATUS_OK;
    }
    if (n != 2) return VTP_STATUS_BAD_PARAMS;
    const uint16_t kbps = rd16(prm);
    if (!vtp_can_bitrate_supported(kbps)) return VTP_STATUS_BAD_PARAMS;
    vtp_can_request_bitrate(kbps, ctrl_defer());
    return STATUS_DEFERRED;
  }

  case 0x10: {  // GPS_SET_RATE  hz:u16  (§9.6)
    if (!(caps & VTP_CAPABILITIES_GPS)) return VTP_STATUS_UNSUPPORTED_OPCODE;
    if (n != 2) return VTP_STATUS_BAD_PARAMS;
    const uint16_t hz = rd16(prm);
    if (hz > g_dev.gps_max_rate_hz) return VTP_STATUS_RATE_EXCEEDED;
    if (hz != 0 && !vtp_gps_rate_supported(hz)) return VTP_STATUS_BAD_PARAMS;
    vtp_gps_request_rate(hz, ctrl_defer());
    return STATUS_DEFERRED;
  }

  case 0x20: {  // IMU_SET_RATE  hz:u16  (§9.6)
    if (!(caps & VTP_CAPABILITIES_IMU)) return VTP_STATUS_UNSUPPORTED_OPCODE;
    if (n != 2) return VTP_STATUS_BAD_PARAMS;
    const uint16_t hz = rd16(prm);
    if (hz > g_dev.imu_max_rate_hz) return VTP_STATUS_RATE_EXCEEDED;
    if (hz != 0 && !vtp_imu_rate_supported(hz)) return VTP_STATUS_BAD_PARAMS;
    vtp_imu_request_rate(hz, ctrl_defer());
    return STATUS_DEFERRED;
  }

  case 0x21: {  // IMU_ZERO  mode:u8   0 = zero the gyro now, 1 = clear the zero
    if (!(caps & VTP_CAPABILITIES_IMU)) return VTP_STATUS_UNSUPPORTED_OPCODE;
    if (n != 1) return VTP_STATUS_BAD_PARAMS;
    // BUSY comes back when the car is moving. The status set is fixed by the
    // schema and BUSY already means "not now, ask again", which is the advice.
    return vtp_imu_zero(prm[0]);
  }

  case 0x22: {  // IMU_SET_FILTER  [ms:u16]   device extension beside 0x21
    // No parameters queries the stored preference; ms opts this connection in (0 = raw).
    // the answer carries ms:u16, so the client's slider can show the device.
    if (!(caps & VTP_CAPABILITIES_IMU)) return VTP_STATUS_UNSUPPORTED_OPCODE;
    if (n != 0 && n != 2) return VTP_STATUS_BAD_PARAMS;
    if (n == 2) {
      const uint8_t st = vtp_imu_set_filter(rd16(prm));
      if (st != VTP_STATUS_OK) return st;
    }
    const uint16_t ms = vtp_imu_filter_ms();
    detail[0] = (uint8_t)(ms & 0xFF);
    detail[1] = (uint8_t)(ms >> 8);
    *dlen = 2;
    return VTP_STATUS_OK;
  }

  case VTP_OP_LOG_STREAM: {  // device extension: the one deflated stream (vtp_device.h)
    if (n != 1) return VTP_STATUS_BAD_PARAMS;
    if (prm[0] != VTP_LOG_START && prm[0] != VTP_LOG_STOP) return VTP_STATUS_BAD_PARAMS;
    // Only fails when there was no memory for the ring at boot.
    if (prm[0] == VTP_LOG_START && !logStreamBegin()) return VTP_STATUS_BUSY;
    // Starting over is fine: a client that retries gets a fresh stream.
    g_log_req = prm[0];
    return VTP_STATUS_OK;
  }

  case 0x30: {  // TIME_SYNC  (§9.5): no owning capability
    if (n != 0) return VTP_STATUS_BAD_PARAMS;   // likewise: the request is two bytes, opcode and tag
    vtp_time_sync_t ts;
    ts.t_device_rx = t_rx;
    ts.t_device_tx = vtp_now_us();
    const int m = vtp_encode_time_sync(&ts, detail, VTP_TIME_SYNC_SIZE);
    if (m != VTP_TIME_SYNC_SIZE) return VTP_STATUS_BAD_PARAMS;  // unreachable: tx >= rx by construction
    *dlen = VTP_TIME_SYNC_SIZE;
    return VTP_STATUS_OK;
  }

  default:
    return VTP_STATUS_UNSUPPORTED_OPCODE;
  }
}

// The sender. Indications go out from here, never from inside a GATT
// callback, and one at a time: a response composed while the previous
// indication is unconfirmed waits for the confirmation (§9).
void ctrl_pump() {
  if (!g_dev.connected) {
    ctrl_reset();
    return;
  }
  const uint64_t now = vtp_now_us();
  if (g_ctrl.ind_inflight) {
    if (now - g_ctrl.inflight_since < 3000000ULL) return;
    g_ctrl.ind_inflight = false;   // the stack never confirmed; do not wedge the control plane on it
  }

  uint8_t  buf[sizeof g_ctrl.main_slot.buf];
  uint8_t  len = 0;
  bool     is_main = false;

  portENTER_CRITICAL(&g_ctrl_mux);
  if (g_ctrl.main_slot.pending) {
    memcpy(buf, g_ctrl.main_slot.buf, g_ctrl.main_slot.len);
    len = g_ctrl.main_slot.len; is_main = true;
  } else if (g_ctrl.busy_slot.pending) {
    memcpy(buf, g_ctrl.busy_slot.buf, g_ctrl.busy_slot.len);
    len = g_ctrl.busy_slot.len; is_main = false;
  }
  portEXIT_CRITICAL(&g_ctrl_mux);
  if (!len) {
    g_ctrl.held = false;
    return;
  }

  // A client that turned indications off after writing can never be answered;
  // holding the streams for it would starve the subscriptions it kept.
  if (!g_ctrl.ind_enabled) {
    portENTER_CRITICAL(&g_ctrl_mux);
    (is_main ? g_ctrl.main_slot : g_ctrl.busy_slot).pending = false;
    portEXIT_CRITICAL(&g_ctrl_mux);
    if (is_main) g_ctrl.owed = false;
    g_ctrl.held = false;
    g_ctrl.discarded++;
    Serial.printf("[ble] control indications went off with a response pending; dropped it\n");
    return;
  }

  const bool ok = g_ctrl_chr->indicate(buf, len, g_dev.conn_handle);
  if (ok) {
    portENTER_CRITICAL(&g_ctrl_mux);
    (is_main ? g_ctrl.main_slot : g_ctrl.busy_slot).pending = false;
    portEXIT_CRITICAL(&g_ctrl_mux);
    g_ctrl.ind_inflight = true;
    g_ctrl.inflight_since = now;
    if (is_main) g_ctrl.owed = false;   // handed to the transport: the send, not the confirmation (§9)
    g_ctrl.held = false;
    g_ctrl.sent++;
  } else {
    // §9.4 (VTP 57b08f7): a hand-over the transport refuses is not delivery.
    // Keep the response, offer it again on the next pump, and queue nothing on
    // any stream ahead of it (vtp_stream_send). It used to be dropped after 2 s,
    // and a client then timed out a request the device had accepted.
    if (!g_ctrl.held) {
      g_ctrl.failed++;
      Serial.printf("[ble] control indication refused; streams held until it goes\n");
    }
    g_ctrl.held = true;
  }
}

void ctrl_task(void*) {
  for (;;) {
    ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(5));
    ctrl_pump();
  }
}

// ---------------------------------------------------------------------------
// Info (§4): rebuilt on every read so the rate in effect is what is read back
// (§9.6). The encoder refuses an Info that breaks the capability matrix.
// ---------------------------------------------------------------------------

void info_refresh() {
  vtp_info_t i;
  memset(&i, 0, sizeof i);
  i.protocol_major = VTP_MAJOR;
  i.protocol_minor = VTP_MINOR;
  i.capabilities = g_dev.caps;
  i.gps_rate_hz = g_dev.gps_rate_hz;
  i.gps_max_rate_hz = g_dev.gps_max_rate_hz;
  i.can_subscription_slots = g_dev.can_slots;
  i.can_max_frames_per_s = g_dev.can_max_fps;
  i.imu_rate_hz = g_dev.imu_rate_hz;
  i.imu_max_rate_hz = g_dev.imu_max_rate_hz;
  i.obd_poll_slots = 0;
  i.clock_flags = g_dev.clock_flags;
  i.reserved_22 = 0;

  uint8_t b[VTP_INFO_SIZE];
  const int n = vtp_encode_info(&i, b, sizeof b);
  if (n == VTP_INFO_SIZE) {
    g_info_chr->setValue(b, (size_t)n);
  } else {
    Serial.printf("[ble] Info refused by the encoder, caps 0x%08lx: the capability matrix is broken\n",
                  (unsigned long)g_dev.caps);
  }
}

// ---------------------------------------------------------------------------
// Callbacks
// ---------------------------------------------------------------------------

class ServerCb : public NimBLEServerCallbacks {
  void onConnect(NimBLEServer* s, NimBLEConnInfo& ci) override {
    g_dev.conn_handle = ci.getConnHandle();
    g_dev.att_mtu = ci.getMTU();
    g_dev.gps.subscribed = false;
    g_dev.can.subscribed = false;
    g_dev.imu.subscribed = false;
    g_dev.gps.begin_connection();   // §8.2: seq 0 on the first notification of a connection
    g_dev.can.begin_connection();
    g_dev.imu.begin_connection();
    vtp_imu_begin_connection();     // smoothing is an explicit per-connection opt-in
    ctrl_reset();
    vtp_can_clear_table();          // §9.1: a client always finds an empty table
    g_log_req = VTP_LOG_STOP;       // a client asks for the stream on every connection
    g_log_subscribed = false;
    g_dev.connected = true;
    vtp_shiftble_on_connect(ci.getConnHandle());   // the other service on this link
    g_last_peer_us = vtp_now_us();   // the peer is demonstrably there
    s->setDataLen(ci.getConnHandle(), 251);              // §2.1
    g_conn_params_due = vtp_now_us() + 1500000ULL;      // §2.3: ask once the phone has done its own update
    Serial.printf("[ble] connected, handle %u, mtu %u\n", ci.getConnHandle(), ci.getMTU());
  }

  void onDisconnect(NimBLEServer* s, NimBLEConnInfo& ci, int reason) override {
    g_dev.connected = false;
    g_dev.gps.subscribed = false;
    g_dev.can.subscribed = false;
    g_dev.imu.subscribed = false;
    g_log_subscribed = false;
    g_log_req = VTP_LOG_STOP;
    ctrl_reset();
    vtp_imu_begin_connection();
    vtp_can_clear_table();
    vtp_shiftble_on_disconnect(ci.getConnHandle());
    g_conn_params_due = 0;
    g_phy_due = 0;
    Serial.printf("[ble] disconnected, reason %d\n", reason);
  }

  void onMTUChange(uint16_t mtu, NimBLEConnInfo& ci) override {
    g_dev.att_mtu = mtu;
    vtp_shiftble_set_mtu(mtu);
    g_last_peer_us = vtp_now_us();   // the peer is demonstrably there
    Serial.printf("[ble] mtu %u -> payload %u: imu %u samples/notification, can %u frames\n",
                  mtu, (unsigned)vtp_payload_cap(),
                  (unsigned)((vtp_payload_cap() > VTP_IMU_HEADER_SIZE) ? (vtp_payload_cap() - VTP_IMU_HEADER_SIZE) / VTP_IMU_SAMPLE_SIZE : 0),
                  (unsigned)((vtp_payload_cap() > VTP_CAN_HEADER_SIZE) ? (vtp_payload_cap() - VTP_CAN_HEADER_SIZE) / (VTP_CAN_RECORD_SIZE + 8) : 0));
  }

  void onConnParamsUpdate(NimBLEConnInfo& ci) override {
    Serial.printf("[ble] conn params: interval %.2f ms, latency %u, timeout %u ms\n",
                  ci.getConnInterval() * 1.25, ci.getConnLatency(), ci.getConnTimeout() * 10);
  }

  void onPhyUpdate(NimBLEConnInfo& ci, uint8_t tx, uint8_t rx) override {
    Serial.printf("[ble] phy tx %u rx %u (1 = 1M, 2 = 2M)\n", tx, rx);
  }
};

class StreamCb : public NimBLECharacteristicCallbacks {
  VtpStream& s;
 public:
  explicit StreamCb(VtpStream& st) : s(st) {}
  void onSubscribe(NimBLECharacteristic* c, NimBLEConnInfo& ci, uint16_t subValue) override {
    s.subscribed = (subValue & 0x0001) != 0;
    g_last_peer_us = vtp_now_us();   // the peer is demonstrably there
    Serial.printf("[ble] %s notifications %s\n", s.name, s.subscribed ? "on" : "off");
  }
};

class LogCb : public NimBLECharacteristicCallbacks {
  void onSubscribe(NimBLECharacteristic* c, NimBLEConnInfo& ci, uint16_t subValue) override {
    g_log_subscribed = (subValue & 0x0001) != 0;
    g_last_peer_us = vtp_now_us();
    Serial.printf("[ble] log notifications %s\n", g_log_subscribed ? "on" : "off");
  }
};

class InfoCb : public NimBLECharacteristicCallbacks {
  void onRead(NimBLECharacteristic* c, NimBLEConnInfo& ci) override {
    g_last_peer_us = vtp_now_us();   // a read needs a live client too
    info_refresh();
  }
};

class InertCb : public NimBLECharacteristicCallbacks {
  void onWrite(NimBLECharacteristic* c, NimBLEConnInfo& ci) override { g_inert_writes++; }
};

class CtrlCb : public NimBLECharacteristicCallbacks {
  void onSubscribe(NimBLECharacteristic* c, NimBLEConnInfo& ci, uint16_t subValue) override {
    g_ctrl.ind_enabled = (subValue & 0x0002) != 0;
    Serial.printf("[ble] control indications %s\n", g_ctrl.ind_enabled ? "on" : "off");
  }

  void onStatus(NimBLECharacteristic* c, NimBLEConnInfo& ci, int code) override {
    g_ctrl.ind_inflight = false;
    if (code != 0 && code != BLE_HS_EDONE) {
      g_ctrl.failed++;
      Serial.printf("[ble] indication status %d\n", code);
    }
    if (g_ctrl_task) xTaskNotifyGive(g_ctrl_task);
  }

  void onWrite(NimBLECharacteristic* c, NimBLEConnInfo& ci) override {
    const uint64_t t_rx = vtp_now_us();   // §9.5: the clock when the write arrived, before anything else
    NimBLEAttValue v = c->getValue();
    const uint8_t* p = v.data();
    const size_t n = v.size();
    g_ctrl.requests++;
    g_last_peer_us = vtp_now_us();   // the peer is demonstrably there

    if (n < 2) { g_ctrl.discarded++; return; }                // no tag to echo
    const uint8_t op = p[0], tag = p[1];

    if (!g_ctrl.ind_enabled) { g_ctrl.discarded++; return; }  // §9.4: cannot be answered, so not applied

    if (g_ctrl.owed) {                                        // §9: one outstanding; refuse, do not apply
      bool room;
      portENTER_CRITICAL(&g_ctrl_mux);
      room = !g_ctrl.busy_slot.pending;
      if (room) slot_fill(g_ctrl.busy_slot, op, tag, VTP_STATUS_BUSY, nullptr, 0);
      portEXIT_CRITICAL(&g_ctrl_mux);
      if (room) g_ctrl.busy++; else g_ctrl.discarded++;
      if (g_ctrl_task) xTaskNotifyGive(g_ctrl_task);
      return;
    }

    g_ctrl.owed = true;
    portENTER_CRITICAL(&g_ctrl_mux);
    g_ctrl.op = op;
    g_ctrl.tag = tag;
    portEXIT_CRITICAL(&g_ctrl_mux);
    uint8_t detail[VTP_TIME_SYNC_SIZE];
    size_t dlen = 0;
    const uint8_t status = handle_request(op, p + 2, n - 2, t_rx, detail, &dlen);
    if (status == STATUS_DEFERRED) return;   // still owed; the sensor task answers
    portENTER_CRITICAL(&g_ctrl_mux);
    slot_fill(g_ctrl.main_slot, op, tag, status, dlen ? detail : nullptr, dlen);
    portEXIT_CRITICAL(&g_ctrl_mux);
    if (g_ctrl_task) xTaskNotifyGive(g_ctrl_task);
  }
};

ServerCb g_server_cb;
InfoCb   g_info_cb;
InertCb  g_inert_cb;
CtrlCb   g_ctrl_cb;
StreamCb g_gps_cb(g_dev.gps);
StreamCb g_can_cb(g_dev.can);
StreamCb g_imu_cb(g_dev.imu);
LogCb    g_log_cb;

TaskHandle_t g_log_task = nullptr;
volatile uint32_t g_log_packets = 0;

// One notification of the log stream. The same gates as vtp_stream_send: a link, a
// subscription, and no control response waiting ahead of it (§9.4).
bool log_send(const uint8_t* buf, size_t len) {
  if (!g_log_chr || !g_dev.connected || !g_log_subscribed || g_ctrl.held) return false;
  const bool ok = g_log_chr->notify(buf, len, g_dev.conn_handle);
  if (ok) g_last_peer_us = vtp_now_us();
  return ok;
}

// Compresses what is due and sends it: the R53 carrier's slsvcPoll loop, on its own task so
// the LCD's sprite pushes in loop() cannot hold it up. A few packets a pass while the link
// takes them; one no buffer takes within VTP_LOG_GIVE_UP_MS is given up on, and the stream
// restarts so the phone reads on from the next packet.
void log_task(void*) {
  static uint8_t pkt[244];
  size_t   pktLen = 0;
  uint32_t stuckSince = 0;
  for (;;) {
    const uint8_t req = g_log_req;
    if (req != 0xFF) {
      g_log_req = 0xFF;
      const bool was = logStreamOn();
      if (req == VTP_LOG_START) logStreamStart((uint32_t)(vtp_now_us() / 1000ULL));
      else logStreamStop();
      pktLen = 0; stuckSince = 0;
      if (req == VTP_LOG_START) Serial.println(logStreamOn() ? "[log] stream started" : "[log] stream FAILED to start");
      else if (was) Serial.println("[log] stream stopped");
    }
    if (!logStreamOn()) {
      pktLen = 0; stuckSince = 0;
      vTaskDelay(pdMS_TO_TICKS(20));
      continue;
    }
    const uint32_t now = (uint32_t)(vtp_now_us() / 1000ULL);
    size_t room = g_dev.att_mtu > 3 ? size_t(g_dev.att_mtu - 3) : 20;
    if (room > sizeof pkt) room = sizeof pkt;
    for (int k = 0; k < 8; k++) {
      if (!pktLen) pktLen = logStreamPacket(pkt, room, now);
      if (!pktLen) break;
      if (!log_send(pkt, pktLen)) {
        if (!stuckSince) stuckSince = now ? now : 1;
        if (now - stuckSince >= VTP_LOG_GIVE_UP_MS) { logStreamLost(); pktLen = 0; stuckSince = 0; }
        break;
      }
      stuckSince = 0;
      logStreamSent(pktLen);
      g_log_packets = g_log_packets + 1;
      pktLen = 0;
    }
    vTaskDelay(pdMS_TO_TICKS(5));
  }
}

}  // namespace

// ---------------------------------------------------------------------------
// Public
// ---------------------------------------------------------------------------

bool vtp_stream_send(VtpStream& s, const uint8_t* buf, size_t len) {
  NimBLECharacteristic* c =
      (&s == &g_dev.imu) ? g_imu_chr : (&s == &g_dev.can) ? g_can_chr : g_gps_chr;
  if (!c || !g_dev.connected || !s.subscribed) return false;
  // A control response the transport refused goes first (§9.4). False keeps
  // the sample with its sender, as a refused notify does.
  if (g_ctrl.held) return false;
  const bool ok = c->notify(buf, len, g_dev.conn_handle);
  if (ok) {
    // A notification the transport took is the cheapest possible proof the
    // link is real, and on a streaming session it arrives ~90 times a second.
    g_last_peer_us = vtp_now_us();
    s.seq++;            // §8.2: counts notifications the transport accepted
    s.total_tx++;
    s.tx_window++;
  } else {
    s.total_fail++;
  }
  return ok;
}

void vtp_ble_begin() {
  NimBLEDevice::init(VTP_DEVICE_NAME);
  NimBLEDevice::setMTU(247);
  NimBLEDevice::setPower(9);
  NimBLEDevice::setDefaultPhy(BLE_GAP_LE_PHY_1M_MASK | BLE_GAP_LE_PHY_2M_MASK,
                              BLE_GAP_LE_PHY_1M_MASK | BLE_GAP_LE_PHY_2M_MASK);   // §2.2

  g_srv = NimBLEDevice::createServer();
  g_srv->setCallbacks(&g_server_cb);
  g_srv->advertiseOnDisconnect(true);

  NimBLEService* svc = g_srv->createService(VTP_SERVICE_UUID);
  g_info_chr = svc->createCharacteristic(VTP_CHAR_INFO_UUID, NIMBLE_PROPERTY::READ, VTP_INFO_SIZE);
  g_gps_chr  = svc->createCharacteristic(VTP_CHAR_GPS_UUID, NIMBLE_PROPERTY::NOTIFY, 128);
  g_can_chr  = svc->createCharacteristic(VTP_CHAR_CAN_UUID, NIMBLE_PROPERTY::NOTIFY, 256);
  g_imu_chr  = svc->createCharacteristic(VTP_CHAR_IMU_UUID, NIMBLE_PROPERTY::NOTIFY, 256);
  g_ctrl_chr = svc->createCharacteristic(VTP_CHAR_CONTROL_UUID,
                                         NIMBLE_PROPERTY::WRITE | NIMBLE_PROPERTY::INDICATE, 64);
  g_mon_chr  = svc->createCharacteristic(VTP_CHAR_MONITOR_VALUES_UUID,
                                         NIMBLE_PROPERTY::WRITE | NIMBLE_PROPERTY::WRITE_ENC, 128);
  g_aid_chr  = svc->createCharacteristic(VTP_CHAR_AIDING_UUID, NIMBLE_PROPERTY::WRITE_NR, 256);
  g_log_chr  = svc->createCharacteristic(VTP_CHAR_LOG_UUID, NIMBLE_PROPERTY::NOTIFY, 256);

  g_info_chr->setCallbacks(&g_info_cb);
  g_gps_chr->setCallbacks(&g_gps_cb);
  g_can_chr->setCallbacks(&g_can_cb);
  g_imu_chr->setCallbacks(&g_imu_cb);
  g_ctrl_chr->setCallbacks(&g_ctrl_cb);
  g_mon_chr->setCallbacks(&g_inert_cb);
  g_aid_chr->setCallbacks(&g_inert_cb);
  g_log_chr->setCallbacks(&g_log_cb);
  svc->start();

  // §3.4 Device Information: what answers "which firmware is this" to generic tools.
  NimBLEService* dis = g_srv->createService(NimBLEUUID((uint16_t)0x180A));
  dis->createCharacteristic(NimBLEUUID((uint16_t)0x2A29), NIMBLE_PROPERTY::READ)->setValue("mini-r53-logger");
  dis->createCharacteristic(NimBLEUUID((uint16_t)0x2A24), NIMBLE_PROPERTY::READ)->setValue(g_dev.model);
  dis->createCharacteristic(NimBLEUUID((uint16_t)0x2A26), NIMBLE_PROPERTY::READ)->setValue(VTP_FW_BUILD " vtp1@57b08f7");
  dis->start();

  info_refresh();

  // The shift light's service, on this same server and this same connection.
  // It carries the strip and its sniffer; every byte that makes this a VTP
  // device is still on the service above, untouched.
  vtp_shiftble_begin(g_srv);

  // Two 128-bit service UUIDs, one advertisement each. Flags are 3 bytes and
  // each UUID is 18, so they cannot share the primary packet.
  //
  // The shift light's UUID goes in the primary packet and VTP's moves to the
  // scan response. That split is not arbitrary: the Android app filters on
  // SL_SERVICE_UUID, and an offloaded scan filter only sees the primary packet
  // on a good many chipsets, so a phone would never find this board if the two
  // were the other way round. A VTP client pays that cost instead, and can:
  // the harness and the lab app both connect by name or by address, and §3.3
  // calls the advertisement advisory, requiring a client to read Info on every
  // connection regardless.
  //
  // The arithmetic for the primary packet: flags 3 + UUID 18 + an 8-character
  // name 10 is exactly the 31 bytes on offer, so VTP_DEVICE_NAME still goes on
  // air unchanged. What is lost is §3.3's three bytes of service data, which
  // would need 21 more and has nowhere to go.
  NimBLEAdvertisementData ad;
  ad.setFlags(BLE_HS_ADV_F_DISC_GEN | BLE_HS_ADV_F_BREDR_UNSUP);
  ad.addServiceUUID(NimBLEUUID(SL_SERVICE_UUID));
  ad.setName(VTP_DEVICE_NAME);
  NimBLEAdvertisementData sr;
  // Refuses rather than truncates when it does not fit. Silence would mean a
  // board that scans as a shift light and is invisible to anything looking for
  // VTP, which is a long way from an obvious symptom.
  if (!sr.addServiceUUID(NimBLEUUID(VTP_SERVICE_UUID)))
    Serial.println("[ble] scan response overflowed - VTP is not being advertised");

  NimBLEAdvertising* adv = NimBLEDevice::getAdvertising();
  adv->setAdvertisementData(ad);
  adv->setScanResponseData(sr);
  adv->enableScanResponse(true);
  adv->start();

  xTaskCreatePinnedToCore(ctrl_task, "vtp_ctrl", 4096, nullptr, 4, &g_ctrl_task, 0);
  // PSRAM for the ring and the compressor, before anything can ask for the stream.
  logStreamBegin();
  // 12 KB, not the 6 KB b9 had: ROM deflate takes about 5.6 KB in one frame (tdefl's Huffman
  // tables on the stack), and b9 hit the canary on every stream start. The carrier runs the same
  // compressor on Arduino's 8 KB loop task. The console's log field prints what is left (stk=).
  xTaskCreatePinnedToCore(log_task, "vtp_log", 12288, nullptr, 3, &g_log_task, 0);

  Serial.printf("[ble] advertising %s: shift light %s (primary), VTP %s (scan rsp), caps 0x%08lx\n",
                VTP_DEVICE_NAME, SL_SERVICE_UUID, VTP_SERVICE_UUID, (unsigned long)g_dev.caps);
}

void vtp_ble_caps_changed() { g_caps_changed = true; }

void vtp_ble_tick() {
  // b13: GPS came up after boot. Info is rebuilt on every read, but a client reads
  // it once per connection, so the one that is connected still thinks there is no
  // gps. Hang up; it reconnects in a few seconds and reads the new capabilities.
  // From the tick for the same reason advertising restarts here: not the caller's task.
  if (g_caps_changed) {
    g_caps_changed = false;
    if (g_dev.connected) {
      Serial.printf("[ble] capabilities now 0x%08lx - dropping the link so the client reads Info again\n",
                    (unsigned long)g_dev.caps);
      NimBLEDevice::getServer()->disconnect(g_dev.conn_handle);
    }
  }
  if (g_conn_params_due && g_dev.connected && vtp_now_us() >= g_conn_params_due) {
    g_conn_params_due = 0;
    // §2: 15 ms, latency 0, 4 s supervision. The phone decides; this is a request.
    g_srv->updateConnParams(g_dev.conn_handle, 12, 12, 0, 400);
    g_phy_due = vtp_now_us() + 1000000ULL;
  }
  if (g_phy_due && g_dev.connected && vtp_now_us() >= g_phy_due) {
    g_phy_due = 0;
    // §2.2: the S3 prefers 2M, but a preference set before connect negotiates
    // nothing on its own. On the bench (2026-09-02) no PHY update ever fired
    // and the link sat at 1M. So ask, once the parameters have settled, and
    // a second after them so the two LL procedures cannot collide. The phone
    // still decides.
    const bool ok = g_srv->updatePhy(g_dev.conn_handle, BLE_GAP_LE_PHY_2M_MASK, BLE_GAP_LE_PHY_2M_MASK, 0);
    Serial.printf("[ble] asked for 2M phy: %s\n", ok ? "sent" : "refused by the stack");
  }

  // Drop a connection with nothing to show for itself, so onDisconnect runs
  // and the advertising watchdog below can do its job.
  //
  // A client subscribed to streams that have nothing to send (IMU stopped,
  // CAN ids this car does not send, no GPS) shows nothing either, and was
  // hung up on every 20 s. The 2026-09-16 phantom had no subscriptions at
  // all, so a subscribed link gets one more test: whether the controller
  // still has the connection. Read RSSI fails on a handle it has dropped.
  if (g_dev.connected && g_last_peer_us != 0 &&
      vtp_now_us() - g_last_peer_us > VTP_BLE_DEAD_US) {
    const bool subscribed = g_dev.gps.subscribed || g_dev.can.subscribed || g_dev.imu.subscribed ||
                            g_log_subscribed || g_ctrl.ind_enabled || vtp_shiftble_subscribed();
    int8_t rssi = 0;
    if (subscribed && ble_gap_conn_rssi(g_dev.conn_handle, &rssi) == 0) {
      g_last_peer_us = vtp_now_us();          // quiet, not gone: look again in 20 s
    } else {
      Serial.printf("[ble] no sign of the central for %us - dropping the link\n",
                    (unsigned)(VTP_BLE_DEAD_US / 1000000ULL));
      g_last_peer_us = vtp_now_us();          // do not fire again while it tears down
      NimBLEDevice::getServer()->disconnect(g_dev.conn_handle);
    }
  }

  // NimBLE does not resume advertising once a central disconnects, and the
  // board went silent for good after the first phone dropped until a reset
  // (diagnosed 2026-09-16). Restarted from the tick, not from onDisconnect:
  // that runs on the host task, and starting advertising there is the trap the
  // shift-light bridge documents at its main.cpp:3883.
  static uint64_t adv_check_due = 0;
  const uint64_t t_adv = vtp_now_us();
  if (t_adv >= adv_check_due) {
    adv_check_due = t_adv + 1000000ULL;
    if (!g_dev.connected && !NimBLEDevice::getAdvertising()->isAdvertising()) {
      Serial.println("[ble] advertising had stopped - restarting");
      NimBLEDevice::getAdvertising()->start();
    }
  }
}

void vtp_ble_note_peer() { g_last_peer_us = vtp_now_us(); }

uint32_t vtp_log_packets() { return g_log_packets; }

uint32_t vtp_log_stack_free() { return g_log_task ? uxTaskGetStackHighWaterMark(g_log_task) : 0; }

void vtp_ctrl_complete(uint32_t ticket, uint8_t status) {
  portENTER_CRITICAL(&g_ctrl_mux);
  const bool owed = g_ctrl.deferred && ticket == g_ctrl.ticket;
  if (owed) {
    g_ctrl.deferred = false;
    slot_fill(g_ctrl.main_slot, g_ctrl.op, g_ctrl.tag, status, nullptr, 0);
  }
  portEXIT_CRITICAL(&g_ctrl_mux);
  if (owed && g_ctrl_task) xTaskNotifyGive(g_ctrl_task);
}

void vtp_ble_get_stats(VtpBleStats* o) {
  o->connected = g_dev.connected;
  o->mtu = g_dev.att_mtu;
  o->ctrl_requests = g_ctrl.requests;
  o->ctrl_busy = g_ctrl.busy;
  o->ctrl_discarded = g_ctrl.discarded;
  o->ctrl_sent = g_ctrl.sent;
  o->ctrl_failed = g_ctrl.failed;
  o->inert_writes = g_inert_writes;
}
