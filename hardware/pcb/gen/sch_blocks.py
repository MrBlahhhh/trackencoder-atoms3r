#!/usr/bin/env python3
"""
The schematic, drawn by hand: one A3 page in titled sections, the R53
carrier's way (wires pin to pin inside a section, flag labels between
sections, rails up and grounds down, bypass caps hanging from the line of the
pin they serve, test points on the wire they probe).

Coordinates are millimetres relative to the block's anchor part, on the
1.27 mm grid KiCad connects on. X is right, **Y IS DOWN**. Every dx/dy is the
member's SYMBOL ORIGIN; pin positions come from the table below with
rotate() applied: 90 is (x, y) -> (y, -x), 180 is (-x, -y), 270 is (-y, x).

Each block declares:
  sheet, at (x, y on the page), anchor (value, netset), anchor_rot,
  parts [(value, netset, dx, dy, rot[, {"ref"/"value": (dx, dy)}])],
  fields {"ref"/"value": (dx, dy)} for the anchor,
  wires [[(x, y), ...]], junctions [(x, y)], labels {net: (x, y, rot)},
  rails [(net, x, y, (dx, dy))].
A pin no wire reaches keeps the generator's stub + label / power symbol.
SECTIONS: {sheet: [(title, x0, y0, x1, y1)]}. PAPER: {sheet: size}.
Values are the bare VALUE field ("100nF", not "100nF 16V"); the net set
tells same-valued parts apart.
"""

from __future__ import annotations

# Symbol pin geometry, SCHEMATIC space (Y down), symbol origin, rot 0, read
# from the KiCad 10 libraries (9 and 10 differ, so re-read after an upgrade):
#
#   Conn_01x04 / 01x05  pins at x -5.08, 2.54 apart from pin 1 at the top
#                       (01x04: y -2.54 .. 5.08; 01x05: y -5.08 .. 5.08)
#   AtomCarrier:AtomS3R  5V 8 (-12.7, -5.08)  3V3 1 (-12.7, -2.54)  GND 9 (-12.7, 7.62)
#                        G5 2 (12.7, -5.08)  G6 3 (12.7, -2.54)  G7 4 (12.7, 0)
#                        G8 5 (12.7, 2.54)  G38 7 (12.7, 5.08)  G39 6 (12.7, 7.62)
#   AtomCarrier:MP1584_Module  IN+ 1 (-10.16, -2.54)  IN- 2 (-10.16, 2.54)
#                              OUT+ 3 (10.16, -2.54)  OUT- 4 (10.16, 2.54)
#   SN65HVD230  D 1 (-10.16, -2.54)  R 4 (-10.16, 0)  Vref 5 (-10.16, 2.54)
#               Rs 8 (-10.16, 5.08)  CANH 7 (10.16, 0)  CANL 6 (10.16, 2.54)
#               VCC 3 (0, -7.62) up   GND 2 (0, 10.16) down
#   AtomCarrier:L9637D  TX 4 (-10.16, -5.08)  RX 1 (-10.16, -2.54)
#               LI 8 (-10.16, 2.54)  LO 2 (-10.16, 5.08)  K 6 (10.16, 0)
#               VCC 3 (-2.54, -10.16) up  VS 7 (2.54, -10.16) up  GND 5 (0, 10.16) down
#   D_TVS_Dual_AAC (PESD1CAN)  A1 1 (-8.89, 0)  A2 2 (8.89, 0)  common 3 (0, 3.81)
#   Device:R / C / Polyfuse  pin 1 (0, -3.81), pin 2 (0, 3.81); rot 90 lays
#               it flat with pin 1 to the LEFT
#   D_Schottky / D_Zener  K 1 (-3.81, 0), A 2 (3.81, 0); rot 180 puts the
#               anode left, rot 270 the cathode up
#   TestPoint   pin at (0, 0); the pad circle is ABOVE at rot 0, below at 180
#   PWR_FLAG    pin at (0, 0); stands above its wire at rot 0, hangs at 180

UP, DOWN, LEFT, RIGHT = (0, -1), (0, 1), (-1, 0), (1, 0)

SHEET = "Carrier"
PAPER = {SHEET: "A3"}

