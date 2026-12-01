#!/usr/bin/env python3
"""
The owner's layout rules for rev B, checked on the placed board.

  ~/.local/bin/kicad-python gen/audit_house_rules.py            (hermes)
  "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" gen/audit_house_rules.py

Rev B (Matt, 2026-11-30) is the board made as small as it goes, for a printed
case that locates it on pegs through its holes and clamps it between
standoffs and lid posts. The rules, each one tested:

  1. rectangular outline with rounded corners, two copper layers; the size
     is printed
  2. three or four 3.2 mm holes, spread across the board and not in a line
  3. round every hole a 6.5 mm circle with nothing in it on EITHER face: no
     pad, no through-hole pin, no part body, and neither module's outline
  4. one cable edge: the AtomS3R's Grove / USB-C end 0.6 mm inside it, and
     the CAN terminal on the same edge with its wire entries facing it
  5. the GPS board may stand over parts: only surface-mount ones, with the
     clearance from the socket and header heights (gen/mech_data.py) printed
     and at least MIN_CLEAR. Its u.FL faces up with nothing over it, and the
     pigtail's way off the board is named. Nothing under the Atom
  6. every drilled pad can be reached with the modules fitted
  7. the logo, if fitted: on the back, at least 12 mm wide, nothing drilled
     behind it (no through-hole pad, no hole, no via) and a no-via rule area
     over it. If it is left off, the maker's name must be in the silk
  8. every surface-mount part on the top
  9. nothing leadless: only chip passives and gull-wing packages

Rev A's "four holes 3.5 mm in from the corners", "Atom centred" and spare
terminal checks went with those rules.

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
sys.path.insert(0, HERE)
import mech_data as md  # noqa: E402

ATOM_INSET = 0.6
GROVE_LOCAL = md.ATOM_GROVE_EDGE_Y[0]
HOLE_CLEAR_R = md.HOLE_CLEAR[0] / 2.0
MIN_CLEAR = 3.0          # mm between the GPS assembly's underside and a part
MIN_LOGO_W = 12.0
# Hole spread: the holes' bounding box must span this fraction of the board
# both ways, and no hole may be closer than MIN_ALTITUDE to the line through
# two others (which is what "not in a line" means for a clamp).
MIN_SPAN = 0.5
MIN_ALTITUDE = 5.0
# Packages with leads a soldering iron and an eye can reach. Anything else
# (QFN, DFN, LGA, BGA, a module with pads underneath) fails rule 9.
LEADED = ("R_0805", "C_0805", "C_1206", "R_1206", "SOIC-", "SOT-23", "D_SMA", "D_SMC")


def box_of(fp, layers):
    """Bounding box (x1, y1, x2, y2) in mm of a footprint's graphics on the
    given layers, line centres (stroke width taken off), or None."""
    xs, ys = [], []
    for g in fp.GraphicalItems():
        if g.GetLayer() in layers and not isinstance(g, pcbnew.PCB_TEXT):
            bb = g.GetBoundingBox()
            half = ToMM(g.GetWidth()) / 2.0 if hasattr(g, "GetWidth") else 0.0
            xs += [ToMM(bb.GetLeft()) + half, ToMM(bb.GetRight()) - half]
            ys += [ToMM(bb.GetTop()) + half, ToMM(bb.GetBottom()) - half]
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def pad_box(pad):
    bb = pad.GetBoundingBox()
    return (ToMM(bb.GetLeft()), ToMM(bb.GetTop()), ToMM(bb.GetRight()), ToMM(bb.GetBottom()))


def circle_box_gap(cx, cy, r, box):
    """Distance from a circle's edge to a rectangle; negative if they overlap."""
    x1, y1, x2, y2 = box
    dx = max(x1 - cx, 0.0, cx - x2)
    dy = max(y1 - cy, 0.0, cy - y2)
    return math.hypot(dx, dy) - r


def overlap(a, b):
    return min(a[2], b[2]) - max(a[0], b[0]) > 0.01 and min(a[3], b[3]) - max(a[1], b[1]) > 0.01


def fmt(box):
    return "x %.2f..%.2f y %.2f..%.2f" % (box[0], box[2], box[1], box[3])


