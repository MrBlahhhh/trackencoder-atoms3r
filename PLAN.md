# VTP adoption, firmware side

The full plan lives in the app repo:
[`trackencoder/docs/vtp-plan.md`](../trackencoder/docs/vtp-plan.md), with
the reasoning in `vtp-evaluation.md` beside it. This file tracks only what
this repo owes that plan, and its state.

Spec pinned to `6a67515254950592585965c80536b3c65378e136` (2026-09-01,
v0.9 RC). Recorded again in `src/05_vtp/vtp_device.h` and
`lib/vtp1/README.md`. Moving the pin is a deliberate act, done in all three
places at once, with the conformance vectors re-run.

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
- **Listen-only** on CAN, always. The car install is receive-only.
- **The bus is 1 Mbit/s.** The ECU is a Haltech Rebel LS and that is what it
  broadcasts at. `VTP_CAN_BITRATE_KBPS` in `vtp_device.h`. Decided 2026-09-01;
  the file said 500 kbps until then, which would have received nothing and
  said nothing about why. Note that README §6's tap notes were written for
  500 kbps and the stub budget roughly halves at 1 Mbit.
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
| 3 | GPS: CFG-VALSET 25 Hz, UBX-NAV-PVT, PPS stamping, gps stream live, `GPS_SET_RATE` | waiting on the module |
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
5. GPS when it arrives.
