# TrackEncoder USB carrier, modules, rev B: order package

Everything to review and send for this board, in one folder. Rev B has never been ordered; the
silkscreen reads `rev B  2026`. The board has no power input: a USB PD hub cable goes into the
AtomS3R's own USB-C.

## Assembly sheet

Every part called out, which way round in red. The six SMT parts are under the GPS board: they go on
before its socket.

![Assembly sheet](assembly-top.png)

## Renders, modules on

The AtomS3R is M5Stack's own shell model; the GPS and the terminal are boxes at their sizes
(`gen/make_models.py`).

![Top](board-top.png)

![Iso](board-iso.png)

![Bottom](board-bottom.png)

## Files

| File | What |
|---|---|
| [`trackencoder-usb-modules-gerbers.zip`](trackencoder-usb-modules-gerbers.zip) | Gerbers and Excellon drills (PTH and NPTH), the upload for the PCB order |
| [`bom.csv`](bom.csv) | JLC assembly BOM, the six SMT parts on five lines |
| [`positions.csv`](positions.csv) | JLC placement file, with the SN65HVD230 and PESD1CAN rotation corrections |
| [`assembly-top.png`](assembly-top.png) | The assembly sheet above |
| [`schematic.pdf`](schematic.pdf) | The schematic, one A3 page |
| [`trackencoder-usb-modules.stl`](trackencoder-usb-modules.stl) | The populated board with M5Stack's Atom shell. mm, origin at the board's top-left corner, X right, Y negative down the board, Z 0 at the board's underside |

For the case, use [`../mech/`](../mech/): `board-mech.json` (every dimension, with its source) and the
box-model STEP and STL.

The board: 39.0 x 31.7 mm, 2 layers, 1.6 mm, 1.0 mm corner radius, three 3.2 mm unplated holes.

## Parts, per board

Assembled by JLC (or reflowed by hand), from `bom.csv`:

| Qty | Ref | Part | LCSC |
|---|---|---|---|
| 1 | U1 | SN65HVD230DR, SOIC-8 | C12084 |
| 1 | D1 | PESD1CAN, SOT-23 | C2687121 |
| 1 | R1 | 0R 0805 | C17477 |
| 2 | C1 C3 | 100 nF 0805 | C49678 |
| 1 | C2 | 10 uF 1206 | C13585 |

Fitted by hand, from `../fab/order-elsewhere.csv`:

| Qty | Ref | Part | LCSC |
|---|---|---|---|
| 1 | J1 | Xinya XY308-2.54-3P screw terminal, 3-way, 2.54 mm | C557686 |
| 1 | J2 | M5Stack AtomS3R (C126) | not an LCSC part |
| 1 + 1 | J2 | 2.54 mm male pin header, 1x5 and 1x4 (snap off a 40-way strip) | any |
| 1 | J3 | MAX-M10S GPS breakout, GOOUUU style (`MAX-M10S-00B-01`), and its antenna | not an LCSC part |
| 1 | J3 | 2.54 mm female socket, 1x5, 8.5 mm tall | any |

`python3 gen/export_order.py --boards N` writes the LCSC cart files for N boards into `../fab/`.

## Before ordering

See [Not verified](../README.md#not-verified) in the board's README. In short: no board has been made,
the module heights the case depends on are standard values and estimates, and JLC's placement preview
has to be checked for U1 and D1. Stock for every LCSC part was checked live on 2026-12-01: all in stock.

Regenerate this folder: `python3 gen/make_models.py`, `python3 gen/export_3d.py`,
`python3 gen/collect_order.py`.
