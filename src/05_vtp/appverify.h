#pragma once
#include <stddef.h>
#include <stdint.h>

// The legacy auth characteristic, kept only so the TrackEncoder app's existing
// handshake still completes. There is no shared key and nothing is checked:
// any write marks the connection done, and config and command writes are
// accepted from every connected client whether it did the handshake or not.
//
// Called only from NimBLE callbacks (connect, disconnect and the auth
// characteristic), which all run on the NimBLE host task, so the state needs
// no lock.

void appVerifyOnConnect(uint16_t connHandle);
void appVerifyOnDisconnect(uint16_t connHandle);

// What a read of the auth characteristic returns to this connection: a random
// 16-byte challenge, or one SL_AUTH_VERIFIED byte once it has written anything.
// `out` holds at least SL_AUTH_CHALLENGE_LEN bytes. Returns the length, 0 for
// an unknown handle.
size_t appVerifyReadValue(uint16_t connHandle, uint8_t* out);

// A write to the auth characteristic. Its contents are ignored.
void appVerifyOnResponse(uint16_t connHandle, const uint8_t* response, size_t len);
