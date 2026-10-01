#!/usr/bin/env python3
"""
The schematic, drawn by hand: one A3 page in titled sections.

Each circuit is drawn once, by hand, as explicit coordinates and wires, and
the generator stamps it out. The earlier cuts (columns of symbols joined
by labels; blocks packed into sheet corners; blocks on pages but with the
modules as numbered headers and the test points floating with a rail
symbol each) all read as machine-made. Matt: "nobody makes schematics like
this". So, the way a page is actually drawn (and the way the
r/PrintedCircuitBoard review checklist asks for it):

  - titled section boxes (SECTIONS), one per functional area;
  - module symbols with the module's own pin names (symbols/R53.kicad_sym):
    the XIAO's two solder rows draw as one module, the buck has IN/OUT;
  - wires pin to pin inside a section, flag labels between sections;
  - no wire crosses a part or a label, no text touches a line;
  - positive rails up, grounds down; a bypass cap hangs from the rail line
    beside the pin it serves; pull-ups stand above their signal line,
    pull-downs below it;
  - the solder taps sit on short buses of the rail they tap, the test
    points on the wire they probe;
  - bulk and filter caps in their own row at the bottom;
  - power flags only where ERC has no power-output pin as the source
    (VBAT_F, GND).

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
"""

from __future__ import annotations

# Symbol pin geometry, SCHEMATIC space (Y down), symbol origin, rot 0.
#
#   Conn_01x03  1 (-5.08, -2.54)  2 (-5.08, 0)   3 (-5.08, 2.54)   facing LEFT
#   Conn_01x06  1..6 at x -5.08, y -6.35 .. 6.35                   facing LEFT
#   R53:XIAO_ESP32S3_L  1..7 at (-15.24, -7.62 .. 7.62): D0 D1 D2 D3 D4 D5 D6
#   R53:XIAO_ESP32S3_R  1..7 at (15.24, -7.62 .. 7.62): 5V GND 3V3 D10 D9 D8 D7
#   R53:MP1584_Module   IN+ 1 (-10.16, -2.54)  IN- 2 (-10.16, 2.54)
#                       OUT+ 3 (10.16, -2.54)  OUT- 4 (10.16, 2.54)
#   L9637D      TX 4 (-10.16, -5.08)  RX 1 (-10.16, -2.54)  LI 8 (-10.16, 2.54)
#               LO 2 (-10.16, 5.08)  K 6 (10.16, 0)  VCC 3 (-2.54, -10.16) up
#               VS 7 (2.54, -10.16) up  GND 5 (0, 10.16) down
#   SN65HVD230  D 1 (-10.16, -2.54)  R 4 (-10.16, 0)  Vref 5 (-10.16, 2.54)
#               Rs 8 (-10.16, 5.08)  CANH 7 (10.16, 0)  CANL 6 (10.16, 2.54)
#               VCC 3 (0, -7.62) up   GND 2 (0, 10.16) down
#   AMS1117-3.3 VI 3 (-7.62, 0)  VO 2 (7.62, 0)  GND 1 (0, 7.62) down
#   PESD1CAN    1 (-7.62, 0)  2 (0, 3.81) down  3 (7.62, 0)
#   TestPoint   pin at (0, 0); the pad circle is ABOVE at rot 0, below at 180
#   Device:R / C / C_Polarized / Polyfuse / D_*: two pins at (0, -3.81) and
#               (0, 3.81) at rot 0 (diodes: (-3.81, 0) K/A1 and (3.81, 0));
#               rot 90 lays a vertical part flat with pin 1 to the LEFT.
#   PWR_FLAG    pin at (0, 0); stands above its wire at rot 0, hangs at 180.

UP, DOWN, LEFT, RIGHT = (0, -1), (0, 1), (-1, 0), (1, 0)

GRID = 1.27
PART_PITCH_V = 8 * GRID
PART_PITCH_H = 10 * GRID
IC_TO_PASSIVES = 20 * GRID
STAGE_GAP = (20 * GRID, 40 * GRID)
RAIL_AIR = 8 * GRID
DIRECT_WIRE_MAX = 20 * GRID
LABEL_FROM_NODES = 3

