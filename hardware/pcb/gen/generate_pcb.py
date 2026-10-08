#!/usr/bin/env python3
"""
Generate the KiCad board for the AtomS3R carrier, rev A.

Run with KiCad's bundled Python so the pcbnew API is available:

  "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" gen/generate_pcb.py

The part and net tables in gen/generate_schematic.py are the single source
of truth: this script imports them, loads each part's real footprint from the
installed KiCad libraries (or the project library), assigns every pad its
net, and places every part by hand from the PLACE table below. A part the
table does not name stops the build.

Layout, top view:

  - corners:       an M3 hole in each (Matt, 2026-10-01)
  - bottom edge:   every cable (Matt, 2026-10-01), so the housing has one
                   wall of openings: the harness terminal left of the Atom,
                   the AtomS3R centred with its Grove port and USB-C (same
                   end, stacked) at the edge, the spare terminal right of it
  - left:          the fuse and reverse block just above the harness
                   terminal, the clamp and input caps up by the buck
  - top left:      the MP1584 on its pins, IN on the left, OUT on the right
  - top middle:    the 5 V output caps, the back-feed Schottky, four taps
  - right:         the MAX-M10S socket, its board standing below the
                   top-right hole so a driver reaches every screw
  - centre:        the CAN transceiver and its clamp, SMD only, and beside
                   it the K-line option's L9637D, for an AtomS3R Ext only,
                   with its KTX / KRX wire pads right of the Atom
  - right:         the title, and the probe pads above the spare terminal
  - back:          the RYAN shield, centred over the Atom, behind the
                   SMD-only middle of the board
  - two layers:    a GND pour on each side, every rail as tracks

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

BOARD_W = 68.0
BOARD_H = 64.0
# Width was the top row, 66 mm: MP1584, the 5 V parts, the GPS. The 5-way
# harness terminal (K on its own screw, Matt 2026-10-05) needs 2.54 mm more
# beside the Atom, so 68. Height is the top row, the logo's 29 mm of ink
# under it, and the Atom's header rows under that.

# The Atom is centred on the bottom edge, its body 0.6 mm inside it. Its
# Grove port and USB-C are on the same end, the USB-C stacked over the Grove
# (Matt, on the part, 2026-10-01), so both plugs come straight off the
# bottom edge, between the two bottom corner holes. make_atom_fp.py puts the
# footprint origin mid-body across, with the Grove edge 9.36 mm below it.
ATOM_INSET = 0.6
ATOM_X = BOARD_W / 2.0
ATOM_Y = BOARD_H - ATOM_INSET - 9.36
# Both screw terminals' pin rows: their silk reaches 4.13 mm below the row,
# so this keeps it 2.4 mm inside the bottom edge.
TERM_Y = BOARD_H - 6.5
FILLET = 3.0
OUT = os.path.join(PROJ, "atoms3r-carrier.kicad_pcb")
PRO = os.path.join(PROJ, "atoms3r-carrier.kicad_pro")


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
for pat in _kicad_footprint_dirs() + [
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
# The logo's ink is centred over the Atom at LOGO_POS, about x 19.6..46.7,
# y 18.6..47.6 on the back: between the MP1584's pins above and the Atom's
# header pins below. No through-hole pad sits in that box, so the probe pads
# are on the right and VBAT's is under the terminal; only SMD parts go on the
# front over it.
#
# The Atom stands 2.5 mm up on its header's spacer, so its courtyard is its
# whole body. The GPS stands about 11 mm up on its socket and its courtyard
# is the socket alone; its two bypass caps sit under its board.
LOGO_POS = (ATOM_X, 33.5)
PLACE = [
    # sheet, value, pad nets (None = any), (x, y, rot)
    # -- 12 V in: terminal on the bottom edge, centred between the
    # bottom-left hole and the Atom. XY308 at 0: pins run right from pin 1,
    # wires enter from the bottom edge; courtyard 2.04 mm past the end pins,
    # 3.62 mm up and 3.92 mm down from the row. The fuse and the reverse
    # block sit right above it so the unfused 12 V trace is short; their
    # names leave room for the terminal's labels, which stand 4.5 mm tall.
    # Five ways since the K-line option: 0.8 mm further left than the 4-way
    # sat, its courtyard 0.3 mm clear of both the hole and the Atom.
    ("Carrier", "Car",         None,              ( 9.26, TERM_Y,  0)),
    ("Carrier", "0.75A",       None,              (14.0, 46.5,   0)),
    ("Carrier", "SS34", {"VBAT_FUSED", "VBAT_F"}, (14.0, 42.0,   0)),
    ("Carrier", "SMCJ26A",     None,              (15.5, 22.0,   0)),
    ("Carrier", "10uF 50V",    None,              ( 4.5, 21.5,  90)),
    ("Carrier", "100nF 50V",   None,              ( 8.0, 21.5,  90)),
    ("Carrier", "VBAT_F",      None,              ( 6.0, 41.5,   0)),
    # -- the buck, IN on the left (VBAT_F side), OUT on the right
    ("Carrier", "MP1584 buck", None,              (19.5,  9.8,   0)),
    ("Carrier", "22uF 16V",  {"+5V", "GND"},      (33.5, 14.0,  90)),
    ("Carrier", "100nF 16V", {"+5V", "GND"},      (33.5,  9.0,  90)),
    ("Carrier", "SS34",      {"+5V", "+5V_ATOM"}, (37.5, 12.0,  90)),
    ("Carrier", "22uF 16V",  {"+5V_ATOM", "GND"}, (41.5, 14.0,  90)),
    ("Carrier", "100nF 16V", {"+5V_ATOM", "GND"}, (41.5,  9.0,  90)),
    ("Carrier", "5V tap",      None,              (34.0,  3.5,   0)),
    ("Carrier", "GND tap",     None,              (37.5,  3.5,   0)),
    ("Carrier", "3V3 tap",     None,              (41.0,  3.5,   0)),
    ("Carrier", "GND tap",     None,              (44.5,  3.5,   0)),
    # -- CAN, SMD only, over the logo. U2 turned 180 so CANH / CANL face the
    # terminal and D / R face the Atom.
    ("Carrier", "PESD1CAN",    None,              (24.0, 31.5,   0)),
    ("Carrier", "SN65HVD230",  None,              (30.5, 31.0, 180)),
    ("Carrier", "100nF 16V", {"+3V3", "GND"},     (37.0, 31.0,  90)),
    ("Carrier", "0R",          None,              (28.5, 36.5,   0)),
    # -- probe points, a row right of the Atom, under the spare terminal
    ("Carrier", "CANH",        None,              (48.5, 41.0,   0)),
    ("Carrier", "CANL",        None,              (52.0, 41.0,   0)),
    ("Carrier", "G39",         None,              (55.5, 41.0,   0)),
    ("Carrier", "GPS_PPS",     None,              (59.0, 41.0,   0)),
    # -- the Atom, and the GPS turned 180 so its board runs up from the
    # socket, u.FL up. Its board's top edge is 9.4 mm down, 5.9 mm from the
    # top-right hole's centre: it used to sit over that hole, and a nut
    # driver could not reach the screw with the GPS fitted (Matt,
    # 2026-10-01). Its caps sit under its board, 5.9 mm above the socket row.
    ("Carrier", "AtomS3R",     None,              (ATOM_X, ATOM_Y, 0)),
    ("Carrier", "MAX-M10S",    None,              (63.6, 23.5, 180)),
    ("Carrier", "10uF 16V",    None,              (62.5, 17.6,  90)),
    ("Carrier", "100nF 16V", {"+3V3", "GND"},     (59.0, 17.6,  90)),
    ("Carrier", "RYAN logo",   None,              (LOGO_POS[0], LOGO_POS[1], 0)),
    # -- the spare terminal on the bottom edge, centred between the Atom
    # and the bottom-right hole, the same way round as the harness one.
    ("Carrier", "Spare",       None,              (49.6, TERM_Y,  0)),
    # -- the K-line option (Matt, 2026-10-05), NOT FITTED on the CAN-only
    # build: the L9637D beside the SN65HVD230, turned 180 so TX, VCC and RX
    # face the column of its parts right of it, just outside the logo's
    # no-via box, and K and VS face left, the way K goes to J1. The 1 W K
    # pull-up sits under it. The {+5V, GND} 100nF here is C10: the power
    # block's comes first in the table and takes C4.
    ("Carrier", "L9637D",      None,              (42.5, 30.5, 180)),
    # R4 and R5 are both 1k since the review of 2026-10-08 (R4 was 4.7k), so
    # both are keyed by their nets as well as their value.
    ("Carrier", "1k",   {"+3V3", "KL_TX"},      (49.8, 27.0,   0)),
    ("Carrier", "100nF 16V", {"+5V", "GND"},      (49.8, 29.9,   0)),
    ("Carrier", "33k",         None,              (49.8, 32.6,   0)),
    ("Carrier", "68k",         None,              (49.8, 35.3, 180)),
    ("Carrier", "1k",   {"VBAT_F", "K_LINE"},   (42.5, 36.6, 180)),
    # The two wire pads the Ext's flying leads land on, right of the Atom
    # under the probe row, the side its G17 / G21 leads come down.
    ("Carrier", "KTX",         None,              (49.5, 45.5,   0)),
    ("Carrier", "KRX",         None,              (53.0, 45.5,   0)),
]

# Mounting holes, one in each corner, 3.5 mm in: a 59 x 57 mm rectangle,
# every one clear of the modules so the board goes in and out of its box
# fully built. An M3 washer is 6.98 mm across.
HOLES = [(3.5, 3.5), (3.5, BOARD_H - 3.5), (BOARD_W - 3.5, 3.5),
         (BOARD_W - 3.5, BOARD_H - 3.5)]

# Silkscreen for the screw terminal, keyed by the net on the pad. Whoever
# is under the dash with a crimp tool has the board in one hand and no
# schematic, and "J1" tells them nothing. The net name does. The terminal
# stands on the left edge, so each name reads left to right beside its pad.
PAD_LABELS = {
    "VBAT_IN":   "+12V",
    "GND":       "GND",
    "CANH":      "CANH",
    "CANL":      "CANL",
    "K_LINE":    "K",
    "+3V3":      "3V3",
    "SPARE_G39": "G39",
}
# Four characters at 1.0 mm is wider than the 2.54 mm pitch, so the names
# stand on end, one per pad, reading up from just above the terminal body.
LABEL_H = 1.0

# The test points, named above each -- the designator is hidden, the net is
# what matters.
TP_LABELS = {
    "+5V": "5V", "GND": "GND", "+3V3": "3V3", "VBAT_F": "VBAT",
    "CANH": "CANH", "CANL": "CANL", "SPARE_G39": "G39", "GPS_PPS": "PPS",
    "KL_TX": "KTX", "KL_RX": "KRX",
}
SMALL_H = 0.8

TITLE_PITCH = 2.2
# Front silk text blocks: (lines, centre of the first line). The revision
# sits under D2 and the maker's name under that, centred on one line in the
# clear patch left of the CAN chip (Matt, 2026-10-01); the board's name
# takes the right edge between the GPS and the probe pads.
SILK_BLOCKS = [
    (("ATOMS3R", "CARRIER"),                    (58.5, 31.0)),
    (("rev A  2026",),                          (15.0, 27.8)),
    (("Ryan 3D Printing", "and Design"),        (15.0, 34.6)),
    # U2 is CAN, on every board; U3 the K-line, fitted only for an AtomS3R
    # Ext, whose proto pins G17 / G21 are wired to the KTX / KRX pads (Matt,
    # 2026-10-05). The proto pin each pad takes is printed under it.
    (("CAN",),                                  (30.5, 22.6)),
    (("K-LINE: Ext only",),                     (42.5, 22.6)),
    (("G17",),                                  (49.5, 47.6)),
    (("G21",),                                  (53.0, 47.6)),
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
            # The K-line option's parts carry KiCad's own DNP flag as well as
            # the NOT FITTED note export_fab reads, so the renders and the STL
            # show the CAN build, not both transceivers.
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
            if p["footprint"].endswith(":Logo_Ryan"):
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
    for fp in placed + hole_parts:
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
                silk(name, pcbnew.ToMM(pad.GetPosition().x),
                     pcbnew.ToMM(pad.GetPosition().y) - 2.1, height=SMALL_H)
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
    print("size        : %.0f x %.0f mm, 2 layer" % (W, H))
    n_fp = len(list(board.GetFootprints()))
    print("footprints  : %d (%d placed, %d holes)" % (n_fp, len(placed), len(hole_parts)))
    print("nets        : %d" % len(nets))
    print("keepouts    : %d promoted from footprints" % promoted)


if __name__ == "__main__":
    main()
