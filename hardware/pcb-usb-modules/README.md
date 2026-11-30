# TrackEncoder USB carrier, modules (`trackencoder-usb-modules`)

Status: **rev A routed and exported, not ordered.** The AtomS3R carrier (`../pcb`, 68 x 64 mm) with its
12 V input and its K-line option taken out: the same plug-in modules, powered by a USB PD hub cable in the
AtomS3R's own USB-C port (Matt, 2026-11-30). It is the TrackEncoder logger sender: 25 Hz GPS, the
AtomS3R's internal BMI270 gyro at 400 Hz, and CAN, over BLE.

**58 x 47 mm**, two layers, 23 footprints of which 6 are soldered SMT parts. kicad-cli DRC at every
severity: 0 violations, 0 unconnected. Everything to review and order from is in [`order/`](order/README.md).

![top](docs/board-top.png) ![bottom](docs/board-bottom.png)

## What plugs in

| Ref | What | How |
|---|---|---|
| J2 | M5Stack AtomS3R (C126) | male 1x5 + 1x4 pin headers into the Atom's bottom sockets, screen up, Grove port and USB-C at the bottom edge. **USB-C is the board's only power input** |
| J3 | MAX-M10S breakout (GOOUUU style, `MAX-M10S-00B-01`) | 1x5 female socket, header `V G T R P`, module side down so the u.FL faces up |
| J1 | CAN harness | Xinya XY308-2.54-3P screw terminal: `CANH`, `CANL`, `GND`. No +12 V, no K-line |
| J4 | spare | the same 3-way terminal: `3V3`, `G39`, `GND` |

Soldered on the board: U1 SN65HVD230 CAN transceiver, C1 its 100 nF, R1 0R on Rs (high-speed mode), D1
PESD1CAN (CANH pin 1, CANL pin 2, GND pin 3), and C2 10 uF + C3 100 nF on 3V3 under the GPS board. No CAN
termination: the car terminates its own bus.

Bare drilled pads: `CANH`, `CANL`, `G39`, `PPS` to probe, and `5V`, `GND`, `3V3`, `GND` taps to solder to.

## Pins

| Atom pin | Net | Goes to |
|---|---|---|
| G5 | `CAN_RXD` | U1 pin 4, R (`PIN_CAN1_RX`) |
| G6 | `CAN_TXD` | U1 pin 1, D (`PIN_CAN1_TX`) |
| G7 | `GPS_PPS` | J3 `P`, and the `PPS` pad (`PIN_GPS_PPS`) |
| G8 | `GPS_TXD` | J3 `T`, the module's TX (`PIN_GPS_RX`) |
| G38 | `GPS_RXD` | J3 `R`, the module's RX (`PIN_GPS_TX`) |
| G39 | `SPARE_G39` | J4 screw 2, and the `G39` pad. A 3.3 V GPIO |
| 3V3 | `+3V3` | the Atom's regulator output: U1, J3 `V`, J4 screw 1, the `3V3` tap |
| 5V | `+5V` | USB VBUS coming **out** of the Atom: the `5V` tap and nothing else |
| GND | `GND` | |

| J1 screw (left to right, wires in from the bottom edge) | 1 `CANH` | 2 `CANL` | 3 `GND` |
|---|---|---|---|
| **J4 screw** | 1 `3V3` | 2 `G39` | 3 `GND` |
| **J3 socket pin** | 1 `V` +3V3 (square pad) | 2 `G`, 3 `T`, 4 `R` | 5 `P` |

`gen/audit_modules.py` checks every one of these on the copper, by pad position, against the parts'
own pin names and `include/pins.h`.

The `5V` pad is an output. Nothing on the board draws from it and nothing may be fed into it; a load
soldered there is limited by the USB source and by the 0.6 mm track (1 A, `gen/audit_pcb.py`).

## Layout

The AtomS3R carrier's rules, tested by `gen/audit_house_rules.py`, which is a build gate here:

