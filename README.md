# AtomS3R Ext mock-up rig

A bench rig that answers one question before any board is paid for: **does the
25 Hz loop actually hold with a real GPS, a real CAN bus and an IMU running at
the same time?**

Nothing here is a product. It is an M5Stack AtomS3R Ext, some jumper wire and
two modules that are already on a buy list, wired so the *firmware* work
transfers to the real board one-for-one and the *hardware* does not have to.

> Split out of the **Socketed Autosports Carrier** project
> (`../socketed-autosports`), which is the 100 × 100 mm carrier this is
> de-risking. That repo holds the schematic, the board, the module choices and
> the reasoning behind every pin. Read
> `docs/gps-and-imu.md` and `docs/enclosure-and-mounting.md` there before
> arguing with anything below.

Scope, deliberately: **CAN, GPS, built-in IMU. No K-line.** The K-line front
end on the carrier is the one block already proven on the car, so it is the one
block that does not need a mock-up.

---

## 1. What the AtomS3R Ext gives you

ESP32-S3-PICO-1-N8R8, so 8 MB flash and 8 MB **octal** PSRAM. Same silicon
family as the DevKitC-1 N16R8 the carrier sockets, same TWAI controller, same
ADC1, and the same octal-PSRAM pin loss.

| | |
|---|---|
| IMU | **BMI270** 6-axis + **BMM150** magnetometer, on an internal I2C bus |
| IMU bus | `G0` = SYS_SCL, `G45` = SYS_SDA. Not brought out, leave it alone |
| Grove | HY2.0-4P: **`G2`** yellow, **`G1`** white, 5 V red, GND black |
| Bottom | **`G5` `G6` `G7` `G8` `G38` `G39`** plus 3V3 / 5V / GND |
| Proto area | `G3 G4 G9 G10 G11 G12 G13 G14 G17 G21 G40 G42 G46 G48` on a 5x6 grid |
| Display | **none.** The Ext is the proto kit, not the dev kit |
| Power | USB-C only, 5 V in |

Two consequences worth stating up front.

**No display means every result comes back over USB CDC serial.** That is fine,
and it is what you want anyway: numbers you can pipe to a file and plot, not a
0.85 inch screen you squint at.

**The IMU is a BMI270, and the carrier's IMU is a BNO055.** Those are not the
same test. The BNO055 fuses on-chip and hands you `LINEAR_ACCEL` with gravity
already gone; the BMI270 hands you raw rates and accelerations and the fusion is
yours to write. So this rig does not validate the BNO055 firmware path at all.

What it *does* validate is the part that bites either way: the sample cadence,
the axis convention, and the six-position sign check from the carrier's
`docs/enclosure-and-mounting.md` §2. Do that procedure here on the bench, on a
sensor whose axes you can see, and you will do it right on the carrier. It is
also a free preview of the ICM-20948 path, which has the same shape: raw parts,
fusion in firmware.

### Pins to stay off

Same discipline as the carrier, different list.

- `G0`, `G45`, `G47`, `G41` — internal I2C, IR, LED driver.
- `G35 G36 G37` — octal PSRAM. Gone, exactly as on the N16R8.
- `G19 G20` — native USB, which is the only way you flash and the only console.
- `G43 G44` — UART0.
- `G3`, `G46` — strapping. They are in the proto board's list; that does not
  make them safe to pull at reset.

---

## 2. What to buy

Call it $50 if you own none of it.

| # | Part | Why this one |
|---|---|---|
| 1 | **Matek M10Q-5883** + its GH-6P cable | The production part. Buy it now either way, this just uses it early. See below before substituting |
| 2 | **SN65HVD230 breakout** ("VP230" blue board), ~$3 each | The carrier's exact transceiver. A CAN base with a different chip proves a different thing. **Have it** |
| 3 | **USB-CAN adapter** — CANable 2.0 / candleLight, or a USB-CAN Analyzer, ~$20 | Second node, traffic generator and reference decoder in one. Do not skip it |
| 4 | Grove HY2.0-4P to bare-wire cable | GPS power and UART, no soldering to the Atom |
| 5 | 2 x 62 Ω, 1 x 4.7 nF, 1 x 120 Ω | To reproduce the carrier's split termination, and to *not* reproduce it. See §6, T5 |
| 6 | Header pins, dupont wire | Proto area |

### The one filter that settles every GPS listing

