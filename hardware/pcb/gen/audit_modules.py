#!/usr/bin/env python3
"""
Check every plug-in module's pads against the module's own pin names, found
by position, and the Atom's against the firmware.

  "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" gen/audit_modules.py

Every other audit takes its truth from the schematic symbol, so a symbol or
footprint with its pins in the wrong order passes all of them. That is how the
shift-light board shipped +5V on IO5, how the R53 boards got the MP1584
upside down, and how three boards put ground on the PESD1CAN's pin 2.

So this starts from the parts. Each table below is the part as its maker
prints it, in the footprint's own frame (component side up, x right, y down),
with where that came from. Each name has the net the carrier means it to carry,
and the placed board's pad at that position (fp.Pads() -> GetNetname()) must
have it. Pad numbers are only trusted where they ARE the physical pin (the
SOIC and SOT-23 below).

Also checked, the other two places a swap hides:
  - the footprint's silk name nearest each pad is that pad's name
  - include/pins.h drives the same Atom pins the copper reaches
  - its K-line pins are free AtomS3R Ext proto pins, each with its wire pad

Exit status is non-zero on any mismatch.
"""

from __future__ import annotations

import math
import os
import re
import sys

try:
    import wx
    wx.DisableAsserts()
except Exception:
    pass

import pcbnew
from pcbnew import ToMM

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
REPO = os.path.abspath(os.path.join(PROJ, "..", ".."))
BOARD_PATH = os.path.join(PROJ, "atoms3r-carrier.kicad_pcb")
PINS_H = os.path.join(REPO, "include", "pins.h")

sys.path.insert(0, HERE)
import make_gps_fp  # noqa: E402  (the u.FL position on the GPS outline)

# AtomS3R, screen up, Grove end toward +y. Read off the part (Matt,
# 2026-10-01); M5Stack's C126_PinMap_01 draws the back, so it shows these rows
# swapped left for right. Rows end level at the Grove end.
ATOM_RIGHT = ["3V3", "G5", "G6", "G7", "G8"]     # far end -> Grove end
ATOM_LEFT = ["G39", "G38", "5V", "GND"]           # far end -> Grove end
ATOM_NETS = {
    "3V3": "+3V3", "5V": "+5V_ATOM", "GND": "GND",
    "G5": "CAN_RXD", "G6": "CAN_TXD", "G7": "GPS_PPS", "G8": "GPS_TXD",
    "G38": "GPS_RXD", "G39": "SPARE_G39",
}

# MAX-M10S breakout, module side down so the u.FL faces up. Its print reads
# V G T R P along the header, V on the square pad, and V is the end AWAY from
# the u.FL (photo of the back, 2026-10-01).
GPS_ROW_FROM_FAR_END = ["V", "G", "T", "R", "P"]
GPS_NETS = {"V": "+3V3", "G": "GND", "T": "GPS_TXD", "R": "GPS_RXD", "P": "GPS_PPS"}

# MP1584 module from the component side, IN at the left. The module prints
# IN+ top-left on its SOLDER side; turned over top to bottom that is IN-
# top-left, IN+ bottom-left, OUT- top-right, OUT+ bottom-right. The footprint
# carries both hole spacings, so two pads per name.
MP1584_NETS = {"IN+": "VBAT_F", "IN-": "GND", "OUT+": "+5V", "OUT-": "GND"}

