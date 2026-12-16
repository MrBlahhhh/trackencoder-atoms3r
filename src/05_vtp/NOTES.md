# 05_vtp: the rig as a VTP/1 device

The AtomS3R Ext speaking [VTP/1](https://github.com/Lapsmith-app/VTP) over
BLE. Info, Control, IMU and CAN are live. GPS, monitor_values and aiding are
present but inert, as the fixed attribute table requires, until the MAX-M10S
is on the bench.

The AtomS3R with the 0.85" screen runs the same build: same module, and every
pin this uses is on the same connector. M5Unified detects it by its panel,
and DIS reports `AtomS3R VTP rig`. Build b5 includes the Ryan Racing logo, live
status screen and mounting guide described below. It is a different PCB from
the Ext, so **redo the six-position sign check on it** before trusting the IMU axes; there is no axis
remap in the streamed telemetry (the level page uses the board's display frame).

Spec pinned to commit `57b08f734007d5d6d0ded61198545cc8333c9c66` (2026-09-05,
main), from b7; b1-b6 were on `6a67515`. The reference encoder from that commit is vendored in `lib/vtp1/`
and the hash is `VTP_SCHEMA_COMMIT` in `vtp_device.h`. Bump both together.

```
pio run -e vtp -t upload -t monitor
```

The current `vtp` environment builds with the versions pinned in
`platformio.ini`. Live bench results are recorded below.

## b14: the screen read CAN OFFLINE on every board — 2026-12-15

Found on the first power-up of the plug-in board with its transceiver fitted: `CAN OFFLINE` with
the Atom on the carrier, off it, and with a bus connected. Continuity from every SN65HVD230 leg to
its net passed.

The cause is in the firmware. The SDK starts a listen-only controller with its receive error
counter at 128 and leaves it frozen there (`CONFIG_TWAI_ERRATA_FIX_LISTEN_ONLY_DOM`, on by default
for the ESP32, S2, S3 and C3; `twai_hal_start` in `components/hal/twai_hal_v1.c`). It is a
workaround for a chip fault where a listen-only controller can still send a dominant error flag:
held error-passive, it can only send recessive ones. So `TWAI_ALERT_ERR_PASS` fires once on every
start, and the error-active alert never follows. Through b13 that alert cleared `bus_ok` and
nothing set it again, so the screen said `CAN OFFLINE`, the console `BUS-NOT-OK`, and the
shift-light telemetry left its CAN-up flag clear, whatever the bus was doing. It also explains
the `pass=1` and `BUS-NOT-OK` in the 2026-10-05 and 2026-12-08 bench notes below.

b14 counts the alert and leaves `bus_ok` alone. `bus_ok` now means the driver is installed and
running and not bus-off. `pass=` on the console reads 1 after every start; that is normal.
Frames were never blocked by this: only the flag was wrong.

Host regressions pass (`python tests/host/run.py`), with a new case for the alert. The harness had
stopped linking at b9 and compiling at b13; it has stubs for the log stream and `vTaskDelete` now.
Flashed 2026-12-15 over USB (COM7, MAC `14:c1:9f:d3:7e:54`, app only at `0x10000`, hash verified).
Before: `err=0 pass=1 ... BUS-NOT-OK`. After: `err=0 pass=1`, no `BUS-NOT-OK`, `rx=0/s` with no
source confirmed on the bus.

Later the same day, with `r53_bench_sim` on a bridge board as the source (500 kbit/s, NO_ACK, 120 ohm
across the pair): the Atom's saved speed was 1000, and at that speed it received nothing and knocked
the simulator bus-off continuously (see BUGS.md: a listen-only Atom at the wrong speed is not silent).
Set to 500 over BLE (`06 01 F4 01` on Control, answered `06 01 00`): `rx=539/s` against 540 sent,
`shift r53 rpm=` following the simulator's sweep, simulator clean. That is the first CAN reception seen
on the plug-in board.

## b13: a GPS that fails at boot is tried again in the background — 2026-12-13

Flashed 2026-12-13 over USB (app image at 0x10000; the board had b12). Boot on the desk:
`[gps] ROM SPG 5.10 (7b202e) at 115200, 1721 ms after boot`, automotive accepted, 25 Hz
epochs at 25/s with no fix indoors, caps 0x57 with gps, and the phone reconnected by
itself. That is the normal first-pass path. The background retry has not run on
hardware yet, and nothing here is car-tested. `pps=0` indoors with no fix; check it
counts once there is one. The host regressions weren't run: this laptop has no C++17
host compiler.

At VIR on 2026-12-12 the car was switched off at 11:09:52 after idling in the paddock.
The Atom lost its supply, came back up about 3 s later and was advertising by 11:10:01,
reporting `can,imu` and no `gps`. It stayed up through the 11:15 engine start, so the
whole 24-minute session has no position, speed or laps. It reported `gps` again only
after the next power cycle at 11:39. Same at 08:54 that morning.

b11's 12 s probe can't have been what gave up: a probe that finds nothing holds
Bluetooth back until 12 s after boot, and this boot was advertising inside 6 s. So the
module answered MON-VER and a later step failed (CFG-VALSET refused twice, or the
module lost after the baud change), and b12 returned from there for good. The console
from that boot wasn't captured, so which step is not known.

What b13 does:

- `bring_up()` is one whole attempt: probe, configuration, baud, dynamic model. The
  boot loop repeats all of it until 12 s after boot, not just the probe.
- If that fails, Bluetooth starts without the gps bit and `vtp_gps_retry` tries again
  every 3 s for two minutes, then every 15 s. A rig with no module prints
  `nothing answered` on tries 1, 21, 41 and so on.
- When an attempt works it sets the capability, starts the read task and calls
  `vtp_ble_caps_changed()`. The tick drops the connected client once, because a client
  reads Info once per connection. TrackEncoder reconnects in about 4 s and subscribes.
  Console: `[gps] up on background try N` then `[ble] capabilities now 0x...`.

Not covered: a module that resets while the Atom stays up goes back to its stock
38400 baud and NMEA, and the read task doesn't notice. Nothing has shown that happening.

To check on the bench: hold the module's supply off at boot (or pull its Grove lead),
confirm Bluetooth comes up with `gps 0`, restore it, and watch for the two lines above
and the phone's link line going from `can,imu` to `gps,can,imu`.

## b12: automotive dynamic model, and a readback of the GPS CPU clock — 2026-11-30

Flashed 2026-12-08 on the AtomS3R plugged into the first plug-in board (rev B, chips not
fitted yet: U1/D1/C1-C3/R1 wait for the LCSC order). Boot: `[gps] ROM SPG 5.10 (7b202e) at
115200, pass 1 at 1745 ms`, `[gps] dynamic model: automotive` (so the module accepted key
0x20110021 = 4), `[gps] CPU clock: default` (no OTP high clock on this module), 25 Hz epochs
at 25/s with no fix indoors, BMI270 at 1600 Hz, CAN BUS-NOT-OK (no transceiver fitted).

Two additions after the GPS takes its configuration:

- `CFG-NAVSPG-DYNMODEL` = 4, automotive (was the module's default, portable), RAM layer like
  the rest. Sent on its own, so a module that refuses it still streams; the console says
  `[gps] dynamic model: automotive` or that it was refused. Automotive assumes low vertical
  acceleration and sanity-checks at 100 m/s (224 mph), 15 m/s vertical and 6000 m.
- A read-only check of the module's CPU clock: `[gps] CPU clock: high` or `default`.

Why the clock is only read: the M10's high-performance rates (25 Hz on one constellation;
the default clock is specified to 18 Hz at a 98 % fix rate) need the high CPU clock, and
u-blox sets that only in the module's one-time-programmable memory. It is permanent, cannot
be reverted, and takes 18 of the module's 64 OTP bytes (integration manual UBX-20053088 R05,
section 2.1.7, Table 8). Nothing here writes OTP. Whether to burn it on a given module is
Matt's call; the string and the verify sequence are in that section.

Not verified on hardware: the DYNMODEL key id (0x20110021, value 4 for automotive) matches a
published CFG-VALGET readback from another u-blox receiver, but has not been read back on
this module; the first boot's console line settles it. What a
module with nothing programmed answers to the OTP-layer readback (values or a NAK) is not
known either; both are reported as `default`.

## b11: GPS probe until 12 s after boot — 2026-11-28

Built, not flashed yet. The boot probe repeats its pass over 115200, 38400 and
9600 (about 4 s a pass) until 12 s of uptime, in place of one pass. The console
line says which pass found the module and when: `[gps] <ver> at <baud>, pass N
at T ms`, or `nothing answered ... in N passes`. A rig with no GPS advertises
about 8 s later than b10, because the probe runs before `vtp_ble_begin()`.

Why: VIR session 1 on 2026-11-28 (TrackEncoder BUG-278). The Atom rebooted as
the car cranked at about 09:00:47, and after that boot it reported `can,imu`
and no GPS; after the 08:56 reboot it had reported `gps,can,imu`. The whole
13-minute session ran without GPS, which also kept the app's mount calibration
from ever running. That boot's console wasn't captured, so a module still
starting after the dip is the likely cause, not a proven one. The `pass N`
figure will show it.

## b10: vtp_log stack 12 KB — 2026-11-27

b9 with the `vtp_log` task at 12,288 bytes in place of 6,144, plus `stk=` at the end
of the console's ` | log` field: the task's stack high-water mark, in bytes free.

Flashed 2026-11-27 at VIR over USB (COM13, MAC `98:88:e0:0e:ec:38`): app only at
`0x10000`, hash verified. Bench, Moto on TrackEncoder 0.1.17, no GPS, no CAN bus:
no panics in 60 s, `stk=5096`, so the compressor's peak is about 7.2 KB. 8 KB
would have left about 1 KB. The phone reports `STREAMING` and decodes records
(15 ms median latency). Packets 22 to 24 a second, deflate 5.5 kB/s to 1.1 kB/s,
`drop=0 lost=0`. `restarts` goes up by one every 2 s: that's `LOG_RESTART_MS`,
the planned fresh stream, not a fault. Not yet run with GPS or CAN traffic, or in
the car.

Reading the console from a pyserial script resets the Atom when the script closes
COM13: twice on 11-27 the phone lost the link (status 8) a few seconds after a
capture ended, and the uptime restarted at the close. Don't read the console
while someone is testing with the phone.

## b9: one compressed log stream — 2026-11-27

Flashed 2026-11-27 at VIR over USB (COM13, MAC `98:88:e0:0e:ec:38`): app only at `0x10000`, rebuilt from `847bdf5`, hash verified. Partition table read first, unchanged (factory 4 MB at `0x10000`): `captures/atoms3r-parttable-before-b9-20261127.bin`. The b8 app was read back first for a rollback: `captures/atoms3r-app-b8-before-b9-20261127.bin`, 1 MB from `0x10000`. Boots; a central connected within seconds (MTU 247, 2M PHY) and took plain VTP/1 IMU at 400 Hz (22 batches/s), heap flat at 172 KB. It never sent the `0x40` start, so the console showed no ` | log` field: the log stream itself is still untested. No GPS answered at boot and CAN read BUS-NOT-OK, so this was the Atom off the carrier or the car off.

esptool's write progress bar dies on the cp1252 console (`UnicodeEncodeError` in colorama) and the write stops with it. Set `PYTHONIOENCODING=utf-8` before `write-flash`.

**b9 reboot-loops once the stream starts (bench, 2026-11-27, TrackEncoder 0.1.17).** The phone gets `LOG_STREAM start: ok`, then the Atom panics a few seconds later and the link drops (status 8). In 45 s, 4 of 5 panics were `Stack canary watchpoint triggered (vtp_log)`. The backtrace runs from `log_task` (`vtp_ble.cpp:569`) into `logStreamPacket` (`logstream.cpp:159`), then into ROM deflate, and one ROM frame takes about 5.6 KB (SP `0x3fcc7340` to `0x3fcc8910`). `vtp_log` is created with 6,144 bytes (`vtp_ble.cpp:695`). The carrier runs the same compressor from `slsvcPoll()` on Arduino's 8 KB loop task. The fifth panic was `ipc0` during BLE controller interrupt allocation at boot (`btdm_intr_alloc` → `heap_caps_malloc`), before any connection. It's not the log stream, and it's not known whether b8 does it too. Fixed in b10: `vtp_log` at 12,288 bytes.

CAN, IMU and GPS go out as records in one raw-deflate stream on one
characteristic (`56544340-…`, a device extension beside VTP/1), in place of
their three streams. It is the R53 carrier's log stream (`logstream.*`,
copied from `R53_Mini_Kline_Canbus_Logger_Shiftlight` build 371) with three
changes: `LOG_FLUSH_MS` set from the build, two record types, and a stats
getter. Same packets and record header, so the R53 Logger's decoder reads it.