**The chip has to be u-blox.** The whole GPS half of this rig is a
`CFG-VALSET` block and a `UBX-NAV-PVT` parser, and neither exists on anything
else. `ATGM332D`, `AT6558`, `TAU1201`, `L76K`, `Air530`, `ATGM336H` are all real
GNSS parts and all speak NMEA or a house protocol, so any of them throws the
firmware away and caps the rate long before 25 Hz.

Listings that name four chips in one title — "M10 ... TAU1201 ATGM332D
NEO-M9N" — are baseboards sold in variants. The title is written for the search
box. Read the variant you are actually adding to the cart, and if the answer is
a bare `NEO-M9N` at a low price, assume a relabelled M8 until `UBX-MON-VER`
says otherwise.

M9N is fine on the merits, incidentally: 25 Hz single-constellation, same UBX
config, same parser. It is just the most counterfeited GNSS part sold.

### If you go external-antenna instead

The `-5883` modules all have the patch soldered on, so an SMA antenna means a
different module: a **u-blox MAX-M10S breakout**, SparkFun GPS-18037 or similar.
Same M10 silicon, same `CFG-VALSET` block, same parser, plus PPS. No compass,
which costs nothing here because the Atom has a magnetometer of its own.

**It changes one wire on this rig.** That board is 3.3 V and the Grove port
carries 5 V. Take power from the bottom header's `3V3` pin and use the Grove
port for `G1`/`G2` only, or cut the red wire out of the Grove lead so it cannot
be plugged in wrong. The carrier has the same trap in a worse place: its GPS
socket feeds 5 V on pin 1.

Buy it a passive magnetic-mount antenna. The SparkFun board has no bias-tee, so
an active antenna gets no power up the coax.

### On buying an HGLRC M100-5883 instead

On the bench it is fine, and it is cheaper. Same u-blox M10, same QMC5883L, same
JST-GH-6P, 3.3–5 V in. It ships at 115200 and 10 Hz where the Matek ships at
9600 and 1 Hz NMEA, and both need the `CFG-VALSET` block regardless.

Its silkscreen order is **`SCL / SDA / RX / TX / 5V / GND`**, which is not
Matek's `5V / GND / RX / TX / CL / DA` and does not become it when reversed.
Wire it by colour and ignore position:

| Wire | Module | Atom |
|---|---|---|
| red | `5V` | Grove 5 V |
| black | `GND` | Grove GND |
| green | `TX` | **`G1`** |
| orange | `RX` | **`G2`** |
| white | `SCL` | **`G39`** |
| blue | `SDA` | **`G38`** |

**It is not a substitute for the carrier's socket**, which is drawn to Matek's
order. Reverse the HGLRC to line the power up and every pair still comes out
swapped, the supply included, so the wrong cable in the wrong module is a dead
module rather than a dead link. Buying one module to serve both the bench and
the board means buying the Matek.

If you already own the **M5Stack Atomic CANBus Base**, it stacks under the Atom
and lands CAN on `G5`/`G6`, which is why the table below uses those pins. It is
a CA-IS3050G with DC-DC isolation, not an SN65HVD230, so it is a fine way to get
frames moving on day one and a poor way to decide anything about the carrier's
transceiver. Use it for the first hour, then swap to the bare breakout.

### The board on the bench

A MakerCircuit VP230: 4-pin strip `3.3V / GND / RX / TX`, screw terminal for
`CANH` / `CANL`, and **a 120 Ω already fitted** — the `120R` silk next to the
121 resistor. Two things to do before trusting it at 500 kbps.

**Meter `Rs` (chip pin 8) to ground.** 0 Ω is high-speed mode, which is what the
carrier does. If there is a 10 k slope-control resistor in there instead, it
will not carry 500 kbps, and the failure looks like a flaky bus rather than a
wrong resistor. Replace it with a link.

**Know that the 120 Ω is not removable without a soldering iron.** On the bench
that is fine, it is one end of a two-node bus. It stops being fine the moment
you tap a car bus that is already terminated at both ends, which is the whole
point of T5. The carrier has the same problem in a worse form: its 62 Ω / 62 Ω /
4.7 nF split is permanent, no jumper, no DNP.

---

## 3. Wiring

Pictures: [`docs/wiring.svg`](docs/wiring.svg) for the rig,
[`docs/termination.svg`](docs/termination.svg) for the bus, and
[`docs/gps-maxm10s.svg`](docs/gps-maxm10s.svg) if the GPS is a MAX-M10S
breakout rather than a Matek.