def main():
    board = pcbnew.LoadBoard(sys.argv[1] if len(sys.argv) > 1 else BOARD_PATH)
    fails = []

    def check(ok, text):
        print("   %s  %s" % ("ok  " if ok else "FAIL", text))
        if not ok:
            fails.append(text)

    # ---- 1. outline --------------------------------------------------------
    print("1. Outline")
    xs, ys, straight, arcs = [], [], True, 0
    for d in board.GetDrawings():
        if d.GetLayer() != pcbnew.Edge_Cuts:
            continue
        s, e = d.GetStart(), d.GetEnd()
        xs += [ToMM(s.x), ToMM(e.x)]
        ys += [ToMM(s.y), ToMM(e.y)]
        if d.GetShape() == pcbnew.SHAPE_T_ARC:
            arcs += 1
        elif d.GetShape() == pcbnew.SHAPE_T_SEGMENT and s.x != e.x and s.y != e.y:
            straight = False
    W, H = max(xs) - min(xs), max(ys) - min(ys)
    check(straight and arcs == 4 and abs(min(xs)) < 1e-6 and abs(min(ys)) < 1e-6,
          "rectangle with %d rounded corners, %.2f x %.2f mm (%.0f mm2), origin at the top-left "
          "corner" % (arcs, W, H, W * H))
    check(board.GetCopperLayerCount() == 2, "%d copper layers" % board.GetCopperLayerCount())

    fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
    atom = next((fp for fp in fps.values() if fp.GetValue() == "AtomS3R"), None)
    gps = next((fp for fp in fps.values() if "MAX-M10S" in fp.GetValue()), None)
    logo = next((fp for ref, fp in fps.items() if ref.startswith("LOGO")), None)
    terms = [fp for fp in fps.values() if "TerminalBlock" in str(fp.GetFPIDAsString())]
    if atom is None or gps is None:
        check(False, "AtomS3R or MAX-M10S socket missing from the board")
        return 1
    # The modules as they stand on the board. The Atom's body is 24 x 24 from
    # its Grove edge; the GPS's is its board outline on F.Fab.
    ap = atom.GetPosition()
    ax, ay = ToMM(ap.x), ToMM(ap.y)
    half = md.ATOM_BODY[0] / 2.0
    atom_body = (ax - half, ay + GROVE_LOCAL - md.ATOM_BODY[0], ax + half, ay + GROVE_LOCAL)
    gps_board = box_of(gps, (pcbnew.F_Fab,))

    # ---- 2. holes ----------------------------------------------------------
    print("2. Mounting holes")
    holes = []
    for ref, fp in sorted(fps.items()):
        if ref.startswith("H"):
            p = fp.GetPosition()
            drill = max(ToMM(pad.GetDrillSize().x) for pad in fp.Pads())
            holes.append((ref, ToMM(p.x), ToMM(p.y), drill))
    check(len(holes) in (3, 4) and all(abs(h[3] - md.HOLE_DIAMETER[0]) < 0.01 for h in holes),
          "%d holes, %.1f mm: %s" % (len(holes), md.HOLE_DIAMETER[0],
                                     ", ".join("%s (%.2f, %.2f)" % h[:3] for h in holes)))
    hx = [h[1] for h in holes]
    hy = [h[2] for h in holes]
    span_x, span_y = (max(hx) - min(hx)) / W, (max(hy) - min(hy)) / H
    check(span_x >= MIN_SPAN and span_y >= MIN_SPAN,
          "spread: %.1f mm of the %.1f mm width (%.0f %%), %.1f mm of the %.1f mm height (%.0f %%)"
          % (max(hx) - min(hx), W, span_x * 100, max(hy) - min(hy), H, span_y * 100))
    worst = None
    for i in range(len(holes)):
        for j in range(i + 1, len(holes)):
            for k in range(len(holes)):
                if k in (i, j):
                    continue
                (x1, y1), (x2, y2), (x3, y3) = [holes[n][1:3] for n in (i, j, k)]
                alt = abs((x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1)) / math.hypot(x2 - x1, y2 - y1)
                if worst is None or alt < worst[0]:
                    worst = (alt, holes[k][0], holes[i][0], holes[j][0])
    check(worst is not None and worst[0] >= MIN_ALTITUDE,
          "not in a line: %s is %.1f mm off the line through %s and %s" % (worst[1], worst[0], worst[2], worst[3]))
    for ref, x, y, _d in holes:
        edge = min(x, y, W - x, H - y)
        check(edge - md.HOLE_DIAMETER[0] / 2.0 >= 1.0,
              "%s: %.2f mm of board between the hole and the nearest edge" % (ref, edge - md.HOLE_DIAMETER[0] / 2.0))

    # ---- 3. keep-clear circles ---------------------------------------------
    print("3. A %.1f mm circle round every hole clear on both faces" % md.HOLE_CLEAR[0])
    worst = {}
    for href, hx_, hy_, _d in holes:
        def note(gap, what):
            if href not in worst or gap < worst[href][0]:
                worst[href] = (gap, what)
            if gap < 0:
                check(False, "%s: %s is %.2f mm inside its circle" % (href, what, -gap))
        note(circle_box_gap(hx_, hy_, HOLE_CLEAR_R, atom_body), "the AtomS3R's outline")
        note(circle_box_gap(hx_, hy_, HOLE_CLEAR_R, gps_board), "the GPS board's outline")
        for ref, fp in fps.items():
            if ref == href:
                continue
            # Every pad is copper on a face; a through-hole pad is both faces
            # and its pin sticks out of the back.
            for pad in fp.Pads():
                note(circle_box_gap(hx_, hy_, HOLE_CLEAR_R, pad_box(pad)),
                     "%s pad %s" % (ref, pad.GetNumber()))
            if ref.startswith(("H", "LOGO")):
                continue
            # The body: courtyard, either face. (The GPS board's overhang was
            # taken above; its courtyard is the socket.)
            body = box_of(fp, (pcbnew.F_CrtYd, pcbnew.B_CrtYd))
            if body and fp is not atom:
                note(circle_box_gap(hx_, hy_, HOLE_CLEAR_R, body), "%s's body" % ref)
        check(worst[href][0] >= 0, "%s: nearest thing %s, %.2f mm outside the circle"
              % (href, worst[href][1], worst[href][0]))
    vias = [t for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA)]
    in_circle = [v for v in vias for _r, hx_, hy_, _d in holes
                 if math.hypot(ToMM(v.GetPosition().x) - hx_, ToMM(v.GetPosition().y) - hy_)
                 < HOLE_CLEAR_R + ToMM(v.GetWidth(pcbnew.F_Cu)) / 2]
    check(not in_circle, "vias inside a circle: %d of %d" % (len(in_circle), len(vias)))

    # ---- 4. one cable edge -------------------------------------------------
    print("4. One cable edge (the bottom)")
    grove = H - (ay + GROVE_LOCAL)
    check(atom.GetOrientationDegrees() % 360 == 0 and abs(grove - ATOM_INSET) < 0.01,
          "AtomS3R Grove / USB-C end %.2f mm inside the bottom edge" % grove)
    check(atom_body[0] >= 0 and atom_body[2] <= W and atom_body[1] >= 0,
          "AtomS3R body %s, inside the outline" % fmt(atom_body))
    check(len(terms) == 1, "%d screw terminal(s)" % len(terms))
    for fp in terms:
        body = box_of(fp, (pcbnew.F_Fab,))
        nets = [pad.GetNetname() for pad in sorted(fp.Pads(), key=lambda p: p.GetPosition().x)]
        # At rotation 0 the XY308's wire entries are on its +y face.
        check(fp.GetOrientationDegrees() % 360 == 0 and 0 < H - body[3] < 3.0,
              "%s (%s) wire entries face the bottom edge, that face %.2f mm inside it"
              % (fp.GetReference(), " ".join(nets), H - body[3]))
        check(not overlap(body, atom_body), "%s body %s, clear of the Atom" % (fp.GetReference(), fmt(body)))
    others = [ref for ref, fp in fps.items()
              if ref.startswith("J") and fp is not atom and fp is not gps and fp not in terms]
    check(not others, "no other cable connector" + (": " + ", ".join(others) if others else ""))

    # ---- 5. GPS over parts, nothing under the Atom -------------------------
    print("5. Under the modules")
    low = md.gps_underside()
    print("       GPS: %.1f mm socket + %.1f mm header plastic = board underside %.1f mm up; "
          "the module hangs %.1f mm under it, so %.1f mm"
          % (md.SOCKET_HEIGHT[0], md.HEADER_PLASTIC[0], md.SOCKET_HEIGHT[0] + md.HEADER_PLASTIC[0],
             md.GPS_BOARD["module_below"][0], low))
    under, tallest = [], (0.0, "nothing")
    for ref, fp in sorted(fps.items()):
        if fp is gps or ref.startswith(("H", "LOGO")):
            continue
        body = atom_body if fp is atom else box_of(fp, (pcbnew.F_CrtYd,))
        if body is None or not overlap(body, gps_board):
            continue
        name = fp.GetFPID().GetLibItemName().wx_str()
        h = md.smt_height(name)
        smd = all(p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD for p in fp.Pads())
        if not smd or h is None:
            check(False, "%s (%s) is under the GPS board and is not a known surface-mount part" % (ref, name))
            continue
        under.append("%s %.2f" % (ref, h))
        if h > tallest[0]:
            tallest = (h, ref)
    check(low - tallest[0] >= MIN_CLEAR,
          "under the GPS board (%s): %s; tallest %s at %.2f mm, %.2f mm clear"
          % (fmt(gps_board), ", ".join(under) or "nothing", tallest[1], tallest[0], low - tallest[0]))
    ux, uy = md.GPS_BOARD["ufl"][0]
    ang = math.radians(gps.GetOrientationDegrees())
    gp = gps.GetPosition()
    # KiCad turns a footprint counter-clockwise on a y-down board.
    ufl = (ToMM(gp.x) + ux * math.cos(ang) + uy * math.sin(ang),
           ToMM(gp.y) - ux * math.sin(ang) + uy * math.cos(ang))
    edges = {"top": ufl[1], "left": ufl[0], "right": W - ufl[0], "bottom (cable)": H - ufl[1]}
    way = min(edges, key=edges.get)
    blocked = atom_body[0] < ufl[0] < atom_body[2] and atom_body[1] < ufl[1] < atom_body[3]
    check(0 < ufl[0] < W and 0 < ufl[1] < H and not blocked and way != "bottom (cable)"
          and gps_board[0] <= ufl[0] <= gps_board[2] and gps_board[1] <= ufl[1] <= gps_board[3],
          "u.FL at (%.2f, %.2f), on the side of the GPS board that faces up, nothing above it; "
          "the pigtail leaves over the %s edge, %.2f mm away" % (ufl[0], ufl[1], way, edges[way]))
    below = []
    for ref, fp in sorted(fps.items()):
        if fp is atom or ref.startswith(("H", "LOGO")):
            continue
        body = box_of(fp, (pcbnew.F_CrtYd,))
        pads = [pad_box(p) for p in fp.Pads()]
        if (body and overlap(body, atom_body)) or any(overlap(p, atom_body) for p in pads):
            below.append(ref)
    check(not below, "under the AtomS3R (it sits %.1f mm up on its header plastic): %s"
          % (md.HEADER_PLASTIC[0], ", ".join(below) or "nothing"))

    # ---- 6. drilled pads reachable -----------------------------------------
    print("6. Drilled pads reachable with the modules fitted")
    hidden, seen = [], []
    for ref, fp in sorted(fps.items()):
        if not ref.startswith("TP"):
            continue
        for pad in fp.Pads():
            b = pad_box(pad)
            seen.append("%s %s" % (ref, pad.GetNetname()))
            if overlap(b, atom_body) or overlap(b, gps_board):
                hidden.append(ref)
    check(not hidden, "%d pads (%s); under a module: %s"
          % (len(seen), ", ".join(seen), ", ".join(hidden) or "none"))

    # ---- 7. logo ------------------------------------------------------------
    print("7. Logo")
    if logo is None:
        texts = " ".join(d.GetText() for d in board.GetDrawings() if isinstance(d, pcbnew.PCB_TEXT))
        check("Ryan 3D Printing" in texts, "no logo fitted: the maker's name is in the silk")
    else:
        lb = box_of(logo, (pcbnew.B_SilkS,))
        check(logo.GetLayer() == pcbnew.B_Cu and lb is not None, "logo is on the back")
        check(lb[2] - lb[0] >= MIN_LOGO_W, "ink %.2f x %.2f mm, %s" % (lb[2] - lb[0], lb[3] - lb[1], fmt(lb)))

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

    # ---- 8 / 9. SMT on top, nothing leadless -------------------------------
    print("8. Every surface-mount part on the top")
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
    print("9. Nothing leadless")
    check(not leadless, "packages that are not chip or gull-wing: %s"
          % (", ".join(leadless) or "none"))

    print("\n%d failure(s)" % len(fails))
    for f in fails:
        print("  " + f)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
