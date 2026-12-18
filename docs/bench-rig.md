# AtomS3R Ext mock-up rig

> The bench rig this board grew out of, kept as the design record. Comments in the
> source that cite "README §N" or a test number like T5 mean this file.

A bench rig that answers one question before any board is paid for: **does the
25 Hz loop actually hold with a real GPS, a real CAN bus and an IMU running at
the same time?**

Nothing here is a product. It is an M5Stack AtomS3R Ext, some jumper wire and
two modules that are already on a buy list, wired so the *firmware* work
transfers to the real board one-for-one and the *hardware* does not have to.

> Split out of a private carrier-board project, the 100 × 100 mm carrier
> this is de-risking. That repo holds the schematic, the board, the module choices and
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

The **LCD AtomS3R** also runs the `vtp` environment. Build b5 gives it a Ryan
Racing startup logo, live status dashboard, and a button-operated mounting
guide with a level dot and gyro movement. The Ext stays headless. See
[the LCD implementation and bench results](../src/05_vtp/NOTES.md#atoms3r-lcd--ryan-racing-dashboard-2026-10-05).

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

About $65 of new parts. The Atom and the transceivers are already here, and
there are no terminators to buy: the car terminates its own bus, and the two
bench talkers come with theirs fitted.

| # | Item | Status | ~$ | Notes |
|---|---|---|---|---|
| 1 | **M5Stack AtomS3R Ext** | have | — | ESP32-S3-PICO-1-N8R8, BMI270 + BMM150 |
| 2 | **SN65HVD230 "VP230" breakout ×3** | have | — | The carrier's exact transceiver. Check `Rs` before use |
| 3 | **GOOUUU MAX-M10S board** | buy | 18 | `MAX-M10S-00B-01`, u.FL, **PPS on a pin**, backup cell. Ships with a bench antenna and a 5-pin header to solder. Deliberately the cheap one — see below |
| 4 | **USB-CAN adapter** — CANable 2.0 | buy | 30 | Second node, traffic generator, reference decode. The one thing not to skip |
| 5 | **u.FL → SMA female bulkhead pigtail**, 10–15 cm, ×2 | buy | 8 | One for the box, one for when the first gets damaged |
| 6 | **Dupont jumper set** M-M / M-F / F-F | buy | 8 | The Atom's bottom header is sockets, so male ends. No Grove lead needed |
| 7 | **Active magnetic-mount GPS antenna**, SMA male, 3 m | **wait** | 12 | Order it *after* the bias measurement below. SMA male, never RP-SMA |
| 8 | PETG or ASA, M3 heat-set inserts | enclosure | — | Not PLA. A parked car in the sun goes past 70 °C |

**In a hurry?** Item 3 from AliExpress is three weeks out. DigiKey stocks the
SparkFun MAX-M10S breakout (GPS-18037) at $46 for delivery this week. If the rig
is what gates the board order, three weeks of waiting to save $28 is the wrong
trade.

**Item 8 depends on a measurement, not on a spec sheet.** Power the GPS board,
put a meter on the u.FL centre pin against ground: about 3.3 V means the board
feeds bias and an active antenna works. 0 V means passive only, so buy a passive
patch and keep the coax short, or put an inline bias-tee in the run. The module
ships with a small antenna that is good enough for every bench test here, so
nothing is blocked while you find out.

Optional, and both worth it if you are placing an order anyway:

| Item | ~$ | What it buys |
|---|---|---|
| 6-pin microSD module, `3v3/CS/MOSI/CLK/MISO/GND` | 2 | The write-latency test. Biggest single risk to the 40 ms budget, and the only reason to go outside the brief |
| MCP2515 SOIC-18 + 16 MHz crystal | 3 | Stage 2, §8. Bare parts only — the 5 V TJA1050 modules prove nothing about this design |

If you already own the **M5Stack Atomic CANBus Base**, it stacks under the Atom
and lands CAN on `G5`/`G6`, which is why the table below uses those pins. It is
a CA-IS3050G with DC-DC isolation, not an SN65HVD230, so it is a fine way to get
frames moving on day one and a poor way to decide anything about the carrier's
transceiver. Use it for the first hour, then swap to the bare breakout.

### Why the cheap GPS, and what it is deciding

The install runs an **external antenna at both ends**, bench and car, which puts
every `-5883` module out of the design: their patch antennas are soldered on and
there is no connector to feed. The replacement is a MAX-M10S breakout, and that
makes the carrier's GPS socket wrong as drawn — wrong connector, wrong rail, two
compass pins that no longer exist, and a PPS pin that is not on it.

No two MAX-M10S breakouts share a pin order. GOOUUU is `VCC GND TX RX PPS`,
Uputronics is `TX RX TP SDA SCL GND`, SparkFun's PTH row is different again. So
that socket has to be drawn for one named module, which is the same discipline
that caught the HGLRC M100-5883 shipping `SCL SDA RX TX 5V GND` against Matek's
`5V GND RX TX CL DA`.

**Which module is undecided until this rig has run**, and that decision is what
gates the board order. See the carrier repo, `docs/gps-and-imu.md`.

Which is the whole reason the rig starts on an $18 board on flying leads: pin
order costs nothing on a bench. When the socket does get drawn, the candidates
are the **Uputronics 5 V** board — 4.5–30 V in, so the carrier keeps its 5 V
rail, and the only one that feeds an active antenna — and the **SparkFun
GPS-18037**, in stock and documented, but 3.3 V and passive-antenna only.

### The one filter that settles every GPS listing

**The chip has to be u-blox.** This whole half of the rig is a `CFG-VALSET`
block and a `UBX-NAV-PVT` parser, and neither exists on anything else.
`ATGM332D`, `AT6558`, `TAU1201`, `L76K`, `Air530` and `ATGM336H` are all real
GNSS parts that speak NMEA or a house protocol, so any of them throws the
firmware away and caps the rate long before 25 Hz.

Listings naming four chips at once — "M10 ... TAU1201 ATGM332D NEO-M9N" — are
baseboards sold in variants, and the title is written for the search box. Check
the variant in the cart. `UBX-MON-VER` on arrival settles it either way: a real
M10 reports SPG 5.x.

### The board on the bench

A MakerCircuit VP230: 4-pin strip `3.3V / GND / RX / TX`, screw terminal for
`CANH` / `CANL`, and **a 120 Ω already fitted** — the `120R` silk next to the
121 resistor. Two things to do before trusting it at 500 kbps.

**Meter `Rs` (chip pin 8) to ground.** 0 Ω is high-speed mode, which is what the
carrier does. If there is a 10 k slope-control resistor in there instead, it
will not carry 500 kbps, and the failure looks like a flaky bus rather than a
wrong resistor. Replace it with a link.

**One of the three needs its 120 Ω removed, and it is a removal, not a purchase.**
The R53 terminates its own bus at both ends, and the OBD port is a spur off it,
so this node never terminates anything. Take the resistor off one board, mark
it, and keep that one for car work. Leave the other two stock: on the bench they
are the two ends of the test bus, and their fitted resistors are exactly what
that needs.

The carrier gets this right already: R7, R8, R11, R12 and C10, C15 are
footprints marked **NOT FITTED, bench use only** in its BOM. The pads are there
if an install ever puts the board at a bus end. Nothing is populated.

---

## 3. Wiring

Pictures: **[`docs/wiring-full.svg`](wiring-full.svg)** is the whole rig,
[`docs/termination.svg`](termination.svg) is the bus and why it needs two
talkers, and [`docs/wiring.svg`](wiring.svg) is the older Matek-on-Grove
variant, kept for `GPS_ON_GROVE = 1`.

`tools/draw_wiring.py` draws the first one. The script is the source; the SVG is
a build output.

Same table as `include/pins.h`. If they ever disagree, the header is right.

| Signal | Atom pin | Goes to | Note |
|---|---|---|---|
| `CAN1_TX` | **`G6`** (bottom) | module **`TX`** pad | native TWAI. **Straight through, not crossed** |
| `CAN1_RX` | **`G5`** (bottom) | module **`RX`** pad | |
| VP230 power | 3V3 / GND (bottom) | module `3.3V` / `GND` | 3.3 V part, no shifting, same as the carrier |
| `CANH` / `CANL` | — | screw terminal to the adapter | twisted pair, keep it short |
| `GPS_TX` (S3 out) | **`G38`** (bottom) | module **`RX`** | module's names, so TX goes to RX |
| `GPS_RX` (S3 in) | **`G8`** (bottom) | module **`TX`** | 3.3 V logic out of the M10, safe |
| `GPS_PPS` | **`G7`** (bottom) | module `PPS` | carrier keeps GPIO2 for this |
| GPS power | 3V3 / GND (bottom) | module `VCC` / `GND` | **not Grove.** Grove is 5 V and the MAX-M10S is a 1.76–3.6 V part |
| IMU | internal | — | nothing to wire |
| `SHIFT_LED` | **`G2`** (Grove yellow) | strip `DIN` | 330–470 Ω in series. See §3.1 |
| strip power | 5 V / GND (**Grove**) | strip `5V` / `GND` | bench only. A car install gets its own 5 V, grounds tied |

**No Grove cable, and the Grove port stays empty.** `G1` and `G2` live on that
connector and nowhere else, so using them would mean a Grove lead for two
signals and a 5 V pin sitting next to a 3.3 V module. Putting the GPS UART on
`G8`/`G38` instead puts the whole rig on the bottom header, and an unplugged 5 V
connector cannot be plugged in wrong. `G39` is the only bottom pin left over.

That header has one `3V3` socket and one `GND` socket, and two things that need
both. Solder a strip into the proto area and bus the rails there — it is what
the proto board is for.

Set `GPS_ON_GROVE` to 1 in `pins.h` if you end up with a Matek instead. It takes
4–9 V, so the Grove port suits it, and then you do want the cable.

The CAN module's `RX` and `TX` are named for the MCU, not for the transceiver,
so they go straight across: `G6` is the TWAI transmit pin and it lands on `TX`.
If the bus comes up silent, swap the two before you suspect anything else. It
costs nothing and neither way damages anything.

The compass goes on its own bus on purpose. It shares the IMU bus on the
carrier, but here the IMU bus is `G0`/`G45` with an LED driver already on it and
a strapping pin as the clock. Not a place to hang a 30 cm flying lead.

`G7`, `G8` and the whole proto area stay free. That is where stage 2 goes.

### 3.1 The shift light

The Grove port, because it is the only connector on the Atom that brings data,
5 V and ground out together, and with `GPS_ON_GROVE = 0` it is otherwise empty.
`G39` is the alternative and costs you a second power lead.

Two things the bench forgives and a car does not.

**Logic level.** A WS2812B running at 5 V wants 0.7 × VDD = 3.5 V to read a
one, and `G2` swings 3.3. It works on a short lead at room temperature and goes
intermittent on a long warm one. Either a 74AHCT125 in the path, or feed the
strip about 4.4 V through a series diode so the threshold comes down to meet
the pin. The S3-Zero in the car today has the same 200 mV shortfall, so this is
a risk the shift-light project already carries rather than a new one.

**Current.** Grove 5 V *is* the USB input, shared with the S3, the M10 and the
transceiver. Eight pixels at full white is about 480 mA on their own. At
brightness 75 with a few slots lit it is nearer 60 mA and a bench sweep is
fine; anything sustained gets its own supply.

Change `PIN_SHIFT_LED` in `pins.h` to move it. Setting `GPS_ON_GROVE = 1`
while the strip is still on `G2` is a compile error rather than a fight over
the connector.

---

## 4. Layout of this repo

```
include/pins.h      every pin, with the carrier's number beside it
src/01_imu/         BMI270 at 200 Hz, six-position sign check
src/02_gps/         M10 at 25 Hz, UBX-NAV-PVT, epoch jitter
src/03_can/         TWAI at 500 kbps against the USB adapter
src/04_combined/    all three on one 40 ms tick, with a timing histogram
src/05_vtp/         the rig as a VTP/1 BLE device: IMU at 1600 Hz, CAN, Control,
                    and the shift light hanging off the same TWAI receive task
lib/vtp1/           vendored VTP/1 reference encoder, pinned to one spec commit
PLAN.md             VTP adoption, firmware side: phases, status, decisions
```

`platformio.ini` has one env per directory. The `01`–`04` sketches are not
written; each `src/` directory has a note describing what it has to do and
nothing else. `05_vtp` is written and is the default env. `pins.h` is real,
and it is the file that matters: the point of this rig is that only that file
changes when the carrier boards land.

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

**`05_vtp`** — the rig speaking [VTP/1](https://github.com/Lapsmith-app/VTP)
over BLE, so the phone app can be tested against real hardware before the
carrier exists. It skips the 40 ms tick: IMU and CAN each stream at their own
ceiling (BMI270 FIFO at 1600 Hz, every CAN frame, batched). Build with
`pio run -e vtp -t upload -t monitor`. Details, test procedure and the known
compromises are in `src/05_vtp/NOTES.md`.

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
| T5 | **Listen-only off an unterminated tap** | see below |
| T6 | Combined loop | worst-case loop under 40 ms; no skipped GPS epoch; RX queue high-water under 25 % |
| T7 | Soak, 1 hour | nothing above degrades; no resets, no heap loss |

**T5 is the one that is really about the car.** The install is receive-only on
a bus that is already terminated at both ends, and the board taps it mid-run.
So the case to prove is not "does our terminator fit" — nothing is fitted — it
is "does a silent, unterminated node read this bus cleanly".

Build it as three nodes: the USB adapter and a spare ESP32 with a second VP230
at the two ends, both terminated and both transmitting, and the Atom hung off
the middle with **its VP230's 120 Ω removed** and the driver in
`TWAI_MODE_LISTEN_ONLY`. Pass is every frame the two talkers send appearing in
the log, zero RX errors, and a stub short enough not to show on a scope.

Two talkers, not one, because a listen-only node never acknowledges anything. A
single transmitter with nothing to ACK it retries, goes error-passive, and stops
— which looks exactly like a receive failure and is not one.

Then prove the silence: kill the other two nodes, leave the Atom running, and
watch the pair on a scope. Listen-only should put nothing on the wire, ever.
That is the property the car is relying on.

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