- Records: CAN is the carrier's type 1 (`id u32`, bit 31 extended, `dlc`,
  data). IMU (type 5) and GPS (type 6) are the VTP/1 notifications byte for
  byte, seq and dropped included, so TrackEncoder decodes them with the code
  it already has. Every record header carries `vtp_now_us() / 1000`, the
  clock the VTP streams stamp in µs.
- Control: opcode `0x40`, `op:u8` 4 start, 0 stop (SL_CMD_LOG's values).
  Stopped on every connect and disconnect; start and stop are carried out on
  the `vtp_log` task, the only one that compresses and sends, as the carrier
  does them on its sender.
- Flush every **40 ms**, not the carrier's 10. On the LS3 link (one
  notification per 15 ms event, 66 a second) 10 ms would need 100 packets a
  second. Simulated on the 2026-11-27 drive at IMU 400 Hz and GPS 25 Hz:
  43 to 55 packets a second at 40 ms, 64 to 82 % of the link; deflate
  1.5 to 2.3 times (the range is the undecoded CAN bytes as zero or random).
- A packet no buffer takes for 250 ms is given up on and the stream restarts,
  as on the carrier. The console's ` | log` field shows plain and sent kB/s,
  packets/s, records dropped, packets lost and restarts.
- TrackEncoder 0.1.15 uses the stream when the characteristic exists and its
  "One compressed stream from the VTP logger" setting is on (the default),
  and falls back to the three streams if the start is refused.

