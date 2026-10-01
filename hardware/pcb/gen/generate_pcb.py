#!/usr/bin/env python3
"""
Generate the KiCad board for the R53 K-line + CAN carrier, rev B.

Run with KiCad's bundled Python so the pcbnew API is available:

  "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" gen/generate_pcb.py

The part and net tables in gen/generate_schematic.py are the single source
of truth: this script imports them, loads each part's real footprint from the
installed KiCad libraries (or the project library), assigns every pad its
net, and places every part by hand from the PLACE table below. Rev A used a
shelf packer and looked like it; forty-odd parts is few enough that the
table IS the layout, and a part the table does not name stops the build.

The board reads as three columns, each a signal chain top to bottom, with
the XIAO soldered flat at the top edge so its USB-C faces out:

  - left, 12 V and the strip:  MP1584 module, then clamp / caps, then fuse
                               and reverse block over the harness terminal's
                               +12V pin; the strip's series resistor and
                               bulk cap over the strip terminal
  - centre, under the XIAO:    the K-line front end, then the CAN
                               transceiver and its clamps, over the K / CANH
                               / CANL pins of the harness terminal
  - right:                     the AMS1117 for the card, the microSD module
                               lying flat with its slot over the right edge,
                               the spare header, and the rail taps in a row
                               along the bottom
  - two layers (rev C):        a GND pour on each side, every rail as tracks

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

BOARD_W = 80.0
BOARD_H = 62.0
# Down from rev A's 90 x 64. Both are inside JLCPCB's 100 x 100 mm tier,
# where the price is per board and not per area, so this is not a saving;
# it is what the parts need once nothing stands 8.5 mm up in a socket.
#
# The layout is organised around the XIAO, soldered flat at the top edge.
#
# ROW SPACING IS CONFIRMED, out of Seeed's own KiCad PCB file for the part
# -- not a spec table, not a rendering. XIAO_ESP32S3_Plus_V1.1_KiCad, opened
# with pcbnew and asked for its through-hole pad positions:
#
#   column x =  1.260   7 pads, 2.54 mm pitch   (pins 1-7)
#   column x = 16.500   7 pads, 2.54 mm pitch   (pins 8-14)
#
#   ROW SPACING = 16.500 - 1.260 = 15.240 mm, which is exactly 0.600".
#
# The two further columns in that file, at x = -0.010 and x = 17.770, are the
# castellated half-holes on the board edges at 1.27 mm pitch. They are not
# these pins and a footprint built from them would be 2.5 mm too wide.
ROW_PITCH = 15.24
SOCK_PINS = 7
XIAO_CX = 40.0                 # module centreline
SOCK_X1 = XIAO_CX - ROW_PITCH / 2.0   # J2, the D0..D6 row
SOCK_X2 = XIAO_CX + ROW_PITCH / 2.0   # J3, the 5V/GND/3V3/D10..D7 row
# Pin 1 (the USB end) sits so the module's PCB end is flush with the top
# edge: the body reaches (21.145 - 15.24) / 2 = 2.95 mm past the end pads.
# The USB-C shell then stands proud of the carrier and a plug's overmould
# never meets the deck. audit_usb.py proves this from the placed pads.
SOCK_Y = 3.0
# Body, from the same file: 17.790 x 21.145 mm outline. Left a touch generous
# -- an outline 0.1 mm too big costs nothing, one 0.1 mm too small fouls the
# module.
DEVKIT_W = 17.9
DEVKIT_L = 21.3
FILLET = 3.0
OUT = os.path.join(PROJ, "r53-kline-can-carrier.kicad_pcb")
PRO = os.path.join(PROJ, "r53-kline-can-carrier.kicad_pro")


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
# Duplicate keys (the two 1k pull-ups, the taps) are taken in table order.
#
# Rev C is two-layer, so +5V is a track and every bypass has to sit at the
# pin it serves: U2 is turned 180 so VCC faces C5, and C4 (the buck's
# 100 nF in rev B) moved to the AMS1117's input.
#
# Designators print to the RIGHT of each part (tidy_silk.py), so every row
# below leaves about 2.5 mm of air on that side of each part. The corner
# washers are 3.48 mm radius circles at the four holes; nothing's courtyard
# may cross one, and it is the box's SIDE that has to clear the circle.
#
#   x 3..29     the 12 V column. C3 over the module's OUT end at the top
#               edge, the MP1584 turned 90 so IN is at the bottom, then D2
#               / C1 / C2 on VBAT_F, then D1 and F1 with the fuse over the
#               harness terminal's +12V pin. R9 / C8 and the strip's test
#               points sit over the strip terminal at bottom-left.
#   x 29.5..52  the XIAO, then under it the K-line front end in three rows
#               and the CAN transceiver in two, over the K / CANH / CANL
#               pins. Signal test points sit in the row of the part they
#               probe, with the net name over each.
#   x 53..80    the AMS1117 with C4 on its input and C9/C10 on its output
#               at the top, the microSD module
#               lying flat with its card slot over the right edge, the
#               spare header up the right edge, the nine rail taps in a
#               row along the bottom.
#
# Terminals are at y = 55.5: their silkscreen reaches 4.13 mm below the pin
# row, 0.37 mm inside the bottom edge. Their courtyards run 3.65 above the
# pin and 3.95 below (measured with GetCourtyard, not off the fab outline):
# the 2P/3P/6P XY308 boxes are 2.07 mm left of pin 1 and 4.62 / 7.16 /
# 14.78 mm right of it.
PLACE = [
    # sheet, value, pad nets (None = any), (x, y, rot)
    # -- 12 V column
    ("Carrier", "22uF 16V",   None,               (13.0,  4.5,   0)),
    ("Carrier", "100nF 16V",  {"+5V", "GND"},     (56.0, 12.5,   0)),
    ("Carrier", "MP1584 buck", None,              (13.0, 18.5,  90)),
    ("Carrier", "SMCJ26A",    None,               ( 8.0, 33.5,   0)),
    ("Carrier", "10uF 50V",   None,               (18.0, 33.5,   0)),
    ("Carrier", "100nF 50V",  None,               (25.5, 33.5,   0)),
    ("Carrier", "SS34",       None,               (10.0, 39.0,   0)),
    ("Carrier", "0.5A",       None,               (20.0, 39.0,   0)),
    # The y=44.5 row, spread for the electrolytic. C8's land is 9.65 x 7.15 mm
    # against the 1210's 4.65 x 3.25, so the two test points either side of it
    # moved out: LED_DOUT 12.5 -> 11.0 and VBAT_F 24.0 -> 25.5. The clash
    # check in place_parts() is what caught it, by name and by overlap --
    # "CLASH TP1(VBAT_F) x C8(100uF): dx=0.10" and 0.60 on the other side.
    # There is nothing between VBAT_F and U3's column at x 29.8, so the row
    # had the room; it just had to be asked for.
    ("Carrier", "330R", None,          ( 7.0, 44.5,   0)),
    ("Carrier", "LED_DOUT", None,      (11.0, 44.5,   0)),
    ("Carrier", "100uF 35V", None,     (18.0, 44.5,   0)),
    ("Carrier", "VBAT_F",     None,               (25.5, 44.5,   0)),
    ("Carrier", "Shift light", None,   ( 9.5, 55.5,   0)),
    ("Carrier", "OBD2 harness", None,             (21.0, 55.5,   0)),
    # -- the XIAO, and the K-line and CAN blocks under it
    ("Carrier", "XIAO left",  None,    (SOCK_X1, SOCK_Y, 0)),
    ("Carrier", "XIAO right", None,    (SOCK_X2, SOCK_Y, 0)),
    ("Carrier", "L9637D",    None,               (33.5, 25.0, 180)),
    ("Carrier", "100nF 16V", {"+5V", "GND"},     (41.0, 25.0,   0)),
    ("Carrier", "K_LINE",    None,               (46.0, 25.0,   0)),
    ("Carrier", "KL_RX",     None,               (49.5, 25.0,   0)),
    ("Carrier", "1k",        None,               (33.5, 31.0,   0)),
    ("Carrier", "1k",        None,               (43.5, 31.0,   0)),
    ("Carrier", "4.7k",      None,               (32.5, 36.0,   0)),
    ("Carrier", "10k",       None,               (38.5, 36.0,   0)),
    ("Carrier", "20k",       None,               (44.5, 36.0,   0)),
    ("Carrier", "SN65HVD230", None,                           (33.5, 41.5,   0)),
    ("Carrier", "PESD1CAN",   None,                           (41.5, 41.5,   0)),
    ("Carrier", "CANH",       None,                           (47.0, 41.5,   0)),
    ("Carrier", "CANL",       None,                           (51.0, 41.5,   0)),
    ("Carrier", "100nF 16V",  {"+3V3", "GND"},                (32.5, 46.5,   0)),
    ("Carrier", "0R",         None,                           (38.5, 46.5,   0)),
    ("Carrier", "62R", {"CANH", "CAN_SPLIT"},                 (44.5, 46.5,   0)),
    ("Carrier", "62R", {"CAN_SPLIT", "CANL"},                 (50.5, 46.5,   0)),
    ("Carrier", "4.7nF 50V",  None,                           (56.5, 46.5,   0)),
    # -- right column
    ("Carrier", "AMS1117-3.3", None,   (58.0,  6.5,   0)),
    ("Carrier", "10uF 16V", None,      (68.0,  5.0,   0)),
    ("Carrier", "100nF 16V", {"EXT_3V3", "GND"}, (68.0, 9.0, 0)),
    ("Carrier", "microSD", None,       (62.5, 14.0,   0)),
    ("Carrier", "Spare", None,         (76.5, 33.5,   0)),
    ("Carrier", "5V tap",     None,               (43.0, 56.0,   0)),
    ("Carrier", "5V tap",     None,               (46.4, 56.0,   0)),
    ("Carrier", "GND tap",    None,               (49.8, 56.0,   0)),
    ("Carrier", "GND tap",    None,               (53.2, 56.0,   0)),
    ("Carrier", "3V3 tap",    None,               (56.6, 56.0,   0)),
    ("Carrier", "3V3 tap",    None,               (60.0, 56.0,   0)),
    ("Carrier", "GND tap",    None,               (63.4, 56.0,   0)),
    ("Carrier", "GND tap",    None,               (66.8, 56.0,   0)),
    ("Carrier", "EXT 3V3 tap", None,              (70.2, 56.0,   0)),
]

# Mounting holes, one per corner, 3.5 mm in from each edge so the four form
# a 73 x 55 mm rectangle. An M3 washer is 6.98 mm across, so each eats a
# 3.49 mm circle out of the corner.
HOLES = [(3.5, 3.5), (3.5, 58.5), (76.5, 3.5), (76.5, 58.5)]

# Silkscreen for the screw terminals, keyed by the net on the pad. Whoever
# is under the dash with a crimp tool has the board in one hand and no
# schematic, and "J1" tells them nothing. The net name does. Four
# characters at 1.0 mm is wider than the 2.54 mm pitch, so they stand on
# end, one per pad, reading upward from just above the terminal body.
PAD_LABELS = {
    "OBD_VBAT": "+12V",
    "GND":      "GND",
    "K_LINE":   "K",
    "CANH":     "CANH",
    "CANL":     "CANL",
    "+5V":      "+5V",
    "LED_DOUT": "DATA",
}
LABEL_FOOT_Y = 51.5      # 0.35 mm above the terminal courtyards' top edge
LABEL_H = 1.0

# The spare header's pins, named to the left of each. And the test points,
# named above each -- the designator is hidden, the net is what matters.
HEADER_LABELS = {
    "+5V": "5V", "EXT_3V3": "3V3", "GND": "GND",
    "SP_GPIO5": "D4", "SP_GPIO6": "D5",
}
TP_LABELS = {
    "+5V": "5V", "GND": "GND", "+3V3": "3V3", "EXT_3V3": "E3V3",
    "VBAT_F": "VBAT", "K_LINE": "K", "KL_RX": "KRX",
    "CANH": "CANH", "CANL": "CANL", "LED_DOUT": "LED",
}
SMALL_H = 0.8

TITLE = ("R53 K-LINE + CAN", "rev C  2026")
TITLE_POS = (64.0, 36.5)            # the gap between the card and the taps
TITLE_PITCH = 2.2
BRAND = "Ryan 3d Printing and Design"
BRAND_POS = (1.8, 19.5, 90)         # up the left edge, past the buck


# ------------------------------------------------------------------ build ----

# Footprints whose own 3D model KiCad does not ship, and a part of the same
# class to stand in.  This is cosmetic only -- no 3D model reaches fab -- but
# without one the part is simply absent from a render.
MODEL_SUBS = {
    "USB_C_Receptacle_HRO_TYPE-C-31-M-12":
        ("Connector_USB.3dshapes/"
         "USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal.step"),
}


def substitute_model(fp, name):
    """Point a modelless footprint at a stand-in of the same class."""
    path = MODEL_SUBS.get(name)
    if path is None:
        return
    models = fp.Models()
    while len(models):
        models.pop()
    m = pcbnew.FP_3DMODEL()
    m.m_Filename = "${KICAD9_3DMODEL_DIR}/" + path
    m.m_Show = True
    models.push_back(m)


def load_footprint(fpid):
    lib, name = fpid.split(":", 1)
    fp = pcbnew.FootprintLoad(lib_path(lib), name)
    if fp is None:
        raise SystemExit("footprint not found: " + fpid)
    substitute_model(fp, name)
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
        return fp.GetBoundingBox(False, False)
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

    def silk_line(x1, y1, x2, y2, width=0.15):
        sh = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        sh.SetStart(pt(x1, y1))
        sh.SetEnd(pt(x2, y2))
        sh.SetLayer(pcbnew.F_SilkS)
        sh.SetWidth(mm(width))
        board.Add(sh)

    # The XIAO's outline, on silkscreen. The two pad rows are separate
    # footprints, so the body that spans them is drawn here, where both
    # rows are known. On the finished board it is the difference between
    # "why is there empty laminate here" and "that is where the module
    # goes, this way round"; it is under the module anyway, so it is only
    # ever read at assembly time.
    def devkit_outline():
        w, l = DEVKIT_W, DEVKIT_L
        cx = XIAO_CX
        y0 = SOCK_Y + (SOCK_PINS - 1) * 2.54 / 2.0 - l / 2.0
        for x1, y1, x2, y2 in ((cx - w / 2, y0, cx + w / 2, y0),
                               (cx + w / 2, y0, cx + w / 2, y0 + l),
                               (cx + w / 2, y0 + l, cx - w / 2, y0 + l),
                               (cx - w / 2, y0 + l, cx - w / 2, y0)):
            silk_line(x1, y1, x2, y2)
        silk("XIAO ESP32-S3", cx, y0 + l / 2.0 - 1.4)
        silk("USB  ^", cx, y0 + l / 2.0 + 1.4)
    devkit_outline()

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

    # --- silkscreen: labels, title, brand ---------------------------------
    # Rotated 90 with left justification, the anchor is the foot of the
    # text and it reads upward from there: every label shares a baseline
    # whatever its length.
    labelled = 0
    for fp in board.GetFootprints():
        fpid = str(fp.GetFPIDAsString())
        value = fp.GetValue()
        if "TerminalBlock" in fpid:
            for pad in fp.Pads():
                name = PAD_LABELS.get(pad.GetNetname())
                if not name:
                    continue
                silk(name, pcbnew.ToMM(pad.GetPosition().x), LABEL_FOOT_Y,
                     angle=90, justify=pcbnew.GR_TEXT_H_ALIGN_LEFT)
                labelled += 1
        elif value == "Spare":
            for pad in fp.Pads():
                name = HEADER_LABELS.get(pad.GetNetname())
                if not name:
                    continue
                silk(name, pcbnew.ToMM(pad.GetPosition().x) - 2.0,
                     pcbnew.ToMM(pad.GetPosition().y), height=SMALL_H,
                     justify=pcbnew.GR_TEXT_H_ALIGN_RIGHT)
                labelled += 1
        elif fp.GetReference().startswith("TP"):
            for pad in fp.Pads():
                name = TP_LABELS.get(pad.GetNetname())
                if not name:
                    continue
                silk(name, pcbnew.ToMM(pad.GetPosition().x),
                     pcbnew.ToMM(pad.GetPosition().y) - 2.1, height=SMALL_H)
                labelled += 1

    tx, ty = TITLE_POS
    for i, line in enumerate(TITLE):
        silk(line, tx, ty + i * TITLE_PITCH)
    bx, by, ba = BRAND_POS
    silk(BRAND, bx, by, ba)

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
        beside the copper, not on it, and inside the board edge."""
        if not (0.6 <= x <= W - 0.6 and 0.6 <= y <= H - 0.6):
            return False
        here = pt(x, y)
        for f in board.GetFootprints():
            for pad in f.Pads():
                if pad.HitTest(here, mm(0.3)):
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
        # XIAO's two rows sit close enough that it is -- try either side.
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

    print("silk labels : %d pins, %d title lines, plus %r"
          % (labelled, len(TITLE), BRAND))
    print("board       : %s" % OUT)
    print("netclasses  : %s" % restored)
    print("size        : %.0f x %.0f mm, 2 layer" % (W, H))
    n_fp = len(list(board.GetFootprints()))
    print("footprints  : %d (%d placed, %d holes)" % (n_fp, len(placed), len(hole_parts)))
    print("nets        : %d" % len(nets))
    print("keepouts    : %d promoted from footprints" % promoted)


if __name__ == "__main__":
    main()
