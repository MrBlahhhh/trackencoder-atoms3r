# AtomS3R carrier — PCB

Status: **rev A routed and exported, not ordered.** CAN on every board, K-line as an option for the
AtomS3R Ext ([Two builds](#two-builds-can-or-can--k-line)). 68 × 64 mm, two layers, kicad-cli DRC at every
severity 0 violations and 0 unconnected, every module pad checked against the part and the firmware
(`gen/audit_modules.py`). The fab package is in `fab/`; [`order/`](order/README.md) holds everything to
review and send in one place: the assembly sheet, renders with the modules on, the gerbers, the BOM and
placement files, and an STL of the populated board for the housing. What stands between this and an
order is under [Before ordering](#before-ordering).

The pipeline in `gen/` is the R53 K-line + CAN carrier's (`R53_Mini_Kline_Canbus_Logger_Shiftlight/hardware/pcb`,
copied 2026-10-01) with this board's tables, footprints and audits in it. Build from the tables:

```
python gen/generate_schematic.py && python gen/tidy_sch_text.py && python gen/validate.py
python gen/build_board.py --freerouting freerouting.jar
python gen/export_fab.py && python gen/export_assembly_sheet.py
python gen/make_models.py && python gen/export_3d.py && python gen/collect_order.py
```

`export_3d.py` puts the module models from `make_models.py` on a copy of the board and exports the STL
and the `order/` renders from it, so the routed board is never touched for a picture.

`build_board.py` ends with two gates: `verify_connected.py` (any DRC error or unconnected item fails the
build) and `audit_modules.py` (any module pad on the wrong net fails it). `freerouting.jar` is gitignored;
copy it from the R53 tree.

## Board

![top](docs/board-top.png) ![bottom](docs/board-bottom.png)

Layout set by Matt, 2026-10-01: the Atom centred on the bottom edge, a mounting hole in every corner, the
harness terminal centred on the left side.

| Where (top view) | What |
|---|---|
| corners | M3 holes at 3.5 mm in, a 59 × 57 mm rectangle |
| bottom edge | every cable, so the housing needs one wall of openings (Matt, 2026-10-01): the harness terminal J1 (`+12V`, `GND`, `CANH`, `CANL`, `K`; 5-way since 2026-10-05, which took the board from 66 to 68 mm wide), the AtomS3R's Grove port and USB-C (same end, stacked), the spare terminal J4 (`3V3`, `G39`, `GND`). Wires enter both terminals from below |
| bottom centre | the AtomS3R, Grove end 0.6 mm inside the bottom edge, between the two terminals |
| left | the fuse and reverse block just above J1, the `VBAT` probe pad beside them |
| top left | MP1584, component side up and flat, IN on the left, OUT on the right, `+`/`−` printed beside every pair |
| between them | fuse, reverse-block SS34, SMCJ26A clamp, input caps |
| top middle | 5 V output caps, the back-feed SS34, `5V` / `GND` / `3V3` / `GND` taps |
| right | MAX-M10S socket, the GPS board standing below the top-right hole with its u.FL facing up and its two bypass caps under it |
| centre | SN65HVD230, PESD1CAN, and right of them the K-line option's L9637D and its five parts, not fitted on the CAN build. Silk: `CAN` over U2, `K-LINE: Ext only` over U3 |
| right of the Atom | `KTX` and `KRX` wire pads under the probe row, `G17` / `G21` printed under them: the AtomS3R Ext's flying leads land here |
| right | the title, then the `CANH`, `CANL`, `G39`, `PPS` probe pads above J4 |
| back | the RYAN shield, 27 × 29 mm of ink, centred over the Atom |

All four holes are clear of the modules, so the board screws in and out of its box fully built. The GPS
board's top edge is 5.9 mm from the top-right hole's centre (it used to sit over that hole; moved down,
Matt, 2026-10-01).

No through-hole pad sits behind the logo, which is why the probe pads are on the right and the `VBAT` pad
is under the terminal, and a no-via rule area over it keeps the router from drilling through the print.
The five SMD ground pads over it reach ground through routed tracks: with the pours deleted the board is
still 0 unconnected.

Rails, from `gen/audit_routes.py` on the routed copper: `+5V_ATOM` drops 43 mV from D3 to the Atom at
1.05 A, everything else under 20 mV.

`fab/assembly-top.png` is the build picture: every part called out, which way round in red
(`gen/export_assembly_sheet.py`).

## What plugs in

The Atom and the GPS plug into sockets and come off; the MP1584 is soldered flat, component side up.

| Module | How | Notes |
|---|---|---|
| M5Stack AtomS3R, 0.85" IPS screen (C126) | male 1×5 + 1×4 pin headers into the Atom's bottom sockets | screen version: no proto area, so the nine header pins and the Grove port are all there is |
| MAX-M10S breakout (GOOUUU style, `MAX-M10S-00B-01`) | stock KiCad 1×5 2.54 mm socket | 13.37 × 15.62 mm; header `V G T R P` (V square = pin 1) along a 13.37 edge, row about 1.5 mm in, V about 1.2 mm from its end. u.FL and any regulator are on the back |
| D-SUN MP1584 buck, fixed 5 V | component side up, flat on the carrier, soldered through its eight corner holes | no trim pot: read 5.0 V on the bench before an Atom goes on. The R53 tree's rev C footprint did not fit real modules (photo-scaled 18.4 mm columns); this one is measured, below |

GPS socket, wired as the rig already runs it (`tools/draw_wiring.py`, `include/pins.h`):

| Socket pin | Board label | Net | Atom |
|---|---|---|---|
| 1 | V (square pad) | `+3V3` | 3V3 |
| 2 | G | `GND` | GND |
| 3 | T, module TX | `GPS_TXD` | G8 |
| 4 | R, module RX | `GPS_RXD` | G38 |
| 5 | P | `GPS_PPS` | G7 |

The board's back carries a 5-pin SOT-23 regulator (marking unreadable in the photo), the backup cell, an
LED and the u.FL, which sits at the corner opposite the header. The rig feeds V from 3V3 and that stays.
**Decided (Matt, 2026-10-01): u.FL faces up.** The header is soldered so the pins leave the module face,
and the board sits module-down. Seen from above it then looks like the back photo: V at the end of the row
away from the u.FL, the board running 14.1 mm away from the row. The carrier's silk outline is drawn that
way, and the area under the board takes nothing taller than the socket clears.

CAN is **not** a module: an SN65HVD230 on the board, the R53 carrier's block (Rs to ground through a 0R,
PESD1CAN clamp), the circuit already working on two of Matt's boards. No termination: the car terminates
both ends of its own bus, and the R53 block's not-fitted split-termination footprints were taken out
(Matt, 2026-10-01). A bench setup with no car terminates at the CAN adapter. About $0.75 of parts at LCSC prices on 2026-10-01: SN65HVD230DR C12084 $0.69, PESD1CAN C2687121
$0.04, 100 nF and 0R under $0.02. Two extended parts, so $6 of JLC loading fees per order if they
assemble it.

**PESD1CAN pinout corrected from the R53 block.** Pins 1 and 2 are the bus lines and pin 3 is the common
node (Nexperia's Table 2; UMW's sheet for C2687121 draws the same). The R53 and socketed-autosports
schematics use `D_TVS_Dual_ACA`, which puts the common node on pin 2, with GND on 2 and CANL on 3. On
those boards CANL sits on the common node and CANH is clamped only against CANL, never to ground. The bus
works, so it never showed. Here it is `D_TVS_Dual_AAC` with CANH 1, CANL 2, GND 3.

### Two builds: CAN, or CAN + K-line

Matt, 2026-10-05: CAN on every board, and K-line as an addition for the AtomS3R Ext only, both running
at once. Nine boards in ten are CAN-only with every K-line part empty. The K-line parts are marked NOT
FITTED, so `fab/bom.csv` and `fab/positions.csv` carry the CAN build only; the assembly sheet shows them
greyed and crossed, "leave empty".

| | CAN (default, any AtomS3R) | CAN + K-line (AtomS3R Ext, two wires) |
|---|---|---|
| Fit | U2 SN65HVD230, C7 100 nF, R1 0R, D4 PESD1CAN | the same, plus U3 L9637D (E-L9637D013TR, C153038), C10 100 nF 0805, R2 33k 0805 (C17633), R3 68k 0805 (C17801), R4 1k 0805 (C17513), R5 1k 1 W 2512 (C54315) |
| Leave empty | U3, C10, R2, R3, R4, R5 | nothing |
| J1 | `+12V GND CANH CANL`, `K` unused | `+12V GND CANH CANL K`, K from OBD pin 7 |
| Atom G5 / G6 | CAN RX / TX | CAN RX / TX, unchanged |
| Wires | none | the Ext's G17 proto pin to `KTX`, G21 to `KRX` (26-30 AWG) |
| Firmware | `PIN_CAN1_*` | and `PIN_KLINE_TX` 17, `PIN_KLINE_RX` 21 in `include/pins.h` |
| Parts from | `fab/bom.csv` as it stands | that, plus the six above bought loose |

The AtomS3R Ext's 5x6 proto grid sits on top of the Atom where the screen would be, and none of its GPIOs
reach the bottom header, so the L9637D talks to it through two flying leads to the `KTX` / `KRX` pads
right of the Atom. G17 and G21 sit side by side on the Ext's header; CAN2's G9-G13 and the strapping pins
G3 / G46 are left alone. `gen/audit_modules.py` checks both pins are free proto pins with a pad on the
right net.

The K-line block is the R53 K-line carrier's, on its own nets: VS on the fused, reverse-blocked `VBAT_F`,
VCC on the buck's `+5V`, K on its own screw (`K_LINE`) with R5 pulling it to `VBAT_F`, R4 pulling `KTX`
to 3V3, R2 / R3 dividing its 5 V RX down at `KRX`. Both changed from the R53 carrier's in the review of
2026-10-08, from ST's electrical characteristics table:

- TX is a TTL input, high from 2.5 V, so 3.3 V drives it. It also has its own 10-40k pull-up to VCC, 5 V, and
  `KTX` goes straight to the Ext's G17, a 3V3 pin. R4 is a 1k to 3V3, which outvotes that pull-up: `KTX`
  stays under about 3.45 V whenever G17 isn't driving it, and G17 sinks about 4 mA to pull it low. The R53
  carrier's 4.7k to 5 V would have put 5 V on G17.
- RX's high is only an internal 5-20k pull-up to 5 V. The R53 carrier's 10k / 20k loaded it to 2.0-2.9 V at
  `KRX`, under the S3's 2.48 V VIH at the weak end. R2 / R3 are 33k / 68k: 2.8-3.2 V.

The PESD1CAN covers CANH / CANL only.

The shift light is **not** on the carrier: the strip plugs into the Atom's Grove port (G2, firmware default).

## AtomS3R header

Screen up, Grove port toward you (the carrier's view): **5-pin row `3V3 G5 G6 G7 G8` on the right**
(confirmed on the part), 4-pin row `G39 G38 5V GND` on the left, level at the Grove end so G8 faces GND.
M5Stack's pin map (`C126_PinMap_01.jpg`) draws the back, so it shows the rows the other way round.

Geometry from M5Stack's shell model (`M5_Hardware/Products/C126_AtomS3R/Structures/AtomS3R.stl`): the
bottom face has a 2.95 mm slot per row, 11.07 and 13.61 mm long, both starting 2.56 mm from the Grove
edge, centred across the body, centres 15.15 mm apart. Footprint: rows **15.24 mm** (0.6") apart, Grove-end
pins **4.28 mm** from the Grove edge (`gen/make_atom_fp.py`). Calipers read 15.97 with the jaws in the end
sockets, which spans the far walls of two openings; the fit test prints 16.0 beside it.

| Pin | Net | Function |
|---|---|---|
| G5 | `CAN_RXD` | TWAI receive (`PIN_CAN1_RX`) |
| G6 | `CAN_TXD` | TWAI transmit (`PIN_CAN1_TX`) |
| G7 | `GPS_PPS` | PPS (`PIN_GPS_PPS`) |
| G8 | `GPS_TXD` | from the module's TX (`PIN_GPS_RX`) |
| G38 | `GPS_RXD` | to the module's RX (`PIN_GPS_TX`) |
| G39 | `SPARE_G39` | spare: out to terminal J4 with 3V3 and GND, and to a probe pad. A 3.3 V GPIO, nothing higher on it |
| 5V | `+5V_ATOM` | carrier 5 V in, through a Schottky |
| 3V3 | `+3V3` | powers the GPS and the CAN transceiver |
| GND | `GND` | |

`gen/audit_modules.py` reads `include/pins.h` (taking the `GPS_ON_GROVE` branch it is set to) and fails
the build if any of these disagree with the copper. `platformio.ini` sets no pin flags.

## Decisions

- **Size:** as small as the parts allow, inside JLC's 100 × 100 mm tier, with mounting holes. The
  enclosure is designed around the finished board, not the other way round. The height is the logo's.
- **Logo:** the RYAN 3D Printing & Design shield, `trackencoder/design/logo-v6.png`, the same branding as
  TrackEncoder's HUD medallion, traced to one-colour silk by `gen/make_logo_fp.py` at 30 mm wide, where
  "3D PRINTING & DESIGN" is about 1 mm tall with 0.18 mm strokes. On the back, which is otherwise empty.
- **Car:** one screw terminal, +12V / GND / CANH / CANL. Fuse, reverse-polarity and TVS reuse the R53
  carrier's harness block.
- **5 V to the Atom through a Schottky (SS34).** With a laptop on the Atom's USB on the car, the buck
  cannot push 5 V back into it. The strip draws through this path too (about 480 mA at full white,
  per `pins.h`).
- **GPS and CAN on the Atom's 3V3.** Together well under 100 mA.

## Measured (Matt's calipers, 2026-10-01)

| Part | Dimension | Value |
|---|---|---|
| MP1584 | body | 22.34 × 16.94 mm |
| MP1584 | IN row to OUT row, hole centres | 19.0 mm |
| MP1584 | across the short side, outer / inner hole centres | 14 / 9 mm read, drawn **14.04 / 8.96** so the pairs land on 2.54 |
| MP1584 | pair pitch | 2.54 mm |
| AtomS3R | header row to header row | 15.97 read with the jaws in the end sockets (see above: 15.24 used) |
| AtomS3R | pin pitch | 2.54 mm, standard 0.1" |

The R53 tree's MP1584 footprint has 15.24 / 10.16 across and 18.4 between rows: about 1.2 mm too
wide and 0.6 mm too short, which is why those boards do not quite fit. A straight-on photo of the
module, scaled by its 16.94 mm body, put the across-side centres at about 13.08 / 8.00 instead, so the
test sheet carries both.

**Gate before any footprint is final:** `python gen/make_fit_test.py` writes `docs/fit-test-1to1.pdf`.
Print it at 100 %, check the 100 mm bar with calipers, and lay each part on its drawing. The MP1584 sheet
carries both patterns; whichever one the module's holes line up with is the footprint.

## Before ordering

**Review, 2026-10-08.** Rebuilt from these sources under KiCad 10: DRC 0 violations, 0 unconnected, every module pad on its net, and every audit passes. `audit_pcb` still lists `VBAT_F` at 0.60 mm; that is the K-line branch into U3 pin 7 (the L9637's VS, milliamps, not fitted on the CAN build), at the SO-8 pad's width. The 1.5 A path from D1 to U1 is 0.90 mm.

- **F1 is now a 0.75 A, 33 V, 1812 polyfuse** (Jinrui JK-mSMD075-33, LCSC C369169), up from the 1206 0.5 A.
  The 0.5 A part holds about 0.31 A at 70 C, under the 0.39 A the board draws at 12 V with the strip
  white; 0.75 A holds about 0.47 A. Its 1.5 A trip current is what the harness-side copper now carries,
  so the `VBAT_*` nets have their own netclass, Battery, at 0.90 mm.
- **K-line values** (K-line build only, not fitted on the CAN build): R4 is 1k to 3V3, R2 / R3 are 33k / 68k.
  See [Two builds](#two-builds-can-or-can--k-line) for why.
- **Stock to check at order time**, not verified from here: SS34 C8678 (two a board) and 22 uF C12891.

- ~~The fit test~~ **Done (Matt, 2026-10-01):** printed at 100 %, the MP1584's holes line up on
  pattern A (14.04 / 8.96) and the AtomS3R's on 15.24 mm rows. Both are what the board is drawn with.
- ~~Which side of the AtomS3R the USB-C is on~~ **Settled (Matt, 2026-10-01):** neither side. It is on
  the Grove end, stacked over the Grove port, so both plugs leave the bottom edge. The enclosure needs one
  opening there for both.
- **The input clamp against the buck.** The SMCJ26A stands off at 26 V and clamps at about 42 V at its
  rated pulse current. The MP1584 is rated for 28 V in. Same pairing as the R53 carrier, which runs; a
  real load dump on an R53 alternator would still go past the buck's rating.
- **The AtomS3R antenna.** It is inside the unit and where is not established; the unit sits 2.5 mm over
  the GND pour. If it is at the far end, a pour keepout under the top 9 mm of the body costs nothing.
- **JLC's placement preview**, for the SN65HVD230 and PESD1CAN rotation corrections carried from the R53
  board, and the SS34 / SMCJ26A bands (`gen/audit_polarity.py` prints where each pin 1 should be).
- ~~Schematic layout gate~~ **Passes (2026-10-05):** `validate.py`, `audit_schematic.py` and
  `audit_sch_layout.py` all clean on the hand-drawn blocks.
- **The GPS antenna lead.** The u.FL is on the GPS board at the top right, not at an edge: an outside
  antenna's cable has to come round to the bottom wall, or the housing needs a second opening.
