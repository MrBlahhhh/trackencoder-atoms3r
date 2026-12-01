# TrackEncoder USB carrier, modules (`trackencoder-usb-modules`)

Status: **rev B routed and exported, not ordered.** The plug-in module board made as small as it goes
(Matt, 2026-11-30), for a printed case that locates it on pegs and clamps it. An M5Stack AtomS3R and a
MAX-M10S GPS breakout plug in; a CAN transceiver is on the board; power comes through the AtomS3R's own
USB-C. It is the TrackEncoder logger sender: 25 Hz GPS, the AtomS3R's internal BMI270 gyro at 400 Hz, and
CAN, over BLE.

**39.0 x 31.7 mm**, two layers, 20 footprints of which 6 are soldered SMT parts. Rev A was 58 x 47 mm:
this is 45 % of its area. kicad-cli DRC at every severity: 0 violations, 0 unconnected. Everything to
order from is in [`order/`](order/README.md); everything the case is drawn from is in [`mech/`](mech/).

![top](docs/board-top.png) ![bottom](docs/board-bottom.png)

## What plugs in

| Ref | What | How |
|---|---|---|
| J2 | M5Stack AtomS3R (C126) | male 1x5 + 1x4 pin headers into the Atom's bottom sockets, screen up, Grove port and USB-C 0.6 mm inside the cable edge. **USB-C is the board's only power input** |
| J3 | MAX-M10S breakout (GOOUUU style, `MAX-M10S-00B-01`) | 1x5 female socket, header `V G T R P`, module side down so the u.FL faces up. It stands over the six SMT parts |
| J1 | CAN harness | Xinya XY308-2.54-3P screw terminal on the cable edge: `CANH`, `CANL`, `GND` |

Soldered on the board, all under the GPS board: U1 SN65HVD230 CAN transceiver, C1 its 100 nF, R1 0R on
Rs (high-speed mode), D1 PESD1CAN (CANH pin 1, CANL pin 2, GND pin 3), and C2 10 uF + C3 100 nF on 3V3
for the GPS. No CAN termination: the car terminates its own bus.

Bare drilled pads (1.5 mm, 0.7 mm drill), each with its name beside it: `5V`, `3V3`, `GND`, `G39`,
`PPS`, `CANH`, `CANL`. `3V3`, `G39` and `GND` are what is left of rev A's spare terminal J4.

## Pins

| Atom pin | Net | Goes to |
|---|---|---|
| G5 | `CAN_RXD` | U1 pin 4, R (`PIN_CAN1_RX`) |
| G6 | `CAN_TXD` | U1 pin 1, D (`PIN_CAN1_TX`) |
| G7 | `GPS_PPS` | J3 `P`, and the `PPS` pad (`PIN_GPS_PPS`) |
| G8 | `GPS_TXD` | J3 `T`, the module's TX (`PIN_GPS_RX`) |
| G38 | `GPS_RXD` | J3 `R`, the module's RX (`PIN_GPS_TX`) |
| G39 | `SPARE_G39` | the `G39` pad. A 3.3 V GPIO |
| 3V3 | `+3V3` | the Atom's regulator output: U1, J3 `V`, the `3V3` pad |
| 5V | `+5V` | USB VBUS coming **out** of the Atom: the `5V` pad and nothing else |
| GND | `GND` | |

J1, screws left to right with the cable edge toward you: 1 `CANH`, 2 `CANL`, 3 `GND`. J3: 1 `V` +3V3
(square pad, at the right), 2 `G`, 3 `T`, 4 `R`, 5 `P`. `gen/audit_modules.py` checks every one of these
on the copper, by pad position, against the parts' own pin names and `include/pins.h`.

The `5V` pad is an output. Nothing on the board draws from it and nothing may be fed into it.

## Layout

Top view, cable edge at the bottom. Coordinates in mm from the top-left corner, x right, y down.