# Parts whose pad numbers are the physical pins, from their datasheets.
DATASHEET_PINS = {
    # TI SN65HVD230 SOIC-8, Pin Functions table: 1 D, 2 GND, 3 VCC, 4 R, 5 Vref,
    # 6 CANL, 7 CANH, 8 Rs.
    "SN65HVD230": {"1": "CAN_TXD", "2": "GND", "3": "+3V3", "4": "CAN_RXD",
                   "5": "", "6": "CANL", "7": "CANH", "8": "CAN_RS"},
    # Nexperia PESD1CAN Table 2, and UMW's sheet for LCSC C2687121: pins 1
    # and 2 the lines, pin 3 the common node.
    "PESD1CAN": {"1": "CANH", "2": "CANL", "3": "GND"},
    # ST L9637 SO-8, pin description: 1 RX, 2 LO, 3 VCC, 4 TX, 5 GND, 6 K,
    # 7 VS, 8 LI. The K-line option; LO and LI unused.
    "L9637D": {"1": "KL_RX_5V", "2": "", "3": "+5V", "4": "KL_TX",
               "5": "GND", "6": "K_LINE", "7": "VBAT_F", "8": ""},
}

# The AtomS3R Ext's proto header (M5Stack's AtomS3R-Ext page): the GPIOs on
# its top board, reached by flying leads, never by the bottom header. G3 and
# G46 are on it but are strapping pins.
EXT_PROTO = {4, 9, 10, 11, 12, 13, 14, 17, 21, 40, 42, 48}
EXT_STRAPPING = {3, 46}

# Firmware pins that reach the carrier by flying lead from the Ext's proto
# grid, and the carrier net whose wire pad each lands on.
FLYING = {
    "PIN_KLINE_TX": "KL_TX",     # pad KTX, into L9637D pin 4
    "PIN_KLINE_RX": "KL_RX",     # pad KRX, from L9637D pin 1 through 10k / 20k
}

# The firmware's names for the Atom pins, and the carrier net each must reach.
# PIN_GPS_TX is the ESP32's TX, which goes to the module's RX (net GPS_RXD).
FIRMWARE = {
    "PIN_CAN1_TX": "CAN_TXD",
    "PIN_CAN1_RX": "CAN_RXD",
    "PIN_GPS_TX": "GPS_RXD",
    "PIN_GPS_RX": "GPS_TXD",
    "PIN_GPS_PPS": "GPS_PPS",
}


def local_pads(fp):
    """[(x, y, net, pad)] in the footprint's own frame, mm."""
    out = []
    for pad in fp.Pads():
        r = pad.GetFPRelativePosition()
        out.append((ToMM(r.x), ToMM(r.y), pad.GetNetname(), pad))
    return out


def silk_names(fp):
    """[(x, y, text)] of the footprint's own F.SilkS texts, local frame."""
    out = []
    for g in fp.GraphicalItems():
        if isinstance(g, pcbnew.PCB_TEXT) and g.GetLayer() == pcbnew.F_SilkS:
            r = g.GetFPRelativePosition()
            out.append((ToMM(r.x), ToMM(r.y), g.GetText()))
    return out


class Report:
    def __init__(self):
        self.failures = []

    def check(self, what, got, want):
        ok = got == want
        print("  %-34s %-12s %s" % (what, got or "-", "ok" if ok else "FAIL, want %s" % want))
        if not ok:
            self.failures.append("%s: %s, want %s" % (what, got, want))

    def fail(self, msg):
        print("  FAIL " + msg)
        self.failures.append(msg)


def check_silk(rep, ref, fp, named):
    """named: [(x, y, name)] local. The nearest silk text that is a pin name
    must be that name, or the silk lies about the copper."""
    texts = [t for t in silk_names(fp) if t[2] in {n for _, _, n in named}]
    if not texts:
        return
    for x, y, name in named:
        nearest = min(texts, key=lambda t: math.hypot(t[0] - x, t[1] - y))
        if nearest[2] != name:
            rep.fail("%s silk beside %s reads %r" % (ref, name, nearest[2]))