Same table as `include/pins.h`. If they ever disagree, the header is right.

| Signal | Atom pin | Goes to | Note |
|---|---|---|---|
| `CAN1_TX` | **`G6`** (bottom) | module **`TX`** pad | native TWAI. **Straight through, not crossed** |
| `CAN1_RX` | **`G5`** (bottom) | module **`RX`** pad | |
| VP230 power | 3V3 / GND (bottom) | module `3.3V` / `GND` | 3.3 V part, no shifting, same as the carrier |
| `CANH` / `CANL` | — | screw terminal to the adapter | twisted pair, keep it short |
| `GPS_TX` (S3 out) | **`G2`** Grove yellow | module **RX** | module's names, so TX goes to RX |
| `GPS_RX` (S3 in) | **`G1`** Grove white | module **TX** | 3.3 V logic out of the M10, safe |
| GPS power | Grove 5 V / GND | module 5 V / GND | module takes 4–9 V, draws ~50 mA |
| `QMC5883L SCL` | **`G39`** | module `CL` | second I2C bus in software |
| `QMC5883L SDA` | **`G38`** | module `DA` | |
| IMU | internal | — | nothing to wire |

The CAN module's `RX` and `TX` are named for the MCU, not for the transceiver,
so they go straight across: `G6` is the TWAI transmit pin and it lands on `TX`.
If the bus comes up silent, swap the two before you suspect anything else. It
costs nothing and neither way damages anything.

The compass goes on its own bus on purpose. It shares the IMU bus on the
carrier, but here the IMU bus is `G0`/`G45` with an LED driver already on it and
a strapping pin as the clock. Not a place to hang a 30 cm flying lead.

`G7`, `G8` and the whole proto area stay free. That is where stage 2 goes.

---

## 4. Layout of this repo

```
include/pins.h      every pin, with the carrier's number beside it
src/01_imu/         BMI270 at 200 Hz, six-position sign check
src/02_gps/         M10 at 25 Hz, UBX-NAV-PVT, epoch jitter
src/03_can/         TWAI at 500 kbps against the USB adapter
src/04_combined/    all three on one 40 ms tick, with a timing histogram
```

`platformio.ini` has one env per directory. **The sketches are not written
yet** — each `src/` directory has a note describing what it has to do and
nothing else. `pins.h` is real, and it is the file that matters: the point of
this rig is that only that file changes when the carrier boards land.

---

## 5. Firmware notes

Four programs, in that order. Resist merging them early. A combined sketch that
fails tells you nothing about which third failed.

Use the **ESP-IDF TWAI driver directly** (`driver/twai.h`), not an Arduino CAN
wrapper. That is the code the carrier will run, so it is the code that should be
under test.

**`01_imu`** — M5Unified, BMI270 at 200 Hz, print raw accel and gyro. Six-position
sign check. Write down the remap matrix that puts it in the car frame, because
that same decision, in `setAxisRemap()` form, is the one waiting on the BNO055.

**`02_gps`** — the real work. The module ships configured for a flight
controller, so probe 115200 / 38400 / 9600, then push it to a known state at
boot with `CFG-VALSET` so a swapped module self-configures and the bench state
is never a mystery:

| Key | Value | Meaning |
|---|---|---|
| `CFG-UART1-BAUDRATE` 0x40520001 | 115200 | |
| `CFG-UART1OUTPROT-NMEA` 0x10740002 | 0 | NMEA does not fit at 25 Hz |
| `CFG-UART1OUTPROT-UBX` 0x10740001 | 1 | |
| `CFG-MSGOUT-UBX_NAV_PVT_UART1` 0x20910007 | 1 | ~100 bytes, everything you log |
| `CFG-RATE-MEAS` 0x30210001 | 40 | ms, so 25 Hz |
| `CFG-RATE-NAV` 0x30210002 | 1 | |
| `CFG-SIGNAL-GPS_ENA` 0x1031001f | 1 | |
| `CFG-SIGNAL-GLO_ENA` 0x10310025 | 0 | 25 Hz is a single-constellation number |
| `CFG-SIGNAL-GAL_ENA` 0x10310021 | 0 | |
| `CFG-SIGNAL-BDS_ENA` 0x10310022 | 0 | |

