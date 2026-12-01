#!/usr/bin/env python3
"""
Generate the KiCad board for the TrackEncoder USB carrier (modules), rev B.

Run with KiCad's bundled Python so the pcbnew API is available:

  "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" gen/generate_pcb.py
  ~/.local/bin/kicad-python gen/generate_pcb.py            (hermes)

The part and net tables in gen/generate_schematic.py are the single source
of truth: this script imports them, loads each part's real footprint from the
installed KiCad libraries (or the project library), assigns every pad its
net, and places every part by hand from the PLACE table below. A part the
table does not name stops the build.

Rev B is rev A (58 x 47 mm) made as small as it goes (Matt, 2026-11-30): the
spare terminal is gone, the Atom is no longer centred, the GPS board stands
over the SMT parts, three holes for a pegged and clamped case instead of four
corner screws, and the logo is scaled to what is left behind the Atom.

Layout "side", the one that is built, top view, cable edge at the bottom:

  - bottom edge:   the only cable edge. The AtomS3R in the bottom-left
                   corner, its Grove port and USB-C (same end, stacked) 0.6 mm
                   inside the edge; the 3-way CAN terminal right of it, wire
                   entries on the same edge
  - right column:  the MAX-M10S socket above the terminal, its board
                   standing up the right side to the top edge, u.FL at the
                   top-left of it; under that board the CAN transceiver, its
                   clamp, Rs and the three caps; the CANH / CANL pads right
                   of the terminal
  - top strip:     above the Atom: two of the three holes and the 5V, 3V3,
                   GND, G39 and PPS pads between them
  - third hole:    right side, between the GPS socket and the terminal
  - back:          the RYAN shield at 12.5 mm between the Atom's header rows
  - two layers:    a GND pour on each side, every rail as tracks

TE_LAYOUT=stack builds the other arrangement that was tried (terminal beside
the Atom, GPS above the Atom), for comparison only.

Output is placed but unrouted; gen/build_board.py runs this as stage 1 and
carries on through routing. The netclasses live in the .kicad_pro and are
preserved across this script's save -- see read_net_settings() below.
"""

import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import pcbnew  # noqa: E402  (needs KiCad's python)

import generate_schematic as sch  # noqa: E402

# ------------------------------------------------------------------ setup ----

LAYOUT = os.environ.get("TE_LAYOUT", "side")
if LAYOUT not in ("side", "stack"):
    raise SystemExit("TE_LAYOUT must be side or stack")

# What sets the size, layout "side":
#   width  39.0 = the Atom's courtyard (24.54, 0.13 mm in from the left edge)
#                 + 0.53 mm to the GPS board's edge (0.8 mm between the Atom's
#                 body and that board, which stands beside it at 11 mm)
#                 + the GPS board (13.37) + 0.43 mm to the right edge
#   height 31.7 = 0.33 mm from the cable edge to the Atom's courtyard (its
#                 body is 0.6 mm in) + that courtyard (24.55) + 0.1 mm
#                 + a hole: the 6.5 mm keep-clear circle starts at the top
#                 edge, and the stock M3 footprint's 6.94 mm courtyard is what
#                 has to clear the Atom's
# Layout "stack" needs 34.5 x 41.7: the terminal beside the Atom sets the
# width, the GPS board above the Atom the height.
BOARD_W, BOARD_H = {"side": (39.0, 31.7), "stack": (34.5, 41.7)}[LAYOUT]

# The Atom's Grove port and USB-C are on the same end, the USB-C stacked over
# the Grove (Matt, on the part, 2026-10-01), 0.6 mm inside the cable edge.
# make_atom_fp.py puts the footprint origin mid-body across, with the Grove
# edge 9.36 mm below it. The body is 24 mm wide, its courtyard 24.54.
ATOM_INSET = 0.6
ATOM_X = 12.4
ATOM_Y = BOARD_H - ATOM_INSET - 9.36
# The screw terminal's pin row. Its body's wire-entry face is 3.40 mm below
# the row, so 1.1 mm inside the cable edge; its silk reaches 4.13 mm below,
# 0.37 mm inside. (Rev A had it 2 mm further in.)
TERM_Y = BOARD_H - 4.5
FILLET = 1.0   # small: the GPS board's corner stands over the top-right one
OUT = os.path.join(PROJ, "trackencoder-usb-modules.kicad_pcb")
PRO = os.path.join(PROJ, "trackencoder-usb-modules.kicad_pro")