| Where | What | Position |
|---|---|---|
| bottom-left | AtomS3R, body 24 x 24 | x 0.40..24.40, y 7.10..31.10; Grove / USB-C face 0.6 mm inside the bottom edge |
| bottom, right of the Atom | J1 CAN terminal | pins at x 26.97 / 29.51 / 32.05, y 27.2; wire-entry face 1.1 mm inside the bottom edge |
| right, above J1 | J3 GPS socket | pins y 14.72, x 27.01 (`P`) .. 37.17 (`V`); the GPS board x 25.20..38.57, y 0.60..16.22, 11 mm up |
| under the GPS board | C1 (26.37, 6.2), U1 (31.13, 6.2), D1 (36.61, 7.3), R1 (35.0, 2.0), C2 (30.5, 11.2), C3 (35.9, 11.4) | |
| top strip, above the Atom | `5V` (9.0, 2.5), `3V3` (12.5, 2.5), `GND` (16.0, 2.5), `G39` (8.0, 5.5), `PPS` (13.2, 5.5) | |
| bottom-right corner | `CANH` (36.6, 25.8), `CANL` (36.6, 29.4) | |
| holes, 3.2 mm | H1 (3.30, 3.25), H2 (21.70, 3.25), H3 (35.70, 20.05) | a 6.5 mm circle clear on both faces round each |
| back | the RYAN shield, 12.5 x 13.4 mm, between the Atom's header rows | x 6.15..18.65, y 15.03..28.45 |

**Clearances.** The GPS board's underside is 11.0 mm above the carrier (8.5 mm socket + its own 2.5 mm
header plastic); the MAX-M10S module hangs 2.4 mm under it, so 8.6 mm. The tallest part below is C2, a
1206 at 1.8 mm: **6.8 mm clear**. Nothing is placed under the Atom, which sits 2.5 mm up on its header
plastic. The GPS board is 0.8 mm from the Atom's body, side by side. The u.FL is at (27.73, 2.04),
facing up, 13.25 mm above the board; the pigtail leaves over the **top** edge, 2 mm away.

**What sets the size.**
- Width 39.0 = the Atom's courtyard (24.54) + the GPS board beside it (13.37) + 0.8 mm between the
  Atom's body and that board + 0.13 and 0.43 mm to the edges.
- Height 31.7 = the Atom (0.6 mm inset + its 24.55 mm courtyard) + one hole above it. The stock M3
  footprint's 6.94 mm courtyard has to clear the Atom's; the 6.5 mm keep-clear circle starts at the
  top edge.

**Three holes, not four.** A fourth has nowhere to go without growing the board: the only free patch,
right of the terminal, is 4.9 mm wide. The three span 83 % of the width and 53 % of the height; H2 is
8.4 mm off the line through the other two. They cannot bracket the Atom, which fills the bottom-left:
its screen (which is its button) is centred 9.9 mm outside the H1-H3 line. The back of the board under
the Atom carries only header pins and the logo, so a rib from the case floor there takes the press;
`mech/board-mech.json` says so under `support`.

### Arrangements tried

| | Size | Area | Result |
|---|---|---|---|
| **GPS beside the Atom, terminal under the GPS column** (built) | 39.0 x 31.7 | 1236 mm2 | routed, every check passes |
| Terminal beside the Atom, GPS above the Atom (`TE_LAYOUT=stack`) | 34.5 x 41.7 | 1439 mm2 | placed and routed in a scratch copy: 0 unconnected, 0 DRC errors, one silk warning left unfixed. 16 % bigger |
| GPS turned 90 beside the Atom | 41 x 31.7 | about 1300 mm2 | worked out on paper only: the GPS board's long side adds 2 mm of width and saves no height, because a hole above the Atom still sets it |
| GPS turned 90 above the Atom | 34.5 x 39.5 | about 1360 mm2 | paper only |

Rev A, for scale: 58 x 47 = 2726 mm2.

## What changed from rev A (58 x 47, commit b06ee20)

- **J4, the spare terminal, is gone.** Its three signals stay as the `3V3`, `GND` and `G39` pads.
- **The Atom is in the corner**, not centred; J1 is beside it on the same edge.
- **The GPS board stands over the SMT parts.** Its socket moved to the right column; its footprint's
  `module side down` text went from silk to F.Fab, because silk across the pads under it is clipped at
  the fab. Pads and outline are unchanged.
- **Three 3.2 mm holes** placed for a pegged, clamped case, each with a 6.5 mm circle clear on both
  faces, instead of four at 3.5 mm from the corners.
- **The logo is scaled to 12.5 mm** (`gen/make_logo_small.py`, x0.4726 of the traced one) and sits
  between the Atom's header rows. Its small lettering will not print legibly at that size.
- **Drilled pads:** one `GND` instead of two, and the three rail pads are the 1.5 mm probe size.
- **Corner radius 1.0 mm** (was 3.0), so the GPS board's corner does not overhang the outline.
- **Designators:** TP1 `3V3`, TP2 `5V`, TP3 `GND`, TP4 `CANH`, TP5 `CANL`, TP6 `G39`, TP7 `PPS`; H1-H3;
  the rest as rev A of this board.