Build: 1,025,867 bytes flash, 67,908 static RAM. The ring (16 KB) and the
compressor (about 165 KB) are in PSRAM.

## b8: one mbuf block per notification — 2026-11-27

Flashed 2026-11-27 over USB (COM13, MAC `98:88:e0:0e:ec:38`): app only at `0x10000`, hash verified. Partition table read first (factory 4 MB at `0x10000`, unchanged). The b7 app was read back first: `captures/atoms3r-app-b7-before-b8-20261127.bin`, 1 MB from `0x10000`, for a rollback. Boots and samples (IMU 1,592/s, heap flat at 181 KB); not yet run with the phone or in the car.

In the LS3 on 2026-11-27 (Moto, IMU 400 Hz, GPS 25 Hz, Haltech at 410
subscribed frames/s) the phone got 20 % of the IMU samples and all of the CAN
and GPS. The two rawtel files show why:

- The link carried **one notification per 15 ms connection event**, 99.4 % of
  23,845 events: 66 slots a second for 25 GPS, 22 IMU and 27 to 41 CAN. Why
  it was one and not the 8.7 measured on 09-02 is not known. No console or
  phone log of that drive survives.
- `ble_hs_mbuf_from_flat` takes its first block from MSYS_1 whatever the
  length (12 blocks of 256 in this core's sdkconfig; MSYS_2 is only used for
  a chunk over 240 bytes). A first block holds 256 - 16 - 8 - 13 = 219 payload
  bytes. An IMU batch of 18 is 236, so it always needed two blocks. GPS (74)
  and a CAN batch up to 13 frames (211) need one.
- With the pool full and one block freeing per event, GPS and CAN took it and
  the IMU waited for two at once. The CAN batch sizes show the same step:
  1,461 batches of 12, 1,307 of 13, 290 of 14.

b8 sets `MYNEWT_VAL_MSYS_1_BLOCK_SIZE=292` (255 payload bytes a block), so
every notification this firmware builds is one block. `CONFIG_BT_NIMBLE_MSYS_1_BLOCK_SIZE`
on the command line does nothing: `sdkconfig.h` defines it after.

That alone does not fit 74 notifications into 66 slots. The app side is
TrackEncoder 0.1.14: a `gpsHz` setting that sends GPS_SET_RATE, and the car's
`imuHz` at 200. A model of this send path, checked against the drive (IMU
29 % against 20 % measured, CAN delay 164 ms against 182), gives 100 % of the
IMU at 200 Hz with GPS at 10 Hz. **Still to do:** read the PHY, data length
and packets per event with the logger powered and the phone on adb, and get
the link back to more than one packet per event.

## Review fixes b6 — 2026-10-06

`05_vtp b6 review` closes F1–F5 from the external review. A same-speed CAN
request is a no-op including its loss counters and census. A changed speed is
persisted from the main loop; failed driver change and rollback return a refusal,
then retry the last successful speed every 250 ms with a 10 ms task wait while
the driver is absent. CAN remains listen-only.

The saved IMU smoothing preference remains queryable with opcode 0x22, but boot
and each new connection stream raw until an explicit set. Setting the saved
value also opts in; querying it does not. TrackEncoder sends its slider on
connect as before. A set/cleared gyro zero reseeds filtering at the next drain.

Both `vtp` and `vtp-stress` built successfully; `python tests/host/run.py`
passed all five finding regressions. No device was flashed in this review.
See [the verification note](../../docs/review-2026-10-06.md) for bench checks.

## Files

