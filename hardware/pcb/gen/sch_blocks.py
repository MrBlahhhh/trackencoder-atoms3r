#!/usr/bin/env python3
"""
The schematic's hand-drawn layout: titled sections, wires pin to pin, rails up
and grounds down.

EMPTY for now. The R53 carrier's blocks were drawn for its parts and are gone
with them; until this board's are drawn, generate_schematic.py lays every part
out with its column packer, stubs and labels, which is electrically the same
schematic and harder to read. Draw the blocks once the board routes.

Format, as the R53 tree used it. Coordinates are millimetres relative to the
block's anchor part, on the 1.27 mm grid KiCad connects on. X is right, **Y IS
DOWN**. Each block declares:
  sheet, at (x, y on the page), anchor (value, netset), anchor_rot,
  parts [(value, netset, dx, dy, rot[, {"ref"/"value": (dx, dy)}])],
  fields {"ref"/"value": (dx, dy)} for the anchor,
  wires [[(x, y), ...]], junctions [(x, y)], labels {net: (x, y, rot)},
  rails [(net, x, y, (dx, dy))].
A pin no wire reaches keeps the generator's stub + label / power symbol.
SECTIONS: {sheet: [(title, x0, y0, x1, y1)]}. PAPER: {sheet: size}.

Symbol pin geometry, SCHEMATIC space (Y down), symbol origin, rot 0:
  AtomCarrier:AtomS3R  5V 8 (-12.7, -5.08)  3V3 1 (-12.7, -2.54)  GND 9 (-12.7, 7.62)
                       G5 2 (12.7, -5.08)  G6 3 (12.7, -2.54)  G7 4 (12.7, 0)
                       G8 5 (12.7, 2.54)  G38 7 (12.7, 5.08)  G39 6 (12.7, 7.62)
  AtomCarrier:MP1584_Module  IN+ 1 (-10.16, -2.54)  IN- 2 (-10.16, 2.54)
                             OUT+ 3 (10.16, -2.54)  OUT- 4 (10.16, 2.54)
  SN65HVD230  D 1 (-10.16, -2.54)  R 4 (-10.16, 0)  Vref 5 (-10.16, 2.54)
              Rs 8 (-10.16, 5.08)  CANH 7 (10.16, 0)  CANL 6 (10.16, 2.54)
              VCC 3 (0, -7.62) up   GND 2 (0, 10.16) down
"""

from __future__ import annotations

BLOCKS = []
SECTIONS = {}
PAPER = {}
