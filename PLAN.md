# VTP adoption, firmware side

## Current to-do review — 2026-10-13

Current firmware source is 05_vtp b7 at VTP 57b08f7 (BUGS.md); the old pin below is the September design history. GPS streaming is implemented and measured (Phase 3 / NOTES.md), not an unbuilt driver task. F1–F5/V1/V2 software fixes are marked complete; b7 still needs its target compile/flash and physical acceptance.

Next: real-bus CAN census/rate/timestamp/ring measurements, a combined-stream soak, notification-pool/control-response behavior and a genuine GPS cold-start test. PCB ordering checks remain antenna placement/lead routing, clamp-to-buck margin, current supplier stock and factory polarity preview. No hardware result is inferred from the host regressions.

The full plan lives in the app repo:
[`trackencoder/docs/vtp-plan.md`](../trackencoder/docs/vtp-plan.md), with
the reasoning in `vtp-evaluation.md` beside it. This file tracks only what
this repo owes that plan, and its state.

Spec pinned to `6a67515254950592585965c80536b3c65378e136` (2026-09-01,
v0.9 RC). Recorded again in `src/05_vtp/vtp_device.h` and
`lib/vtp1/README.md`. Moving the pin is a deliberate act, done in all three
places at once, with the conformance vectors re-run.

## October 6 external review — completed in b6

F1–F5 are confirmed and fixed: same-speed CAN requests retain loss baselines,
CAN NVS persistence runs in `loop()`, missing-driver recovery yields and retries,
gyro zero changes reseed smoothing, and smoothing requires each connection's
explicit opt-in. Host regressions and production/stress firmware builds pass.
Hardware checks remain in [the verification note](docs/review-2026-10-06.md).

## Decisions

- **Rates.** IMU at the BMI270 ceiling, 1600 Hz, accel and gyro on one ODR.
  CAN forwards every frame, no cap. No shared 40 ms tick; each stream runs
  at its own ceiling and the phone is what gets tested. Decided 2026-09-01.
- **Toolchain.** pioarduino `espressif32@55.3.37` (arduino-esp32 3.3.7),
  NimBLE-Arduino 2.5.1, M5Unified 0.2.21. Same pins as the shift-light
  bridge, which builds against them.
- **The reference encoder is vendored**, not hand-rolled. `lib/vtp1/`.
- **GPS clock.** When the M10S lands, `esp_timer` stays free-running. PPS
  stamps the solution epoch on the device clock and sets the fix's
  solution-epoch flag. `gnss_disciplined` stays clear. No slewing code.
  **How, settled 2026-09-13 by measurement:** anchor the 1 Hz edge to the
  first epoch after it, whose `iTOW` names the second the edge began, then
  every epoch's true time is `edge + (iTOW - anchor)`. `CFG-TP5` stays at
  1 Hz; driving it at 25 Hz buys nothing. NAV-PVT reaches the device 22.9 ms
  after the instant it describes, p90 within 0.9 ms of that, so arrival
  stamping would put every fix over half an epoch late.
- **Listen-only** on CAN, always. The car install is receive-only.
- **The shift light lives inside `05_vtp`, not beside it.** Added 2026-09-19.
  It taps the TWAI receive task directly rather than the subscription table,
  so the strip keeps working with no client connected, and it adds no
  characteristic, capability bit or Control opcode: the attribute table stays
  the fixed seven the spec pins at `VTP_SCHEMA_COMMIT`, and a client that has
  never heard of a shift light sees an unchanged device. There is therefore no
  build where this is a VTP peripheral and not a shift light.
- **The RPM decode is per car and editable at runtime**, because three cars
  are in scope: R53, GT86, 135i. `CARS[]` in `vtp_shift.cpp` carries the
  identifier, byte offset, width, byte order, divisor and thresholds, and
  every one of those is settable from the console and persisted to NVS. Only
  the R53 row is marked `verified`, meaning read off that car's own bus; the
  other two are copied from public tables and are marked so, loudly, at boot
  and on every `l car`. The `w <id>` console verb exists to settle them
  against the bus, which is the only source that cannot be wrong.
- **All three cars are 500 kbit**, so `VTP_CAN_BITRATE_KBPS` is untouched.
  `vtp_shift_begin()` shouts if a profile's expected rate ever disagrees with
  the build, because the symptom otherwise is a silent bus with no error.
- **The bit rate is per car, and the default is 500 kbit/s.** Changed
  2026-09-13, when the target car became the R53 Mini rather than the Haltech
  Rebel LS this was planned around. The R53's powertrain pair runs at 500 and
  does not reach OBD2 from the factory; it was wired to pins 6 and 14, with an
  AEM gauge on the same pair carrying RPM and lambda on 0x180-0x18F. That is
  not inference: it is the bridge already running on that car, in
  `R53_Mini_Kline_Canbus_Logger_Shiftlight/docs/HARDWARE.md`.
  `VTP_CAN_BITRATE_KBPS` in `vtp_device.h` now defaults to 500 and takes a
  `-D` override, so a Haltech build is a build flag rather than an edit.
  Getting this wrong is silent: listen-only at the wrong rate hears nothing
  and raises no error while it fails to.