| | |
|---|---|
| `vtp_device.h` | tuning constants, the µs clock (`esp_timer`), per-stream seq/dropped state, `g_dev` |
| `vtp_ble.cpp` | NimBLE server: the seven characteristics, DIS, Control request/indicate machinery, connection lifecycle |
| `vtp_imu.cpp` | BMI270 at register level through M5Unified's I2C device: FIFO in headerless acc+gyr mode, sample-schedule estimator, batch encoder |
| `vtp_can.cpp` | TWAI listen-only at the car's bit rate, subscription table with masks and periodic mode, the ring, batch encoder |
| `vtp_shift.cpp` | shift light: per-car RPM decode tapped off the receive task, WS2812B render, the `l` and `w` console verbs |
| `vtp_shiftble.cpp` | the shift light's own GATT service, the one the Android app talks to |
| `appverify.cpp`, `appkey.h` | the app handshake, copied from esp32-shift-light-R53-mini: shift-light config and command writes need a verified app |
| `main.cpp` | boot order, the line console, and the one-line-a-second status |
| `vtp_display.cpp`, `vtp_display_ui.h` | screen-board startup logo, SPI-only live dashboard and read-only mounting guide, no display calls on the Ext |
| `display_logo.h` | generated, flash-resident RGB565 copies of the TrackEncoder medallion |
| `../../lib/vtp1/` | vendored `vtp1.h`, `vtp1_generated.h`, `vtp1_encode.[ch]` |

Pins come from `include/pins.h`: CAN1 on TX 6 / RX 5, IMU on the internal
I2C M5Unified already owns, strip on G2 (Grove).

## AtomS3R LCD — Ryan Racing dashboard (2026-10-05)

The 128 x 128 screen starts with the existing TrackEncoder medallion and the
current initialization stage, then automatically shows a dark blue/gold
dashboard: phone connection, GPS satellite count, IMU rate, CAN bit rate and
frames/s, plus the selected car and fresh RPM. Missing GPS is `--`; stale GPS
is `..`; a fresh satellite count is green only with `gnssFixOK` and a usable
position fix. Faults and unavailable sensors are displayed explicitly. These
are device statuses; the phone owns mounting calibration, so the LCD does not
claim orientation is calibrated or that the phone is recording.

Build b5 holds the ready logo for another **2 seconds**, without delaying BLE,
sensor acquisition or the main loop. A short screen-button press toggles the
dashboard and **mounting guide**; pressing during the logo opens the guide
immediately. The view resets to the dashboard on restart. Long presses have no
assigned action.

Use the guide while parked: its bubble dot shows gravity-derived tilt, with
two signed inclinations in degrees and the gyro's angular-rate magnitude in
degrees/second. The dot turns green within 2 degrees of centre while still;
30 degrees reaches its display limit. The angle numbers continue past that
limit. Motion, inverted mounting, clipping and missing/stale IMU readings are
labelled. `HOLD STILL` uses gyro movement, gravity magnitude and known GPS
movement; it is not proof the car is parked, especially without a GPS fix.
Level mounting is optional. TrackEncoder still learns the car axes automatically,
and this page never zeroes the gyro, changes calibration or saves settings.

The display reads a coherent latest FIFO sample, published once per drain
without another I2C transaction. Its acceleration smoothing is display-only;
the VTP stream and its filter settings retain their existing behavior. The
level page follows M5Unified's AtomS3R board frame (`X = sensor Y`,
`Y = -sensor X`, `Z = sensor Z`), leaving the raw streamed axes unchanged.
Readings older than 500 ms hide the dot. The GPIO41 screen button is polled
directly with 30 ms debounce. Console `d` prints the view, tilt, gyro and flags.

The LP5562 backlight shares the BMI270 I2C bus. Brightness is set once, before
`vtp_imu_begin()`, and stays fixed. The live renderer pushes a 32 KB sprite
over the panel's separate SPI bus at 4 Hz. There are no runtime brightness,
sleep/wake, `M5.update()`, or `M5.Imu.update()` calls. Allocation failure leaves
the LCD off and lets telemetry continue. Headless Ext boards skip this path.

`tools/bake_display_logo.py` packs the neighbouring TrackEncoder
`design/logo-medallion.png` (or `--source path`) into `display_logo.h`; the
source hash is recorded there. The checked-in header makes normal builds
independent of Python, Pillow, and the neighbouring repository.

The host preview uses the same UI renderer, packed images and M5GFX Font0;
it approximates the library's rounded-corner rasterization. With a C++17
compiler and the pinned libraries already downloaded:

```powershell
g++ -std=c++17 -O2 -Wall -Wextra -I .pio/libdeps/vtp/M5GFX/src tools/render_vtp_screen.cpp -o .pio/render_vtp_screen.exe
.pio/render_vtp_screen.exe live .pio/screen-live.ppm
.pio/render_vtp_screen.exe --test
.pio/render_vtp_screen.exe level .pio/mount-level.ppm
```

Preview modes: `boot`, `waiting`, `live`, `fault`, `stale`, `level`, `tilted`,
`moving`, `no-imu`, `clipped`. `--test` checks known gravity vectors, signed
angles and unavailable/motion states. Pillow can open
the PPM and save a PNG. Layout is previewed at the panel's native resolution;
physical display colour/orientation is checked separately on the device.

![Host preview: startup, waiting, live, fault and stale GPS](../../docs/vtp-display-preview.png)

![Host preview: level, tilted, moving, missing IMU and clipped](../../docs/vtp-mount-preview.png)

Before the bench upload, back up flash. On this Atom/Windows native USB link,
esptool 5.1.2's default 64-block read window stalled. The helper
`tools/read_flash_backup.py` runs the ordinary esptool CLI with one read block
in flight and checks the returned MD5 digest; it does not write flash or eFuses.
The ROM-only fallback worked but was too slow for an 8 MB capture. Normal
firmware upload must preserve the NVS region containing car/filter/zero settings.

### LCD bench result — 2026-10-05

- Production `pio run -e vtp`: passed, 1,016,451 bytes flash / 66,484 bytes
  static RAM. Images total 19,392 bytes in flash; the runtime sprite is 32 KB.
- Connected LCD Atom: USB MAC `98:88:e0:0e:ec:38`, COM47, ESP32-S3-PICO-1,
  8 MB flash and 8 MB PSRAM. The user confirmed readable text and normal colours.