def audit_atom(rep, fp):
    ref = fp.GetReference()
    print("\n%s AtomS3R  (screen up, Grove end +y)" % ref)
    pads = local_pads(fp)
    right = sorted([p for p in pads if p[0] > 0], key=lambda p: p[1])
    left = sorted([p for p in pads if p[0] < 0], key=lambda p: p[1])
    if len(right) != len(ATOM_RIGHT) or len(left) != len(ATOM_LEFT):
        rep.fail("%s: rows of %d and %d pads, want 5 right and 4 left"
                 % (ref, len(right), len(left)))
        return {}
    if abs(right[-1][1] - left[-1][1]) > 0.01:
        rep.fail("%s: rows do not end level at the Grove end" % ref)
    by_name, named = {}, []
    for row, names, side in ((right, ATOM_RIGHT, "right"), (left, ATOM_LEFT, "left")):
        for (x, y, net, _pad), name in zip(row, names):
            rep.check("%s %-5s row %d (%s)" % (side, name, names.index(name) + 1, ref),
                      net, ATOM_NETS[name])
            by_name[name] = net
            named.append((x, y, name))
    check_silk(rep, ref, fp, named)

    # The Grove end has to face the board edge it is meant to come off.
    board_h = ToMM(fp.GetBoard().GetBoardEdgesBoundingBox().GetBottom())
    grove_local = 2 * 2.54 + 4.28
    rot = fp.GetOrientationDegrees() % 360
    if rot != 0:
        rep.fail("%s turned %.0f: the Grove-edge check assumes 0" % (ref, rot))
    else:
        grove_y = ToMM(fp.GetPosition().y) + grove_local
        gap = board_h - grove_y
        print("  Grove edge %.2f mm inside the bottom edge" % gap)
        if not 0 <= gap <= 1.0:
            rep.fail("%s Grove edge is %.2f mm from the bottom edge" % (ref, gap))
    return by_name


def audit_gps(rep, fp):
    ref = fp.GetReference()
    print("\n%s MAX-M10S  (module side down, row read from the end away from the u.FL)" % ref)
    pads = local_pads(fp)
    ux, uy = make_gps_fp.UFL
    row = sorted(pads, key=lambda p: -math.hypot(p[0] - ux, p[1] - uy))
    if len(row) != 5:
        rep.fail("%s: %d pads, want 5" % (ref, len(row)))
        return
    named = []
    for (x, y, net, pad), name in zip(row, GPS_ROW_FROM_FAR_END):
        rep.check("%s (%s)" % (name, ref), net, GPS_NETS[name])
        named.append((x, y, name))
    square = [p for p in pads if p[3].GetShape() == pcbnew.PAD_SHAPE_RECT]
    if len(square) != 1 or square[0][2] != GPS_NETS["V"]:
        rep.fail("%s: the square pad is not V" % ref)
    check_silk(rep, ref, fp, named)


def audit_mp1584(rep, fp):
    ref = fp.GetReference()
    print("\n%s MP1584  (component side up, IN at the left: IN- top, IN+ bottom)" % ref)
    for x, y, net, _pad in sorted(local_pads(fp), key=lambda p: (p[0], p[1])):
        name = ("IN" if x < 0 else "OUT") + ("-" if y < 0 else "+")
        rep.check("%-4s at (%6.2f, %6.2f)" % (name, x, y), net, MP1584_NETS[name])
    # The module's own IN / OUT print has to sit on the IN / OUT side.
    for x, _y, text in silk_names(fp):
        if text in ("IN", "OUT") and (x < 0) != (text == "IN"):
            rep.fail("%s silk %r is on the wrong side" % (ref, text))


def audit_datasheet(rep, fp, value):
    ref = fp.GetReference()
    print("\n%s %s  (pad number = pin, datasheet)" % (ref, value))
    want = DATASHEET_PINS[value]
    for pad in sorted(fp.Pads(), key=lambda p: int(p.GetNumber())):
        num = pad.GetNumber()
        rep.check("pin %s (%s)" % (num, ref), pad.GetNetname(), want[num])