# Netclasses live in the .kicad_pro, and gen/generate_schematic.py is what
# writes them.  This module builds its board with CreateEmptyBoard(), which
# knows only the Default class, and saving that board rewrites the project
# file from the board's own settings -- silently throwing Power and CAN
# away.  Everything downstream then routes at the default 0.2 mm, including
# the 1 A rails, and nothing complains: the widths are legal, just wrong.
#
# So the classes are lifted out before the save and put back after it.

def read_net_settings():
    try:
        with open(PRO, encoding="utf-8") as fh:
            return json.load(fh).get("net_settings")
    except Exception:
        return None


def restore_net_settings(keep):
    if not keep:
        return "none to restore -- run gen/generate_schematic.py first"
    with open(PRO, encoding="utf-8") as fh:
        pro = json.load(fh)
    if pro.get("net_settings") == keep:
        return "unchanged"
    pro["net_settings"] = keep
    with open(PRO, "w", encoding="utf-8") as fh:
        json.dump(pro, fh, indent=2)
    names = [c.get("name") for c in keep.get("classes", [])]
    return "restored %s (%d patterns)" % (
        ", ".join(n for n in names if n), len(keep.get("netclass_patterns", [])))


def _kicad_footprint_dirs():
    """Every installed KiCad's footprint dir, newest version first.

    Newest by NUMBER: sorted() as strings puts "9.0" after "10.0". This was
    a hardcoded 9.0 path until rev B, the one finder in the tree the KiCad
    10 sweep missed."""
    found = glob.glob(r"C:\Program Files\KiCad\*\share\kicad\footprints")
    def ver(d):
        return [int(x) for x in re.findall(r"\d+", d.split(os.sep)[-4])]
    return sorted(found, key=ver, reverse=True)


KICAD_FP = None
for pat in [os.environ.get("KICAD10_FOOTPRINT_DIR") or ""] + _kicad_footprint_dirs() + [
            "/usr/share/kicad/footprints",
            "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"]:
    if os.path.isdir(pat):
        KICAD_FP = pat
        break

PROJECT_FP = os.path.join(PROJ, "footprints")


def full_value(p):
    """'100nF' + '100V' -> '100nF 100V'.

    The schematic tables split ratings out of VALUE so review tools can
    parse them, but the placement table below is keyed on the rating as
    written, which reads better and disambiguates (there are 16 V and
    50 V 100nF parts). Reassemble for lookup only; the board's own VALUE
    field stays bare, matching the schematic.
    """
    return " ".join(x for x in (p["value"], p.get("voltage", ""),
                                p.get("tolerance", "")) if x)


def mm(v):
    return pcbnew.FromMM(v)