SHEET = "Carrier"
PAPER = {SHEET: "A3"}

# The page: A3 landscape, 420 x 297, frame 10 mm in, title block from about
# (300, 256) to the bottom right. Section boxes (x0, y0, x1, y1); a
# section's title sits in its top-left 45 x 6 mm, keep parts out of it.
SECTIONS = {SHEET: [
    ("OBD2 Harness & Power",      12.7,   12.7, 160.02, 100.33),
    ("XIAO ESP32-S3",            165.1,   12.7, 279.4,  100.33),
    ("Mounting Holes",           284.48,  12.7, 407.67,  50.8),
    ("3V3 Regulator",            284.48,  55.88, 407.67, 100.33),
    ("K-line Front End",          12.7,  105.41, 134.62, 190.5),
    ("CAN Transceiver",          139.7,  105.41, 279.4,  190.5),
    ("Solder Taps",              284.48, 105.41, 407.67, 150.0),
    ("Spare Header",             284.48, 154.94, 407.67, 200.66),
    ("microSD",                   12.7,  195.58,  90.17, 250.19),
    ("Shift Light Output",        95.25, 195.58, 200.66, 250.19),
    ("Bulk & Filter Capacitors", 205.74, 195.58, 407.67, 250.19),
]}


# ---------------------------------------------------------------- power ----
# Harness on the left, its signal pins carrying flag labels to their
# sections; the battery pin runs through the fuse and the Schottky to the
# clamp and into the buck, whose output is the +5V rail. The VBAT_F power
# flag hangs under the bus it declares (the L9637D's VS is a power input
# and the Schottky is not a source).
POWER = {
    "sheet": SHEET,
    "at": (25.4, 38.1),
    "anchor": ("OBD2 harness", {"OBD_VBAT", "GND", "K_LINE", "CANH", "CANL"}),
    "anchor_rot": 180,
    "parts": [
        # value          nets                          dx      dy   rot
        ("0.5A",        {"OBD_VBAT", "VBAT_FUSED"},  15.24,   5.08,  90,   # pin 1 left, named below
         {"ref": (0.0, 3.81), "value": (0.0, 6.35)}),
        ("SS34",        {"VBAT_FUSED", "VBAT_F"},    27.94,   5.08, 180),  # anode left
        ("PWR_FLAG",    {"VBAT_F"},                  40.64,   5.08, 180, {"value": (1.27, 3.81)}),
        ("VBAT_F",      {"VBAT_F"},                  45.72,  -2.54,   0),  # TP1
        ("SMCJ26A",     {"VBAT_F", "GND"},           53.34,   8.89, 270),  # cathode up
        ("MP1584 buck", {"VBAT_F", "GND", "+5V"},    93.98,   7.62,   0,  # IN left, OUT right
         {"ref": (-7.62, -6.35), "value": (0.0, 8.89)}),
    ],
    "wires": [
        [(5.08, 5.08), (11.43, 5.08)],                   # J1.1 -> F1
        [(5.08, 2.54), (7.62, 2.54)], [(7.62, 2.54), (7.62, 0.0)],   # both GND pins
        [(5.08, 0.0), (7.62, 0.0)], [(7.62, 0.0), (12.7, 0.0)],      # ...to one symbol
        [(19.05, 5.08), (24.13, 5.08)],                  # F1 -> D1 anode
        [(31.75, 5.08), (83.82, 5.08)],                  # VBAT_F, D1 cathode to IN+
        [(45.72, -2.54), (45.72, 5.08)],                 # TP1
        [(53.34, 12.7), (53.34, 15.24)],                 # D2 anode to ground
        [(83.82, 10.16), (78.74, 10.16)],                # IN-
        [(104.14, 5.08), (109.22, 5.08)],                # OUT+ -> +5V
        [(104.14, 10.16), (109.22, 10.16)],              # OUT-
    ],
    "junctions": [(7.62, 0.0), (40.64, 5.08), (45.72, 5.08), (53.34, 5.08)],
    "labels": {
        "OBD_VBAT":   (8.89, 5.08, 270),
        "VBAT_FUSED": (21.59, 5.08, 270),
        "VBAT_F":     (38.1, 5.08, 90),
    },
    "rails": [
        ("GND", 12.7, 0.0, RIGHT),
        ("GND", 53.34, 15.24, DOWN),
        ("GND", 78.74, 10.16, LEFT),
        ("+5V", 109.22, 5.08, RIGHT),
        ("GND", 109.22, 10.16, RIGHT),
    ],
}


