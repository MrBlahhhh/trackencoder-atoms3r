# AtomS3R carrier rev A: order package

Everything to review and send for this board, in one folder. Rev A has never been ordered; the
silkscreen reads `rev A  2026`.

## Assembly sheet

Every part called out, which way round in red. The grey parts are the K-line option: leave them empty on
the CAN build.

![Assembly sheet](assembly-top.png)

## Renders, modules on

The CAN build: the K-line option's pads are empty. The AtomS3R is M5Stack's own shell model; the MP1584, GPS and terminals are boxes at their measured
sizes (`gen/make_models.py`). The MP1584 lies flat, component side up, inductor at the OUT end: it is
fixed 5 V with no trim pot, so read 5.0 V on the bench before an Atom goes on.

![Top](board-top.png)

![Iso](board-iso.png)

![Bottom](board-bottom.png)

## Two builds

CAN on every board; K-line added for an AtomS3R Ext only, both running at once (Matt, 2026-10-05). The
BOM and placement file here are the CAN build.

| | CAN (default, any AtomS3R) | CAN + K-line (AtomS3R Ext) |
|---|---|---|
| Fit | U2 SN65HVD230, C7, R1, D4 | the same, plus U3 L9637D (C153038), C10 100 nF, R2 33k (C17633), R3 68k (C17801), R4 1k (C17513), all 0805, R5 1k 1 W 2512 (C54315) |
| Leave empty | U3, C10, R2, R3, R4, R5 | nothing |
| J1 | `+12V GND CANH CANL`, `K` unused | `+12V GND CANH CANL K` |
| Wires | none | Ext proto G17 to `KTX`, G21 to `KRX` |

For a K-line board, buy U3 and its five parts loose on top of this order. J1 is a Xinya XY308-2.54-5P
(LCSC C915914).

## Files

| File | What |
|---|---|
| [`atoms3r-carrier-gerbers.zip`](atoms3r-carrier-gerbers.zip) | Gerbers and Excellon drills, the upload for the PCB order |
| [`atoms3r-carrier.stl`](atoms3r-carrier.stl) | The CAN build with every fitted part on, for the housing (the K-line parts are under 2 mm and inside the same outline). mm, origin at the board's top-left corner, X right, Y negative down the board, Z 0 at the board's underside. 68.0 x 64.0 mm, 17.0 mm to the top of the Atom, 6.6 mm to the top of the MP1584's inductor |
| [`bom.csv`](bom.csv) | JLC assembly BOM, SMD parts |
| [`positions.csv`](positions.csv) | JLC placement file, with the SN65HVD230 and PESD1CAN rotation corrections |
| [`assembly-top.png`](assembly-top.png) | The assembly sheet above |

The board: 68.0 x 64.0 mm, 2 layers, 1.6 mm, M3 holes in all four corners. 1 oz copper carries every
rail (`gen/audit_pcb.py`); the 5 V paths are the closest, 1.05 A needed on tracks good for 1.12 A.

## Checked for this package (2026-10-05)

- Every cable leaves the bottom edge: J1 (`+12V GND CANH CANL K`) and J4 (`3V3 G39 GND`) with their wire
  entries facing it, and the Atom's Grove port and USB-C on the same end, between them.
- K-line as an Ext-only addition (2026-10-05): rebuilt from `gen/` with KiCad 10, every part placed and
  routed again. 43 footprints; the six K-line parts are NOT FITTED, so `bom.csv` and `positions.csv` list
  the same 16 parts as before. 68 x 64 mm (was 66) for the 5-way J1; every connector on the bottom edge.
- kicad-cli DRC at every severity: 0 violations, 0 unconnected; with the pours deleted, still 0
  unconnected. Schematic parity: only library-name and field differences, no net or footprint.
- `verify_connected`, `audit_modules` (every module pad against the part and `include/pins.h`, and the K-line's Ext proto pins),
  `audit_polarity`, `audit_pcb`, `audit_routes`, `audit_paste`, `audit_mechanical`, `validate`,
  `audit_schematic`, `audit_sch_layout`: all pass.
- MP1584 pattern A (14.04 / 8.96 mm across, 19.0 mm IN to OUT) and the Atom's 15.24 mm rows passed the
  1:1 print fit test on 2026-10-01.

## Before ordering

- **The GPS antenna lead.** The u.FL is on the GPS board at the top right, not at an edge. An antenna
  inside the housing needs nothing; one outside needs its cable brought round to the bottom wall, or a
  second opening.
- **The AtomS3R's antenna** sits somewhere inside the unit, 2.5 mm over the ground pour, and where is not
  established. A pour keepout under the far end of the Atom costs nothing if it turns out to be there.
- **Input clamp against the buck:** the SMCJ26A clamps at about 42 V and the MP1584 is rated 28 V in.
  Same as the R53 carrier, which runs; a severe load dump would still go past the buck.
- **If JLC assembles:** check their placement preview for the SN65HVD230 and PESD1CAN rotations and the
  SS34 / SMCJ26A bands. A parts list for building them yourself is
  `python gen/export_order.py --boards N`.

Regenerate this folder: `python gen/make_models.py`, `python gen/export_3d.py`,
`python gen/collect_order.py`.