- Full 8 MB pre-upload backup passed the device's MD5 check and matched the
  boot sector from independent ROM and stub reads. Capture:
  `captures/atoms3r-9888e00eec38-before-lcd-20261005.bin` (ignored, retain locally).
  SHA-256: `0945c47ec591becbcf4b52422dfbf091f754367b5feb2d1d679eee654bcf3399`.
- This unit had the factory partition layout (`factory` at `0x10000`, NVS
  `0x9000`/`0x4000`, plus factory storage/assets), which differs from the
  project's `default_8MB.csv`. The standard uploader was stopped before any
  write. **Only the app at `0x10000` was installed**, hash verified, preserving
  the bootloader, partition table and factory assets. For this unchanged unit,
  after building, use `esptool --chip esp32s3 --port COM47 write-flash 0x10000
  .pio/build/vtp/firmware.bin`; do not use the standard multi-image upload
  without explicitly planning the partition migration.
- BLE DIS reports `AtomS3R VTP rig` / `05_vtp b4 lcd vtp1@6a67515`. With the
  LCD active, 20.13 seconds of notifications at MTU 247 delivered **1,781
  batches / 32,058 samples**, zero decoder rejects, sequence gaps or reported
  drops. Serial counters stayed at `i2cerr=0`, `ovf=0`; the sample period was
  about 628.3 us (roughly 1,592 samples/s at nominal 1,600 Hz). Logs and summary
  are in `captures/lcd-ble-*20261005.*`.
- BLE connection and disconnection were exercised with the LCD active.
  Real GPS lock, CAN traffic/RPM and simultaneous CAN/LED load were not exercised
  on this bare bench unit; those dashboard states have host previews only.

### Prototype board attached — 2026-10-05

The same LCD Atom was then connected to the prototype. The user confirmed the
GPS antenna is connected indoors and there is no CAN source on this bench.

- GPS was detected at boot; BLE Info now declares GPS and reports 25 Hz
  (`caps=0x57`). The UART continues producing about 25 NAV-PVT epochs/s.
- With GPS, IMU and LCD active together, a 20.10-second BLE run at MTU 247
  delivered **503 GPS updates and 1,777 IMU batches / 31,986 samples**. Both
  streams had zero decoder rejects, sequence gaps and reported drops. IMU
  counters stayed at `i2cerr=0`, `ovf=0`.
- GPS reports no fix and zero satellites with this indoor antenna position.
  There were no PPS pulses, so timestamps are currently arrival-based, not
  PPS-anchored. Satellite reception, usable position/velocity and PPS timing
  remain to be checked with an antenna that has a clear sky view.
- CAN received no frames; RPM remained stale. There is also a latched
  error-passive event (`pass=1`, `BUS-NOT-OK`), so bus health is not validated
  by this no-source test. Check it with a powered transceiver and a real CAN
  source at the selected bit rate before treating CAN/RPM as verified.
- Logs: `captures/prototype-board-status-20261005.log`,
  `captures/prototype-ble-stream-20261005.log`, and
  `captures/prototype-ble-summary-20261005.json` (ignored, local captures).
  No firmware or settings changes were made for this check.

### Mounting guide b5 — 2026-10-05

- Production build passed: 1,020,699 bytes flash / 66,572 bytes static RAM.
  The shared-renderer host checks passed for level, known signed tilts,
  inverted mounting, stale/clipped input and motion. All five guide layouts
  were inspected at the panel's native pixel scale.
- App-only upload at `0x10000` passed its hash verification. DIS reports
  `05_vtp b5 level vtp1@6a67515`; the existing partition table and NVS were
  preserved.
- At the device's current 400 Hz IMU setting and 25 Hz GPS, **20.07 seconds**
  at MTU 247 delivered **446 IMU batches / 8,018 samples and 502 GPS updates**,
  with zero decoder rejects, sequence gaps or reported drops. Serial counters
  stayed at `i2cerr=0`, `ovf=0`. This follow-up did not change rate or calibration.
- Still on the bench, the display input stayed fresh and unclipped, about
  `X=-0.3`, `Y=-0.6` degrees with gyro magnitude `0.09–0.27` degrees/second.
  This validates the live guide input; physical button/dot movement still
  requires the user's visual check. The guide page was not selected during
  this captured run.
- GPS remains indoors without a fix; CAN has no source. The preceding
  prototype-board limitations still apply. Local logs:
  `captures/mount-ble-stream-20261005.log` and
  `captures/mount-ble-summary-20261005.json` (ignored).

## Rates

Both sensors run at their own ceiling. There is no shared tick.

- **IMU 1600 Hz.** Accel and gyro share one ODR on the BMI270, and 1600 is
  the top of the range where both are available. `IMU_SET_RATE` accepts the
  chip's discrete set {25, 50, 100, 200, 400, 800, 1600} and 0 to stop.
  Anything else gets `bad_params`, above 1600 gets `rate_exceeded`. Info
  reports `imu_max_rate_hz = 1600` and the current rate.
- **CAN, every frame.** No rate cap. Batches go out when they fill, or when
  the oldest frame in one is 20 ms old. Info reports 16 subscription slots and
  a 2000 frame/s figure that is a budget claim, not a measurement. Measure it
  (see below) and correct the constant if it lies.

**The bus rate is per car**, set by `VTP_CAN_BITRATE_KBPS`: 500 kbit/s by
default, for the R53, and `-D VTP_CAN_BITRATE_KBPS=1000` for a Haltech. Get
this wrong and there is no symptom to find: a listen-only node at the wrong
rate receives nothing and, by design, raises no error while it does so.
`rx=0/s` with a bus that is definitely talking means check this first.

Airtime at 1600 Hz IMU: 12 bytes a sample plus a 20-byte header, 18 samples
per notification at MTU 247, so about 89 notifications/s and 20 KB/s. That is
the load the phone has to sustain, and the first number to watch. CAN at
1000 f/s in 15-frame batches is another 67 notifications/s on top. The two
streams share whatever the phone grants per connection event, and the IMU is
the one with a dial on it (`config/imu_hz.txt` in the app).