# ----------------------------------------------------------------- XIAO ----
# The two solder rows on one origin draw as one module. Supplies top right,
# every signal a flag label to its section: the K-line pair and the SD MISO
# on the right, the SD bus, the strip data, CAN TX and the spare GPIOs on
# the left.
XIAO = {
    "sheet": SHEET,
    "at": (215.9, 55.88),
    "anchor": ("XIAO left", None),
    "anchor_rot": 0,
    "fields": {"ref": (-12.7, -11.43), "value": (-12.7, 11.43)},
    "parts": [
        ("XIAO right", None, 0.0, 0.0, 0, {"ref": (10.16, -11.43), "value": (2.54, 11.43)}),
    ],
    "wires": [
        [(-15.24, -7.62), (-20.32, -7.62)],   # D0  SD_CS
        [(-15.24, -5.08), (-20.32, -5.08)],   # D1  strip data
        [(-15.24, -2.54), (-20.32, -2.54)],   # D2  SD_MOSI
        [(-15.24, 0.0), (-20.32, 0.0)],       # D3  CAN_TXD
        [(-15.24, 2.54), (-20.32, 2.54)],     # D4  spare
        [(-15.24, 5.08), (-20.32, 5.08)],     # D5  spare
        [(-15.24, 7.62), (-20.32, 7.62)],     # D6  SD_CLK
        [(15.24, -7.62), (20.32, -7.62)], [(20.32, -7.62), (20.32, -15.24)],  # 5V in
        [(15.24, -5.08), (30.48, -5.08)],     # GND
        [(15.24, -2.54), (20.32, -2.54)],     # 3V3 out
        [(15.24, 0.0), (20.32, 0.0)],         # D10 KL_RX
        [(15.24, 2.54), (20.32, 2.54)],       # D9  KL_TX
        [(15.24, 5.08), (20.32, 5.08)],       # D8  CAN_RXD
        [(15.24, 7.62), (20.32, 7.62)],       # D7  SD_MISO
    ],
    "junctions": [],
    "labels": {
        "SD_CS":       (-20.32, -7.62, 180),
        "LED_DIN_3V3": (-20.32, -5.08, 180),
        "SD_MOSI":     (-20.32, -2.54, 180),
        "CAN_TXD":     (-20.32, 0.0, 180),
        "SP_GPIO5":    (-20.32, 2.54, 180),
        "SP_GPIO6":    (-20.32, 5.08, 180),
        "SD_CLK":      (-20.32, 7.62, 180),
        "KL_RX":       (20.32, 0.0, 0),
        "KL_TX":       (20.32, 2.54, 0),
        "CAN_RXD":     (20.32, 5.08, 0),
        "SD_MISO":     (20.32, 7.62, 0),
    },
    "rails": [
        ("+5V", 20.32, -15.24, UP),
        ("GND", 30.48, -5.08, RIGHT),
        ("+3V3", 20.32, -2.54, RIGHT),
    ],
}


