#include <cassert>
#include <iostream>
#include "../../src/05_vtp/vtp_imu.cpp"
VtpDevice g_dev;
// The compressed log stream (b9) is off in these tests.
bool logStreamOn() { return false; }
void logStreamRecord(uint8_t,uint32_t,const uint8_t*,uint16_t,const uint8_t*,uint16_t) {}
bool vtp_stream_send(VtpStream&,const uint8_t*,size_t) { return false; }
void vtp_ctrl_complete(uint32_t,uint8_t) {}
bool vtp_gps_moving() { return false; }
void sample(int16_t gyro,int16_t accel=4096) {
  memset(fake_bmi.frame,0,12);
  fake_bmi.frame[0]=gyro&255; fake_bmi.frame[1]=(uint16_t)gyro>>8;
  fake_bmi.frame[6]=accel&255; fake_bmi.frame[7]=(uint16_t)accel>>8;
  g_b.n=0; drain();
}
int main() {
  g_bmi=&fake_bmi; fake_bmi.avail=12;
  g_period=625; g_rate=1600; g_dev.att_mtu=247;
  g_dev.connected=g_dev.imu.subscribed=true;
  nvs["vtpimu/lpms"]=1000; filter_load();
  vtp_imu_begin_connection(); sample(100);
  assert(vtp_imu_filter_ms()==1000 && g_filter_now==0);
  sample(0,0); assert(g_b.v[0][0]==0 && g_b.v[0][3]==0);
  assert(vtp_imu_set_filter(1001)==VTP_STATUS_BAD_PARAMS);
  sample(100); assert(g_filter_now==0);
  // Setting the stored value must activate it too, without a redundant NVS write.
  assert(vtp_imu_set_filter(1000)==VTP_STATUS_OK); sample(100);
  sample(0,0); assert(g_b.v[0][0]>900 && g_b.v[0][3]>0);
  vtp_imu_begin_connection(); sample(0,0);
  assert(g_filter_now==0 && g_b.v[0][0]==0 && g_b.v[0][3]==0);
  assert(vtp_imu_filter_ms()==1000);
  assert(vtp_imu_set_filter(0)==VTP_STATUS_OK); sample(100); assert(g_filter_now==0);
  std::cout<<"F5: stored filter queries survive; boot/reconnect remain raw until explicit set\n";

  vtp_imu_set_filter(1000); sample(100);
  g_win_valid=true; g_win_done_us=vtp_now_us(); g_win_done_n=800;
  g_win_mean[0]=100; g_win_mean[1]=g_win_mean[2]=0;
  memset(g_win_p2p,0,sizeof g_win_p2p);
  assert(vtp_imu_zero(0)==VTP_STATUS_OK);
  sample(100); assert(g_b.v[0][3]==0 && g_lp[3]==0);
  assert(vtp_imu_zero(1)==VTP_STATUS_OK);
  sample(100); assert(g_b.v[0][3]==gyr_u(100) && g_lp[3]==gyr_u(100));
  std::cout<<"F4: setting and clearing gyro zero reseeds the very next filtered sample\n";
}
