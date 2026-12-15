#include <cassert>
#include <iostream>
#include "../../src/05_vtp/vtp_can.cpp"
VtpDevice g_dev;
std::vector<std::pair<uint32_t,uint8_t>> completed;
bool vtp_stream_send(VtpStream&,const uint8_t*,size_t) { return true; }
void vtp_shift_can_frame(uint32_t,uint8_t,const uint8_t*) {}
// The compressed log stream (b9) is off in these tests.
bool logStreamOn() { return false; }
void logStreamRecord(uint8_t,uint32_t,const uint8_t*,uint16_t,const uint8_t*,uint16_t) {}
void vtp_ctrl_complete(uint32_t ticket,uint8_t status) { completed.emplace_back(ticket,status); }
void reset() {
  g_dev.can.dropped=g_dev.can.total_dropped=0;
  g_dev.connected=g_dev.can.subscribed=true;
  g_dev.att_mtu=247;
  g_driver_ok=g_st.bus_ok=driver_installed=true;
  g_st.rx_missed=g_st.rx_overrun=0;
  g_rate_pending=g_rate_save=false; g_kbps=500;
  receive_calls=stop_calls=nvs_writes=0;
  install_results.clear(); start_results.clear(); install_speeds.clear(); completed.clear();
  on_task_delay=nullptr; on_receive=nullptr; driver_status={};
  vtp_can_clear_table(); vtp_can_census_reset();
  assert(vtp_can_subscribe(0,0,VTP_SUB_MODE_EVERY_FRAME,0)==VTP_STATUS_OK);
}
void run_task() { try { can_task(nullptr); } catch(TaskYield&) {} }
int main() {
  reset(); driver_status={7,3}; g_census_n=1;
  on_receive=[] {
    if(receive_calls==1)vtp_can_request_bitrate(500,1);
    if(receive_calls==3)throw TaskYield{};
  };
  run_task();
  assert(g_dev.can.total_dropped==10 && g_st.rx_missed==7 && g_st.rx_overrun==3);
  assert(install_speeds.empty() && stop_calls==0 && g_census_n==1);
  assert(completed.size()==1 && completed[0].second==VTP_STATUS_OK);
  std::cout<<"F1: same-speed retry preserves loss baselines and census\n";

  // Both a successful change and a rollback install have new zero-based counters.
  for(bool fail_new : {false,true}) {
    reset(); driver_status={7,3};
    if(fail_new)install_results={ESP_FAIL,ESP_OK};
    on_receive=[] {
      if(receive_calls==1)vtp_can_request_bitrate(1000,2);
      if(receive_calls==2)driver_status={2,1};
      if(receive_calls==3)throw TaskYield{};
    };
    run_task();
    assert(g_dev.can.total_dropped==13 && g_st.rx_missed==9 && g_st.rx_overrun==4);
    assert(completed[0].second==(fail_new?VTP_STATUS_BAD_PARAMS:VTP_STATUS_OK));
    assert(g_kbps==(fail_new?500:1000));
  }

  reset(); bool installed;
  assert(apply_bitrate(1000,&installed)==VTP_STATUS_OK && installed);
  assert(nvs_writes==0);
  assert(apply_bitrate(250,&installed)==VTP_STATUS_OK && installed);
  vtp_can_poll();
  assert(nvs_writes==1 && nvs["vtpcan/kbps"]==250);
  vtp_can_poll(); assert(nvs_writes==1);
  assert(apply_bitrate(250,&installed)==VTP_STATUS_OK && !installed);
  vtp_can_poll(); assert(nvs_writes==1);
  std::cout<<"F2: persistence deferred to poll, latest applied speed wins\n";

  reset(); install_results={ESP_FAIL,ESP_FAIL,ESP_OK};
  unsigned waits=0;
  on_task_delay=[&](unsigned ticks) { assert(ticks>0); ++waits; if(waits>30)throw TaskYield{}; };
  on_receive=[] { throw TaskYield{}; };
  vtp_can_request_bitrate(1000,3); run_task();
  assert(waits==25 && g_driver_ok && g_st.bus_ok && g_kbps==500);
  assert(install_speeds==std::vector<uint16_t>({1000,500,500}));
  assert(completed.size()==1 && completed[0].second==VTP_STATUS_BAD_PARAMS);
  assert(nvs_writes==0);
  std::cout<<"F3: failed change/rollback yields and recovers last good speed\n";

  reset(); install_results={ESP_FAIL,ESP_FAIL,ESP_FAIL,ESP_FAIL}; waits=0;
  on_task_delay=[&](unsigned ticks) { assert(ticks>0); if(++waits==55)throw TaskYield{}; };
  vtp_can_request_bitrate(1000,4); run_task();
  assert(!g_driver_ok && !g_st.bus_ok && receive_calls==0 && g_kbps==500);
  assert(install_speeds==std::vector<uint16_t>({1000,500,500,500}));
  assert(completed.size()==1 && completed[0].second==VTP_STATUS_BAD_PARAMS);
  std::cout<<"F3: persistent failure stays bounded, never receives on an absent driver\n";

  // A listen-only controller is error-passive from its first instant (SDK errata workaround), bus or no bus.
  reset(); const uint32_t passive_before=g_st.err_pass;
  handle_alerts(TWAI_ALERT_ERR_PASS);
  assert(g_st.bus_ok && g_st.err_pass==passive_before+1);
  handle_alerts(TWAI_ALERT_BUS_OFF);
  assert(!g_st.bus_ok);
  handle_alerts(TWAI_ALERT_BUS_RECOVERED);
  assert(g_st.bus_ok);
  std::cout<<"b14: error-passive alone leaves the bus up; bus-off still takes it down\n";
}