# ------------------------------------------------------------------ LDO ----
# 5 V in on the left, 3V3 out on the right with its two caps hanging from
# the output line and the solder tap on it, then the flag label the SD
# module and the spare header pick up.
LDO = {
    "sheet": SHEET,
    "at": (314.96, 78.74),
    "anchor": ("AMS1117-3.3", {"+5V", "EXT_3V3", "GND"}),
    "anchor_rot": 0,
    "fields": {"value": (2.54, -5.08)},
    "parts": [
        ("10uF",        {"EXT_3V3", "GND"}, 12.7,  3.81, 0),
        ("100nF",       {"EXT_3V3", "GND"}, 22.86, 3.81, 0),
        ("EXT 3V3 tap", {"EXT_3V3"},        33.02, 0.0,  0),   # TP4, on the output
    ],
    "wires": [
        [(-7.62, 0.0), (-12.7, 0.0)], [(-12.7, 0.0), (-12.7, -5.08)],   # +5 V in
        [(7.62, 0.0), (48.26, 0.0)],                                     # out
        [(0.0, 7.62), (22.86, 7.62)],                                    # ground bus
        [(12.7, 7.62), (12.7, 10.16)],
    ],
    "junctions": [(12.7, 0.0), (22.86, 0.0), (33.02, 0.0), (12.7, 7.62)],
    "labels": {"EXT_3V3": (48.26, 0.0, 0)},
    "rails": [("+5V", -12.7, -5.08, UP), ("GND", 12.7, 10.16, DOWN)],
}


# --------------------------------------------------------------- K-line ----
# Micro side left, car side right. The 5 V line above the transceiver
# carries its bypass and feeds the TX pull-up, which stands above the TX
# line; the receive divider's lower leg hangs below the RX line.
KLINE = {
    "sheet": SHEET,
    "at": (63.5, 149.86),
    "anchor": ("L9637D", {"KL_RX_5V", "+5V", "KL_TX", "GND", "K_LINE",
                          "VBAT_F"}),
    "anchor_rot": 0,
    "fields": {"ref": (5.08, -8.89), "value": (1.27, 10.16)},
    "parts": [
        # value     nets                         dx      dy   rot
        ("4.7k",   {"+5V", "KL_TX"},           -27.94,  -8.89,   0),  # TX pull-up
        ("100nF",  {"+5V", "GND"},             -12.7,  -16.51, 180),  # C5, GND up
        ("10k",    {"KL_RX_5V", "KL_RX"},      -19.05,  -2.54, 270,
         {"ref": (0.0, 2.54), "value": (0.0, 5.08)}),                 # pin 1 right
        ("20k",    {"KL_RX", "GND"},           -27.94,   1.27,   0),
        ("KL_RX",  {"KL_RX"},                  -33.02,   2.54, 180,  # TP12, hangs below, named left
         {"ref": (-2.54, -1.27), "value": (-2.54, 3.81)}),
        ("1k",     {"VBAT_F", "K_LINE"},        25.4,   -6.35,   0),
        ("1k",     {"VBAT_F", "K_LINE"},        33.02,  -6.35,   0),
        ("K_LINE", {"K_LINE"},                  40.64,  -5.08,   0),  # TP11
    ],
    "wires": [
        [(-2.54, -10.16), (-2.54, -12.7)],               # VCC up
        [(-2.54, -12.7), (-27.94, -12.7)],               # ...across to the pull-up
        [(-16.51, -12.7), (-16.51, -17.78)],             # ...and the rail symbol
        [(-12.7, -20.32), (-7.62, -20.32)],              # C5 ground, sideways
        [(-10.16, -5.08), (-38.1, -5.08)],               # TX, R3 standing on it
        [(-10.16, -2.54), (-15.24, -2.54)],              # RX through the divider
        [(-22.86, -2.54), (-38.1, -2.54)],
        [(-27.94, 5.08), (-27.94, 7.62)],                # R5 to ground
        [(-33.02, 2.54), (-33.02, -2.54)],               # TP12
        [(0.0, 10.16), (0.0, 12.7)],                     # ground
        [(2.54, -10.16), (2.54, -20.32)],                # VS up
        [(2.54, -20.32), (33.02, -20.32)],               # ...across to the pull-ups
        [(25.4, -20.32), (25.4, -10.16)],
        [(33.02, -20.32), (33.02, -10.16)],
        [(10.16, 0.0), (43.18, 0.0)],                    # the K line itself
        [(25.4, -2.54), (25.4, 0.0)],
        [(33.02, -2.54), (33.02, 0.0)],
        [(40.64, -5.08), (40.64, 0.0)],
    ],
    "junctions": [(-16.51, -12.7), (-12.7, -12.7), (-27.94, -5.08),
                  (-27.94, -2.54), (-33.02, -2.54), (25.4, -20.32),
                  (25.4, 0.0), (33.02, 0.0), (40.64, 0.0)],
    "labels": {
        "KL_TX":    (-38.1, -5.08, 180),
        "KL_RX":    (-38.1, -2.54, 180),
        "KL_RX_5V": (-12.7, -2.54, 270),
        "VBAT_F":   (12.7, -20.32, 90),
        "K_LINE":   (43.18, 0.0, 0),
    },
    "rails": [
        ("+5V", -16.51, -17.78, UP),
        ("GND", -7.62, -20.32, RIGHT),
        ("GND", -27.94, 7.62, DOWN),
        ("GND", 0.0, 12.7, DOWN),
    ],
}