def firmware_pins():
    """{name: gpio} from include/pins.h, taking the branch GPS_ON_GROVE picks."""
    text = open(PINS_H, encoding="utf-8").read()
    flags = {k: int(v) for k, v in re.findall(r"^#define\s+(GPS_ON_GROVE)\s+(\d+)", text, re.M)}
    out, stack = {}, []
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"#if\s+(\w+)", s)
        if m:
            stack.append(bool(flags.get(m.group(1), 0)))
            continue
        if s.startswith("#else") and stack:
            stack[-1] = not stack[-1]
            continue
        if s.startswith("#endif") and stack:
            stack.pop()
            continue
        if all(stack):
            m = re.match(r"#define\s+(PIN_\w+)\s+(\d+)", s)
            if m:
                out[m.group(1)] = int(m.group(2))
    return out


def audit_firmware(rep, atom_nets):
    print("\nFirmware  (include/pins.h, GPS_ON_GROVE branch as set)")
    if not os.path.exists(PINS_H):
        rep.fail("include/pins.h not found at %s" % PINS_H)
        return
    pins = firmware_pins()
    for name, want_net in FIRMWARE.items():
        gpio = pins.get(name)
        if gpio is None:
            rep.fail("%s not defined in pins.h" % name)
            continue
        got = atom_nets.get("G%d" % gpio, "not a bottom pin")
        rep.check("%s = G%d" % (name, gpio), got, want_net)


def audit_flying(rep, board):
    """The K-line's Ext proto pins: free, not strapping, and landing on a pad.

    A flying lead has no copper to check, so what can be checked is that the
    firmware picked a proto pin nothing else uses, and that the carrier has a
    wire pad on the net that pin is meant to reach."""
    print("\nFlying leads  (include/pins.h, AtomS3R Ext proto grid to wire pads)")
    pins = firmware_pins()
    pad_nets = {pad.GetNetname() for fp in board.GetFootprints()
                if fp.GetReference().startswith("TP") for pad in fp.Pads()}
    for name, want_net in FLYING.items():
        gpio = pins.get(name)
        if gpio is None:
            rep.fail("%s not defined in pins.h" % name)
            continue
        others = sorted(n for n, g in pins.items() if g == gpio and n != name)
        if gpio in EXT_STRAPPING:
            rep.fail("%s = G%d is a strapping pin" % (name, gpio))
        elif gpio not in EXT_PROTO:
            rep.fail("%s = G%d is not on the Ext's proto header" % (name, gpio))
        elif others:
            rep.fail("%s = G%d is also %s" % (name, gpio, ", ".join(others)))
        got = want_net if want_net in pad_nets else "no wire pad"
        rep.check("%s = G%d (proto)" % (name, gpio), got, want_net)


def main():
    # A path argument audits another copy of the board (the mutation test).
    board = pcbnew.LoadBoard(sys.argv[1] if len(sys.argv) > 1 else BOARD_PATH)
    rep = Report()
    atom_nets = {}
    seen = set()
    for fp in board.GetFootprints():
        name = fp.GetFPID().GetLibItemName().wx_str()
        value = fp.GetValue()
        if name == "AtomS3R_Header":
            atom_nets = audit_atom(rep, fp)
        elif name == "MAX-M10S_Socket":
            audit_gps(rep, fp)
        elif name == "MP1584_DSUN_TH":
            audit_mp1584(rep, fp)
        elif value in DATASHEET_PINS:
            audit_datasheet(rep, fp, value)
        else:
            continue
        seen.add(name if name in ("AtomS3R_Header", "MAX-M10S_Socket",
                                  "MP1584_DSUN_TH") else value)
    for want in ("AtomS3R_Header", "MAX-M10S_Socket", "MP1584_DSUN_TH",
                 *DATASHEET_PINS):
        if want not in seen:
            rep.fail("%s is not on the board" % want)
    audit_firmware(rep, atom_nets)
    audit_flying(rep, board)

    print("\n%d checks failed" % len(rep.failures))
    for f in rep.failures:
        print("  " + f)
    return 1 if rep.failures else 0


if __name__ == "__main__":
    sys.exit(main())