**The ring.** Frames sit in a 256-slot ring between the receive task and the
radio, and leave it only when the transport accepts a notification. So a
refused notification costs latency, not data: a 100 ms BLE stall at 1000 f/s
is 100 frames, which the ring holds and drains over the next few connection
intervals. Only when the ring itself fills does anything go, oldest first,
counted in `dropped` and flagged as shedding on the batch that reports it.
`ring=` on the console is the depth now and the high-water mark since boot; if
the mark stays well under 256 the link is keeping up.

## What the console line means

One line a second. Every counter is since boot unless it says `/s`.

```
[vtp] t=12.3s conn=1 mtu=247 | imu 1600Hz smp=1600/s per=625.02us seq=1234 tx=89/s drop=0 fifo<=432 i2cerr=0 ovf=0 | can rx=512/s fwd=512/s tx=33/s drop=0 ring=4<=31 subs=1 err=0 pass=0 off=0 miss=0 | ctrl req=3 busy=0 sent=3 fail=0 inert=0 | heap 180000 min 170000
```

- `imu smp/s` should sit within a percent of the ODR: this BMI270 runs 0.4 %
  fast at every rate tried. `per=` is the measured sample period over the
  baseline whose length follows the slash; it settles within a window and the
  slash number is how long it has been measured over. `drop` counts samples
  lost to FIFO overflow or an I2C error.
  `q=held<=max` is batches waiting on the radio and the high-water mark;
  eight is the queue and means the IMU is shedding. `fifo<=` is the high-water
  mark of bytes read in one drain. `ovf` is FIFO overflows.
- `can rx` is what TWAI delivered, `fwd` what passed the subscription table,
  `tx` notifications sent. `ring=held<=max` is the ring depth now and its
  high-water mark; anything approaching 256 means the radio is behind the bus.
  `miss` is the driver's own missed+overrun count and feeds `dropped` on the
  wire, though it does not raise the shedding flag, because those frames were
  lost before the subscription table ever saw them. `BUS-NOT-OK` appears when
  TWAI is not in the running state.
- `shift` is the car profile in force, the decoded RPM, the lit slots out of
  the total, `hits` frames matching the configured id since boot, and `show`
  the number of times FastLED actually clocked the strip in the last second.
  A `?` on the RPM means the reading is stale and the strip is dark; a `*`
  means it is the bench sweep, not the bus. `show` is the one to watch: an
  unchanged frame is not re-sent, so it reads 0 at idle, about 10 while
  blinking, and under 20 through a colour ramp. That is the whole cost of the
  RMT channel, and it is what would interfere with NimBLE or the I2C drain if
  anything is going to.
- `ctrl busy` is requests refused because one was still owed. `fail` is
  indications that never confirmed. `inert` is writes to monitor_values or
  aiding, all ignored.

## The console

Line based, so the old bare letters want an Enter after them now.

| | |
|---|---|
| `i` / `r` | the CAN id census, and reset it |
| `l` | show the shift-light config |
| `l car r53｜gt86｜e82` | load a profile, discarding decode edits, keeping the strip settings |
| `l id <hex>` | the frame carrying RPM |
| `l at <off> <1｜2> <le｜be> <divx10>` | where in it, how wide, which order, over what |
| `l rpm <start> <mid> <red> <blink>` | thresholds |
| `l led <n> <brightness> <0｜1 mirrored>` | the strip |
| `l on` / `l off` / `l sweep` / `l save` | `sweep` is a 1000–9000 ramp over 10 s and never persists: `l save` and the app's Save write the config without it, and a sweep saved by firmware before b2 is ignored at boot; `save` writes NVS |
| `w <hex>` / `w off` | watch one id: every adjacent byte pair, both orders, raw and scaled, 4/s |
| `s <fps>` | `vtp-stress` only |

Edits are rejected rather than clamped, and a rejected line leaves the running
config untouched, for the same reason `settingsApply()` rejects in the R53
firmware: a config that fails validation did not come from something that
agrees with this build, and repairing it quietly hides the mismatch until the
strip does something surprising at 7000 rpm. A number too big for its field
is rejected as out of range, not wrapped into one that fits. Every edit is
republished to the phone's config characteristic, so the app reads what the
console set.

## App verification

The shift light's service does the R53 firmware's silent handshake: config
and command writes count only from a connection that has answered the board's
challenge with the shared app key (`sl_proto.h`, `appverify.cpp`). Reads and
telemetry stay open, and so does the whole VTP service, so a logger that only
speaks VTP never verifies and still gets everything. The Android app from 1.2,
the web app from eb49c8b and the twins app verify; an older app can watch and
not change anything, and the console says `[sl] config write refused: app not
verified`.

## Putting an unverified car on the bus

Only the R53 decode in `vtp_shift.cpp` has been read off a real car. The GT86
and E82 rows are copied from public tables, which is guesswork with a
plausible-looking failure mode: a wrong offset lights the strip off road speed
or coolant temperature convincingly enough to waste an afternoon. So:

1. `l car gt86`, then `i` to see what the bus actually sends.
2. `w 140`. Rev the engine and watch which column tracks it. Every adjacent
   pair is printed in both byte orders, raw and divided by the divisor in
   force, four times a second.
3. `l at <off> <len> <le|be> <divx10>` until the `rpm=` field on the status
   line reads the tachometer, then `l rpm ...` for the thresholds.
4. `l save`, and set `verified` in the profile table with a note saying where
   the number came from.

## Testing, in order

**1. nRF Connect.** Scan for `VTP-Atom`. The scan response carries service
data under the VTP UUID: `[minor][caps low byte][class]`, so expect
`00 16 00` with IMU, CAN and Control set (`0x16` = CAN|IMU|Control; `0x56`
once masked subscriptions is added, which it is when TWAI comes up). Read
Info: 24 bytes, caps at offset 2. Enable notifications on imu
(`56544304`) and watch the rate. Enable indications on control
(`56544305`) and write `20 01 20 03` (IMU_SET_RATE, tag 1, 800 Hz LE); the
indication is `20 01 00`. Write `20 02 E8 03` (1000 Hz) and get `20 02 02`
(bad_params). Write `30 03` for TIME_SYNC.

