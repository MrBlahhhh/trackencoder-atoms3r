#!/usr/bin/env python3
"""
Prove the module's USB-C port can take a cable, from the routed board.

  "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" gen/audit_usb.py

Ported from the shift-light carrier, where rev A sat with the port facing
an electrolytic can from 5 mm away through a clean ERC, DRC, netlist
compare and audit_pcb -- none of them know what a connector is. The
comment that placed the module said which way it faced; nothing ever
compared the prose to the copper.

So this script asks the board, not the comment. The XIAO's USB-C sits at
the pin-1 end of both pad rows (Seeed's own drawing), so the port's
position and direction come from those two pads' *global* positions:
their midpoint is the port, and outward is away from the module centre.
Wrong rotation conventions cannot survive that -- whatever angle the
footprint carries, the pads are where the pads are.

Checks:
  1. The port faces the nearest board edge, and that edge is close --
     within BURIED_MM -- so the shell clears (or overhangs) the outline.
  2. A corridor the size of a USB-C plug overmold, from the port face
     outward, contains no other footprint. Courtyards tell heights no
     lies here: anything at all parked in front of a port is a defect.

Exit status is non-zero on a blocked or buried port.
"""

from __future__ import annotations

import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
PCB = os.path.join(PROJ, "r53-kline-can-carrier.kicad_pcb")

# The XIAO is two footprints on this board, one per castellated edge, so
# the port end is pad 1 of each row and the module box is their union.
ROW_VALUES = ("XIAO left", "XIAO right")
USB_END_PAD = "1"
PLUG_W_MM = 13.0             # USB-C overmold width, generous
PLUG_REACH_MM = 25.0         # how far the overmold + fingers need
BURIED_MM = 3.0              # port face further inboard than this = buried


def mm(iu):
    return iu / 1e6


def main():
    board = pcbnew.LoadBoard(PCB)
    rows = {fp.GetValue(): fp for fp in board.GetFootprints()
            if fp.GetValue() in ROW_VALUES}
    if len(rows) != 2:
        print("expected both %r on the board, found %r"
              % (ROW_VALUES, sorted(rows)))
        return 1
    ends = []
    for v in ROW_VALUES:
        pads = {p.GetNumber(): p.GetPosition() for p in rows[v].Pads()}
        if USB_END_PAD not in pads:
            print("%s has no pad %s; footprint changed under this audit"
                  % (v, USB_END_PAD))
            return 1
        ends.append(pads[USB_END_PAD])
    a, b = ends

    # The module's box: both rows' pads together. Plain min/max over the
    # numbers, not BOX2I.Merge through SWIG -- that once returned a box that
    # had forgotten pad 1, and this audit reported the port buried 7 mm
    # inboard on a board where it overhung the edge.
    xs, ys = [], []
    for fp in rows.values():
        for p in fp.Pads():
            pb = p.GetBoundingBox()
            xs += [mm(pb.GetLeft()), mm(pb.GetRight())]
            ys += [mm(pb.GetTop()), mm(pb.GetBottom())]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    px, py = (mm(a.x) + mm(b.x)) / 2, (mm(a.y) + mm(b.y)) / 2

    # Outward is the dominant axis of (port - centre). The two pads span the
    # module's width, so the port axis is perpendicular to their separation.
    dx, dy = px - cx, py - cy
    if abs(dx) >= abs(dy):
        ux, uy = (1 if dx > 0 else -1), 0
    else:
        ux, uy = 0, (1 if dy > 0 else -1)

    # The port face: the module body edge beyond the pads. Take the pad
    # box edge in the outward direction; the body reaches about 3 mm past
    # the end pads, which only makes the real face closer to the edge.
    face = {(1, 0): max(xs), (-1, 0): min(xs),
            (0, 1): max(ys), (0, -1): min(ys)}[(ux, uy)]

    edges = board.GetBoardEdgesBoundingBox()
    edge = {(1, 0): mm(edges.GetRight()), (-1, 0): mm(edges.GetLeft()),
            (0, 1): mm(edges.GetBottom()), (0, -1): mm(edges.GetTop())}[(ux, uy)]

    inboard = (edge - face) * (1 if ux + uy > 0 else -1)
    print("port at (%.2f, %.2f), facing (%+d, %+d); face %.2f, board edge %.2f"
          % (px, py, ux, uy, face, edge))
    print("port face sits %.2f mm inboard of the edge  (limit %.1f)"
          % (inboard, BURIED_MM))

    failures = []
    if inboard > BURIED_MM:
        failures.append("port is buried %.2f mm inboard of the board edge"
                        % inboard)

    # Corridor: from the face outward, PLUG_W_MM wide, centred on the port.
    if ux:
        lo_x, hi_x = sorted((face, face + ux * PLUG_REACH_MM))
        lo_y, hi_y = py - PLUG_W_MM / 2, py + PLUG_W_MM / 2
    else:
        lo_y, hi_y = sorted((face, face + uy * PLUG_REACH_MM))
        lo_x, hi_x = px - PLUG_W_MM / 2, px + PLUG_W_MM / 2
    print("corridor x %.1f..%.1f  y %.1f..%.1f" % (lo_x, hi_x, lo_y, hi_y))

    for fp in board.GetFootprints():
        if fp.GetValue() in ROW_VALUES:
            continue
        fb = fp.GetBoundingBox(False, False)
        fx0, fy0 = mm(fb.GetLeft()), mm(fb.GetTop())
        fx1, fy1 = mm(fb.GetRight()), mm(fb.GetBottom())
        if fx0 < hi_x and fx1 > lo_x and fy0 < hi_y and fy1 > lo_y:
            failures.append("%s (%s) sits in the plug corridor at x %.1f..%.1f"
                            " y %.1f..%.1f"
                            % (fp.GetReference(), fp.GetValue(),
                               fx0, fx1, fy0, fy1))

    if failures:
        print("\n%d failures" % len(failures))
        for f in failures:
            print("  FAIL  %s" % f)
        return 1
    print("\nok: the corridor is empty and the port reaches the edge")
    return 0


if __name__ == "__main__":
    sys.exit(main())