# ------------------------------------------------------------------ CAN ----
# Micro side left, bus right: the bypass hangs from the VCC line beside the
# pin, the dual clamp between the two lines, the split termination beside
# the test points on the bus pins.
CAN = {
    "sheet": SHEET,
    "at": (177.8, 149.86),
    "anchor": ("SN65HVD230", {"CAN_TXD", "GND", "+3V3", "CAN_RXD", "CANL",
                              "CANH", "CAN_RS"}),
    "anchor_rot": 0,
    "fields": {"ref": (5.08, -6.35)},
    "parts": [
        # value       nets                          dx      dy   rot
        ("100nF",    {"+3V3", "GND"},              17.78,  -8.89,   0),  # C6, at pin 3
        ("0R",       {"CAN_RS", "GND"},           -15.24,   8.89,   0),
        ("PESD1CAN", {"CANH", "GND", "CANL"},      27.94,  10.16,   0),
        ("62R",      {"CANH", "CAN_SPLIT"},        58.42,   3.81,   0),
        ("62R",      {"CAN_SPLIT", "CANL"},        58.42,  21.59,   0),
        ("4.7nF",    {"CAN_SPLIT", "GND"},         54.61,  12.7,  270),  # pin 1 right
        ("CANH",     {"CANH"},                     63.5,   -5.08,   0),  # TP13
        ("CANL",     {"CANL"},                     63.5,   30.48, 180),  # TP14, hangs below
    ],
    "wires": [
        [(0.0, -7.62), (0.0, -15.24)],                   # +3V3 riser
        [(0.0, -12.7), (17.78, -12.7)],                  # ...the line C6 hangs from
        [(17.78, -5.08), (22.86, -5.08)],                # C6 ground, sideways
        [(0.0, 10.16), (0.0, 12.7)],                     # GND
        [(-10.16, 5.08), (-17.78, 5.08)],                # Rs, R6 on the line
        [(-15.24, 12.7), (-15.24, 15.24)],
        [(-10.16, -2.54), (-17.78, -2.54)],              # TXD
        [(-10.16, 0.0), (-17.78, 0.0)],                  # RXD
        [(10.16, 0.0), (68.58, 0.0)],                    # CANH
        [(19.05, 0.0), (19.05, 10.16)],                  # ...to the clamp
        [(10.16, 2.54), (12.7, 2.54)], [(12.7, 2.54), (12.7, 25.4)],
        [(12.7, 25.4), (68.58, 25.4)],                   # CANL
        [(36.83, 25.4), (36.83, 10.16)],                 # ...to the clamp
        [(27.94, 13.97), (27.94, 16.51)],                # clamp ground
        [(58.42, 7.62), (58.42, 17.78)],                 # split node
        [(50.8, 12.7), (48.26, 12.7)],                   # C7 ground
        [(63.5, -5.08), (63.5, 0.0)],                    # TP13
        [(63.5, 30.48), (63.5, 25.4)],                   # TP14
    ],
    "junctions": [(0.0, -12.7), (-15.24, 5.08), (19.05, 0.0), (36.83, 25.4),
                  (58.42, 0.0), (58.42, 25.4), (58.42, 12.7), (63.5, 0.0),
                  (63.5, 25.4)],
    "labels": {
        "CAN_TXD":   (-17.78, -2.54, 180),
        "CAN_RXD":   (-17.78, 0.0, 180),
        "CAN_RS":    (-17.78, 5.08, 180),
        "CANH":      (68.58, 0.0, 0),
        "CANL":      (68.58, 25.4, 0),
        "CAN_SPLIT": (58.42, 10.16, 0),
    },
    "rails": [
        ("+3V3", 0.0, -15.24, UP),
        ("GND", 22.86, -5.08, RIGHT),
        ("GND", 0.0, 12.7, DOWN),
        ("GND", -15.24, 15.24, DOWN),
        ("GND", 27.94, 16.51, DOWN),
        ("GND", 48.26, 12.7, LEFT),
    ],
}


