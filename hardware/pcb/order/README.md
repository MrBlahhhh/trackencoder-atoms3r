# AtomS3R carrier rev A: order package

Everything to review and send for this board, in one folder. Rev A has never been ordered; the
silkscreen reads `rev A  2026`.

## Assembly sheet

Every part called out, which way round in red.

![Assembly sheet](assembly-top.png)

## Renders, modules on

The AtomS3R is M5Stack's own shell model; the MP1584, GPS and terminals are boxes at their measured
sizes (`gen/make_models.py`). The MP1584 lies flat, component side up, inductor at the OUT end: it is
fixed 5 V with no trim pot, so read 5.0 V on the bench before an Atom goes on.

![Top](board-top.png)

![Iso](board-iso.png)

![Bottom](board-bottom.png)

## Files

| File | What |
|---|---|
| [`atoms3r-carrier-gerbers.zip`](atoms3r-carrier-gerbers.zip) | Gerbers and Excellon drills, the upload for the PCB order |
| [`atoms3r-carrier.stl`](atoms3r-carrier.stl) | The board with every part on, for the housing. mm, origin at the board's top-left corner, X right, Y negative down the board, Z 0 at the board's underside. 66.0 x 64.0 mm, 17.0 mm to the top of the Atom, 6.6 mm to the top of the MP1584's inductor |
| [`bom.csv`](bom.csv) | JLC assembly BOM, SMD parts |
| [`positions.csv`](positions.csv) | JLC placement file, with the SN65HVD230 and PESD1CAN rotation corrections |
| [`assembly-top.png`](assembly-top.png) | The assembly sheet above |

The board: 66.0 x 64.0 mm, 2 layers, 1.6 mm, M3 holes in all four corners. 1 oz copper carries every
rail (`gen/audit_pcb.py`); the 5 V paths are the closest, 1.05 A needed on tracks good for 1.12 A.

## Checked for this package (2026-10-05)

- Every cable leaves the bottom edge: J1 (`+12V GND CANH CANL`) and J4 (`3V3 G39 GND`) with their wire
  entries facing it, and the Atom's Grove port and USB-C on the same end, between them.
- Rebuilt from `gen/` with KiCad 10: same schematic, same placement of all 35 footprints. Only the
  autorouter's tracks differed, so the committed, audited routing is what is here.
- kicad-cli DRC at every severity: 0 violations, 0 unconnected; with the pours deleted, still 0
  unconnected. The gerbers in the zip re-plot identical from the committed board.
- `verify_connected`, `audit_modules` (every module pad against the part and `include/pins.h`),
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
