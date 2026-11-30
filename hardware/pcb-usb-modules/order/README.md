# TrackEncoder USB carrier, modules, rev A: order package

Everything to review and send for this board, in one folder. Rev A has never been ordered; the
silkscreen reads `rev A  2026`. The board has no power input: a USB PD hub cable goes into the
AtomS3R's own USB-C.

## Assembly sheet

Every part called out, which way round in red.

![Assembly sheet](assembly-top.png)

## Renders, modules on

The AtomS3R is M5Stack's own shell model; the GPS and the terminals are boxes at their measured sizes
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
| [`trackencoder-usb-modules.stl`](trackencoder-usb-modules.stl) | The populated board for the housing. mm, origin at the board's top-left corner, X right, Y negative down the board, Z 0 at the board's underside |

The board: 58.0 x 47.0 mm, 2 layers, 1.6 mm, M3 holes in all four corners 3.5 mm in.

## Parts, per board

Assembled by JLC (or reflowed by hand), from `bom.csv`:

| Qty | Ref | Part | LCSC |
|---|---|---|---|
| 1 | U1 | SN65HVD230DR, SOIC-8 | C12084 |
| 1 | D1 | PESD1CAN, SOT-23 | C2687121 |
| 1 | R1 | 0R 0805 | C17477 |
| 2 | C1 C3 | 100 nF 0805 (a 50 V part) | C49678 |
| 1 | C2 | 10 uF 1206 (a 50 V part) | C13585 |

Fitted by hand, from `../fab/order-elsewhere.csv`:

| Qty | Ref | Part | LCSC |
|---|---|---|---|
| 2 | J1 J4 | Xinya XY308-2.54-3P screw terminal, 3-way, 2.54 mm | none verified: search for the part number |
| 1 | J2 | M5Stack AtomS3R (C126) | not an LCSC part |
| 1 + 1 | J2 | 2.54 mm male pin header, 1x5 and 1x4 (snap off a 40-way strip) | any |
| 1 | J3 | MAX-M10S GPS breakout, GOOUUU style (`MAX-M10S-00B-01`), and its antenna | not an LCSC part |
| 1 | J3 | 2.54 mm female socket, 1x5 | any |

`python3 gen/export_order.py --boards N` writes the LCSC cart files for N boards into `../fab/`.

## Before ordering

See [Not verified](../README.md#not-verified) in the board's README. In short: no board has been made,
the USB power path through the Atom has not been measured, the 3-way terminal has no verified LCSC
number, and JLC's placement preview has to be checked for U1 and D1.

Regenerate this folder: `python3 gen/make_models.py`, `python3 gen/export_3d.py`,
`python3 gen/collect_order.py`.
