#include "vtp_shiftble.h"
#include "vtp_shift.h"
#include "vtp_can.h"
#include "vtp_ble.h"
#include "sl_proto.h"
#include "appverify.h"

#include <Arduino.h>
#include <NimBLEDevice.h>
#include <string.h>

namespace {

NimBLECharacteristic* s_config    = nullptr;
NimBLECharacteristic* s_telemetry = nullptr;
NimBLECharacteristic* s_canframe  = nullptr;

bool s_connected = false;

// Whether the phone is subscribed to telemetry specifically. The link watchdog
// leans on this: see the note where telemetry is sent. Its own flag, because a
// shared one went false when the app dropped the CAN stream while still
// listening to telemetry, and the watchdog then hung up on it.
volatile bool s_tlm_subscribed = false;

// Negotiated ATT MTU for the current connection. 23 is the spec minimum and
// what is in force until the exchange completes, so the first batch or two go
// out small and the rest run full size.
volatile uint16_t s_mtu = 23;

// Deferred work from BLE callbacks. NimBLE runs those on its own host task, and
// doing anything slow there (an NVS commit, a blocking LED flash) stalls the
// stack and gets the connection dropped. The callback records the intent; the
// main loop carries it out.
volatile bool s_want_save     = false;
volatile bool s_want_identify = false;
volatile bool s_want_reboot   = false;
volatile bool s_want_defaults = false;
volatile bool s_want_publish  = false;   // a refused write left the phone's bytes in the attribute

// A config write, parked for loop(). cfg is read by render() on the other core,
// so it is only ever written from loop(): adopting it here on the host task let
// render() see a half-written blob, and SL_CMD_DEFAULTS' memset left
// blinkPeriodMs at 0 under an enabled strip, a divide by zero.
uint8_t      s_pending[SL_CONFIG_SIZE_V2];
size_t       s_pending_len = 0;
volatile bool s_want_apply = false;
portMUX_TYPE s_pending_mux = portMUX_INITIALIZER_UNLOCKED;

uint32_t s_last_tlm = 0;
uint32_t s_published_gen = 0;

// loop() only: cfg is written there, so reading it here is never torn.
void publish_config() {
  if (!s_config) return;
  s_published_gen = vtp_shift_config_gen();
  s_config->setValue((uint8_t*)&cfg, sizeof cfg);
}

// The challenge and the verified byte differ per connection and the attribute
// holds one value, so it is set for each reader. NimBLE calls onRead on the
// host task just before copying the value into the response, and every read is
// served from that one task, so two readers can't swap values in between.
class AuthCb : public NimBLECharacteristicCallbacks {
  void onRead(NimBLECharacteristic* c, NimBLEConnInfo& ci) override {
    vtp_ble_note_peer();
    uint8_t value[SL_AUTH_CHALLENGE_LEN];
    const size_t len = appVerifyReadValue(ci.getConnHandle(), value);
    c->setValue(value, len);
  }
  void onWrite(NimBLECharacteristic* c, NimBLEConnInfo& ci) override {
    vtp_ble_note_peer();
    NimBLEAttValue v = c->getValue();
    appVerifyOnResponse(ci.getConnHandle(), v.data(), v.size());
  }
};

class ConfigCb : public NimBLECharacteristicCallbacks {
  void onRead(NimBLECharacteristic*, NimBLEConnInfo&) override { vtp_ble_note_peer(); }