- Unchanged: the CAN block, the modules and their pin nets, power through the Atom's USB-C only, the
  netclasses and the board rules.

## Mechanical outputs for the case: `mech/`

| File | What |
|---|---|
| [`mech/board-mech.json`](mech/board-mech.json) | Every dimension the case needs in the board's frame (origin top-left corner, x right, y down, z up from the board's top face), each block saying whether its numbers are measured, from the footprint, from M5Stack's shell model, from a datasheet, or an estimate |
| `mech/trackencoder-usb-modules.step` | The populated board: 18 solids, the board plus box models at their real heights |
| `mech/trackencoder-usb-modules.stl` | The same solids as a mesh |

The STEP and STL are **box models** from `gen/mech_data.py`: this KiCad install ships no 3D models and
none exists for the Atom, the GPS breakout or the Xinya terminal. The Atom is a plain 24 x 24 x 12.9 mm
block on its header strips, with square corners and no openings cut; its USB-C, Grove and screen
openings are in the JSON. Their frame is KiCad's: y negated, z = 0 at the board's underside.
`stl/` and `order/` keep the version with M5Stack's shell mesh (`gen/export_3d.py`).

## Build

The pipeline is `../pcb`'s, with this board's tables. From this directory:

```
python3 gen/make_symbols.py && python3 gen/make_logo_small.py && python3 gen/make_gps_fp.py
python3 gen/generate_schematic.py && python3 gen/tidy_sch_text.py && python3 gen/validate.py
python3 gen/build_board.py --freerouting freerouting.jar
python3 gen/export_fab.py && python3 gen/export_assembly_sheet.py
python3 gen/make_models.py && python3 gen/export_3d.py && python3 gen/export_mech.py
python3 gen/collect_order.py
```

`build_board.py` ends with three gates: `verify_connected.py`, `audit_modules.py`,
`audit_house_rules.py`. The other audits run by hand under KiCad's Python: `audit_pcb`, `audit_routes`,
`audit_polarity`, `audit_mechanical`, `audit_paste`; and `audit_schematic`, `audit_sch_layout` under any
Python. On hermes (Linux, KiCad 10.0.8 AppImage) KiCad's Python is `~/.local/bin/kicad-python`; the
scripts find the full JRE in `~/Applications/java17-desktop` and numpy in `~/Applications/kicad-py311-extra`
by themselves.

New or changed for rev B: `generate_pcb.py` (placement; `TE_LAYOUT=stack` builds the other
arrangement), `audit_house_rules.py` (rewritten for the rules above), `audit_modules.py` (J4 out, the
seven drilled pads and their labels in), `mech_data.py` and `export_mech.py` (new), `make_logo_small.py`
(new), `make_gps_fp.py` (one text to F.Fab), `tidy_silk.py` (U1's name inside its outline),
`export_assembly_sheet.py`, `export_order.py`. Not run and not adapted, inherited from the R53 tree:
`check_stock.py`, `verify_cart.py`, `export_us_order.py`, `learn_moq.py`, `export_assembly_bom.py`,
`export_pinscope_bom.py`, `export_centroid.py`.

## Checked (2026-11-30, built from the tables on hermes)

| Check | Result |
|---|---|
| `gen/validate.py` (loads in KiCad, ERC, netlist compared node for node) | passes: 12 nets, 20 components |
| kicad-cli ERC, every severity | 0 errors. 52 warnings, all `lib_symbol_issues` (35) and `footprint_link_issues` (17): this machine's KiCad has no global library table, the same ones `validate.py` waives |
| kicad-cli DRC, every severity | 0 violations, 0 unconnected |
| the same with both ground pours deleted | 0 unconnected (one `via_dangling` warning: a stitching via with no pour left to reach) |
| `gen/verify_connected.py` | 0 violations, 0 unconnected |
| `gen/audit_modules.py` | 0 of 41 checks failed: every Atom, GPS, terminal, SN65HVD230 and PESD1CAN pad on its net, the firmware's five pins, `+5V` on J2 pin 8 and TP2 only, and the seven drilled pads each on its net with its name beside it |
| `gen/audit_house_rules.py` | 0 failures of 29 checks. Hole keep-clear circles: nearest thing 0.34 mm outside H1's (the `G39` pad's courtyard), 0.25 mm outside H2's (the GPS board), 0.41 mm outside H3's (the GPS socket); 0 of 9 vias in a circle or behind the logo; 6.80 mm under the GPS board; nothing under the Atom |
| `gen/audit_pcb.py` | nothing flagged. `+5V` 1.00 A and `+3V3` 0.20 A on 0.60 mm (good for 1.12 A); C1 2.4 mm from U1 pin 3; 36 drilled holes, none closer than 0.25 mm. It lists as open the Atom's antenna position, and nine bounding-box overlaps that are by design (the six parts under the GPS board, the logo behind the Atom, and two hole courtyards it tests as squares) |
| `gen/audit_routes.py` | nothing flagged. `+5V` 19 mV at 1 A to the pad, `+3V3` under 1 mV to the GPS and to U1. On-board CAN copper 42.3 mm (CANH), 35.1 mm (CANL), pads included: longer than rev A's 29 / 24, because the transceiver is now behind the GPS socket from its terminal |
| `gen/audit_polarity.py` | 0 checks failed; two parts have an orientation, U1 and D1 |
| `gen/audit_mechanical.py` | 0 failures, 0 warnings |
| `gen/audit_paste.py` | 0 failures, 0 warnings: 19 apertures, smallest area ratio 1.85 |
| `gen/audit_schematic.py`, `gen/audit_sch_layout.py` | 0 text clashes, 0 of 16 symbols unwired; clean |

