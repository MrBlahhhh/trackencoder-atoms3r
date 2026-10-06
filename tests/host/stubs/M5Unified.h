#pragma once
#include "Arduino.h"
namespace m5 {
enum class imu_t{imu_bmi270};
class IMU_Base {public:
 uint8_t regs[256]{};size_t avail=0;bool fail_data=false;int writes=0; uint8_t frame[12]{};
 bool writeRegister8(uint8_t r,uint8_t v){regs[r]=v;writes++;return true;}
 uint8_t readRegister8(uint8_t r){return r==0?0x24:regs[r];}
 bool readRegister(uint8_t r,uint8_t* p,size_t n){if(r==0x24){p[0]=avail&255;p[1]=avail>>8;return true;}if(fail_data)return false;for(size_t i=0;i<n;i++)p[i]=frame[i%12];return true;}
 int getAddress(){return 0x68;}
};}
static m5::IMU_Base fake_bmi;
struct FakeImu {m5::imu_t getType(){return m5::imu_t::imu_bmi270;}m5::IMU_Base* getImuInstancePtr(int){return &fake_bmi;}};
struct FakeM5{FakeImu Imu;};static FakeM5 M5;
