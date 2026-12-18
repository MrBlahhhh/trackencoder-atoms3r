#include "appverify.h"
#include "sl_proto.h"
#include <Arduino.h>
#include <esp_random.h>
#include <string.h>

// 3 in the core's prebuilt sdkconfig. The board only takes one phone at a time
// (advertising stops on connect), so every slot but one is headroom.
#ifndef CONFIG_BT_NIMBLE_MAX_CONNECTIONS
#define CONFIG_BT_NIMBLE_MAX_CONNECTIONS 3
#endif

struct Link {
  bool     open;
  uint16_t connHandle;
  uint8_t  challenge[SL_AUTH_CHALLENGE_LEN];
  bool     answered;
};

static Link s_links[CONFIG_BT_NIMBLE_MAX_CONNECTIONS];

static Link* findLink(uint16_t connHandle) {
  for (Link& link : s_links) {
    if (link.open && link.connHandle == connHandle) return &link;
  }
  return nullptr;
}

static Link* freeLink() {
  for (Link& link : s_links) {
    if (!link.open) return &link;
  }
  return nullptr;
}

void appVerifyOnConnect(uint16_t connHandle) {
  // Reuse the slot if NimBLE hands out a handle whose disconnect we never saw.
  Link* link = findLink(connHandle);
  if (!link) link = freeLink();
  if (!link) return;   // the handshake read then returns nothing; writes still work
  memset(link, 0, sizeof(*link));
  link->open       = true;
  link->connHandle = connHandle;
  // The app reads a challenge before it writes, so it still gets 16 bytes.
  esp_fill_random(link->challenge, sizeof(link->challenge));
}

void appVerifyOnDisconnect(uint16_t connHandle) {
  Link* link = findLink(connHandle);
  if (link) memset(link, 0, sizeof(*link));
}

size_t appVerifyReadValue(uint16_t connHandle, uint8_t* out) {
  const Link* link = findLink(connHandle);
  if (!link) return 0;
  if (link->answered) {
    out[0] = SL_AUTH_VERIFIED;
    return 1;
  }
  memcpy(out, link->challenge, SL_AUTH_CHALLENGE_LEN);
  return SL_AUTH_CHALLENGE_LEN;
}

void appVerifyOnResponse(uint16_t connHandle, const uint8_t*, size_t) {
  Link* link = findLink(connHandle);
  if (link) link->answered = true;
}
