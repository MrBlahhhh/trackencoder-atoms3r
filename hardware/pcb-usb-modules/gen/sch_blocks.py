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
#   SN65HVD230  D 1 (-10.16, -2.54)  R 4 (-10.16, 0)  Vref 5 (-10.16, 2.54)
#               Rs 8 (-10.16, 5.08)  CANH 7 (10.16, 0)  CANL 6 (10.16, 2.54)
#               VCC 3 (0, -7.62) up   GND 2 (0, 10.16) down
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
    ("AtomS3R",                   210.82,  12.7, 289.56,  76.2),
    ("GPS",                       294.64,  12.7, 407.67,  76.2),
    ("CAN Transceiver & Harness Terminal", 12.7, 12.7, 160.02, 93.98),
    ("Solder Taps",               165.1,   81.28, 241.3,  129.54),
    ("Mounting Holes & Logo",     246.38,  81.28, 349.25, 114.3),
]}

_TP_ABOVE = {"ref": (0.0, -4.5), "value": (0.0, -7.0)}
_TP_BELOW = {"ref": (0.0, 4.5), "value": (0.0, 7.0)}
_RIGHT_OF = {"ref": (3.81, -1.27), "value": (3.81, 1.27)}
_BELOW = {"ref": (0.0, 3.81), "value": (0.0, 6.35)}


# ----------------------------------------------------------------- Atom ----
# Supplies on the left (5 V out to its tap, 3V3 out to the GPS and the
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
        "CAN_RXD":   (17.78, -5.08, 0),
        "CAN_TXD":   (17.78, -2.54, 0),
        "GPS_PPS":   (17.78, 0.0, 0),
        "GPS_TXD":   (17.78, 2.54, 0),
        "GPS_RXD":   (17.78, 5.08, 0),
        "SPARE_G39": (19.05, 7.62, 270),
    },
    "rails": [
        ("+5V", -15.24, -10.16, UP),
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
    "at": (55.88, 49.53),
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
        ("CANH",     {"CANH"},                     63.5,   -5.08,   0, _TP_ABOVE),  # TP5
        ("CANL",     {"CANL"},                     63.5,   30.48, 180, _TP_BELOW),  # TP6
        # The harness terminal, on the end of the bus it carries: pins face
        # left, CANH at the top. No power comes in here; USB feeds the Atom.
        ("CAN bus",  {"CANH", "CANL", "GND"},      81.28,  12.7,    0,
         {"ref": (0.0, -6.35), "value": (0.0, 6.35)}),                          # J1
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
        [(10.16, 0.0), (71.12, 0.0)],                    # CANH
        [(71.12, 0.0), (71.12, 10.16)], [(71.12, 10.16), (76.2, 10.16)],   # ...to J1.1
        [(68.58, 25.4), (68.58, 12.7)], [(68.58, 12.7), (76.2, 12.7)],     # CANL to J1.2
        [(76.2, 15.24), (73.66, 15.24)], [(73.66, 15.24), (73.66, 17.78)],  # J1.3 GND
        [(19.05, 0.0), (19.05, 10.16)],                  # ...to the clamp
        [(10.16, 2.54), (12.7, 2.54)], [(12.7, 2.54), (12.7, 25.4)],
        [(12.7, 25.4), (68.58, 25.4)],                   # CANL
        [(36.83, 25.4), (36.83, 10.16)],                 # ...to the clamp
        [(27.94, 13.97), (27.94, 16.51)],                # clamp ground
        [(63.5, -5.08), (63.5, 0.0)],                    # TP6
        [(63.5, 30.48), (63.5, 25.4)],                   # TP6
    ],
    "junctions": [(0.0, -12.7), (-15.24, 5.08), (19.05, 0.0), (36.83, 25.4),
                  (63.5, 0.0), (63.5, 25.4)],
    "labels": {
        "CAN_TXD":   (-17.78, -2.54, 180),
        "CAN_RXD":   (-17.78, 0.0, 180),
        "CAN_RS":    (-17.78, 5.08, 180),
        # On the wires, to name the nets: both run pin to pin, U1 to J1.
        "CANH":      (43.18, 0.0, 0),
        "CANL":      (43.18, 25.4, 0),
    },
    "rails": [
        ("+3V3", 0.0, -15.24, UP),
        ("GND", 22.86, -5.08, RIGHT),
        ("GND", 0.0, 12.7, DOWN),
        ("GND", -15.24, 15.24, DOWN),
        ("GND", 27.94, 16.51, DOWN),
        ("GND", 73.66, 17.78, DOWN),
    ],
}


# ---------------------------------------------------------- solder taps ----
# Each tap stands on a short bus of its rail: 5 V and 3V3 above, the two
# ground taps hanging under a ground bus below, the PWR_FLAG standing on it.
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
        # The board's one PWR_FLAG. GND has no power-output pin on it (the
        # Atom's GND is a power input in its symbol); +3V3 and +5V are both
        # driven by the Atom's own pins and need none.
        ("PWR_FLAG", {"GND"},  7.62, 15.24,   0, {"value": (0.0, -5.08)}),
    ],
    "wires": [
        [(-5.08, 0.0), (0.0, 0.0)],
        [(10.16, 0.0), (15.24, 0.0)],
        [(0.0, 15.24), (20.32, 15.24)],
    ],
    "junctions": [(7.62, 15.24), (15.24, 15.24)],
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

# CAN before GPS so the CAN block's {+3V3, GND} 100nF is C7 and the GPS
# block's is C9, matching the board.
BLOCKS = [ATOM, CAN, GPS, TAPS, HOLES]
