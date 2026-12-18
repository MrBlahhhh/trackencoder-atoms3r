# TrackEncoder sender: AtomS3R hardware and firmware

The data box behind the TrackEncoder app. It reads your car's CAN bus, a 25 Hz GPS and a 6-axis IMU,
and sends all three to the phone over Bluetooth LE, where TrackEncoder logs them and puts them on the
video. It also drives an optional WS2812B shift light straight off the RPM on the bus, with or without
a phone connected.

Everything here is open: the board, the case, the firmware. Build it as it comes, or change it to suit
your car. MIT licensed.

![The plug-in board with the AtomS3R and GPS fitted](hardware/pcb-usb-modules/order/board-iso.png)

## What's in it

| | |
|---|---|
| Controller | M5Stack AtomS3R (ESP32-S3, 8 MB flash, 8 MB PSRAM), with or without its 0.85" screen |
| GPS | u-blox MAX-M10S breakout, 25 Hz, PPS-stamped fixes, u.FL for an external antenna |
| IMU | the AtomS3R's BMI270, accel and gyro, 25 to 1600 Hz |
| CAN | SN65HVD230 with PESD1CAN protection, **listen-only**, 125, 250, 500 or 1000 kbit/s |
| Power | the AtomS3R's USB-C, 5 V. No 12 V input on this board |
| Size | board 39.0 x 31.7 mm; printed case 44.8 x 50.0 x 26.8 mm, 68.3 mm across its mounting ears |

The board is [`hardware/pcb-usb-modules`](hardware/pcb-usb-modules/README.md). Gerbers, BOM and
placement files are in its [`order/`](hardware/pcb-usb-modules/order/) folder, the case STLs and STEP
files in [`case/`](hardware/pcb-usb-modules/case/).

## Wiring it to the car

| Terminal J1 | To |
|---|---|
| 1 `CANH` | the car's CAN high |
| 2 `CANL` | the car's CAN low |
| 3 `GND` | chassis or signal ground |

- **Power** comes in through the AtomS3R's USB-C. Any car USB port or 12 V-to-USB adapter that holds
  5 V will do.
- **Termination:** none on the board, on purpose. The car's bus is already terminated at both ends, and
  this box taps into the middle of it. Keep the stub from the bus to J1 short and the pair twisted,
  and shorter still on a 1 Mbit bus.
- **GPS antenna:** u.FL on the GPS board, facing up. Use an active antenna with a clear view of the
  sky for track use. The small one that ships with the module is fine on the bench.
- **Shift light:** WS2812B strip data on the Grove port's yellow wire (`G2`), with a 330 to 470 ohm
  resistor in series. Grove 5 V is the USB input, shared with everything else in the box: 8 LEDs at the
  default brightness are fine, full white on 8 is about 480 mA on its own. A longer or brighter strip
  wants its own 5 V supply with the grounds tied. The pin swings 3.3 V, a little under what a 5 V
  WS2812B wants; on a long lead in a hot car, add a 74AHCT125 buffer.

**Before you connect it to a car, check the CAN speed.** The box remembers the last speed it was set to.
Run at the wrong speed, it can disrupt the car's bus instead of just hearing nothing; see
[BUGS.md](BUGS.md). The speed is on the boot line on USB serial (`[can] TWAI listen-only, 500 kbps`)
and on the screen if your Atom has one. The TrackEncoder app sets it from the car you pick, every time it
connects.

## Using it with TrackEncoder

1. Power the box. It advertises as `VTP-Atom`.
2. In TrackEncoder, pick your car and connect to `VTP-Atom`. The app sets the CAN speed and IMU rate
   and subscribes to the CAN frames it needs.
3. The screen model shows a live dashboard: phone link, GPS satellites, IMU rate, CAN speed and
   frames/s, the car and RPM. Press the screen to switch to the mounting guide, a bubble level for
   lining the box up while parked. Mounting level is optional; the app learns the car's axes itself.