**2. The harness.** From a clone of the spec at the pinned commit:

```
uv run vtp1-harness
uv run vtp1-harness --seconds 30 --markdown report.md
```

It reads Info, exercises the roles the device declares, and prints each
finding beside the spec section. Exit 1 is a MUST violated. Keep the report
in `logs/`. Windows needs a BLE adapter Python's bleak can drive; the built-in
radio usually is.

**3. The app.** `TrackEncoder VTP` (`trackencoder-vtplab`, applicationId
`com.trackencoder.vtplab`) installs beside the production app. Connect, watch
the IMU channels and the loss counters, then pull the USB cable mid-stream
and check the counters say what happened.

**4. CAN.** CANable on the bus **at the build's bit rate** (500 kbit/s unless
built with `-D VTP_CAN_BITRATE_KBPS=1000`), terminated at its end, the Atom
listen-only on the tap per README §6 T5. README's tap notes were written for
500 kbps: at 1 Mbit the tolerable stub is about half as long, so on a 1000
build check the tap before blaming the firmware. Generate a few hundred frames/s and
compare `rx` to what the adapter sent. Then subscribe from the app or nRF
Connect (`02 tt id(4) mode arg(2)`) and confirm `fwd` tracks the filter; with
`mode` 1 and `arg` an interval in milliseconds, `fwd` should fall to the rate
you asked for while `rx` stays where it was.

**5. The Haltech.** Rebel LS on the tap, engine not running is enough. `rx=`
tells you the bus's actual frame rate, which is the number that decides
everything else: the ECU broadcasts each identifier at its own fixed rate and
nothing on this device or the phone can make it faster. Write down `rx=`, the
identifiers seen (`fwd` with a catch-all subscription), and the per-identifier
rate before deciding what the app should subscribe to.

## Numbers to write down

| | want | measured 2026-09-02 | where |
|---|---|---|---|
| IMU samples/s at 1600 | 1600 ± 1, `drop=0`, `i2cerr=0`, `ovf=0` over 10 min | **~1607/s**, all three zero over ~7 min. The BMI270 runs 0.45 % fast. The console said 1616–1621 that evening because its window was 1.00–1.01 s and it divided by one; fixed | console |
| IMU period estimate | the chip's true period, no steps | **622.50 µs** (1606.4 Hz), stable to 0.01 µs over a 114 s baseline, no steps. Agrees with the rig's own `seq` rate and with the phone's arrival rate to 0.05 %. The 625.00 written here before was the nominal, not the chip | console `per=` |
| IMU notifications/s | ~89 at MTU 247, none failed | **90/s**, `fail=0`; phone sees 89.2/s arrive | console `tx=` |
| CAN rx vs sent | equal, `miss=0`, `drop=0` at 500 f/s and at 1000 f/s | no bus yet. **Synthetic** (`vtp-stress`, see below): 1450 f/s forwarded with `drop=0`, ring high-water 18; 3000 f/s `drop=0`, high-water 108; 6000 f/s sheds (3231 in 60 s) with the ring full | console |
| CAN ring depth | high-water well under 256 with the phone connected | **18** at the whole Haltech bus plus IMU at 1600. 108 at twice that. Full at 6000 | console `ring=` |
| Haltech frame rate | whatever it is, per identifier | not run | console `rx=`, CANable log |
| CAN timestamp jitter | under 1 ms end-of-frame to stamp | not run | scope on RX, or PPS-stamped generator later |
| Connection interval | what the Moto grants; requested 15 ms | **15.00 ms**, latency 0, timeout 5000 ms. Android walks 7.5 → 45 → 15 across the first two seconds | console `onConnParamsUpdate` |
| PHY | 2M if the phone will | **2M**, once asked for outright a second after the conn-params request. The `setDefaultPhy` preference alone negotiated nothing (first run, 1M) | console `onPhyUpdate` |
| TIME_SYNC delay floor | a number | **10.2 ms**, 34.9 ms and 41.7 ms across connections; device processing 19–22 µs | phone logcat |
| Reconnect | seq 0, no gap, table empty | clean four times: two phone-side force-stops (reason 531), two device-side resets from a reflash, where the phone noticed via supervision timeout and was back within ~10 s with no gap | both |
| IMU_SET_RATE | rate changes, Info says so, no gap | **400 Hz on request**, `ok`, `acc_conf 0xaa`, smp 401–403/s, per 2490.27 µs, 22–23 notifications/s. Same 0.4 % oscillator error as at 1600 | both |
| Heap | `min` flat after the first minute | **204 KB free, min 202 KB**, flat across five connections and two reflashes | console |
| Radio ceiling | a number | **~580 notifications/s** at 15 ms and 2M: 6000 f/s CAN made 467–505/s beside the IMU's 89. About 8.7 packets per connection event | console `tx=` |
| IMU under CAN load | `drop=0` | **0 at 1450 and at 3000 f/s** once batches queued for the radio (eight deep; peaked at 4). Before the queue, 3000 f/s cost 4 % of IMU samples while CAN lost none | console `q=`, phone |
| Harness | exit 0 | **run twice**, `logs/harness-2026-09-02-{a,b}.md`. First run: 38 passed, 3 failed. One was real: CAN_RESET and TIME_SYNC answered `ok` with a stray parameter byte; fixed, second run passes it. The other two (§9.1 table cleared, §8.2 seq restarts on reconnect) are a Windows artefact: the rig console shows **no link-layer disconnect** during the harness's "link drop", so there was nothing to reset. The phone's twelve real disconnects reset both every time | logs/ |
| Refusals | the right status | `IMU_SET_RATE 1000` → `bad_params`; a 17th subscription → `table_full`, rig `subs=16` | phone logcat |
| Periodic mode | first frame then rationed | `0x360` at 25 Hz among twelve every-frame ids at 1450 f/s synthetic: `rx 1452, fwd 1362`, 89/s rationed against 87 expected, `drop=0` | console |
| Shift light, cost of the RMT channel | `show=` small, and the IMU counters unmoved | **0/s at idle, 10/s blinking, ≤17/s through a colour ramp**, because an unchanged frame is not re-sent. IMU held 1604–1610 smp/s with `drop=0 i2cerr=0 ovf=0` across a full 1000–9000 sweep, 2026-09-19. Heap flat at 186 KB. Caveat: bench only, **no strip on the pin and no bus on the transceiver**, so this measures the render path and not a lit strip | console |
| Shift light, against a real bus | `hits=` climbing and `rpm=` tracking the tacho | not run. The R53 decode is inherited from a bridge already running on that car; GT86 and E82 are unverified table copies. `w <id>` is the procedure | console |
| Screen off | link survives | 60 s with the phone asleep: 60/60 connected, 88–90 notifications/s | console |
| Bluetooth off/on | disconnect, then reconnect on its own | link dropped 2 s after `svc bluetooth disable` (root), phone back and reading Info 4 s after `enable` | both |
| Reconnect storm | no leak | 10 force-stop/relaunch cycles 9 s apart: 10 clean connects on the rig, 0 gaps on the phone, heap 197 KB, floor 194 KB | both |
| Soak | an hour, `imu 0/0` | **2 h 46 min** on one boot, through two stress runs and the screen-off: `imu 0/0`, no gap or reject warning in a log buffer spanning the whole period | phone |

