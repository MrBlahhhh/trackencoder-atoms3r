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

## Phases

| | | state |
|---|---|---|
| 0 | Pin the spec, run the vectors | **done** 163/163 locally. Synthetic peripheral and harness not yet run on this machine |
| 2 | Skeleton + IMU: NimBLE server, fixed attribute table, Control by indicate, BMI270 FIFO at 1600 Hz | **written, not compiled.** `src/05_vtp` |
| 4 | CAN: TWAI listen-only, subscription table, masks, periodic mode, batching | **written, not compiled.** Pulled forward because the rates decision made it the same job as IMU |
| 3 | GPS: CFG-VALSET 25 Hz, UBX-NAV-PVT, PPS stamping, gps stream live, `GPS_SET_RATE` | waiting on the module |
| 5 | Bench verdict: everything at once against the real phone, an hour, numbers | after 2 and 4 pass on the bench |

Phases 1 and 6 are the app's and are tracked in the app plan.

## Next

1. `pio run -e vtp -t upload -t monitor`. Fix whatever the compiler says.
2. nRF Connect, then the harness, then the lab app, per
   `src/05_vtp/NOTES.md`.
3. Fill in the numbers table in NOTES.md. `can_max_fps` and the TWAI stamp
   jitter are the two the constants depend on.
4. GPS when it arrives.