The link is [VTP/1](https://github.com/Lapsmith-app/VTP), an open telemetry protocol, so anything
that speaks it can use this box, not just TrackEncoder.

## Building and flashing the firmware

You need [PlatformIO](https://platformio.org/) (the VS Code extension or the CLI). Everything else,
the ESP32 platform and the libraries, is pinned in `platformio.ini` and downloads on the first build.

```
git clone https://github.com/MrBlahhhh/trackencoder-atoms3r.git
cd trackencoder-atoms3r
pio run -e vtp -t upload -t monitor
```

Plug the AtomS3R in by USB-C. If it doesn't show up as a serial port, hold its reset button until the
green LED lights to put it in download mode, then upload again.

The first upload replaces M5Stack's factory demo. Later uploads keep your saved settings (car, CAN
speed, shift light, gyro zero). `pio run -e vtp -t erase` wipes the whole flash, settings included,
and you upload again after it.

On Windows, if esptool aborts partway through the write, set `PYTHONIOENCODING=utf-8` first. Its
progress bar can trip over the console encoding and leave a half-written app.

## Making it yours

Most of what you'd want to change can be done without rebuilding: from the TrackEncoder app, or from
the USB serial console at 115200 baud. Type a command and press Enter.

### Car profiles and RPM

Three cars are built in. The R53 decode was read off the car; the GT86 and 135i rows came from public
CAN tables and haven't been checked on a car yet.

| Key | Car | RPM frame | Checked on a car |
|---|---|---|---|
| `r53` | MINI Cooper S R53 | `0x316` | yes |
| `gt86` | Toyota GT86 / Subaru BRZ (FA20) | `0x140` | no |
| `e82` | BMW 135i E82 (N54) | `0x0AA` | no |

All three run at 500 kbit/s. For any other car, or to check one of the unchecked rows:

1. `i` lists every CAN identifier on the bus and how often it's sent. `r` resets the count.
2. `w <id>` watches one frame, for example `w 140`. It prints every adjacent byte pair in both byte
   orders, raw and scaled, four times a second. Rev the engine and find the column that follows the tach.
3. `l id <hex>` and `l at <offset> <1|2> <le|be> <divisor x10>` set where the RPM is. Adjust until
   `rpm=` on the status line matches the tach.
4. `l rpm <start> <mid> <redline> <blink>` sets the shift points.
5. `l save` keeps it.

`l` shows the current setup, and `l car <key>` loads a built-in profile. To add your own car to the
table permanently, add a row to `CARS[]` in [`src/05_vtp/vtp_shift.cpp`](src/05_vtp/vtp_shift.cpp).
The field order is in the comments above it. `-D VTP_SHIFT_CAR=<n>` in `platformio.ini` picks which row a
new box starts on.

### Shift light

| Command | Does |
|---|---|
| `l led <count> <brightness> <0\|1>` | number of LEDs, brightness 0 to 255, 1 to light from both ends inward |
| `l on` / `l off` | enable or disable the strip |
| `l sweep` | a 1000 to 9000 rpm test ramp over 10 s; never saved |
| `l save` | write the setup to flash |

Defaults are 8 LEDs, brightness 75, mirrored. Colours and blink rate are set from the app. A bad value
is rejected, not clamped, and leaves the running setup alone. The data pin is `PIN_SHIFT_LED` in
[`include/pins.h`](include/pins.h); build with `-D PIN_SHIFT_LED=39` to use the board's `G39` pad
instead.

### CAN speed

The app sets it. Without the app, write `06 tt F4 01` to the Control characteristic for 500 kbit/s
(the last two bytes are the speed in kbit/s, little-endian; `tt` is any tag byte). Supported speeds
are 125, 250, 500 and 1000. A new box starts at `VTP_CAN_BITRATE_KBPS` in
[`src/05_vtp/vtp_device.h`](src/05_vtp/vtp_device.h), 500 unless you change it.

### Other settings in the firmware

| What | Where |
|---|---|
| Bluetooth name (`VTP-Atom`, 8 characters max so it fits the advertisement) | `VTP_DEVICE_NAME`, `src/05_vtp/vtp_device.h` |
| IMU rate at boot (default 1600 Hz; the app usually sets it) | `VTP_IMU_DEFAULT_HZ`, same file |
| Pins, if you build your own carrier | [`include/pins.h`](include/pins.h) |
| Screen layout and colours | `src/05_vtp/vtp_display_ui.h` |
| Boot logo | `tools/bake_display_logo.py --source your-logo.png` regenerates `display_logo.h` |

What each file does is listed in [`src/05_vtp/NOTES.md`](src/05_vtp/NOTES.md#files).

## The console status line

Once a second the firmware prints one line, along these lines:

```
[vtp] t=12.3s conn=1 mtu=247 | imu 1600Hz smp=1600/s ... drop=0 | can rx=512/s fwd=512/s ... err=0 pass=1 off=0 | ...
```

The ones that matter most:

- `conn=1` means a phone is connected.
- `can rx=` is frames per second off the bus. `0/s` on a running car usually means the wrong CAN speed
  or swapped `CANH`/`CANL`.
- `pass=1` is normal on every start; it's how the ESP32 runs listen-only. `off=` above 0 means bus-off.
- `drop=` should stay at 0. `ring=` is how far the radio is behind the bus, out of 256 frames.
- `shift` shows the car, the RPM, and how many LEDs are lit. A `?` after the RPM means no fresh reading.

Every field is explained in [`src/05_vtp/NOTES.md`](src/05_vtp/NOTES.md#what-the-console-line-means).

## In this repo

```
src/05_vtp/            the firmware (the vtp env)
include/pins.h         every pin
lib/vtp1/              VTP/1 reference encoder, pinned to one spec commit
hardware/
  pcb-usb-modules/     the plug-in board: KiCad, order files, case
  pcb/                 an earlier, larger carrier with a 12 V input and K-line option
  pcb-usb-smt/         an all-surface-mount version, not built
tests/host/            host-side regression tests: python tests/host/run.py
tools/                 logo baker, wiring drawing, screen preview, flash backup
docs/bench-rig.md      the bench rig this grew out of, and its test plan
src/01_imu .. 04_*     bring-up notes from the bench rig (02_gps has a sketch)
BUGS.md                known issues, open and fixed
```

## Support

Open an issue on GitHub. Include the boot lines and a few status lines from the serial console, the
car, and which AtomS3R you have (screen or Ext).