# A3 landscape, 420 x 297, frame 10 mm in, title block bottom right from
# about (300, 250). A section's title sits in its top-left 45 x 6 mm; parts
# stay out of it.
SECTIONS = {SHEET: [
    ("Harness, Protection & 5 V",  12.7,   12.7, 205.74,  60.96),
    ("AtomS3R",                   210.82,  12.7, 289.56,  76.2),
    ("GPS",                       294.64,  12.7, 407.67,  76.2),
    ("CAN Transceiver",            12.7,   66.04, 160.02, 147.32),
    ("Solder Taps",               165.1,   81.28, 241.3,  129.54),
    ("Mounting Holes & Logo",     246.38,  81.28, 349.25, 114.3),
    ("K-Line Option, AtomS3R Ext only",  12.7,  152.4,  121.92, 213.36),
]}

_TP_ABOVE = {"ref": (0.0, -4.5), "value": (0.0, -7.0)}
_TP_BELOW = {"ref": (0.0, 4.5), "value": (0.0, 7.0)}
_RIGHT_OF = {"ref": (3.81, -1.27), "value": (3.81, 1.27)}
_BELOW = {"ref": (0.0, 3.81), "value": (0.0, 6.35)}


# ---------------------------------------------------------------- power ----
# The harness on the left: its CAN pins flag off to the CAN section, the
# battery pin runs through the fuse and the reverse block to the clamp, the
# input caps and the buck's IN+. The buck's OUT+ is +5V, with its caps and
# the 5V tap's rail; the back-feed Schottky makes +5V_ATOM, which flags off
# to the Atom. Grounds collect on a bus under each stage.
POWER = {
    "sheet": SHEET,
    "at": (25.4, 33.02),
    "anchor": ("Car", {"VBAT_IN", "GND", "CANH", "CANL", "K_LINE"}),
    "anchor_rot": 180,                    # pins face right: 5 at the top, 1 at the bottom
    "fields": {"ref": (0.0, -8.89), "value": (0.0, 8.89)},
    "parts": [
        # value          nets                          dx      dy   rot
        ("0.75A",       {"VBAT_IN", "VBAT_FUSED"},   17.78,   5.08,  90, _BELOW),
        ("SS34",        {"VBAT_FUSED", "VBAT_F"},    30.48,   5.08, 180, _BELOW),  # anode left
        ("PWR_FLAG",    {"VBAT_F"},                  38.1,    5.08, 180, {"value": (1.27, 3.81)}),
        ("VBAT_F",      {"VBAT_F"},                  43.18,  0.0,   0, _TP_ABOVE),  # TP1
        ("SMCJ26A",     {"VBAT_F", "GND"},           50.8,    8.89, 270, _RIGHT_OF),  # cathode up
        ("10uF",        {"VBAT_F", "GND"},           62.23,   8.89,   0, _RIGHT_OF),
        ("100nF",       {"VBAT_F", "GND"},           69.85,   8.89,   0, _RIGHT_OF),
        ("PWR_FLAG",    {"GND"},                     55.88,  15.24,  180, {"value": (1.27, 3.81)}),
        ("MP1584 buck", {"VBAT_F", "GND", "+5V"},    91.44,   7.62,   0,
         {"ref": (0.0, -7.62), "value": (0.0, 10.16)}),
        ("22uF",        {"+5V", "GND"},             109.22,   8.89,   0, _RIGHT_OF),
        ("100nF",       {"+5V", "GND"},             116.84,   8.89,   0, _RIGHT_OF),
        ("SS34",        {"+5V", "+5V_ATOM"},        127.0,    5.08, 180, _BELOW),  # anode left
        ("PWR_FLAG",    {"+5V_ATOM"},               135.89,   5.08, 180, {"value": (1.27, 3.81)}),
        ("22uF",        {"+5V_ATOM", "GND"},        149.86,   8.89,   0, _RIGHT_OF),
        ("100nF",       {"+5V_ATOM", "GND"},        157.48,   8.89,   0, _RIGHT_OF),
    ],
    # A PWR_FLAG's name and a part's ratings print to the right of it and
    # run right, so each stage leaves the width of "PWR_FLAG" or "100nF"
    # before the next thing on that side.
    "wires": [
        [(5.08, 2.54), (10.16, 2.54)],                     # J1.2 GND
        [(5.08, 0.0), (20.32, 0.0)],                 # J1.3 CANH
        [(5.08, -2.54), (20.32, -2.54)],                 # J1.4 CANL
        [(5.08, -5.08), (20.32, -5.08)],                 # J1.5 K
        [(5.08, 5.08), (13.97, 5.08)],                   # J1.1 -> F1
        [(21.59, 5.08), (26.67, 5.08)],                  # F1 -> D1 anode
        [(34.29, 5.08), (81.28, 5.08)],                  # VBAT_F, D1 cathode to IN+
        [(43.18, 0.0), (43.18, 5.08)],                 # TP1
        [(50.8, 12.7), (50.8, 15.24)],                   # clamp anode
        [(62.23, 12.7), (62.23, 15.24)],                 # C1
        [(69.85, 12.7), (69.85, 15.24)],                 # C2
        [(81.28, 10.16), (81.28, 15.24)],                  # IN-
        [(50.8, 15.24), (81.28, 15.24)],                   # input ground bus
        [(74.93, 15.24), (74.93, 17.78)],                 # ...its symbol
        [(101.6, 5.08), (123.19, 5.08)],                 # +5V, OUT+ to D3 anode
        [(113.03, 5.08), (113.03, 0.0)],               # ...its rail symbol
        [(101.6, 10.16), (101.6, 15.24)],                  # OUT-
        [(109.22, 12.7), (109.22, 15.24)],               # C3
        [(116.84, 12.7), (116.84, 15.24)],               # C4
        [(101.6, 15.24), (116.84, 15.24)],                 # output ground bus
        [(113.03, 15.24), (113.03, 17.78)],
        [(130.81, 5.08), (167.64, 5.08)],                # +5V_ATOM
        [(149.86, 12.7), (149.86, 15.24)],               # C5
        [(157.48, 12.7), (157.48, 15.24)],               # C6
        [(149.86, 15.24), (157.48, 15.24)],
        [(153.67, 15.24), (153.67, 17.78)],
    ],
    "junctions": [(38.1, 5.08), (43.18, 5.08), (50.8, 5.08), (62.23, 5.08),
                  (69.85, 5.08), (55.88, 15.24), (62.23, 15.24), (69.85, 15.24),
                  (74.93, 15.24), (109.22, 5.08), (113.03, 5.08), (116.84, 5.08),
                  (109.22, 15.24), (113.03, 15.24), (135.89, 5.08), (149.86, 5.08),
                  (157.48, 5.08), (153.67, 15.24)],
    "labels": {
        "VBAT_IN":    (8.89, 5.08, 270),
        "VBAT_FUSED": (24.13, 5.08, 270),
        "VBAT_F":     (76.2, 5.08, 90),
        "CANH":       (20.32, 0.0, 0),
        "CANL":       (20.32, -2.54, 0),
        "K_LINE":     (20.32, -5.08, 0),
        "+5V_ATOM":   (167.64, 5.08, 0),
    },
    "rails": [
        ("GND", 10.16, 2.54, RIGHT),
        ("GND", 74.93, 17.78, DOWN),
        ("+5V", 113.03, 0.0, UP),
        ("GND", 113.03, 17.78, DOWN),
        ("GND", 153.67, 17.78, DOWN),
    ],
}