Copper: 98 track segments, 9 vias (6 ground stitching at 0.6 / 0.4 mm, 3 signal at 0.6 / 0.3). `+5V` and
`+3V3` 0.60 mm, signals and CAN 0.25 mm, ground 0.60 mm with 0.30 mm pad escapes. The board rules in
the `.kicad_pro` are rev A's.

## Not verified

- **No board has been made.** Everything above is the CAD checking itself.
- **Heights are not measured on parts.** The 8.5 mm socket and 2.5 mm header plastic are standard
  values; the GPS board's thickness (1.0 mm), what stands on its upper side, the terminal's wire-entry
  height (2.5 mm) and screw positions, and the pin lengths under the board are estimates.
  `mech/board-mech.json` marks each. Measure the Atom's ports and the terminal before cutting openings.
- **The Atom's USB-C and Grove openings** are the cut-outs in M5Stack's shell model, not measured on a
  unit; which cut-out is which port rests on the USB-C being stacked over the Grove (Matt, 2026-10-01).
- **The GPS board's position on its socket** (row 1.5 mm from its edge, V 1.4 mm from its side) is from
  photos, two of which disagreed by 0.3 mm. It sets the 0.8 mm gap to the Atom and the 0.25 mm between
  H2's keep-clear circle and the GPS board.
- **Soldering order.** The six SMT parts are under the GPS board, inside the socket's reach: they go
  on first. With the socket fitted and the GPS unplugged they can still be reworked.
- **Powering through the Atom.** That a USB PD hub cable in the Atom's USB-C runs the Atom, the GPS and
  the transceiver together has not been measured. The 3V3 loads are about 25 mA (GPS tracking) and
  17 mA (SN65HVD230, dominant), from datasheets.
- **5 V on the Atom's 5V pin with USB in.** Taken from the brief (Matt, 2026-11-30); not measured.
- **J1 is LCSC C557686** (Ningbo Xinlaiya XY308-2.54-3P), found on JLC's own parts search on 2026-12-01
  with 5,205 in stock at $0.38. jlcsearch had listed only the 4-way to 7-way. The footprint is KiCad's own
  XY308-2.54-3P (1.2 mm drills).
- **JLC placement rotations** for U1 and D1 (`fab/positions.csv` applies the pipeline's SOIC / SOT-23
  corrections). Check their preview before paying for assembly.
- **The AtomS3R's antenna** position inside the unit is not established; it sits 2.5 mm over the
  ground pour, and now beside the GPS board.
- **The logo at 12.5 mm**: the shield, the R and RYAN should print; "3D PRINTING & DESIGN" is about
  0.4 mm tall and will fill in.
- **Stock and prices**, live from JLC on 2026-12-01, for 5 boards: SN65HVD230DR C12084 127,644 at $0.57;
  PESD1CAN C2687121 90,793 at $0.04; C49678, C13585 and C17477 are basic parts with millions. All five
  cover the order many times over.
- KiCad's schematic-parity check (not part of the pipeline) lists only bookkeeping differences, as for
  rev A: library nicknames, fields, BOM flags, the `/` before a labelled net's name, and the unconnected
  Vref pin's automatic net name. `validate.py` compares the netlists node for node and passes.