# ---------------------------------------------------------- solder taps ----
# Each rail's taps stand on a short bus of that rail: the two 5 V and the
# two 3V3 above, the four ground taps hanging under a ground bus below.
TAPS = {
    "sheet": SHEET,
    "at": (297.18, 124.46),
    "anchor": ("5V tap", {"+5V"}),
    "anchor_rot": 0,
    "parts": [
        ("5V tap",  {"+5V"},  12.7,   0.0,   0),
        ("3V3 tap", {"+3V3"}, 35.56,  0.0,   0),
        ("3V3 tap", {"+3V3"}, 48.26,  0.0,   0),
        ("GND tap", {"GND"},   0.0,  12.7, 180),
        ("GND tap", {"GND"},  12.7,  12.7, 180),
        ("GND tap", {"GND"},  25.4,  12.7, 180),
        ("GND tap", {"GND"},  38.1,  12.7, 180),
    ],
    "wires": [
        [(-5.08, 0.0), (12.7, 0.0)],
        [(30.48, 0.0), (48.26, 0.0)],
        [(0.0, 12.7), (53.34, 12.7)],
    ],
    "junctions": [(0.0, 0.0), (12.7, 0.0), (35.56, 0.0), (48.26, 0.0),
                  (0.0, 12.7), (12.7, 12.7), (25.4, 12.7), (38.1, 12.7)],
    "labels": {},
    "rails": [("+5V", -5.08, 0.0, UP), ("+3V3", 30.48, 0.0, UP),
              ("GND", 53.34, 12.7, DOWN)],
}


# ------------------------------------------------------- sockets, fanouts ----
# Connectors whose pins are plain fan-outs: every pin a stub and a flag
# label or a rail symbol. A block with no wires keeps that and only says
# where the connector sits.
def socket(value, at):
    return {"sheet": SHEET, "at": at, "anchor": (value, None), "anchor_rot": 0,
            "parts": [], "wires": [], "junctions": [], "labels": {}, "rails": []}

SPARE = socket("Spare", (335.28, 177.8))
SD = socket("microSD", (55.88, 222.25))


# ---------------------------------------------------------- shift light ----
# Data from the XIAO through the series resistor to the terminal, the test
# point on the driven side; rails out to the left as short buses with the
# reservoir cap across them at the far end.
STRIP = {
    "sheet": SHEET,
    "at": (165.1, 222.25),
    "anchor": ("Shift light", {"+5V", "LED_DOUT", "GND"}),
    "anchor_rot": 0,                      # pins face left, into the circuit
    "parts": [
        ("330R",     {"LED_DIN_3V3", "LED_DOUT"}, -25.4,   0.0,  90),  # pin 1 left
        ("LED_DOUT", {"LED_DOUT"},                -19.05, -5.08,   0,   # TP15
         {"ref": (0.0, -4.5), "value": (0.0, -7.0)}),        # named above it
        ("100uF",    {"+5V", "GND"},              -60.96,  0.0,   0),  # + up
    ],
    "wires": [
        [(-5.08, 0.0), (-21.59, 0.0)],                   # DOUT to R9
        [(-19.05, -5.08), (-19.05, 0.0)],                # TP15
        [(-29.21, 0.0), (-35.56, 0.0)],                  # DIN from the XIAO
        [(-5.08, -2.54), (-7.62, -2.54)], [(-7.62, -2.54), (-7.62, -13.97)],
        [(-7.62, -13.97), (-60.96, -13.97)], [(-60.96, -13.97), (-60.96, -3.81)],
        [(-5.08, 2.54), (-7.62, 2.54)], [(-7.62, 2.54), (-7.62, 12.7)],
        [(-7.62, 12.7), (-60.96, 12.7)], [(-60.96, 12.7), (-60.96, 3.81)],
        [(-30.48, -13.97), (-30.48, -16.51)],            # +5V symbol
        [(-30.48, 12.7), (-30.48, 15.24)],               # GND symbol
    ],
    "junctions": [(-19.05, 0.0), (-30.48, -13.97), (-30.48, 12.7),
                  (-60.96, -13.97), (-60.96, 12.7)],
    "labels": {"LED_DOUT": (-11.43, 0.0, 270), "LED_DIN_3V3": (-35.56, 0.0, 180)},
    "rails": [("+5V", -30.48, -16.51, UP), ("GND", -30.48, 15.24, DOWN)],
}