# ----------------------------------------------------------------- Atom ----
# Supplies on the left (5 V in from the carrier, 3V3 out to the GPS and the
# transceiver, ground), every signal a flag to its section on the right, and
# the spare G39 past its probe pad to the spare terminal, with 3V3 and GND
# beside it.
ATOM = {
    "sheet": SHEET,
    "at": (238.76, 43.18),
    "anchor": ("AtomS3R", None),
    "anchor_rot": 0,
    "fields": {"ref": (0.0, -10.16), "value": (0.0, 12.7)},
    "parts": [
        ("G39", {"SPARE_G39"}, 25.4, 12.7, 180, _TP_BELOW),   # TP8
        ("Spare", {"+3V3", "SPARE_G39", "GND"}, 43.18, 7.62, 0,
         {"ref": (0.0, -6.35), "value": (0.0, 6.35)}),        # J4, pins face left
    ],
    "wires": [
        [(-12.7, -5.08), (-15.24, -5.08)], [(-15.24, -5.08), (-15.24, -10.16)],   # 5V
        [(-12.7, -2.54), (-22.86, -2.54)], [(-22.86, -2.54), (-22.86, -10.16)],   # 3V3
        [(-12.7, 7.62), (-15.24, 7.62)], [(-15.24, 7.62), (-15.24, 10.16)],       # GND
        [(12.7, -5.08), (17.78, -5.08)],                 # G5
        [(12.7, -2.54), (17.78, -2.54)],                 # G6
        [(12.7, 0.0), (17.78, 0.0)],                     # G7
        [(12.7, 2.54), (17.78, 2.54)],                   # G8
        [(12.7, 5.08), (17.78, 5.08)],                   # G38
        [(12.7, 7.62), (38.1, 7.62)], [(25.4, 7.62), (25.4, 12.7)],               # G39 -> TP8, J4.2
        [(38.1, 5.08), (35.56, 5.08)], [(35.56, 5.08), (35.56, 0.0)],             # J4.1 3V3
        [(38.1, 10.16), (35.56, 10.16)], [(35.56, 10.16), (35.56, 12.7)],         # J4.3 GND
    ],
    "junctions": [(25.4, 7.62)],
    "labels": {
        "+5V_ATOM":  (-15.24, -10.16, 90),
        "CAN_RXD":   (17.78, -5.08, 0),
        "CAN_TXD":   (17.78, -2.54, 0),
        "GPS_PPS":   (17.78, 0.0, 0),
        "GPS_TXD":   (17.78, 2.54, 0),
        "GPS_RXD":   (17.78, 5.08, 0),
        "SPARE_G39": (19.05, 7.62, 270),
    },
    "rails": [
        ("+3V3", -22.86, -10.16, UP),
        ("GND", -15.24, 10.16, DOWN),
        ("+3V3", 35.56, 0.0, UP),
        ("GND", 35.56, 12.7, DOWN),
    ],
}