| Where (top view) | What |
|---|---|
| corners | M3 holes 3.5 mm in, a 51 x 40 mm rectangle, every washer clear of the modules: the board screws in fully built |
| bottom edge | every cable: J1, the Atom's Grove / USB-C end 0.6 mm inside the edge and centred, J4 |
| left column | the four taps under the top-left hole, then U1, C1, R1, D1 and the `CANH` / `CANL` pads above J1 |
| right column | the GPS socket, its board standing below the top-right hole (5.8 mm from the hole's centre), C2 and C3 under it, the `G39` / `PPS` pads above J4 |
| top middle | title silk only: the logo is behind it |
| back | the RYAN shield, 26.5 x 28.4 mm of ink, over the Atom above its header pins, with a no-via rule area. No through-hole pad, hole or via behind it |

**Why 58 x 47 and not smaller.** The width is the bottom edge: hole, 3-way terminal, Atom, 3-way
terminal, hole, with 0.29 mm between courtyards. The height is the logo's 28.4 mm plus the Atom's
header rows below it (no through-hole pad behind the print) plus 1.85 mm above it. Both are at their
floor while the logo keeps its size; a smaller logo is the only thing that would shorten the board.
Area is 2726 mm2 against rev A's 4352, 37 % less.

## What changed from the AtomS3R carrier rev A

- **No power input.** Removed: the MP1584 buck (and its footprint, model and symbol), the 0.75 A
  polyfuse, both SS34s, the SMCJ26A, the buck's four input / output caps and the two on the Atom's 5 V
  pin, the `VBAT` probe pad, the `VBAT_*` nets and the Battery netclass, the `+5V_ATOM` back-feed
  arrangement. The Atom's 5V pin is now net `+5V` and reaches only the `5V` tap.
- **CAN only.** Removed: the L9637D, its cap and four resistors, the `KTX` / `KRX` wire pads and their
  silk.
- **J1 is 3-way** (`CANH CANL GND`) instead of 5-way.
- **Kept unchanged:** the CAN block, the Atom and GPS footprints and their pin nets, J4, the 3V3 bypass
  and bulk caps, the probe pads and taps, the logo, the netclasses (Default 0.25, Power 0.6, CAN 0.25,
  Fine 0.2) and the board rules.
- **Designators renumbered**, because the pipeline's schematic audit refuses gaps:

  | rev A | here | | rev A | here |
  |---|---|---|---|---|
  | U2 SN65HVD230 | U1 | | TP2 3V3 tap | TP1 |
  | D4 PESD1CAN | D1 | | TP3 5V tap | TP2 |
  | C7 100 nF (CAN) | C1 | | TP4, TP5 GND taps | TP3, TP4 |
  | C8 10 uF (GPS) | C2 | | TP6 CANH, TP7 CANL | TP5, TP6 |
  | C9 100 nF (GPS) | C3 | | TP8 G39, TP9 PPS | TP7, TP8 |

  R1, J1-J4, H1-H4 and LOGO1 keep their names.
- **Schematic:** J1 is drawn on the end of the CAN bus it carries; the `5V` pin of the AtomS3R symbol is
  a power output.

## Build

The pipeline is `../pcb`'s, with this board's tables. From this directory:

```
python3 gen/make_symbols.py
python3 gen/generate_schematic.py && python3 gen/tidy_sch_text.py && python3 gen/validate.py
python3 gen/build_board.py --freerouting freerouting.jar
python3 gen/export_fab.py && python3 gen/export_assembly_sheet.py
python3 gen/make_models.py && python3 gen/export_3d.py && python3 gen/collect_order.py
```

`build_board.py` ends with three gates: `verify_connected.py`, `audit_modules.py`,
`audit_house_rules.py`. The other audits run by hand under KiCad's Python: `audit_pcb`, `audit_routes`,
`audit_polarity`, `audit_mechanical`, `audit_paste`; and `audit_schematic`, `audit_sch_layout` under any
Python.

On hermes (Linux, KiCad 10.0.8 AppImage) three things differ from the Windows laptop, all handled in the
scripts:

- KiCad's Python is `~/.local/bin/kicad-python`; the stock symbols are per-symbol `.kicad_symdir`
  folders, which `generate_schematic.py` now reads.
- KiCad's Python has no numpy. `maze_route.py` and `tidy_silk.py` take a directory holding one built for
  Python 3.11 from `KICAD_PY_EXTRA`, and default to `~/Applications/kicad-py311-extra` (installed
  2026-11-30 with `pip install --target`, numpy 2.2.6).
- Freerouting 1.9 needs a JRE with AWT and a display. hermes has only `openjdk-17-jre-headless`, so
  `build_board.py` takes the `java` to use from `FREEROUTING_JAVA` and runs it under `xvfb-run`. It
  defaults to the full JRE unpacked at `~/Applications/java17-desktop/java-17-openjdk-amd64`, so no
  variable is needed on hermes. The jar is `~/Applications/freerouting-1.9.0.jar`.

Changed from `../pcb/gen`: `audit_modules.py` (MP1584, L9637D and flying-lead checks out; the two
terminals and the `+5V` fan-out in), `audit_pcb.py` / `audit_routes.py` / `audit_polarity.py` (tables),
`export_assembly_sheet.py`, `export_3d.py`, `make_models.py`, `export_order.py`, `collect_order.py`
(also writes `docs/schematic.pdf`). New: `audit_house_rules.py`. Deleted: `make_mp1584_fp.py`,
`route_bucks.py`, `make_fit_test.py`. Not run and not adapted, inherited from the R53 tree:
`check_stock.py`, `verify_cart.py`, `export_us_order.py`, `learn_moq.py`, `export_assembly_bom.py`,
`export_pinscope_bom.py`, `export_centroid.py`.

## Checked (2026-11-30, built from the tables on hermes)

| Check | Result |
|---|---|
| `gen/validate.py` (loads in KiCad, ERC, netlist compared node for node) | passes: 12 nets, 23 components |
| kicad-cli ERC, every severity | 0 errors. 60 warnings, all `lib_symbol_issues` (40) and `footprint_link_issues` (20): this machine's KiCad has no global library table, the same ones `validate.py` waives |
| kicad-cli DRC, every severity | 0 violations, 0 unconnected |
| the same with both ground pours deleted | 0 unconnected (two `via_dangling` warnings: stitching vias with no pour left to reach) |
| `gen/verify_connected.py` | 0 violations, 0 unconnected |
| `gen/audit_modules.py` | 0 of 37 checks failed: every Atom, GPS, terminal, SN65HVD230 and PESD1CAN pad on its net, the firmware's five pins, `+5V` on J2 pin 8 and TP2 only |
| `gen/audit_house_rules.py` | 0 failures. Closest washer to a body 0.27 mm (H4 to J4); GPS board 2.34 mm from H3's washer; 0 of 6 vias behind the logo; 6 SMT parts, none on the back |
| `gen/audit_pcb.py` | nothing flagged. `+5V` 1.00 A and `+3V3` 0.20 A on 0.60 mm (good for 1.12 A); 38 drilled holes, none closer than 0.25 mm. It lists as open the Atom's antenna position, and three bounding-box overlaps that are by design (C2 and C3 under the GPS board, the logo behind the Atom) |
| `gen/audit_routes.py` | nothing flagged. `+5V` 31 mV at 1 A to the tap, `+3V3` under 1 mV to the GPS and to U1. On-board CAN stubs 28.6 mm (CANH), 23.7 mm (CANL) |
| `gen/audit_polarity.py` | 0 checks failed; two parts have an orientation, U1 and D1 |
| `gen/audit_mechanical.py` | 0 failures, 0 warnings |
| `gen/audit_paste.py` | 0 failures, 0 warnings: 19 apertures, smallest area ratio 1.85 |
| `gen/audit_schematic.py`, `gen/audit_sch_layout.py` | 0 text clashes, 0 of 18 symbols unwired; clean |

Copper: 116 track segments, 6 vias (all ground stitching, 0.6 / 0.4 mm as on rev A). `+5V` and `+3V3`
0.60 mm, signals and CAN 0.25 mm, ground 0.60 mm with 0.30 mm pad escapes. The board rules in the
`.kicad_pro` are identical to rev A's; the Battery netclass is gone.

## Not verified

- **No board has been made.** Everything above is the CAD checking itself.
- **Powering through the Atom.** That a USB PD hub cable in the Atom's USB-C runs the Atom, the GPS and
  the transceiver together has not been measured. The 3V3 loads are about 25 mA (GPS tracking) and
  17 mA (SN65HVD230, dominant), from datasheets, on the Atom's own regulator.
- **5 V on the Atom's 5V pin with USB in.** Taken from the brief for this board (Matt, 2026-11-30); not
  measured, and whether anything sits between VBUS and the pin is not established.
- **XY308-2.54-3P has no LCSC number here** (J1, J4). jlcsearch lists the 4-way to 7-way of the family
  and not the 3-way; `fab/order-elsewhere.csv` says to search for it. Its footprint is KiCad's stock one
  and no part has been laid on it.
- **Fit.** The AtomS3R rows (15.24 mm) and its outline were checked on rev A's 1:1 print on 2026-10-01
  and the footprint is unchanged. The GPS socket's position against the top-right hole and the right
  edge (board outline 1.55 mm inside the edge) is from the footprint's drawn outline, not from a part.
- **JLC placement rotations** for U1 and D1 (`fab/positions.csv` applies the pipeline's SOIC / SOT-23
  corrections: both come out at 180). Check their preview before paying for assembly.
- **The AtomS3R's antenna** position inside the unit is still not established; it sits 2.5 mm over the
  ground pour, as on rev A.
- **The GPS antenna lead:** the u.FL is at the top right, not at an edge.
- **Stock and prices** of the five LCSC parts were not checked.
- KiCad's schematic-parity check (not part of the pipeline) lists 66 warnings, the same kinds it lists
  for rev A: library nicknames, fields, BOM flags, the `/` KiCad puts before a labelled net's name, and
  the unconnected Vref pin's automatic net name. `validate.py` compares the netlists node for node and
  passes.
