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

// The same for the CAN sniffer. A phone on the CAN screen may subscribe to
// nothing else, and the watchdog hung up on it whenever the filtered stream
// went quiet for 20 s.
volatile bool s_can_subscribed = false;

// Negotiated ATT MTU for the current connection. 23 is the spec minimum and
// what is in force until the exchange completes, so the first batch or two go
// out small and the rest run full size.
volatile uint16_t s_mtu = 23;

// Deferred work from BLE callbacks. NimBLE runs those on its own host task, and
// doing anything slow there (an NVS commit, a blocking LED flash) stalls the
// stack and gets the connection dropped. The callback queues the action; the
// main loop carries them out in the order they arrived, because the order is
// the result: a config then Defaults ends on the defaults, and a Save saves
// what was running when it was sent. Separate flags ran Defaults before any
// config write whichever came last.
//
// Config writes go through here too. cfg is read by render() on the other
// core, so it is only ever written from loop(): adopting it on the host task
// let render() see a half-written blob, and SL_CMD_DEFAULTS' memset left
// blinkPeriodMs at 0 under an enabled strip, a divide by zero.
enum ActionKind : uint8_t { ACT_APPLY, ACT_DEFAULTS, ACT_SAVE, ACT_IDENTIFY, ACT_REBOOT };
struct Action {
  ActionKind kind;
  uint16_t   len;                        // ACT_APPLY: the real write length
  uint8_t    blob[SL_CONFIG_SIZE_V2];
};
// Eight is more than a phone sends between two loop() passes, even across an
// identify flash. Past that an action is refused whole, never reordered.
constexpr uint8_t ACTIONS_N = 8;
Action       s_actions[ACTIONS_N];
uint8_t      s_act_head = 0, s_act_tail = 0, s_act_held = 0;
portMUX_TYPE s_act_mux = portMUX_INITIALIZER_UNLOCKED;

volatile bool s_want_publish  = false;   // a refused write left the phone's bytes in the attribute

// Host task.
void action_push(ActionKind kind, const uint8_t* blob = nullptr, size_t len = 0) {
  bool queued = false;
  portENTER_CRITICAL(&s_act_mux);
  if (s_act_held < ACTIONS_N) {
    Action& a = s_actions[s_act_head];
    a.kind = kind;
    a.len = (uint16_t)(len > 0xFFFF ? 0xFFFF : len);   // apply() rejects anything but 32 or 36
    if (blob) memcpy(a.blob, blob, len < sizeof a.blob ? len : sizeof a.blob);
    s_act_head = (s_act_head + 1) % ACTIONS_N;
    s_act_held++;
    queued = true;
  }
  portEXIT_CRITICAL(&s_act_mux);
  if (!queued) {
    Serial.printf("[sl] %u actions already waiting; action %u refused\n", ACTIONS_N, (unsigned)kind);
    if (kind == ACT_APPLY) s_want_publish = true;   // the attribute holds bytes that never ran
  }
}

// loop().
bool action_pop(Action* out) {
  bool got = false;
  portENTER_CRITICAL(&s_act_mux);
  if (s_act_held) {
    *out = s_actions[s_act_tail];
    s_act_tail = (s_act_tail + 1) % ACTIONS_N;
    s_act_held--;
    got = true;
  }
  portEXIT_CRITICAL(&s_act_mux);
  return got;
}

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
    action_push(ACT_APPLY, v.data(), v.size());
  }
};

void apply_config(const Action& a) {
  const size_t len = a.len;
  if (!vtp_shift_apply(a.blob, len)) {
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
        action_push(ACT_SAVE);
        break;

      case SL_CMD_DEFAULTS:
        action_push(ACT_DEFAULTS);   // writes cfg, so loop() does it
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
        action_push(ACT_REBOOT);
        break;

      case SL_CMD_IDENTIFY:
        action_push(ACT_IDENTIFY);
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
  void onSubscribe(NimBLECharacteristic*, NimBLEConnInfo&, uint16_t sub) override {
    vtp_ble_note_peer();
    s_can_subscribed = (sub & 0x0001) != 0;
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
  s_can_subscribed = false;
  s_mtu = 23;             // the previous connection's MTU says nothing about this one
  appVerifyOnConnect(conn_handle);
}

void vtp_shiftble_on_disconnect(uint16_t conn_handle) {
  s_connected = false;
  s_tlm_subscribed = false;
  s_can_subscribed = false;
  appVerifyOnDisconnect(conn_handle);
  // Streaming is per-connection state. Leaving it on would keep filling the
  // ring for a phone that has gone, so the next client inherits a backlog of
  // frames from someone else's session.
  vtp_shift_set_stream(SL_STREAM_OFF);
}

void vtp_shiftble_set_mtu(uint16_t mtu) { s_mtu = mtu; }

bool vtp_shiftble_connected() { return s_connected; }
bool vtp_shiftble_subscribed() { return s_tlm_subscribed || s_can_subscribed; }

void vtp_shiftble_poll() {
  // Deferred callback work, on the main task where blocking is safe.
  if (s_want_publish) {
    s_want_publish = false;
    publish_config();
  }
  // In arrival order, and at most a queue's worth a pass, so a phone that
  // keeps writing cannot hold loop() here.
  Action a;
  for (uint8_t i = 0; i < ACTIONS_N && action_pop(&a); i++) {
    switch (a.kind) {
      case ACT_APPLY:
        apply_config(a);
        break;
      case ACT_DEFAULTS:
        vtp_shift_defaults();
        publish_config();
        break;
      case ACT_SAVE:
        Serial.println(vtp_shift_save() ? "[sl] saved" : "[sl] SAVE FAILED");
        publish_config();
        break;
      case ACT_IDENTIFY:
        vtp_shift_identify();
        break;
      case ACT_REBOOT:
        Serial.println("[sl] rebooting on request");
        delay(100);
        ESP.restart();
        break;
    }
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

  // Records stay in the ring until the stack has taken them. The no-argument
  // notify() says true whatever happens (see telemetry above), so they left
  // the ring on a refusal and the phone saw a gap nothing had counted. The
  // handle path skips the CCCD check, hence the subscription test.
  if (!s_can_subscribed) return;
  CanFrameRec recs[SL_FRAMES_PER_PKT];
  uint32_t first = 0;
  const size_t n = vtp_shift_peek_frames(recs, max_recs, &first);
  if (n > 0) {
    uint8_t pkt[1 + SL_FRAMES_PER_PKT * sizeof(CanFrameRec)];
    pkt[0] = (uint8_t)n;
    memcpy(pkt + 1, recs, n * sizeof(CanFrameRec));
    if (s_canframe->notify(pkt, 1 + n * sizeof(CanFrameRec), g_dev.conn_handle)) {
      vtp_shift_commit_frames(first, n);
      vtp_ble_note_peer();
    }
  }
}