Those key IDs are from the M10 configuration interface. **Check the hex against
the u-blox M10 interface description before trusting it**, and confirm in
u-center that the VALSET landed rather than assuming. Write your own
`UBX-NAV-PVT` parser with a real checksum. TinyGPSPlus is NMEA-only and is not
coming with you.

**`03_can`** — 500 kbps to start. `TWAI_MODE_NO_ACK` self-test first to prove the
driver, then a real bus against the USB adapter. Poll `twai_read_alerts()` and
print every alert. An error-passive transceiver nobody is watching looks exactly
like a quiet bus.

**`04_combined`** — all three, one 40 ms tick, and a timing histogram. Stamp
`esp_timer_get_time()` at the top and bottom of the loop and print p50 / p99 /
max every ten seconds. Turn on whatever radio the production firmware runs. WiFi
up is the normal state on this thing, and it is the whole reason the carrier's
analog is all on ADC1.

---

## 6. Test matrix

Numbers, not impressions. Ten minute runs unless stated.

| | Test | Pass |
|---|---|---|
| T1 | BMI270 at 200 Hz | zero I2C errors; gyro bias under 1 °/s after a still calibration; all six positions correct sign |
| T2 | GPS epoch cadence, clear sky | period 40 ms, p99 jitter under 5 ms; **zero** UBX checksum failures; 8+ sats, pDOP under 3 |
| T3 | GPS cold start | 3D fix inside 60 s from cold, GPS-only |
| T4 | CAN at 500 kbps, adapter holding 50 % bus load | zero RX queue overruns, zero bus-off, no error-passive alerts |
| T5 | **Termination** | see below |
| T6 | Combined loop | worst-case loop under 40 ms; no skipped GPS epoch; RX queue high-water under 25 % |
| T7 | Soak, 1 hour | nothing above degrades; no resets, no heap loss |

**T5 is the one that is really about the carrier.** The carrier terminates
permanently: 62 Ω + 62 Ω + 4.7 nF, no jumper, no DNP. A car bus is already
terminated at both ends, and hanging a third terminator on it puts roughly 40 Ω
across a transceiver specified into 60. Set that case up here — adapter
terminated, 120 Ω at the far end, then add the split network — and put a scope
on the pair. If the differential swing collapses or the error counters move,
that is a board change, and it is much cheaper to find now than after assembly.

Log to CSV over serial and keep the runs. "It felt fine" is not a result you can
compare against the next one.

---

## 7. What this rig does not prove

Say it out loud, because the decision to order boards rests on the gap.

- **microSD write latency.** The largest single risk to a 40 ms budget, and out
  of scope here. A card that stalls 300 ms mid-write eats seven epochs. If you
  add one thing beyond the brief, add this: the same 6-pin module the carrier
  sockets, on the proto area, and log the write-latency histogram.
- **CAN2 / MCP2515.** The newest and least proven block on the board. See §8.
- **12 V power.** Regulator, reverse-polarity diode, the 5 V OR-ing diode, the
  polyfuse, inrush. All untested until a board exists.
- **Ignition sense and the analog senders.** Dividers and ADC1 behaviour under a
  live alternator.
- **The shift light.** WS2812 timing through the 74AHCT1G125 buffer.
- **The BNO055 itself**, per §1.
- **Every socket pin order.** Still the carrier's open question, and a bench rig
  on flying leads cannot answer it.
- **K-line.** Out of scope by choice, and already proven on the car.

---

## 8. Optional stage 2: prove CAN2 while you are here

CAN2 on the carrier is a bare MCP2515, a 16 MHz crystal and a second
SN65HVD230, and it has never run. It is the block most likely to cost a respin,
and the proto area has exactly the pins for it.

Build it from **bare parts, not a breakout module**. The usual MCP2515 module is
a 5 V board with a TJA1050, which is the arrangement the carrier deleted on
purpose. Testing it proves nothing about the 3.3 V design and reintroduces the
level shifting that no longer exists.

| Signal | Atom pin |
|---|---|
| `CAN2_SCK` | `G12` |
| `CAN2_MOSI` | `G11` |
| `CAN2_MISO` | `G13` |
| `CAN2_CS` | `G10` |
| `CAN2_INT` | `G9` |

All five are in the proto board's reserved list, and everything runs at 3.3 V,
same as the carrier. Then run both buses at once against the adapter and confirm
the SPI traffic and the TWAI controller stay out of each other's way at 25 Hz.