# ------------------------------------------------------------------ GPS ----
# The socket turned so its pins face right, P at the top: the three signals
# flag off to the Atom, PPS with its probe pad above the line, the module's
# ground straight to a symbol, and V along the bottom with its two caps
# hanging from it.
GPS = {
    "sheet": SHEET,
    "at": (309.88, 40.64),
    "anchor": ("MAX-M10S", None),
    "anchor_rot": 180,
    "fields": {"ref": (0.0, -8.89), "value": (0.0, 8.89)},
    "parts": [
        ("GPS_PPS", {"GPS_PPS"},      12.7, -10.16,  0, _TP_ABOVE),   # TP9
        ("100nF",   {"+3V3", "GND"},  12.7,   8.89,  0, _RIGHT_OF),
        ("10uF",    {"+3V3", "GND"},  22.86,  8.89,  0, _RIGHT_OF),
    ],
    "wires": [
        [(5.08, -5.08), (20.32, -5.08)],                 # P
        [(12.7, -10.16), (12.7, -5.08)],                 # TP9
        [(5.08, -2.54), (20.32, -2.54)],                 # R
        [(5.08, 0.0), (20.32, 0.0)],                     # T
        [(5.08, 2.54), (7.62, 2.54)],                    # G
        [(5.08, 5.08), (38.1, 5.08)],                    # V
        [(38.1, 5.08), (38.1, 2.54)],                    # ...its rail symbol
        [(12.7, 12.7), (22.86, 12.7)],                   # cap grounds
        [(17.78, 12.7), (17.78, 15.24)],
    ],
    "junctions": [(12.7, -5.08), (12.7, 5.08), (22.86, 5.08), (17.78, 12.7)],
    "labels": {
        "GPS_PPS": (20.32, -5.08, 0),
        "GPS_RXD": (20.32, -2.54, 0),
        "GPS_TXD": (20.32, 0.0, 0),
    },
    "rails": [
        ("GND", 7.62, 2.54, RIGHT),
        ("+3V3", 38.1, 2.54, UP),
        ("GND", 17.78, 15.24, DOWN),
    ],
}


