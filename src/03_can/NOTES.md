# 03_can

Not written yet. What `main.cpp` here has to do:

- ESP-IDF TWAI driver directly (`driver/twai.h`), not an Arduino CAN wrapper.
  That is the code the carrier will run, so that is the code under test.
- 500 kbps. `TWAI_MODE_NO_ACK` self-test first, to prove the driver with no
  transceiver and no second node in the picture.
- Then a real bus against the USB-CAN adapter. RX every frame, TX a counter
  frame at 25 Hz so the adapter can spot a gap.
- `twai_read_alerts()` on a loop, print every alert. An error-passive
  transceiver that nobody is watching looks exactly like a quiet bus.
- Track RX queue high-water and overrun count. Pass is zero overruns and no
  bus-off with the adapter holding 50 % bus load (T4).

T5 lives here too: rerun the same test with the carrier's permanent 62/62/4.7nF
split termination added to an already-terminated bus, and put a scope on the
pair. That is the one result that could still change the board.
