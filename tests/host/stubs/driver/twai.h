#pragma once
#include "Arduino.h"
using esp_err_t=int; using gpio_num_t=int;
#define ESP_OK 0
#define ESP_FAIL -1
#define TWAI_MODE_LISTEN_ONLY 1
#define TWAI_ALERT_BUS_ERROR 1
#define TWAI_ALERT_ERR_PASS 2
#define TWAI_ALERT_ERR_ACTIVE 4
#define TWAI_ALERT_BUS_OFF 8
#define TWAI_ALERT_BUS_RECOVERED 16
#define TWAI_ALERT_ARB_LOST 32
#define TWAI_ALERT_RX_QUEUE_FULL 64
#define TWAI_ALERT_RX_FIFO_OVERRUN 128
struct twai_message_t { uint32_t identifier; bool extd,rtr; uint8_t data_length_code,data[8]; };
struct twai_general_config_t { int mode,rx_queue_len; uint32_t alerts_enabled; };
struct twai_timing_config_t { uint16_t kbps; };
struct twai_filter_config_t {};
struct twai_status_info_t { uint32_t rx_missed_count,rx_overrun_count; };
#define TWAI_GENERAL_CONFIG_DEFAULT(a,b,c) twai_general_config_t{c,0,0}
#define TWAI_TIMING_CONFIG_1MBITS() twai_timing_config_t{1000}
#define TWAI_TIMING_CONFIG_500KBITS() twai_timing_config_t{500}
#define TWAI_TIMING_CONFIG_250KBITS() twai_timing_config_t{250}
#define TWAI_TIMING_CONFIG_125KBITS() twai_timing_config_t{125}
#define TWAI_FILTER_CONFIG_ACCEPT_ALL() twai_filter_config_t{}
static bool driver_installed=true;
static unsigned receive_calls=0, stop_calls=0;
static twai_status_info_t driver_status{};
static std::deque<int> install_results, start_results;
static std::vector<uint16_t> install_speeds;
static std::function<void()> on_receive;
inline int twai_receive(twai_message_t*,int) {
  assert(driver_installed); ++receive_calls;
  fake_us+=100000;
  if(on_receive)on_receive();
  return ESP_FAIL;
}
inline int twai_read_alerts(uint32_t*,int) { return ESP_FAIL; }
inline int twai_get_status_info(twai_status_info_t* s) { assert(driver_installed); *s=driver_status; return ESP_OK; }
inline int twai_initiate_recovery() { return ESP_OK; }
inline int twai_stop() { ++stop_calls; return ESP_OK; }
inline int twai_driver_uninstall() { driver_installed=false; return ESP_OK; }
inline int twai_start() {
  const int result=start_results.empty()?ESP_OK:start_results.front();
  if(!start_results.empty())start_results.pop_front();
  return result;
}
inline int twai_driver_install(twai_general_config_t* g,twai_timing_config_t* t,twai_filter_config_t*) {
  assert(g->mode==TWAI_MODE_LISTEN_ONLY);
  install_speeds.push_back(t->kbps);
  const int result=install_results.empty()?ESP_OK:install_results.front();
  if(!install_results.empty())install_results.pop_front();
  if(result==ESP_OK) { driver_installed=true; driver_status={}; }
  return result;
}