# ------------------------------------------------------------------ CAN ----
# The R53 carrier's drawing, less its split termination. Logic pins in from
# the Atom on the left, the bus out on the right with the clamp between the
# two lines and the probe pads on them. The clamp is D_TVS_Dual_AAC now
# (common on pin 3, the part's real pinout); its pins land where the R53's
# did.
CAN = {
    "sheet": SHEET,
    "at": (55.88, 102.87),
    "anchor": ("SN65HVD230", {"CAN_TXD", "GND", "+3V3", "CAN_RXD", "CANL",
                              "CANH", "CAN_RS"}),
    "anchor_rot": 0,
    "fields": {"ref": (5.08, -6.35), "value": (-2.54, -10.16)},
    "parts": [
        # value       nets                          dx      dy   rot
        ("100nF",    {"+3V3", "GND"},              17.78,  -8.89,   0),  # C7, at pin 3
        ("0R",       {"CAN_RS", "GND"},           -15.24,   8.89,   0),
        ("PESD1CAN", {"CANH", "CANL", "GND"},      27.94,  10.16,   0,
         {"ref": (0.0, -3.81), "value": (0.0, -6.35)}),
        ("CANH",     {"CANH"},                     63.5,   -5.08,   0, _TP_ABOVE),  # TP6
        ("CANL",     {"CANL"},                     63.5,   30.48, 180, _TP_BELOW),  # TP7
    ],
    "wires": [
        [(0.0, -7.62), (0.0, -15.24)],                   # +3V3 riser
        [(0.0, -12.7), (17.78, -12.7)],                  # ...the line C7 hangs from
        [(17.78, -5.08), (22.86, -5.08)],                # C7 ground, sideways
        [(0.0, 10.16), (0.0, 12.7)],                     # GND
        [(-10.16, 5.08), (-17.78, 5.08)],                # Rs, R1 on the line
        [(-15.24, 12.7), (-15.24, 15.24)],
        [(-10.16, -2.54), (-17.78, -2.54)],              # TXD
        [(-10.16, 0.0), (-17.78, 0.0)],                  # RXD
        [(10.16, 0.0), (68.58, 0.0)],                    # CANH
        [(19.05, 0.0), (19.05, 10.16)],                  # ...to the clamp
        [(10.16, 2.54), (12.7, 2.54)], [(12.7, 2.54), (12.7, 25.4)],
        [(12.7, 25.4), (68.58, 25.4)],                   # CANL
        [(36.83, 25.4), (36.83, 10.16)],                 # ...to the clamp
        [(27.94, 13.97), (27.94, 16.51)],                # clamp ground
        [(63.5, -5.08), (63.5, 0.0)],                    # TP6
        [(63.5, 30.48), (63.5, 25.4)],                   # TP7
    ],
    "junctions": [(0.0, -12.7), (-15.24, 5.08), (19.05, 0.0), (36.83, 25.4),
                  (63.5, 0.0), (63.5, 25.4)],
    "labels": {
        "CAN_TXD":   (-17.78, -2.54, 180),
        "CAN_RXD":   (-17.78, 0.0, 180),
        "CAN_RS":    (-17.78, 5.08, 180),
        "CANH":      (68.58, 0.0, 0),
        "CANL":      (68.58, 25.4, 0),
    },
    "rails": [
        ("+3V3", 0.0, -15.24, UP),
        ("GND", 22.86, -5.08, RIGHT),
        ("GND", 0.0, 12.7, DOWN),
        ("GND", -15.24, 15.24, DOWN),
        ("GND", 27.94, 16.51, DOWN),
    ],
}


# ---------------------------------------------------------- solder taps ----
# Each tap stands on a short bus of its rail: 5 V and 3V3 above, the two
# ground taps hanging under a ground bus below.
TAPS = {
    "sheet": SHEET,
    "at": (182.88, 99.06),
    "anchor": ("5V tap", {"+5V"}),
    "anchor_rot": 0,
    "fields": _TP_ABOVE,
    "parts": [
        ("3V3 tap", {"+3V3"}, 15.24,  0.0,   0, _TP_ABOVE),
        ("GND tap", {"GND"},   0.0,  15.24, 180, _TP_BELOW),
        ("GND tap", {"GND"},  15.24, 15.24, 180, _TP_BELOW),
    ],
    "wires": [
        [(-5.08, 0.0), (0.0, 0.0)],
        [(10.16, 0.0), (15.24, 0.0)],
        [(0.0, 15.24), (20.32, 15.24)],
    ],
    "junctions": [(15.24, 15.24)],
    "labels": {},
    "rails": [("+5V", -5.08, 0.0, UP), ("+3V3", 10.16, 0.0, UP),
              ("GND", 20.32, 15.24, DOWN)],
}


# ------------------------------------------------------------- mechanical ----
_HOLE = {"ref": (0.0, -3.81), "value": (0.0, 3.81)}   # clear of the ring
HOLES = {
    "sheet": SHEET,
    "at": (259.08, 99.06),
    "anchor": ("M3", set()),
    "anchor_rot": 0,
    "fields": _HOLE,
    "parts": [("M3", set(), 12.7, 0.0, 0, _HOLE), ("M3", set(), 25.4, 0.0, 0, _HOLE),
              ("M3", set(), 38.1, 0.0, 0, _HOLE),
              ("RYAN logo", set(), 63.5, 0.0, 0, {"ref": (0.0, -6.35), "value": (0.0, 6.35)})],
    "wires": [], "junctions": [], "labels": {}, "rails": [],
}

