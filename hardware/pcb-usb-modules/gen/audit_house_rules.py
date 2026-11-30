#!/usr/bin/env python3
"""
The owner's layout rules, checked on the placed board.

  ~/.local/bin/kicad-python gen/audit_house_rules.py            (hermes)
  "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" gen/audit_house_rules.py

The AtomS3R carrier's README states these as prose (Matt, 2026-10-01) and its
pipeline trusted the PLACE table to honour them. This board was shrunk around
them, so they are tested:

  1. rectangular outline, two copper layers; the size is printed
  2. four M3 holes, 3.5 mm in from the edges at the corners
  3. every hole's washer (6.98 mm) clear of every module and connector body,
     so the board screws in and out fully built -- which includes "the GPS
     board is not over a mounting hole"
  4. every cable leaves the bottom edge: both screw terminals with their wire
     entries facing it, the AtomS3R's Grove / USB-C end 0.6 mm inside it and
     centred across the board
  5. nothing drilled behind the logo: no through-hole pad, no hole, no via
     inside the logo's ink box, and a no-via rule area over it
  6. every surface-mount part on the top
  7. nothing leadless: only chip passives and gull-wing packages

Exit status is non-zero on any failure.
"""

from __future__ import annotations

import math
import os
import sys

import pcbnew
from pcbnew import ToMM

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
BOARD_PATH = os.path.join(PROJ, "trackencoder-usb-modules.kicad_pcb")

HOLE_INSET = 3.5
WASHER_R = 6.98 / 2          # DIN 125 M3 washer is 7 mm; the README says 6.98
ATOM_INSET = 0.6
GROVE_LOCAL = 2 * 2.54 + 4.28   # footprint origin to the Grove edge, make_atom_fp.py
# Packages with leads a soldering iron and an eye can reach. Anything else
# (QFN, DFN, LGA, BGA, a module with pads underneath) fails rule 7.
LEADED = ("R_0805", "C_0805", "C_1206", "R_1206", "SOIC-", "SOT-23", "D_SMA", "D_SMC")


def box_of(fp, layers):
    """Bounding box (x1, y1, x2, y2) in mm of a footprint's graphics on the
    given layers, or None."""
    xs, ys = [], []
    for g in fp.GraphicalItems():
        if g.GetLayer() in layers and not isinstance(g, pcbnew.PCB_TEXT):
            bb = g.GetBoundingBox()
            xs += [ToMM(bb.GetLeft()), ToMM(bb.GetRight())]
            ys += [ToMM(bb.GetTop()), ToMM(bb.GetBottom())]
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def circle_box_gap(cx, cy, r, box):
    """Distance from a circle's edge to a rectangle; negative if they overlap."""
    x1, y1, x2, y2 = box
    dx = max(x1 - cx, 0.0, cx - x2)
    dy = max(y1 - cy, 0.0, cy - y2)
    return math.hypot(dx, dy) - r


