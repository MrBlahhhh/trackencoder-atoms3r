#pragma once
#include <cstdint>
#include <cstddef>
#include <cstdio>
#include <cstring>
#include <vector>
#include <deque>
#include <functional>
static uint64_t fake_us=2000000;
static bool yield_task=false;
struct TaskYield {};
using TaskHandle_t=void*;
using portMUX_TYPE=int;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(p) ((void)0)
#define portEXIT_CRITICAL(p) ((void)0)
#define pdMS_TO_TICKS(n) (n)
#define pdTRUE 1
#define IRAM_ATTR
#define INPUT_PULLDOWN 1
#define RISING 1
#define SERIAL_8N1 0
inline uint32_t millis(){return fake_us/1000;}
inline void delay(unsigned n){fake_us+=uint64_t(n)*1000;}
inline void delayMicroseconds(unsigned n){fake_us+=n;}
static std::function<void(unsigned)> on_task_delay;
inline void vTaskDelay(unsigned n){if(yield_task)throw TaskYield{};delay(n);if(on_task_delay)on_task_delay(n);}
inline void vTaskDelete(void*){throw TaskYield{};}
inline int xTaskCreatePinnedToCore(void(*)(void*),const char*,int,void*,int,TaskHandle_t*,int){return 1;}
inline void xTaskNotifyGive(TaskHandle_t){}
inline void ulTaskNotifyTake(bool,int){}
inline void pinMode(int,int){}
inline int digitalPinToInterrupt(int n){return n;}
inline void attachInterrupt(int,void(*)(),int){}
inline void detachInterrupt(int){}
struct FakeSerial {
 std::deque<uint8_t> rx;
 std::vector<uint8_t> tx;
 std::function<void()> on_flush;
 void begin(int,int=0,int=0,int=0){} void end(){} void updateBaudRate(int){}
 int available(){return rx.size();} int read(){int b=rx.front();rx.pop_front();return b;}
 size_t write(const uint8_t* b,size_t n){tx.insert(tx.end(),b,b+n);return n;}
 void flush(){if(on_flush)on_flush();tx.clear();}
 template<class...T> void printf(const char*,T...){}
 void println(const char* = ""){}
};
static FakeSerial Serial,Serial1;
struct FakeESP{void restart(){}};
static FakeESP ESP;
