# TrackEncoder logger sender, surface-mount board ("option B")

Status: **rev A routed and exported, never manufactured.** One board that does what the AtomS3R carrier in
`../pcb` does with plug-in modules: 25 Hz GPS, 400 Hz gyro and accelerometer, listen-only CAN, a small LCD,
sent over BLE by an ESP32-S3. The chips are the ones the modules carry (ESP32-S3 with 8 MB flash and 8 MB
PSRAM, BMI270, MAX-M10S, GC9107 panel), so `src/05_vtp` carries over with a pin-map change.

**59 × 50 mm**, two layers, every part on top, JLCPCB assembles all of it except the LCD panel.
kicad-cli DRC at every severity with schematic parity: 0 violations, 0 unconnected, 0 parity. ERC: 0.
`gen/checks.py`: 39 checks, 0 failed (the run is kept in [`docs/checks.txt`](docs/checks.txt)).

![top](docs/board-top.png) ![bottom](docs/board-bottom.png)

The renders show the bare board: this KiCad install has no 3D part models.

## Build

Everything here is generated. The tables are in `gen/design.py`; nothing else is edited by hand.

```
bash gen/build.sh           # tables -> libraries, schematic -> placement -> Freerouting -> pours -> gates -> fab files
bash gen/build.sh finish    # gates and fab files again on the routed board as it stands
python3 gen/check_stock.py  # stock and price per BOM line (network), then run "finish" to refresh fab/bom-full.csv
```