  // Dropped here, before anything is parked for loop(), unless this connection
  // has verified. The write still succeeds at the ATT level: NimBLE-Arduino has
  // no way for onWrite to return an error.
  void onWrite(NimBLECharacteristic* c, NimBLEConnInfo& ci) override {
    vtp_ble_note_peer();
    if (!appVerified(ci.getConnHandle())) {
      Serial.println("[sl] config write refused: app not verified");
      s_want_publish = true;   // put back what is running, so a read shows nothing changed
      return;
    }
    NimBLEAttValue v = c->getValue();
    const size_t len = v.size();
    portENTER_CRITICAL(&s_pending_mux);
    memcpy(s_pending, v.data(), len < sizeof s_pending ? len : sizeof s_pending);
    s_pending_len = len;   // the real length: apply() rejects anything but 32 or 36
    portEXIT_CRITICAL(&s_pending_mux);
    s_want_apply = true;
  }
};

void apply_pending() {
  uint8_t buf[sizeof s_pending];
  portENTER_CRITICAL(&s_pending_mux);
  const size_t len = s_pending_len;
  memcpy(buf, s_pending, sizeof buf);
  portEXIT_CRITICAL(&s_pending_mux);

  if (!vtp_shift_apply(buf, len)) {
    Serial.printf("[sl] config rejected (%u bytes)\n", (unsigned)len);
    // Overwrite the attribute with what is actually running. A rejected write
    // otherwise leaves the phone's value sitting in the characteristic, and
    // the next read hands it back as though it had been accepted.
    publish_config();
    return;
  }
  // Echo the adopted blob back. The firmware may have changed `car` out from
  // under the phone (the decode is what decides which profile this is, not
  // what the phone claimed), and a v1 writer needs to see the v2 tail it did
  // not send.
  publish_config();
  Serial.println("[sl] config applied (not yet saved)");
}

class CommandCb : public NimBLECharacteristicCallbacks {
  void onWrite(NimBLECharacteristic* c, NimBLEConnInfo& ci) override {
    vtp_ble_note_peer();
    NimBLEAttValue v = c->getValue();
    if (v.size() < 1) return;
    const uint8_t* p = v.data();
    if (!appVerified(ci.getConnHandle())) {
      Serial.printf("[sl] command %u refused: app not verified\n", (unsigned)p[0]);
      return;
    }

    switch (p[0]) {
      case SL_CMD_SAVE:
        s_want_save = true;
        break;

      case SL_CMD_DEFAULTS:
        s_want_defaults = true;   // writes cfg, so loop() does it
        break;

      case SL_CMD_STREAM:
        if (v.size() >= 2) vtp_shift_set_stream(p[1]);
        break;

      case SL_CMD_FILTER: {
        uint32_t ids[SL_MAX_FILTER];
        size_t n = (v.size() - 1) / 4;
        if (n > SL_MAX_FILTER) n = SL_MAX_FILTER;
        for (size_t i = 0; i < n; i++) memcpy(&ids[i], p + 1 + i * 4, 4);
        vtp_shift_set_filter(ids, n);
        break;
      }

      case SL_CMD_REBOOT:
        s_want_reboot = true;
        break;

      case SL_CMD_IDENTIFY:
        s_want_identify = true;
        break;

      default:
        break;
    }
  }
};

// A CCCD write is the phone saying "start sending me this", which is both
// inbound traffic and the moment a passive client goes quiet for good.
class TelemetrySubCb : public NimBLECharacteristicCallbacks {
  void onSubscribe(NimBLECharacteristic*, NimBLEConnInfo&, uint16_t sub) override {
    vtp_ble_note_peer();
    s_tlm_subscribed = sub != 0;
  }
};

class CanFrameSubCb : public NimBLECharacteristicCallbacks {
  void onSubscribe(NimBLECharacteristic*, NimBLEConnInfo&, uint16_t) override {
    vtp_ble_note_peer();
  }
};

AuthCb         s_auth_cb;
ConfigCb       s_config_cb;
CommandCb      s_command_cb;
TelemetrySubCb s_tlm_sub_cb;
CanFrameSubCb  s_can_sub_cb;

}  // namespace

void vtp_shiftble_begin(NimBLEServer* srv) {
  NimBLEService* svc = srv->createService(SL_SERVICE_UUID);

  s_config = svc->createCharacteristic(
      SL_CONFIG_UUID, NIMBLE_PROPERTY::READ | NIMBLE_PROPERTY::WRITE, sizeof(ConfigBlob));
  s_config->setCallbacks(&s_config_cb);
  publish_config();

  s_telemetry = svc->createCharacteristic(
      SL_TELEMETRY_UUID, NIMBLE_PROPERTY::READ | NIMBLE_PROPERTY::NOTIFY, sizeof(TelemetryBlob));
  s_telemetry->setCallbacks(&s_tlm_sub_cb);

  s_canframe = svc->createCharacteristic(
      SL_CANFRAME_UUID, NIMBLE_PROPERTY::NOTIFY, 1 + SL_FRAMES_PER_PKT * sizeof(CanFrameRec));
  s_canframe->setCallbacks(&s_can_sub_cb);

  NimBLECharacteristic* cmd = svc->createCharacteristic(
      SL_COMMAND_UUID, NIMBLE_PROPERTY::WRITE, 1 + SL_MAX_FILTER * 4);
  cmd->setCallbacks(&s_command_cb);

  NimBLECharacteristic* auth = svc->createCharacteristic(
      SL_AUTH_UUID, NIMBLE_PROPERTY::READ | NIMBLE_PROPERTY::WRITE, SL_AUTH_CHALLENGE_LEN);
  auth->setCallbacks(&s_auth_cb);

  // No svc->start() here. NimBLE 2.x starts every service when the server
  // starts, and calling it is a deprecation warning for no effect. What does
  // matter is that this runs before advertising, which is what starts the
  // server: a service created after that point is never published.

  Serial.printf("[sl] service up, proto v%d, config %u bytes (v1 writes of %u also accepted)\n",
                SL_PROTO_VERSION, (unsigned)sizeof(ConfigBlob), SL_CONFIG_SIZE_V1);
}

void vtp_shiftble_on_connect(uint16_t conn_handle) {
  s_connected = true;
  s_tlm_subscribed = false;   // subscriptions do not survive a connection
  s_mtu = 23;             // the previous connection's MTU says nothing about this one
  appVerifyOnConnect(conn_handle);
}

