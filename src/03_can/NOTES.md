# 03_can

Not written yet. What `main.cpp` here has to do:

- ESP-IDF TWAI driver directly (`driver/twai.h`), not an Arduino CAN wrapper.
  That is the code the carrier will run, so that is the code under test.
- **`TWAI_MODE_LISTEN_ONLY` is the mode that matters.** The install is
  receive-only off the car's bus: the node never transmits, never acknowledges,
  never sends an error frame. Make it a build flag so the other modes are one
  rebuild away, and default it to listen-only so a mistake fails silent rather
  than loud.
- 500 kbps. `TWAI_MODE_NO_ACK` self-test first, to prove the driver with no
  transceiver and no second node in the picture.
- Then a real bus. RX every frame, print id / dlc / data / timestamp.
- `twai_read_alerts()` on a loop, print every alert. An error-passive
  transceiver that nobody is watching looks exactly like a quiet bus.
- Track RX queue high-water and overrun count. Pass is zero overruns and no
  bus-off with the bus held at 50 % load (T4).

**Bench topology, because listen-only changes it.** A silent node cannot ACK, so
one transmitter alone on the wire gets no acknowledgement, retries, and goes
error-passive. That reads as a receive failure and is not one. Put two talkers
on the bus — the USB adapter at one end, a spare ESP32 and a second VP230 at the
other — and hang the Atom off the middle as a third, silent node.

**Termination.** Two terminators, one at each end, on the two talkers. The
Atom's transceiver is mid-bus and wants its fitted 120 Ω **removed**, which is
also what the car needs: that bus is already terminated at both ends. The
carrier matches this — its split-termination parts are footprints marked NOT
FITTED in the BOM, for a bench where the board might be an end node.

T5 lives here: read the bus clean as a silent unterminated tap, then kill the
other two nodes and scope the pair to confirm the Atom puts nothing on the wire.