# ------------------------------------------------------ K-line option ----
# The L9637D and its five parts, NOT FITTED on the CAN-only build, and the two
# wire pads that are on every board. TX turns up and runs left to the KTX pad
# with its 4.7k pull-up to +3V3 standing on it; RX runs left through the 10k to the
# KRX pad, the 20k hanging to ground. VCC rises to +5V with C10 lying across
# the riser; VS rises to VBAT_F with the 1k K pull-up hanging from it onto the
# K line, which leaves as K_LINE for J1's fifth screw.
KLINE = {
    "sheet": SHEET,
    "at": (72.39, 191.77),
    "anchor": ("L9637D", {"KL_RX_5V", "+5V", "KL_TX", "GND", "K_LINE", "VBAT_F"}),
    "anchor_rot": 0,
    "fields": {"ref": (10.16, 6.35), "value": (10.16, 8.89)},
    "parts": [
        # value   nets                     dx       dy     rot
        ("100nF", {"+5V", "GND"},         -6.35, -15.24, 270,
         {"ref": (0.0, 2.54), "value": (0.0, 5.08)}),                       # C10, pin 1 on the riser
        ("4.7k",  {"+3V3", "KL_TX"},     -33.02, -13.97,   0, _RIGHT_OF),
        ("10k",   {"KL_RX_5V", "KL_RX"}, -29.21,  -2.54, 270,
         {"ref": (0.0, 2.54), "value": (0.0, 5.08)}),                       # pin 1 right, at RX
        ("20k",   {"KL_RX", "GND"},      -40.64,   1.27,   0, _RIGHT_OF),
        ("1k",    {"VBAT_F", "K_LINE"},   17.78, -13.97,   0, _RIGHT_OF),
        ("KTX",   {"KL_TX"},             -45.72, -10.16,   0, _TP_ABOVE),
        ("KRX",   {"KL_RX"},             -45.72,  -2.54, 180, _TP_BELOW),
    ],
    "wires": [
        [(-2.54, -10.16), (-2.54, -20.32)],              # VCC riser, C10 across it
        [(-10.16, -15.24), (-12.7, -15.24)],             # C10 ground, sideways
        [(-10.16, -5.08), (-12.7, -5.08)],               # TX up and left, to KTX
        [(-12.7, -5.08), (-12.7, -10.16)],
        [(-12.7, -10.16), (-45.72, -10.16)],
        [(-33.02, -17.78), (-33.02, -20.32)],            # 4.7k up to +3V3
        [(-10.16, -2.54), (-25.4, -2.54)],               # RX to the 10k
        [(-33.02, -2.54), (-45.72, -2.54)],              # ...and on to KRX
        [(-40.64, 5.08), (-40.64, 7.62)],                # 20k ground
        [(2.54, -10.16), (2.54, -22.86)],                # VS riser
        [(2.54, -17.78), (17.78, -17.78)],               # ...to the 1k
        [(17.78, -10.16), (17.78, 0.0)],                 # 1k down onto K
        [(10.16, 0.0), (30.48, 0.0)],                    # K
        [(0.0, 10.16), (0.0, 12.7)],                     # GND
    ],
    "junctions": [(-2.54, -15.24), (-33.02, -10.16), (-40.64, -2.54),
                  (2.54, -17.78), (17.78, 0.0)],
    "labels": {
        "KL_TX":    (-27.94, -10.16, 0),
        "KL_RX_5V": (-24.13, -2.54, 0),
        "KL_RX":    (-38.1, -2.54, 0),
        "VBAT_F":   (2.54, -22.86, 90),
        "K_LINE":   (30.48, 0.0, 0),
    },
    "rails": [
        ("+5V", -2.54, -20.32, UP),
        ("+3V3", -33.02, -20.32, UP),
        ("GND", -12.7, -15.24, LEFT),
        ("GND", -40.64, 7.62, DOWN),
        ("GND", 0.0, 12.7, DOWN),
    ],
}


# CAN before GPS so the CAN block's {+3V3, GND} 100nF is C7 and the GPS
# block's is C9, matching the board. KLINE last: its {+5V, GND} 100nF is C10,
# after POWER has taken C4.
BLOCKS = [POWER, ATOM, CAN, GPS, TAPS, HOLES, KLINE]
