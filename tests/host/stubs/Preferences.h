#pragma once
#include <map>
#include <string>
#include <cstdint>
static std::map<std::string, int> nvs;
static unsigned nvs_writes = 0;
class Preferences {
  std::string prefix;
public:
  bool begin(const char* ns, bool = false) { prefix = std::string(ns) + "/"; return true; }
  void end() {}
  int getInt(const char* key, int def) { auto i=nvs.find(prefix+key); return i==nvs.end()?def:i->second; }
  uint16_t getUShort(const char* key, uint16_t def) { return getInt(key,def); }
  size_t putInt(const char* key, int value) { nvs[prefix+key]=value; ++nvs_writes; return 4; }
  size_t putUShort(const char* key, uint16_t value) { putInt(key,value); return 2; }
};