def pt(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def lib_path(lib):
    if os.path.isdir(os.path.join(PROJECT_FP, lib + ".pretty")):
        return os.path.join(PROJECT_FP, lib + ".pretty")
    return os.path.join(KICAD_FP, lib + ".pretty")


# --------------------------------------------------------------- placement ----

# Every part, by hand. Keyed on (sheet, value, pad-net signature) so the
# table survives reference renumbering; (x, y, rotation_degrees) in mm.
# Duplicate keys (the two {+3V3, GND} 100nF) are taken in table order, which
# is the schematic's order: CAN first, then GPS.
#
# The logo, 12.5 x 13.42 mm of ink, is centred between the Atom's header rows
# on the back: 13.54 mm from pad edge to pad edge, so 0.5 mm each side. No
# through-hole pad and no via inside its box; nothing is placed on the front
# over it either, so no part needs a via there.
#
# Heights that make the placement legal (mech/board-mech.json has them all):
# the GPS board's underside is 11.0 mm up (8.5 mm socket + its own 2.5 mm
# header plastic) and the module under it hangs to about 8.6 mm; the tallest
# part below it is the 1206 at 1.8 mm, so 6.8 mm clear. Nothing is placed
# under the Atom, which sits 2.5 mm up on its header plastic.
LOGO_POS = (ATOM_X, ATOM_Y)
if LAYOUT == "side":
    GPS_V = (37.17, 14.72)     # the socket's pin 1 (V), turned 180
    TERM_X = 26.97             # the terminal's pin 1 (CANH)
    HOLES = [(3.3, 3.25), (21.7, 3.25), (35.7, 20.05)]
    PADS = {"5V tap": (9.0, 2.5), "3V3 tap": (12.5, 2.5), "GND tap": (16.0, 2.5),
            "G39": (8.0, 5.5), "GPS_PPS": (13.2, 5.5),
            "CANH": (36.6, 25.8), "CANL": (36.6, 29.4)}
    # The second row's names go beside their pads: above them is the first row.
    LABEL_RIGHT = ("SPARE_G39", "GPS_PPS")
else:
    GPS_V = (32.67, 14.72)
    TERM_X = 26.97
    HOLES = [(3.3, 3.25), (17.0, 3.25), (30.9, 20.6)]
    PADS = {"5V tap": (3.0, 9.5), "3V3 tap": (6.5, 9.5), "GND tap": (10.0, 9.5),
            "G39": (3.0, 13.2), "GPS_PPS": (6.5, 13.2),
            "CANH": (27.5, 27.0), "CANL": (31.5, 27.0)}
    LABEL_RIGHT = ()
_GX = GPS_V[0] - 37.17         # the parts under the GPS board move with it

PLACE = [
    # sheet, value, pad nets (None = any), (x, y, rot)
    # -- the Atom, and the CAN terminal beside it on the same edge. XY308 at
    # 0: pins run right from pin 1 (CANH, CANL, GND), wires enter from the
    # bottom edge; courtyard 2.05 mm left of pin 1, 7.13 right.
    ("Carrier", "AtomS3R",     None,              (ATOM_X, ATOM_Y, 0)),
    ("Carrier", "CAN bus",     None,              (TERM_X, TERM_Y,  0)),
    # -- the GPS turned 180 so its board runs up from the socket, u.FL at the
    # top (far) end, facing up; the antenna pigtail leaves over the top edge.
    ("Carrier", "MAX-M10S",    None,              (GPS_V[0], GPS_V[1], 180)),
    # -- under the GPS board, in a row across it: C1, U1, D1. U1 at 0: D /
    # GND / VCC / R down its left side, toward the Atom; Rs / CANH / CANL /
    # Vref down its right. C1 stands beside pins 2 and 3, GND pad up, 3V3 pad
    # down. R1 above pin 8. The clamp right of the bus pins, turned 270: its
    # two line pads up, CANL left (nearer U1's pin 6) and CANH right, ground
    # down. The GPS's own caps below U1, by the socket's V and G pins.
    ("Carrier", "100nF 16V", {"+3V3", "GND"},     (26.37 + _GX,  6.2,  90)),
    ("Carrier", "SN65HVD230",  None,              (31.13 + _GX,  6.2,   0)),
    ("Carrier", "PESD1CAN",    None,              (36.61 + _GX,  7.3, 270)),
    ("Carrier", "0R",          None,              (35.0 + _GX,   2.0,   0)),
    ("Carrier", "100nF 16V", {"+3V3", "GND"},     (35.9 + _GX,  11.4, 180)),
    ("Carrier", "10uF 16V",    None,              (30.5 + _GX,  11.2, 180)),
    ("Carrier", "RYAN logo",   None,              (LOGO_POS[0], LOGO_POS[1], 0)),
] + [("Carrier", value, None, (x, y, 0)) for value, (x, y) in PADS.items()]

# Mounting holes: 3.2 mm, for 2.8 mm case pegs. Three, because a fourth does
# not fit without growing the board (Matt, 2026-11-30: then three, well
# spread, not in a line). Each keeps a 6.5 mm circle clear on both faces: a
# standoff under the board and a lid post on top.
HOLE_CLEAR = 6.5

# Silkscreen for the screw terminal, keyed by the net on the pad. Whoever
# is under the dash with a crimp tool has the board in one hand and no
# schematic, and "J1" tells them nothing. The net name does.
PAD_LABELS = {
    "GND":       "GND",
    "CANH":      "CANH",
    "CANL":      "CANL",
    "+3V3":      "3V3",
    "SPARE_G39": "G39",
}
# Four characters at 1.0 mm is wider than the 2.54 mm pitch, so the names
# stand on end, one per pad, reading up from just above the terminal body.
LABEL_H = 1.0

# The test points, named above each -- the designator is hidden, the net is
# what matters.
TP_LABELS = {
    "+5V": "5V", "GND": "GND", "+3V3": "3V3",
    "CANH": "CANH", "CANL": "CANL", "SPARE_G39": "G39", "GPS_PPS": "PPS",
}
SMALL_H = 0.8

TITLE_PITCH = 2.2
# Front silk text blocks: (lines, centre of the first line). Under the Atom,
# the one part of the front with nothing on it: read with the Atom off.
_AY = ATOM_Y - 21.54
SILK_BLOCKS = [
    (("TRACKENCODER", "USB CARRIER"),           (ATOM_X,  9.0 + _AY)),
    (("rev B  2026",),                          (ATOM_X, 17.6 + _AY)),
    (("power:", "Atom USB-C"),                  (ATOM_X, 22.2 + _AY)),
]


# ------------------------------------------------------------------ build ----

def load_footprint(fpid):
    lib, name = fpid.split(":", 1)
    fp = pcbnew.FootprintLoad(lib_path(lib), name)
    if fp is None:
        raise SystemExit("footprint not found: " + fpid)
    return fp


def courtyard_box(fp):
    """Board-coordinate bounding box of a footprint's courtyard.

    Built from the courtyard graphics directly rather than from
    GetCourtyard(). That call returns a cached polygon which pcbnew does not
    reliably re-transform after a script rotates a footprint, so for a
    rotated connector it kept describing an unrotated outline a few
    millimetres from where the part actually is. Each graphic item's own
    GetBoundingBox() is already in board coordinates and already rotated,
    so summing them needs no transform of our own.
    """
    xs, ys = [], []
    for g in fp.GraphicalItems():
        if g.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
            bb = g.GetBoundingBox()
            xs += [bb.GetLeft(), bb.GetRight()]
            ys += [bb.GetTop(), bb.GetBottom()]
    if not xs:
        return None
    return pcbnew.BOX2I(pcbnew.VECTOR2I(min(xs), min(ys)),
                        pcbnew.VECTOR2I(max(xs) - min(xs), max(ys) - min(ys)))


def main():
    sch.assign_refs()

    board = pcbnew.CreateEmptyBoard()
    board.SetCopperLayerCount(2)
    bds = board.GetDesignSettings()
    # JLCPCB's two-layer process wants 0.3 mm via drills; the Power class
    # vias are 0.85 / 0.4 and the Default 0.6 / 0.3, both inside it.
    bds.m_MinThroughDrill = mm(0.3)

    # --- nets -------------------------------------------------------------
    netnames = set()
    for sh in sch.SHEETS:
        for p in sh["parts"]:
            netnames.update(p["pins"].values())
    nets = {}
    for name in sorted(netnames):
        item = pcbnew.NETINFO_ITEM(board, name)
        board.Add(item)
        nets[name] = item

    # --- board outline (rounded rectangle) --------------------------------
    def edge_line(x1, y1, x2, y2):
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(pt(x1, y1))
        s.SetEnd(pt(x2, y2))
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(mm(0.1))
        board.Add(s)

    def edge_arc(cx, cy, sx, sy, angle):
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_ARC)
        s.SetCenter(pt(cx, cy))
        s.SetStart(pt(sx, sy))
        s.SetArcAngleAndEnd(pcbnew.EDA_ANGLE(angle, pcbnew.DEGREES_T), False)
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(mm(0.1))
        board.Add(s)

    f, W, H = FILLET, BOARD_W, BOARD_H
    edge_line(f, 0, W - f, 0)
    edge_line(W, f, W, H - f)
    edge_line(W - f, H, f, H)
    edge_line(0, H - f, 0, f)
    edge_arc(f, f, 0, f, 90)
    edge_arc(W - f, f, W - f, 0, 90)
    edge_arc(W - f, H - f, W, H - f, 90)
    edge_arc(f, H - f, f, H, 90)

    # --- silkscreen helpers -----------------------------------------------
    def silk(text, x, y, angle=0, height=LABEL_H, thickness=0.15,
             justify=pcbnew.GR_TEXT_H_ALIGN_CENTER):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(text)
        t.SetLayer(pcbnew.F_SilkS)
        t.SetPosition(pt(x, y))
        t.SetTextSize(pcbnew.VECTOR2I(mm(height), mm(height)))
        t.SetTextThickness(mm(thickness))
        t.SetTextAngle(pcbnew.EDA_ANGLE(angle, pcbnew.DEGREES_T))
        t.SetHorizJustify(justify)
        t.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
        board.Add(t)
        return t

    # --- load, net, and place every part ----------------------------------
    placed, hole_parts, unplaced = [], [], []
    place_index = {}
    for sheet_name, value, netset, pos in PLACE:
        key = (sheet_name, value,
               frozenset(netset) if netset is not None else None)
        place_index.setdefault(key, []).append(pos)

    for sh in sch.SHEETS:
        for p in sh["parts"]:
            if p["prefix"].startswith("#"):
                continue
            fp = load_footprint(p["footprint"])
            fp.SetReference(p["ref"])
            fp.SetValue(p["value"])
            # A NOT FITTED part would carry KiCad's own DNP flag as well as the
            # note export_fab reads. This board has none.
            if (p["note"] or "").upper().startswith("NOT FITTED"):
                fp.SetDNP(True)
            for pad in fp.Pads():
                net = p["pins"].get(pad.GetNumber())
                if net is not None:
                    pad.SetNet(nets[net])
            # Solid plane connections rather than thermal spokes for
            # through-hole pads on a plane net, whose spokes get starved by
            # the surrounding via field.
            full = getattr(pcbnew, "ZONE_CONNECTION_FULL", None)
            if full is not None:
                for pad in fp.Pads():
                    thru = pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH
                    if thru and p["pins"].get(pad.GetNumber()) in ("GND", "+5V"):
                        pad.SetLocalZoneConnection(full)

            board.Add(fp)

            if p["footprint"].startswith("MountingHole"):
                hole_parts.append(fp)
                continue
            netset = frozenset(p["pins"].values())
            hit = None
            fv = full_value(p)
            for key in ((sh["name"], fv, netset),
                        (sh["name"], fv, None)):
                lst = place_index.get(key)
                if lst:
                    hit = lst.pop(0)
                    break
            if hit is None:
                unplaced.append("%s %s (%s)" % (p["ref"], fv, sh["name"]))
                continue
            x, y, rot = hit
            fp.SetOrientationDegrees(rot)
            fp.SetPosition(pt(x, y))
            if ":Logo_Ryan" in p["footprint"]:
                # Drawn on F.SilkS; flipping puts it on B.SilkS, mirrored so
                # it reads the right way round from below.
                fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
            placed.append(fp)

    for fp, (x, y) in zip(hole_parts, HOLES):
        fp.SetPosition(pt(x, y))

    # A part the table does not name has no business on the board. The old
    # shelf packer would have dropped it somewhere plausible and said
    # nothing.
    if unplaced:
        raise SystemExit("not in PLACE: " + ", ".join(unplaced))
    unused = [k for k, v in place_index.items() if v]
    if unused:
        raise SystemExit("PLACE entries that matched no part: %r" % unused)

    # Courtyard overlaps, including the holes -- a hole is a part: it has a
    # courtyard, it has a washer, and a screw through it does not care that
    # the netlist is clean.
    boxes = []
    hole_rings = []
    for fp in hole_parts:
        # A hole's courtyard is a circle (6.94 mm on the stock M3 footprint),
        # which is what KiCad's DRC tests; as a box it would claim corners
        # nothing is in.
        bb = courtyard_box(fp)
        hole_rings.append((fp.GetReference(), pcbnew.ToMM(fp.GetPosition().x),
                           pcbnew.ToMM(fp.GetPosition().y),
                           pcbnew.ToMM(bb.GetWidth()) / 2.0))
    for fp in placed:
        bb = courtyard_box(fp)
        if bb is None:
            # Only the logo has no courtyard: it is silkscreen on the back.
            continue
        boxes.append((fp.GetReference(), fp.GetValue()[:14],
                      pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()),
                      pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom())))
    clashes = 0
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            r1, v1, ax1, ay1, ax2, ay2 = boxes[i]
            r2, v2, bx1, by1, bx2, by2 = boxes[j]
            ox = min(ax2, bx2) - max(ax1, bx1)
            oy = min(ay2, by2) - max(ay1, by1)
            if ox > 0.01 and oy > 0.01:
                print("  CLASH %s(%s) x %s(%s): dx=%.2f dy=%.2f" %
                      (r1, v1, r2, v2, ox, oy))
                clashes += 1
    for href, hx, hy, hr in hole_rings:
        for r2, v2, bx1, by1, bx2, by2 in boxes:
            dx = max(bx1 - hx, 0.0, hx - bx2)
            dy = max(by1 - hy, 0.0, hy - by2)
            if (dx * dx + dy * dy) ** 0.5 < hr - 0.005:
                print("  CLASH %s x %s(%s): %.2f mm inside the hole's courtyard"
                      % (href, r2, v2, hr - (dx * dx + dy * dy) ** 0.5))
                clashes += 1
    if clashes:
        raise SystemExit("%d courtyard clashes in PLACE" % clashes)

    # --- perimeter keepout -------------------------------------------------
    # Copper-to-edge clearance is 0.5 mm; an autorouter reading the Specctra
    # export does not know that rule, so the band is made an explicit rule
    # area.  It also pulls the plane pours back from the routed edge.
    band = 0.6
    for x1, y1, x2, y2 in ((0, 0, W, band), (0, H - band, W, H),
                           (0, 0, band, H), (W - band, 0, W, H)):
        ka = pcbnew.ZONE(board)
        ka.SetIsRuleArea(True)
        # KiCad 10 renamed SetDoNotAllowCopperPour -> SetDoNotAllowZoneFills.
        no_pour = getattr(ka, "SetDoNotAllowZoneFills", None) or ka.SetDoNotAllowCopperPour
        no_pour(True)
        ka.SetDoNotAllowTracks(True)
        ka.SetDoNotAllowVias(True)
        ka.SetLayerSet(pcbnew.LSET.AllCuMask(2))
        olk = ka.Outline()
        olk.NewOutline()
        for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2)):
            olk.Append(mm(x), mm(y))
        board.Add(ka)

    # --- no vias through the logo ------------------------------------------
    # A via is a hole, and a hole through the shield is a hole in the print.
    # Tracks may still cross under it: silk prints over solder mask either way.
    # The box is the logo's silk extent plus 0.3 mm.
    xs, ys = [], []
    for fp in placed:
        if not fp.GetReference().startswith("LOGO"):
            continue
        for g in fp.GraphicalItems():
            if g.GetLayer() == pcbnew.B_SilkS:
                bb = g.GetBoundingBox()
                xs += [pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetRight())]
                ys += [pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetBottom())]
    if not xs:
        raise SystemExit("logo not found on B.SilkS")
    lx1, ly1, lx2, ly2 = min(xs) - 0.3, min(ys) - 0.3, max(xs) + 0.3, max(ys) + 0.3
    ka = pcbnew.ZONE(board)
    ka.SetIsRuleArea(True)
    ka.SetZoneName("logo: no vias")
    (getattr(ka, "SetDoNotAllowZoneFills", None) or ka.SetDoNotAllowCopperPour)(False)
    ka.SetDoNotAllowTracks(False)
    ka.SetDoNotAllowVias(True)
    ka.SetDoNotAllowPads(False)
    ka.SetDoNotAllowFootprints(False)
    ka.SetLayerSet(pcbnew.LSET.AllCuMask(2))
    olk = ka.Outline()
    olk.NewOutline()
    for x, y in ((lx1, ly1), (lx2, ly1), (lx2, ly2), (lx1, ly2)):
        olk.Append(mm(x), mm(y))
    board.Add(ka)
    print("logo        : x %.2f..%.2f  y %.2f..%.2f, no vias" % (lx1, lx2, ly1, ly2))

    # --- footprint keepouts, promoted to board level ------------------------
    # Rule areas inside a footprint are invisible to the Specctra export;
    # board-level ones are exported, and gen/maze_route.py reads them too.
    promoted = 0
    for fp in board.GetFootprints():
        for z in list(fp.Zones()):
            if not z.GetIsRuleArea():
                continue
            ka = pcbnew.ZONE(board)
            ka.SetIsRuleArea(True)
            (getattr(ka, "SetDoNotAllowZoneFills", None)
             or ka.SetDoNotAllowCopperPour)(z.GetDoNotAllowZoneFills()
                                            if hasattr(z, "GetDoNotAllowZoneFills")
                                            else z.GetDoNotAllowCopperPour())
            ka.SetDoNotAllowTracks(z.GetDoNotAllowTracks())
            ka.SetDoNotAllowVias(z.GetDoNotAllowVias())
            ka.SetZoneName(z.GetZoneName())
            ka.SetLayerSet(z.GetLayerSet())
            src, dst = z.Outline(), ka.Outline()
            for i in range(src.OutlineCount()):
                dst.NewOutline()
                oc = src.Outline(i)
                for j in range(oc.PointCount()):
                    pt_ = oc.CPoint(j)
                    dst.Append(pt_.x, pt_.y)
            board.Add(ka)
            promoted += 1

    # --- inner-layer planes ------------------------------------------------
    def plane(layer, netname):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(nets[netname])
        z.SetLocalClearance(mm(0.3))
        z.SetMinThickness(mm(0.25))
        ol2 = z.Outline()
        ol2.NewOutline()
        for x, y in ((0, 0), (W, 0), (W, H), (0, H)):
            ol2.Append(mm(x), mm(y))
        board.Add(z)
        return z

    # Rev C is two-layer: GND pours on BOTH outer layers, no rail pour.
    # Every rail routes as tracks at its netclass width; the pours refill
    # around them afterwards as copper in parallel. export_dsn.py strips the
    # pours from what the router sees, so it cannot treat GND as "already
    # connected" and leave a pad on an island -- which is how two boards
    # came back with dead GND slivers before that rule existed.
    plane(pcbnew.B_Cu, "GND")
    plane(pcbnew.F_Cu, "GND")

    # --- silkscreen: labels, title ------------------------------------------
    # Rotated 90 with left justification, the anchor is the foot of the text
    # and it reads upward from there: every name shares a baseline 0.35 mm
    # above the terminal's courtyard, whatever its length.
    labelled = 0
    for fp in board.GetFootprints():
        fpid = str(fp.GetFPIDAsString())
        if "TerminalBlock" in fpid:
            foot_y = pcbnew.ToMM(courtyard_box(fp).GetTop()) - 0.35
            for pad in fp.Pads():
                name = PAD_LABELS.get(pad.GetNetname())
                if not name:
                    continue
                silk(name, pcbnew.ToMM(pad.GetPosition().x), foot_y,
                     angle=90, justify=pcbnew.GR_TEXT_H_ALIGN_LEFT)
                labelled += 1
        elif fp.GetReference().startswith("TP"):
            for pad in fp.Pads():
                name = TP_LABELS.get(pad.GetNetname())
                if not name:
                    continue
                if pad.GetNetname() in LABEL_RIGHT:
                    silk(name, pcbnew.ToMM(pad.GetPosition().x) + 1.45,
                         pcbnew.ToMM(pad.GetPosition().y), height=SMALL_H,
                         justify=pcbnew.GR_TEXT_H_ALIGN_LEFT)
                else:
                    silk(name, pcbnew.ToMM(pad.GetPosition().x),
                         pcbnew.ToMM(pad.GetPosition().y) - 1.6, height=SMALL_H)
                labelled += 1

    for lines, (tx, ty) in SILK_BLOCKS:
        for i, line in enumerate(lines):
            silk(line, tx, ty + i * TITLE_PITCH)

    # --- orientation marks -------------------------------------------------
    # A pin-1 dot beside every IC and connector, a "+" beside every polarised
    # capacitor's positive pad, and both of them on the back as well where the
    # part is through-hole. These are the marks somebody populating the board
    # by hand looks for, and the ones that stop a module or an electrolytic
    # going in the wrong way round; the courtyard and the reference designator
    # say nothing about which end is pin 1.
    import math

    def _shape(kind, layer, filled=False, width=0.15):
        s = pcbnew.PCB_SHAPE(board, kind)
        s.SetLayer(layer)
        s.SetWidth(mm(width))
        if filled:
            s.SetFilled(True)
        board.Add(s)
        return s

    def mark_dot(x, y, layer, r=0.3):
        s = _shape(pcbnew.SHAPE_T_CIRCLE, layer, filled=True)
        s.SetCenter(pt(x, y))
        s.SetEnd(pt(x + r, y))

    def mark_plus(x, y, layer, a=0.45):
        for x1, y1, x2, y2 in ((x - a, y, x + a, y), (x, y - a, x, y + a)):
            s = _shape(pcbnew.SHAPE_T_SEGMENT, layer)
            s.SetStart(pt(x1, y1))
            s.SetEnd(pt(x2, y2))

    def clear_spot(x, y):
        """Silk on a pad is scraped off at the fab, so a mark has to sit
        beside the copper, not on it, and inside the board edge. It also
        stays off the parts' own outlines and text, or it reads as part of
        them."""
        if not (0.6 <= x <= W - 0.6 and 0.6 <= y <= H - 0.6):
            return False
        here = pt(x, y)
        for f in board.GetFootprints():
            for pad in f.Pads():
                if pad.HitTest(here, mm(0.3)):
                    return False
            for g in f.GraphicalItems():
                if g.GetLayer() == pcbnew.F_SilkS and g.HitTest(here, mm(0.45)):
                    return False
        return True

    # A ground pad on a surface-mount part connects to the pour solidly, not
    # through a thermal relief. On a two-layer board the pour is the return
    # path, and a fine pad's relief comes out with a single spoke, which is
    # both a DRC error ("starved thermal") and a real bit of impedance in the
    # return. The through-hole terminals keep their reliefs, where a relief is
    # what makes hand-soldering a plane possible.
    solid = 0
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetname() == "GND" and pad.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
                pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
                solid += 1
    print("zone joins  : %d SMD ground pads connected solid" % solid)

    marked, skipped = 0, []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        pads = list(fp.Pads())
        pad1 = next((p for p in pads if p.GetNumber() == "1"), None)
        if pad1 is None or len(pads) < 2:
            continue
        polarised = "CP_Elec" in str(fp.GetFPIDAsString())
        if not polarised and ref[:1] not in ("U", "J"):
            continue
        # The centroid of the pads, not the footprint origin: a connector's
        # origin IS pad 1, which gives no direction to push the dot in.
        fx = sum(pcbnew.ToMM(p.GetPosition().x) for p in pads) / len(pads)
        fy = sum(pcbnew.ToMM(p.GetPosition().y) for p in pads) / len(pads)
        px, py = pcbnew.ToMM(pad1.GetPosition().x), pcbnew.ToMM(pad1.GetPosition().y)
        dx, dy = px - fx, py - fy
        norm = math.hypot(dx, dy)
        if norm < 0.01:
            continue
        bb = pad1.GetBoundingBox()
        reach = pcbnew.ToMM(max(bb.GetWidth(), bb.GetHeight())) / 2.0 + 0.8
        ux, uy = dx / norm, dy / norm
        # Straight out past pad 1 first; if that spot is over copper -- the
        # Atom's two rows sit close enough that it can be -- try either side.
        for cx, cy in ((ux, uy), (-uy, ux), (uy, -ux)):
            mx, my = px + cx * reach, py + cy * reach
            if clear_spot(mx, my):
                break
        else:
            skipped.append(ref)
            continue
        through = any(p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH for p in pads)
        layers = [pcbnew.F_SilkS] + ([pcbnew.B_SilkS] if through else [])
        for layer in layers:
            (mark_plus if polarised else mark_dot)(mx, my, layer)
        marked += 1
    print("orientation : %d marks (pin 1 / polarity)%s"
          % (marked, ", no room for %s" % ", ".join(skipped) if skipped else ""))

    board.SetFileName(OUT)
    keep = read_net_settings()
    pcbnew.SaveBoard(OUT, board)
    restored = restore_net_settings(keep)

    print("silk labels : %d pins, %d text lines, logo on the back"
          % (labelled, sum(len(lines) for lines, _ in SILK_BLOCKS)))
    print("board       : %s" % OUT)
    print("netclasses  : %s" % restored)
    print("size        : %.1f x %.1f mm, 2 layer" % (W, H))
    n_fp = len(list(board.GetFootprints()))
    print("footprints  : %d (%d placed, %d holes)" % (n_fp, len(placed), len(hole_parts)))
    print("nets        : %d" % len(nets))
    print("keepouts    : %d promoted from footprints" % promoted)


if __name__ == "__main__":
    main()