# ------------------------------------------------------- bulk and filter ----
# The battery-side filter pair and the buck's output bulk pair in one row
# between their rails. The GND power flag hangs on the ground bus: GND has
# no power-output pin anywhere, so ERC needs telling here that it is a
# source.
BULK = {
    "sheet": SHEET,
    "at": (233.68, 222.25),
    "anchor": ("10uF", {"VBAT_F", "GND"}),          # C1
    "anchor_rot": 0,
    "parts": [
        # value       nets               dx     dy   rot
        ("100nF",    {"VBAT_F", "GND"}, 12.7,   0.0,   0),   # C2
        ("22uF",     {"+5V", "GND"},    27.94,  0.0,   0),   # C3
        ("100nF",    {"+5V", "GND"},    40.64,  0.0,   0),   # C4
        ("PWR_FLAG", {"GND"},           20.32,  7.62, 180, {"value": (1.27, 3.81)}),
    ],
    "wires": [
        [(0.0, -3.81), (0.0, -7.62)], [(0.0, -7.62), (12.7, -7.62)],
        [(12.7, -7.62), (12.7, -3.81)],                              # VBAT_F pair
        [(27.94, -3.81), (27.94, -7.62)], [(27.94, -7.62), (40.64, -7.62)],
        [(40.64, -7.62), (40.64, -3.81)],                            # +5V pair
        [(34.29, -7.62), (34.29, -10.16)],                           # ...its symbol
        [(0.0, 3.81), (0.0, 7.62)], [(0.0, 7.62), (48.26, 7.62)],       # ground bus
        [(12.7, 7.62), (12.7, 3.81)], [(27.94, 7.62), (27.94, 3.81)],
        [(40.64, 7.62), (40.64, 3.81)],
    ],
    "junctions": [(34.29, -7.62), (12.7, 7.62), (20.32, 7.62), (27.94, 7.62),
                  (40.64, 7.62)],
    "labels": {"VBAT_F": (1.27, -7.62, 0)},
    "rails": [("+5V", 34.29, -10.16, UP), ("GND", 48.26, 7.62, DOWN)],
}


# ------------------------------------------------------------- mechanical ----
_HOLE = {"ref": (0.0, -3.81), "value": (0.0, 3.81)}   # clear of the ring
HOLES = {
    "sheet": SHEET,
    "at": (304.8, 35.56),
    "anchor": ("M3", set()),
    "anchor_rot": 0,
    "fields": _HOLE,
    "parts": [("M3", set(), 12.7, 0.0, 0, _HOLE), ("M3", set(), 25.4, 0.0, 0, _HOLE),
              ("M3", set(), 38.1, 0.0, 0, _HOLE)],
    "wires": [], "junctions": [], "labels": {}, "rails": [],
}

# BULK before KLINE so the power table's 100nF (C4) is the bulk one and the
# K-line's own (C5) stays with the L9637D.
BLOCKS = [POWER, XIAO, LDO, BULK, KLINE, CAN, TAPS, SPARE, SD, STRIP, HOLES]