- **The airtime work was sized for the other car.** The 256-frame ring,
  `VTP_CAN_MAX_FPS = 2000`, the 20 ms batch flush and the 1450/3000 f/s stress
  runs all answer "can this carry a Haltech broadcasting flat out at 1 Mbit".
  Against an AEM gauge on a handful of identifiers at 500 kbit they are
  generous rather than wrong, and the real number still comes from putting the
  rig on the car and reading `rx=`.
- **Frames wait on the radio, they do not die on it.** A 256-frame ring sits
  between the receive task and BLE; a refused notification costs latency, not
  data. Only a full ring discards, oldest first, and that alone raises the
  shedding flag. Decided 2026-09-01, replacing "a refused notification throws
  the batch away", which is what the code did.
- **CAN batches wait up to 20 ms**, not 10. Below about 1500 f/s the flush
  timer, not the batch size, was setting the notification rate, and packets
  per connection event are what the IMU and CAN compete for.

## Phases

| | | state |
|---|---|---|
| 0 | Pin the spec, run the vectors | **done** 163/163 locally. Synthetic peripheral and harness not yet run on this machine |
| 2 | Skeleton + IMU: NimBLE server, fixed attribute table, Control by indicate, BMI270 FIFO at 1600 Hz | **runs.** 2026-09-02: connects first try, 15 ms interval, 2M PHY, 89 notifications/s with zero loss, IMU_SET_RATE proven, reconnects after a device reset on its own. **Harness run** (one real finding, fixed; two host artefacts, documented). **Soak done**: 2 h 46 min, `imu 0/0` |
| 4 | CAN: TWAI listen-only, subscription table, masks, periodic mode, batching, the ring | **runs on synthetic frames**, 2026-09-02: subscriptions, ring, batching and the phone's decode all proven at 1450 and 3000 f/s with zero loss. TWAI itself has not seen a bus |
| 3 | GPS: CFG-VALSET 25 Hz, UBX-NAV-PVT, PPS stamping, gps stream live, `GPS_SET_RATE` | **Done (2026-10-08 note):** `vtp_gps.cpp`, the caps bit and `GPS_SET_RATE` are written, and 25 Hz fixes went out over BLE with `caps=0x57` (NOTES.md). The rest of this cell is the 09-13 history. **Module proven, VTP side not written.** 2026-09-13: `02_gps` runs a real MAX-M10S (ROM SPG 5.10) at 25.0 epochs/s, zero checksum, framing or NMEA errors, no missed epochs. §5's key IDs verified by `CFG-VALGET` readback. PPS anchoring measured and chosen; the run is in `logs/gps-2026-09-13.md`, which is local, since `logs/` is ignored. The numbers the decision rests on are in **Decisions** above. `vtp_gps.cpp`, the caps bit and `GPS_SET_RATE` are still to do |
| 5 | Bench verdict: everything at once against the real phone, an hour, numbers | **partly answered 2026-09-02 with synthetic CAN**: the whole Haltech bus plus IMU at 1600 Hz is carried with zero loss and a tenfold ring margin; the radio ceiling is ~580 notifications/s. The hour soak and a real bus remain |

Phases 1 and 6 are the app's and are tracked in the app plan.

## Next

1. `PYTHONIOENCODING=utf-8 pio run -e vtp -t upload -t monitor`. Without
   the encoding, esptool's progress bar can abort the write partway on a
   cp1252 console and leave the app partition corrupt.
2. nRF Connect, then the harness, then the lab app, per
   `src/05_vtp/NOTES.md`.
3. Put the Haltech on the tap and read `rx=`. The ECU's own broadcast rate
   per identifier is the number every airtime decision below rests on, and
   nothing on this device can raise it.
4. Fill in the numbers table in NOTES.md. `can_max_fps`, the TWAI stamp
   jitter and the ring high-water mark are the three the constants depend on.
5. *(done, see Phase 3)* GPS: the module and the bring-up sketch are proven, so what is left is
   `src/05_vtp/vtp_gps.cpp`, the `VTP_CAPABILITIES_GPS` bit,
   `gps_rate_hz`/`gps_max_rate_hz` in Info, and making `GPS_SET_RATE` (0x10)
   real instead of the `BAD_PARAMS` stub. Lift the UBX parser out of
   `02_gps/main.cpp` unchanged and bring the PPS anchor with it.
6. T3, the cold start, needs `UBX-CFG-RST`: an ESP32 reset leaves the module
   powered and its ephemeris intact, so every TTFF measured so far is a hot
   start and reads 0 to 1 s.