void vtp_shiftble_on_disconnect(uint16_t conn_handle) {
  s_connected = false;
  s_tlm_subscribed = false;
  appVerifyOnDisconnect(conn_handle);
  // Streaming is per-connection state. Leaving it on would keep filling the
  // ring for a phone that has gone, so the next client inherits a backlog of
  // frames from someone else's session.
  vtp_shift_set_stream(SL_STREAM_OFF);
}

void vtp_shiftble_set_mtu(uint16_t mtu) { s_mtu = mtu; }

bool vtp_shiftble_connected() { return s_connected; }
bool vtp_shiftble_subscribed() { return s_tlm_subscribed; }

void vtp_shiftble_poll() {
  // Deferred callback work, on the main task where blocking is safe.
  if (s_want_publish) {
    s_want_publish = false;
    publish_config();
  }
  if (s_want_defaults) {
    s_want_defaults = false;
    vtp_shift_defaults();
    publish_config();
  }
  if (s_want_apply) {
    s_want_apply = false;
    apply_pending();
  }
  if (s_want_save) {
    s_want_save = false;
    Serial.println(vtp_shift_save() ? "[sl] saved" : "[sl] SAVE FAILED");
    publish_config();
  }
  if (s_want_identify) {
    s_want_identify = false;
    vtp_shift_identify();
  }
  if (s_want_reboot) {
    s_want_reboot = false;
    Serial.println("[sl] rebooting on request");
    delay(100);
    ESP.restart();
  }
  // Console edits, and anything else that moved cfg without going through the
  // calls above.
  if (vtp_shift_config_gen() != s_published_gen) publish_config();

  if (!s_connected) return;

  const uint32_t now = millis();
  if (now - s_last_tlm >= (1000u / SL_TELEMETRY_HZ)) {
    s_last_tlm = now;

    VtpCanStats cs; vtp_can_get_stats(&cs);

    TelemetryBlob t;
    t.rpm   = vtp_shift_rpm();
    t.flags = 0;
    if (cs.bus_ok)                         t.flags |= SL_TLM_CAN_UP;
    if (vtp_shift_rpm_fresh())             t.flags |= SL_TLM_RPM_FRESH;
    if (cfg.flags & SL_FLAG_SIMULATE)      t.flags |= SL_TLM_SIMULATING;
    if (vtp_shift_unsaved())               t.flags |= SL_TLM_UNSAVED;
    t.ledLevel     = vtp_shift_level();
    t.framesPerSec = vtp_shift_frames_per_sec();
    const uint32_t missed = cs.rx_missed + cs.rx_overrun;
    t.rxMissed     = missed > 0xFFFFu ? 0xFFFFu : (uint16_t)missed;
    t.uptimeSec    = now / 1000u;
    s_telemetry->setValue((uint8_t*)&t, sizeof t);

    // A shift-light phone subscribes once and then only listens, so a
    // notification the stack took stands in for inbound traffic and keeps the
    // link watchdog in vtp_ble.cpp from hanging up on it. Sent to the handle:
    // the no-argument notify() goes through ble_gatts_chr_updated(), returns
    // true whatever happens, and kept a dead link alive forever. The handle
    // path returns the stack's real answer but skips the CCCD check, so the
    // subscription test comes first.
    if (s_tlm_subscribed && s_telemetry->notify((uint8_t*)&t, sizeof t, g_dev.conn_handle)) {
      vtp_ble_note_peer();
    }
  }

  // One batch per pass, not a drain-until-empty. A flood on the bus would
  // otherwise keep this running until the ring emptied, and the strip would
  // visibly stutter while the phone caught up.
  //
  // Cap the batch to what this connection's MTU carries. A notify is not
  // fragmented: anything past ATT_MTU-3 is dropped on the floor, and since the
  // count byte still claims the full batch the client discards the packet
  // whole. No error, no short read, just a CAN stream that silently never
  // arrives. Android requests 247 and lands on 13; iOS never offers more than
  // 185 and lands on 10.
  const uint16_t mtu = s_mtu < 23 ? 23 : s_mtu;
  size_t max_recs = (size_t)(mtu - 3 - 1) / sizeof(CanFrameRec);
  if (max_recs < 1) max_recs = 1;
  if (max_recs > SL_FRAMES_PER_PKT) max_recs = SL_FRAMES_PER_PKT;

  CanFrameRec recs[SL_FRAMES_PER_PKT];
  const size_t n = vtp_shift_drain_frames(recs, max_recs);
  if (n > 0) {
    uint8_t pkt[1 + SL_FRAMES_PER_PKT * sizeof(CanFrameRec)];
    pkt[0] = (uint8_t)n;
    memcpy(pkt + 1, recs, n * sizeof(CanFrameRec));
    s_canframe->setValue(pkt, 1 + n * sizeof(CanFrameRec));
    s_canframe->notify();
  }
}