| Script | Does |
|---|---|
| `gen/design.py` | the circuit, the placement, the net classes: one table of parts with pad-to-net maps |
| `gen/generate.py` | `lib/SMT.kicad_sym`, `lib/SMT.pretty`, the schematic, the project and the `.kicad_dru` |
| `gen/board.py` | places the footprints and lays the locked copper: USB pair, GPS RF track and its ground vias, the regulator and BMI270 escapes, fan-out vias |
| `gen/route.py` | Specctra export and import round Freerouting 1.9; removes fan-out vias the router did not use |
| `gen/finish.py` | top ground pour, vias that join pour islands, stitching on a 3 mm grid |
| `gen/checks.py` | the gates below; exits non-zero on any failure |
| `gen/export.py` | gerbers, drill, JLC BOM and CPL (rotations fitted to JLC's own footprints), PDF, renders |

It needs KiCad 10 (`kicad-cli`, `kicad-python`), Java 17 and `~/Applications/freerouting-1.9.0.jar`.
Freerouting is not fully repeatable from run to run on this board, so `build.sh` tries up to three pass limits
and keeps the first result with 0 DRC violations, 0 unconnected and clean parity. `gen/generate.py` copies one
footprint (USB-C) from the shared pressure-can-node library. The last full run took one attempt, about three minutes.

## Board

Top view, cable edge at the bottom. Coordinates are mm from the top-left corner.

| Where | What |
|---|---|
| corners | M3 holes 3.5 mm in from both edges: a 52 × 43 mm rectangle |
| top edge | the ESP32 module's antenna end, on the edge. No copper on either layer above y = 6.9 mm, across the whole width |
| top left | ESP32-S3-WROOM-1-N8R8 (U1), its decoupling beside pin 2 |
| left | RESET, USER, BOOT buttons (labelled on the silk) |
| top right | the LCD seat, 17.6 × 20.8 mm, x 36.4 to 54.0, y 8.2 to 29.0: nothing under it but tracks |
| between them | panel VDD cap, backlight resistor and MOSFET, the WS2812B status LED |
| middle | BMI270 (U6) at (28.0, 30.2), 5.4 mm from the board centre, axes square to the edges. Silk arrows: **+X towards the top edge, +Y towards the left edge**, +Z up out of the board |
| lower left | 3.3 V regulator, CAN transceiver and its clamp, USB ESD part |
| lower right | MAX-M10S (U4) straight above the SMA jack, twelve probe pads |
| bottom edge | every cable: J1 CAN screw terminal, J2 USB-C, J3 SMA (GPS antenna), J4 spare screw terminal |
| back | title and the pin names of each connector as read from the back. No parts |

### Connections that take a pull

- **J1, J4**: Xinya XY308-2.54-3P through-hole screw terminals, 1.2 mm plated holes in 2.0 mm pads. Their
  ground pins join both pours solid, no thermal spokes. JLC through-hole hand soldering.
- **J2 USB-C**: HRO TYPE-C-31-M-12 with its four through-hole shell stakes in plated slots, all on ground,
  solid. The body overhangs the edge by 0.30 mm, as the footprint is drawn (the pressure node's footprint).
- **J3 GPS antenna**: edge-launch SMA jack (BAT Wireless BWSMA-KE-P001, LCSC C496550). Two ground legs
  soldered on the top face and two on the bottom face of the 1.6 mm board, plus the centre pin. The body is
  9.4 mm past the edge. Lands are LCSC's own footprint for the part (4.8 × 1.2 mm, legs at ±2.55 mm).

### LCD

Panel: **N085-1212TBWIG41-H12**, 0.85 in, 128 × 128 IPS, GC9107, 4-wire SPI, one white backlight LED, a
12-way 0.7 mm solder-tail FPC (no connector exists for this tail). Pinout and dimensions are from the vendor
drawing (displaymodule.com DM-TFT085-483), pin by pin:

| Tail pin | Panel name | Net | GPIO |
|---|---|---|---|
| 1, 5, 6, 12 | GND | `GND` | |
| 2 | LEDK | `LCD_LEDK`, to the AO3400A drain | |
| 3 | LEDA | `LCD_LEDA`, from +5V through 100R (20 mA at the panel's 3.0 V) | |
| 4 | VDD | `+3V3` | |
| 7 | D/C | `LCD_DC` | 42 |
| 8 | CS | `LCD_CS` | 14 |
| 9 | SCL | `LCD_SCK` | 15 |
| 10 | SDA | `LCD_MOSI` | 21 |
| 11 | RESET | `LCD_RST` | 48 |

**JLC cannot place it: it is the one hand-fitted part.** JLC's library lists it as C5123573 with 0 in stock today;
displaymodule.com sells it as DM-TFT085-483. Fitting: lay the panel face down below its seat (towards the
cable edge) with the tail reaching up onto the pads, pin 1 at the silk "1" (right), the tail's two holes over
the two silk circles; solder the twelve pads; put foam tape on the seat; fold the panel up and over onto it.
The tail folds 180 degrees under the panel. Seen in use, the panel's tail side is its bottom and faces the
cable edge, 21 mm above it, so the picture is upright with the cables hanging down. Rotation is a firmware
setting if the box wants it another way.

## Pin map for the firmware

| GPIO | Net | Goes to | Atom |
|---|---|---|---|
| 0 | `BOOT` | BOOT button to ground (strapping pin, internal pull-up) | same |
| 1 | `I2C_SDA` | BMI270 SDA, 4.7k to 3V3 | **new**: the Atom's IMU bus is internal, G45 |
| 2 | `I2C_SCL` | BMI270 SCL, 4.7k to 3V3 | **new**: the Atom's is G0 |
| 4 | `IMU_INT1` | BMI270 INT1 | **new** |
| 5 | `CAN_RX` | SN65HVD230 R | same |
| 6 | `CAN_TX` | SN65HVD230 D | same |
| 7 | `GPS_PPS` | MAX-M10S TIMEPULSE | same |
| 8 | `GPS_TXD` | MAX-M10S TXD (ESP receives) | same |
| 14 | `LCD_CS` | panel CS | same |
| 15 | `LCD_SCK` | panel SCL | same |
| 16 | `LCD_BL` | backlight MOSFET gate, 10k to ground. High = on, PWM dims | **new**: the Atom uses an LP5562 on I2C |
| 19 / 20 | `USB_DM` / `USB_DP` | USB-C through the USBLC6 | same |
| 21 | `LCD_MOSI` | panel SDA | same |
| 38 | `GPS_RXD` | MAX-M10S RXD (ESP transmits) | same |
| 39 | `SPARE_G39` | J4 pin 2 and a probe pad | same |
| 41 | `BTN` | USER button to ground, firmware pull-up | same |
| 42 | `LCD_DC` | panel D/C | same |
| 47 | `LED_DATA` | WS2812B DIN through 330R | **new** |
| 48 | `LCD_RST` | panel RESET | same |
| EN | `EN` | RESET button, 10k to 3V3, 1 µF | |
| 35, 36, 37 | open | the module's octal PSRAM | |

`gen/checks.py` proves this table twice, against the schematic netlist and against the board's pads, from a
list written out of the design brief rather than out of `design.py`. BMI270 address 0x68 (SDO to ground,
CSB to VDDIO). GPS at 115200 baud as today. J1: CANH, CANL, GND. J4: 3V3, G39, GND.

Probe pads: 5V, 3V3, GND, CANH, CANL, PPS, G39, GTX (module TXD), GRX (module RXD), and three GPS pads the
brief asked for on test pads only: GRST (RESET_N), SAFE (SAFEBOOT_N), VBCK (V_BCKP).

## What differs from the AtomS3R

- **IMU on GPIO1 / GPIO2** with INT1 on GPIO4, in place of the Atom's internal bus on G45 / G0. No
  magnetometer: the BMM150 is not used and not fitted.
- **Backlight on GPIO16** through a MOSFET, off at reset. The Atom's LP5562 I2C driver is gone, so the
  brightness code changes from an I2C write to a PWM duty.
- **A WS2812B status LED on GPIO47** and a second way in: BOOT and RESET buttons, which the Atom hides.
- **Same screen controller and SPI pins** (GC9107 on 21 / 15 / 14 / 42 / 48), but a different panel from a
  different vendor: see the unverified list.
- **GPS antenna on an SMA jack** on the cable edge. The breakout's u.FL, backup cell and regulator are gone.
- **USB-C powers the board** through a 0.5 A resettable fuse and a 1 A LDO. No Grove port, no 5 V output.
- Module pins: `PIN_GPS_*`, `PIN_CAN1_*`, G39 and the button keep their numbers.

## Circuit notes

- **Power.** USB-C, 5.1k on CC1 and CC2, VBUS through F1 (JK-nSMD050-30: 0.5 A hold, 1 A trip) to `+5V`,
  TLV76733 to `+3V3` (10 µF in, 22 µF out, SNS to OUT, EN to IN). The regulator's pad has a ground via each
  side of the package and pour on both layers. At about 0.2 A it dissipates 0.34 W.
- **USB.** D+ and D− run as a 0.2 mm pair 0.5 mm apart from the receptacle to the USBLC6, pass through it
  (pins 6→1 and 4→3, joined inside the part) and run as a 0.25 mm pair 0.5 mm apart up to the module, all on
  the top layer with no vias. Path lengths: D+ 29.2 mm (B6) and 28.5 mm (A6), D− 30.2 mm (B7) and 33.1 mm
  (A7). Not length-matched closer than that: the ESP32-S3's USB is full speed, 12 Mbit/s, where 4.6 mm is 0.03 ns.
- **CAN.** SN65HVD230 on 3V3, Rs to ground through 0R, PESD1CAN with CANH on pin 1, CANL on pin 2, ground on
  pin 3. No termination.
- **GPS.** VCC and V_IO on 3V3 with 100 nF and 10 µF. VIO_SEL open (3.3 V I/O). RF_IN is DC-blocked inside
  the module. Bias for an active antenna as the integration manual's parts list has it: VCC_RF, 10R (R8),
  10 nF to ground (C14), 27 nH (L3), RF line. The RF track is 0.8 mm wide and **3.75 mm long between the
  RF_IN pad and the SMA centre land** (7.05 mm pad centre to pad centre), straight, top layer, ground pour
  both sides, three ground vias beside it, unbroken ground underneath (a rule area keeps bottom tracks out).
- **Status LED.** WS2812B-2020 on +5V, 100 nF, 330R in DIN from GPIO47.

## Rules the board is held to

Net classes: Default 0.25 / 0.2 / via 0.6-0.3; Power (`+5V`, `+3V3`, `GND`, `VBUS`) 0.6; CAN 0.3 with
0.25 clearance; USB 0.25; RF (`GPS_RF`) 0.8; Fine 0.2 / via 0.5-0.25, defined and not needed. Board
minimums: track 0.2, clearance 0.2, copper to edge 0.5, hole clearance 0.25, text 0.8.
`trackencoder-smt.kicad_dru` holds the footprint-scoped exceptions: copper to edge 0.3 at the USB-C
receptacle and 0.25 at the SMA lands, the receptacle's own peg-to-pad hole clearance, and 0.15 mm
between the TLV767's own lands and its thermal pad.

Narrower than its class, by hand and only at fine-pitch pins (all listed by `checks.py`): the regulator and
BMI270 escapes (0.25 to 0.3 mm on `+3V3`, `+5V`, `GND`), the VBUS pad escapes (0.4 mm) and the USB pair at
the receptacle (0.2 mm between 0.3 mm pads).

## Fab files

| File | |
|---|---|
| `fab/trackencoder-smt-gerbers.zip` | gerbers and Excellon drill (PTH and NPTH), also unpacked in `fab/gerbers/` |
| `fab/bom-jlc.csv` | Comment, Designator, Footprint, LCSC Part # |
| `fab/cpl-jlc.csv` | Designator, Mid X, Mid Y, Layer, Rotation |
| `fab/cpl-check.txt` | how each rotation was arrived at |
| `fab/bom-full.csv` | the same lines with quantity, basic or extended, stock, price and how each part is fitted |
| `docs/schematic.pdf` | one sheet; net labels carry the connections |
| `docs/board-top.png`, `docs/board-bottom.png` | renders |
| `docs/checks.txt` | the gate run |

The CPL rotations of the polarised parts are not KiCad's: `gen/export.py` fetches JLC's footprint for each
LCSC number and fits its numbered pads onto ours. Twelve parts fit within 0.13 mm (U1 to U6, D1, D2, Q1, J1,
J3, J4). The USB-C receptacle's pads are named differently, so it takes the offset the pressure node measured.
JLC's symbols for the BMI270, MAX-M10S, TLV76733, AO3400A and WS2812B-2020-V6 name every pin as this design does.
**JLC's placement preview is still the check before paying.**

Order notes for JLC: assemble top side; J1, J4 are through-hole hand soldering; J3 is soldered on both
faces; LCD1 is not in the BOM or the CPL.

## Not verified

- **Never manufactured, never powered.** Nothing below has been seen on a real board.
- **Bluetooth range.** The antenna keep-out follows Espressif's drawing, but the LCD's metal frame is 7 mm to
  the right of the antenna area and 2 mm below its line, and an M3 screw is 7.5 mm to its left.
- **GPS reception.** A 3.75 mm coplanar track on 1.6 mm FR-4 is not a controlled 50 Ω line; at this length
  it should not matter, and it is unmeasured. No ESD part on the antenna line: the manual asks for one only
  where the antenna contact can be touched.
- **25 Hz GPS and 400 Hz IMU** are proven in firmware on the same chips, not on this board. The BMI270 is
  4 mm from the edge of the GPS module and 14 mm from the regulator; its noise and offset here are unmeasured.
- **No GPS backup supply.** V_BCKP is left open on the VBCK probe pad, as the MAX-M10S integration manual
  says for a design without one ("leave open"; it does not say tie to VCC). Every power-up is a cold start.
  I found no reflow-solderable backup cell or supercap in JLC's library: the MS621FE is hand-solder only.
- **The LCD panel.** Same controller and size as the Atom's, but whether it is the Atom's exact panel
  (offsets, colour order, inversion) is unknown. Which face of the tail carries the contacts is not stated in
  the drawing; the pads are drawn plated through, which is what the fold-under fitting relies on. The fold
  length puts the pads within about 1 mm, covered by 3.2 mm long lands. Not fitted, not lit.
- **The SMA land pattern** is LCSC's footprint for C496550. The part's data sheet has no dimensioned
  drawing. Check one jack on a 1.6 mm board before ordering many.
- **Stock** (`fab/bom-full.csv`, checked 2026-11-30): the index gives no JLC stock figure for the basic
  resistors and capacitors, PESD1CAN, USBLC6, the USB-C receptacle, the SMA jack or the screw terminal;
  LCSC's shelf figure is listed for those where there is one. Three to look at before ordering: the 100 nF
  C14663 (JLC basic, LCSC shelf shows 0), the 1 uF C15849 (JLC basic, LCSC shelf 50) and PESD1CAN C2687121
  (no figure from either index). The screw terminal shows 296 at LCSC, the MAX-M10S 958 at JLC.
- **JLC's placement preview** has not been looked at, and whether JLC will solder the edge-launch SMA on
  both faces has not been asked.
- **No thermal vias under the ESP32 module.** KiCad's footprint has 0.2 mm ones, below JLC's standard
  drill; they were removed and the module's ground pad joins the top pour.
- **WS2812B-2020-V6** (C52917434) is the 2020 part JLC has in stock (the plain WS2812B-2020 C965555 shows 0).
  JLC's symbol gives it the WS2812B-2020 pinout (DO, GND, DI, VDD); its data sheet was not read.
- **The RYAN logo is not on the back.** At the size where its small text prints (27 × 29 mm) it needs that
  much board with no via behind it, and the board has about 160 vias spread across 59 × 50 mm.
