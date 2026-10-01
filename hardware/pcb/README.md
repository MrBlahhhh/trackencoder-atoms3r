# AtomS3R carrier — PCB

Status: **design not started.** The pipeline in `gen/` is a copy of the R53 K-line + CAN carrier's
(`R53_Mini_Kline_Canbus_Logger_Shiftlight/hardware/pcb`, 2026-10-01), byte-identical, with its gates
intact: the transistor pinout table, the connectivity gate at the end of `build_board.py`, plane
stripping in `export_dsn.py`, and the numeric KiCad finder. `generate_schematic.py`, `generate_pcb.py`,
the footprint makers and `symbols/R53.kicad_sym` still describe the R53 board and get replaced here.

## What plugs in

Modular: every module sits in sockets or on header pins, nothing soldered flat.

| Module | How | Notes |
|---|---|---|
| M5Stack AtomS3R, 0.85" IPS screen (C126) | male 1×5 + 1×4 pin headers into the Atom's bottom sockets | screen version: no proto area, so the nine header pins and the Grove port are all there is |
| MAX-M10S breakout (GOOUUU style, `MAX-M10S-00B-01`) | stock KiCad 1×5 2.54 mm socket | 13.37 × 15.62 mm; header `V G T R P` (V square = pin 1) along a 13.37 edge, row about 1.5 mm in, V about 1.2 mm from its end. u.FL and any regulator are on the back |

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
and the board sits module-down. Seen from above it then looks like the back photo: V at the left end of
the row, the board running 14.1 mm away from the row, the u.FL at the far right corner. The carrier's silk
outline is drawn that way, and the area under the board takes nothing taller than the socket clears.

CAN is **not** a module: an SN65HVD230 on the board, the R53 carrier's block unchanged (Rs to ground
through a 0R, PESD1CAN clamp, split termination footprints not fitted), the circuit already working on
two of Matt's boards. About $0.75 of parts at LCSC prices on 2026-10-01: SN65HVD230DR C12084 $0.69,
PESD1CAN C2687121 $0.04, 100 nF and 0R under $0.02. Two extended parts, so $6 of JLC loading fees per
order if they assemble it.
| MP1584 adjustable buck | through-hole | **the R53 tree's footprint does not fit real modules**: its 18.4 mm column pitch was photo-scaled. Measured before this board uses one |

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
| G39 | `SPARE_G39` | spare, on a labelled pad |
| 5V | `+5V_ATOM` | carrier 5 V in, through a Schottky |
| 3V3 | `+3V3` | powers the GPS and CAN modules |
| GND | `GND` | |

Cross-check against `include/pins.h` and any `-D` pin flags in `platformio.ini` before routing.

## Decisions

- **Size:** as small as the parts allow, inside JLC's 100 × 100 mm tier, with mounting holes. The
  enclosure is designed around the finished board, not the other way round.
- **Logo on the silkscreen:** the RYAN 3D Printing & Design shield, `trackencoder/design/logo-v6.png`,
  the same branding as TrackEncoder's HUD medallion. Traced to one-colour silk; the fine
  "3D PRINTING & DESIGN" line needs the logo about 20 mm wide or more to stay legible.

- **Car:** one screw terminal, +12V / GND / CANH / CANL. Fuse, reverse-polarity and TVS reuse the R53
  carrier's harness block.
- **5 V to the Atom through a Schottky (2 A).** With a laptop on the Atom's USB on the car, the buck
  cannot push 5 V back into it. The strip draws through this path too (about 480 mA at full white,
  per `pins.h`).
- **GPS and CAN modules on the Atom's 3V3.** Together well under 100 mA.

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

## Waiting on measurements

- The fit test, printed and checked, for the MP1584 and the AtomS3R.