def main():
    board = pcbnew.LoadBoard(sys.argv[1] if len(sys.argv) > 1 else BOARD_PATH)
    fails = []

    def check(ok, text):
        print("   %s  %s" % ("ok  " if ok else "FAIL", text))
        if not ok:
            fails.append(text)

    # ---- 1. outline --------------------------------------------------------
    print("1. Outline")
    xs, ys, straight = [], [], True
    for d in board.GetDrawings():
        if d.GetLayer() != pcbnew.Edge_Cuts:
            continue
        s, e = d.GetStart(), d.GetEnd()
        xs += [ToMM(s.x), ToMM(e.x)]
        ys += [ToMM(s.y), ToMM(e.y)]
        if d.GetShape() == pcbnew.SHAPE_T_SEGMENT and s.x != e.x and s.y != e.y:
            straight = False
    W, H = max(xs) - min(xs), max(ys) - min(ys)
    check(straight and abs(min(xs)) < 1e-6 and abs(min(ys)) < 1e-6,
          "rectangle (corners rounded), %.2f x %.2f mm, origin at the top-left corner" % (W, H))
    check(board.GetCopperLayerCount() == 2, "%d copper layers" % board.GetCopperLayerCount())

    fps = {fp.GetReference(): fp for fp in board.GetFootprints()}

    # ---- 2. holes ----------------------------------------------------------
    print("2. Mounting holes, %.1f mm in from the edges" % HOLE_INSET)
    holes = []
    for ref, fp in sorted(fps.items()):
        if ref.startswith("H"):
            p = fp.GetPosition()
            holes.append((ref, ToMM(p.x), ToMM(p.y)))
    want = {(HOLE_INSET, HOLE_INSET), (W - HOLE_INSET, HOLE_INSET),
            (HOLE_INSET, H - HOLE_INSET), (W - HOLE_INSET, H - HOLE_INSET)}
    got = {(round(x, 3), round(y, 3)) for _, x, y in holes}
    check(len(holes) == 4 and got == {(round(x, 3), round(y, 3)) for x, y in want},
          "4 holes at " + ", ".join("(%.1f, %.1f)" % (x, y) for _, x, y in holes))

    # ---- 3. washers clear of the modules -----------------------------------
    print("3. Washers (%.2f mm) clear of every module and connector body" % (2 * WASHER_R))
    bodies = {}
    for ref, fp in fps.items():
        if ref.startswith(("J", "U")):
            # The fab outline is the body as it stands on the board: for the
            # GPS socket it is the GPS board's outline, not just the socket.
            bodies[ref] = box_of(fp, (pcbnew.F_Fab, pcbnew.F_CrtYd))
    worst = None
    for href, hx, hy in holes:
        for ref, box in sorted(bodies.items()):
            gap = circle_box_gap(hx, hy, WASHER_R, box)
            if worst is None or gap < worst[0]:
                worst = (gap, href, ref)
            if gap < 0:
                check(False, "%s washer overlaps %s by %.2f mm" % (href, ref, -gap))
    check(worst[0] >= 0, "closest: %s washer to %s (%s), %.2f mm"
          % (worst[1], worst[2], fps[worst[2]].GetValue(), worst[0]))
    gps = next((fp for fp in fps.values() if "MAX-M10S" in fp.GetValue()), None)
    if gps is None:
        check(False, "no MAX-M10S socket on the board")
    else:
        gbox = box_of(gps, (pcbnew.F_Fab,))
        gap, href = min((circle_box_gap(hx, hy, WASHER_R, gbox), href) for href, hx, hy in holes)
        d, _ = min((circle_box_gap(hx, hy, 0.0, gbox), href) for href, hx, hy in holes)
        check(gap >= 0, "GPS board outline x %.2f..%.2f y %.2f..%.2f: %.2f mm from the nearest "
              "hole's centre (%s), %.2f mm from its washer"
              % (gbox[0], gbox[2], gbox[1], gbox[3], d, href, gap))

    # ---- 4. cables on the bottom edge --------------------------------------
    print("4. Every cable on the bottom edge")
    atom = next((fp for fp in fps.values() if fp.GetValue() == "AtomS3R"), None)
    if atom is None:
        check(False, "no AtomS3R on the board")
    else:
        p = atom.GetPosition()
        grove = H - (ToMM(p.y) + GROVE_LOCAL)
        check(atom.GetOrientationDegrees() % 360 == 0 and abs(grove - ATOM_INSET) < 0.01,
              "AtomS3R Grove / USB-C end %.2f mm inside the bottom edge" % grove)
        check(abs(ToMM(p.x) - W / 2) < 0.01,
              "AtomS3R centred: x %.2f, board centre %.2f" % (ToMM(p.x), W / 2))
    for ref, fp in sorted(fps.items()):
        if "TerminalBlock" not in str(fp.GetFPIDAsString()):
            continue
        box = box_of(fp, (pcbnew.F_Fab, pcbnew.F_CrtYd))
        pads_y = max(ToMM(pad.GetPosition().y) for pad in fp.Pads())
        # At rotation 0 the XY308's wire entries are on its +y face.
        check(fp.GetOrientationDegrees() % 360 == 0 and H - box[3] < 3.0 and pads_y < box[3],
              "%s (%s) wire entries face the bottom edge, body %.2f mm inside it"
              % (ref, fp.GetValue(), H - box[3]))
    others = [ref for ref, fp in fps.items()
              if ref.startswith("J") and fp is not atom and fp is not gps
              and "TerminalBlock" not in str(fp.GetFPIDAsString())]
    check(not others, "no other cable connector on the board" +
          (": " + ", ".join(others) if others else " (the GPS socket takes a module, "
           "its antenna lead clips to the module's u.FL)"))

    # ---- 5. nothing drilled behind the logo --------------------------------
    print("5. Nothing drilled behind the logo")
    logo = next((fp for ref, fp in fps.items() if ref.startswith("LOGO")), None)
    if logo is None:
        check(False, "no logo on the board")
    else:
        check(logo.GetLayer() == pcbnew.B_Cu, "logo is on the back")
        lb = box_of(logo, (pcbnew.B_SilkS,))
        print("       ink box x %.2f..%.2f  y %.2f..%.2f" % (lb[0], lb[2], lb[1], lb[3]))

        def inside(x, y, r):
            return lb[0] - r < x < lb[2] + r and lb[1] - r < y < lb[3] + r

        drilled = []
        for ref, fp in fps.items():
            for pad in fp.Pads():
                if pad.GetDrillSize().x <= 0:
                    continue
                q = pad.GetPosition()
                r = max(ToMM(pad.GetSize().x), ToMM(pad.GetDrillSize().x)) / 2
                if inside(ToMM(q.x), ToMM(q.y), r):
                    drilled.append("%s.%s" % (ref, pad.GetNumber()))
        check(not drilled, "through-hole pads or holes inside the ink box: %s"
              % (", ".join(drilled) or "none"))
        vias = [t for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA)]
        bad = [v for v in vias if inside(ToMM(v.GetPosition().x), ToMM(v.GetPosition().y),
                                         ToMM(v.GetWidth(pcbnew.F_Cu)) / 2)]
        check(not bad, "vias inside the ink box: %d of %d on the board" % (len(bad), len(vias)))
        area = [z for z in board.Zones() if z.GetIsRuleArea() and z.GetDoNotAllowVias()
                and "logo" in z.GetZoneName()]
        ok = False
        if area:
            bb = area[0].GetBoundingBox()
            ok = (ToMM(bb.GetLeft()) <= lb[0] and ToMM(bb.GetRight()) >= lb[2]
                  and ToMM(bb.GetTop()) <= lb[1] and ToMM(bb.GetBottom()) >= lb[3])
        check(ok, "no-via rule area covers the ink box")

    # ---- 6 / 7. SMT on top, nothing leadless -------------------------------
    print("6. Every surface-mount part on the top")
    smd, back, leadless = [], [], []
    for ref, fp in sorted(fps.items()):
        pads = list(fp.Pads())
        if not pads or not all(p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD for p in pads):
            continue
        smd.append(ref)
        if fp.GetLayer() != pcbnew.F_Cu:
            back.append(ref)
        name = fp.GetFPID().GetLibItemName().wx_str()
        if not name.startswith(LEADED):
            leadless.append("%s (%s)" % (ref, name))
    check(not back, "%d SMT parts (%s), on the back: %s"
          % (len(smd), " ".join(smd), ", ".join(back) or "none"))
    print("7. Nothing leadless")
    check(not leadless, "packages that are not chip or gull-wing: %s"
          % (", ".join(leadless) or "none"))

    print("\n%d failure(s)" % len(fails))
    for f in fails:
        print("  " + f)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
