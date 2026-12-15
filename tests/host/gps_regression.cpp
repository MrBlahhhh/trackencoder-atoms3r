// V1 (BUGS.md): every NAV-PVT fix type through the real build_and_queue and the
// vendored encoder, checking the solution-scoped bits of what would go out.
#include <cassert>
#include <iostream>
#include <vector>
#include "../../src/05_vtp/vtp_gps.cpp"
VtpDevice g_dev;
// The compressed log stream (b9) is off in these tests.
bool logStreamOn() { return false; }
void logStreamRecord(uint8_t,uint32_t,const uint8_t*,uint16_t,const uint8_t*,uint16_t) {}
std::vector<std::vector<uint8_t>> sent;
bool vtp_stream_send(VtpStream& s, const uint8_t* p, size_t n) { sent.emplace_back(p, p + n); s.seq++; return true; }
void vtp_ctrl_complete(uint32_t, uint8_t) {}
void vtp_ble_caps_changed() {}

static void put32(uint8_t* b, int at, int32_t v) { for (int i = 0; i < 4; i++) b[at + i] = (uint8_t)(v >> (8 * i)); }

// A NAV-PVT payload with the fields build_and_queue reads.
static std::vector<uint8_t> pvt(uint8_t fixType, bool fix_ok, uint8_t num_sv) {
  std::vector<uint8_t> b(92, 0);
  b[20] = fixType;
  b[21] = fix_ok ? 0x01 : 0x00;
  b[23] = num_sv;
  put32(b.data(), 24, -800000000);   // lon
  put32(b.data(), 28, 360000000);    // lat
  b[76] = 120;                       // pDOP 1.20
  return b;
}

static uint32_t validity_of(const std::vector<uint8_t>& rec) {
  uint32_t v = 0;
  for (int i = 0; i < 4; i++) v |= (uint32_t)rec[VTP_GPS_FIX_OFF_VALIDITY + i] << (8 * i);
  return v;
}

int main() {
  g_dev.connected = true;
  g_dev.gps.subscribed = true;
  g_rate_hz = 25;
  struct Case { uint8_t type; bool ok; bool num_sv; bool pos; };
  const Case cases[] = {
    {0, false, false, false},   // none: no count, no position, no PDOP
    {1, true,  true,  false},   // dead reckoning: names a solution, carries no position here
    {2, true,  true,  true},
    {3, true,  true,  true},
    {4, true,  true,  true},
    {5, true,  true,  false},   // time only: satellites counted, no position, no PDOP
    {3, false, true,  false},   // 3D without gnssFixOK: no position, so no PDOP
  };
  for (const Case& c : cases) {
    sent.clear();
    const auto p = pvt(c.type, c.ok, 9);
    build_and_queue(p.data(), 1000000);
    pump();
    assert(sent.size() == 1);   // the encoder took it: refusals would leave nothing
    const uint32_t v = validity_of(sent[0]);
    assert(((v & VTP_GPS_VALIDITY_NUM_SV) != 0) == c.num_sv);
    assert(((v & VTP_GPS_VALIDITY_POSITION) != 0) == c.pos);
    assert(((v & VTP_GPS_VALIDITY_P_DOP) != 0) == c.pos);
  }
  std::cout << "V1: num_sv on every solution, p_dop only with a position, all fix types encode\n";
  return 0;
}