## Stress, without a bus

`pio run -e vtp-stress -t upload` builds the device plus a synthetic CAN
generator that is absent from the production build. On the console, `s 1450`
fabricates 1450 frames/s on the thirteen Haltech identifiers the car's map
subscribes to, payloads sweeping, through the same subscription table, ring
and batching a real frame takes. `s 0` stops it. `synth=` on the status line
says it is on, so a bench number is never mistaken for a bus.

Measured 2026-09-02, IMU at 1600 Hz throughout, phone at 15 ms and 2M:

| synthetic CAN | CAN notifications/s | CAN ring high-water | CAN dropped | IMU queue peak | IMU dropped |
|---|---|---|---|---|---|
| 1450 f/s (the whole Haltech bus) | 150 | 18 / 256 | 0 | 1 / 8 | 0 |
| 3000 f/s | 328 | 108 | 0 | 4 | 0 |
| 6000 f/s | 467 | 256, full | 3231 / 60 s | 8, full | 14670 / 60 s |
| back to 0 | | drained | | drained | 0 |

The two dropped figures at 6000 f/s are high. Until b2 the console's `drop=`
counted a drop again every time a notification carrying it was refused and
retried, and at 6000 f/s the radio refused constantly. The wire's `dropped`
field was right; the console total was not. Re-run the row before quoting it.

The realistic load is carried with a factor of ten of ring to spare. The
radio tops out near 580 notifications a second. Past that both streams shed
and both say so, which is what §8.3 asks for. Heap flat at 194 KB with both
rings. The phone reported no transport gaps at any load: every notification
the rig sent arrived.

## The harness, and what it found

`uv run vtp1-harness -v --markdown logs/report.md` from a clone of the spec
at the pinned commit. `bleak` drives this laptop's own radio on Windows. Stop
the lab app first: the rig holds one central at a time, and the harness has
to be it.

It found one real defect on its first run: the two zero-parameter opcodes,
CAN_RESET and TIME_SYNC, answered `ok` to a request carrying an extra byte.
§9 says a request with parameters where none are defined is malformed and
gets `bad_params`. Fixed in `handle_request`; the second run passes it.

It also reports two reconnect failures, §9.1 (subscription table cleared)
and §8.2 (`seq` restarts), and those are the host, not the rig. The console
during the harness shows exactly one `[ble] connected` and **no
`[ble] disconnected` at any point**: Windows' Bluetooth stack kept the
link-layer connection up under the harness's "disconnect" and handed it
straight back, so the rig, correctly, saw one connection and reset nothing.
Every real disconnect the phone produced, twelve of them across the day,
reset both. Worth an issue upstream, since a harness that cannot drop the
link on its most common host cannot test those two sections there.

58 to 67 checks skip for want of CAN frames: the harness subscribes with a
mask of zero and looks for broadcast traffic, and there is no bus on the
bench. The stress build's synthetic frames would not help, because the
harness opens its CAN checks with a CAN_RESET and then needs frames that
survive it, and it does not know to ask this device for any.

## Compromises, stated

- **IMU acquisition time is estimated, not read.** The BMI270 FIFO in
  headerless mode carries no sensor time. The driver anchors a schedule on
  the first drain, then holds `t = anchor + k·period` with a window-minimum
  envelope and a slow slope correction, so batch `t_base` is the sample's
  place in the chip's own sequence, not the I2C readout time. Readout
  latency is on the order of 60 µs and is constant, which is what the spec
  asks for. A gap in the sequence ends the batch and counts in `dropped`.
- **CAN frames are stamped in the receive task.** TWAI has no hardware RX
  timestamp. The stamp is arrival plus queue jitter. Drain is prompt and the
  queue is shallow, so the bound should be well under 1 ms; measure it.
- **monitor_values rejection.** The spec wants writes to an inert
  monitor_values refused with an ATT error. NimBLE-Arduino 2.5.1 has no hook
  to return an arbitrary ATT error from a write callback, so the
  characteristic is declared `WRITE | WRITE_ENC`, which makes the stack
  refuse an unencrypted write with *insufficient authentication*. An error,
  the wrong one. Noted for the harness report.
- **Software-timestamped `t_device_rx` for TIME_SYNC** is taken in the write
  callback, which is the earliest hook the stack offers.
- **`can_max_fps = 2000`** is a claim until the bench says otherwise.

## README test matrix mapping

| README | here |
|---|---|
| T1 BMI270 at 200 Hz | superseded: 1600 Hz over the FIFO, same zero-I2C-error pass, sign check still by hand |
| T4 / T5 CAN | unchanged, run through the VTP stream instead of a serial log |
| T6 combined | the 40 ms tick is gone; the pass is IMU and CAN at full rate with zero drops on the wire |
| T7 soak | one hour, harness clean, heap flat |
| T2 / T3 GPS | waits for the module |
