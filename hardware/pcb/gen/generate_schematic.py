#!/usr/bin/env python3
"""
Generate the KiCad schematic for the ESP32-S3 CAN + microSD automotive logger.

The netlist below is the single source of truth: every component lists its
pins and the net each pin lands on.  Symbol geometry and -- critically --
pin numbering come from the official KiCad symbol libraries, so pin numbers
are never hand-typed here.

Output: <project>/*.kicad_sch (hierarchical, one sheet per functional block),
        <project>/bom.csv, <project>/netlist.txt

Usage:  python3 gen/generate_schematic.py [--symbol-dir /usr/share/kicad/symbols]
"""

import argparse
import csv
import math
import os
import re
import uuid

# --------------------------------------------------------------------------
# S-expression reading (only what we need: pin geometry + raw symbol text)
# --------------------------------------------------------------------------

TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|\(|\)|[^\s()]+')


def parse_sexp(text):
    toks = TOKEN.findall(text)
    pos = 0

    def read():
        nonlocal pos
        tok = toks[pos]
        pos += 1
        if tok == "(":
            out = []
            while toks[pos] != ")":
                out.append(read())
            pos += 1
            return out
        return tok

    out = []
    while pos < len(toks):
        out.append(read())
    return out


def unquote(s):
    if s.startswith('"'):
        return s[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return s


def children(node, tag):
    return [c for c in node if isinstance(c, list) and c and c[0] == tag]


def _property_spans(text):
    """[(start, end)] of each top-level (property ...) block in a symbol."""
    spans = []
    depth, i, in_str = 0, 0, False
    start = None
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "(":
            if depth == 1 and start is None and text.startswith("(property ", i):
                start = i
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 1 and start is not None:
                spans.append((start, i + 1))
                start = None
        i += 1
    return spans


# The schematic format this generator emits, and the symbol-library format its
# embedded definitions were validated against.  KiCad opens older schematics and
# upgrades them on load, so emitting the 7.0 format is safe on 7, 8 and 9 alike.
SCH_FORMAT_VERSION = "20230121"          # KiCad 7.0
# Symbol-library generations this project has been regenerated and diffed
# against. 20241209 is KiCad 9.0, 20251024 is KiCad 10.0. Both produce a
# byte-identical bom.csv and netlist.txt on this netlist; only the embedded
# lib_symbols boilerplate differs (KiCad 10 adds in_pos_files, show_name,
# do_not_autoplace, duplicate_pin_numbers_are_jumpers, and relocates hide).
VALIDATED_SYMBOL_VERSIONS = ("20241209", "20251024")
VALIDATED_SYMBOL_VERSION = VALIDATED_SYMBOL_VERSIONS[-1]


def find_symbol_dir():
    """Locate the stock KiCad symbol libraries on Windows, macOS or Linux."""
    import glob as _glob

    for var in ("KICAD10_SYMBOL_DIR", "KICAD9_SYMBOL_DIR", "KICAD8_SYMBOL_DIR", "KICAD7_SYMBOL_DIR",
                "KICAD6_SYMBOL_DIR"):
        path = os.environ.get(var)
        if path and os.path.isdir(path):
            return path

    patterns = [
        r"C:\Program Files\KiCad\*\share\kicad\symbols",
        r"C:\Program Files (x86)\KiCad\*\share\kicad\symbols",
        "/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols",
        "/usr/share/kicad/symbols",
        "/usr/local/share/kicad/symbols",
        os.path.expanduser("~/.local/share/kicad/*/symbols"),
    ]
    found = []
    for pat in patterns:
        found.extend(p for p in _glob.glob(pat) if os.path.isdir(p))
    if found:
        # Highest KiCad version wins when several are installed -- by
        # NUMBER, not by string: sorted() as text puts "9.0" after "10.0"
        # and quietly hands back the old libraries.
        return max(found, key=lambda p: [int(n) for n in re.findall(r"\d+", p)])
    return None


# A two-pin symbol's pin numbers say nothing its graphic does not already say
# -- polarity is the cathode bar and the plus sign, not the digit -- and they
# reliably collide with whatever the pin connects to. "+5VS" printed through a
# solder jumper's "2" rendered the rail as "+2VS", which is worse than useless
# on the one drawing somebody reads with a probe in their hand.
#
# KiCad's own Device:R and Device:C already hide theirs. This extends that to
# every two-pin symbol, which is where the collisions were.
_PIN_NUMBERS_RE = re.compile(r"\(pin_numbers\b[^()]*(?:\([^()]*\)[^()]*)*\)")


def hide_pin_numbers(text):
    """Force (pin_numbers (hide yes)) into a library symbol definition."""
    hidden = "(pin_numbers (hide yes))"
    if _PIN_NUMBERS_RE.search(text):
        return _PIN_NUMBERS_RE.sub(hidden, text, count=1)
    nl = text.find("\n")
    if nl < 0:
        return text
    return text[:nl + 1] + "\t\t" + hidden + "\n" + text[nl + 1:]


class SymbolLibs:
    """Reads the installed KiCad symbol libraries."""

    def __init__(self, symbol_dir, extra_dirs=()):
        # extra_dirs come first so a project-local library wins. Exactly one
        # part needs that here: the L9637D is in no KiCad library, so
        # symbols/R53.kicad_sym carries it. Searching project-local first also
        # means a part can be overridden without editing the install.
        self.symbol_dir = symbol_dir
        self.search_dirs = [d for d in extra_dirs if d] + [symbol_dir]
        self._parsed = {}
        self._raw = {}
        self.lib_version = None

    def _load(self, lib):
        if lib in self._parsed:
            return
        for d in self.search_dirs:
            path = os.path.join(d, lib + ".kicad_sym")
            if os.path.exists(path):
                break
        else:
            raise SystemExit(
                "symbol library not found: %s.kicad_sym (looked in %s)"
                % (lib, ", ".join(self.search_dirs)))
        text = open(path, encoding="utf-8").read().replace("\r\n", "\n")
        root = parse_sexp(text)[0]
        ver = children(root, "version")
        if ver and self.lib_version is None:
            self.lib_version = unquote(ver[0][1])
        self._parsed[lib] = {unquote(s[1]): s for s in children(root, "symbol")}

        # Byte-exact source text for each top-level symbol, so the definitions
        # we embed in the schematic are identical to the library's.
        # One indent level is two spaces (7.0 libraries) or one tab (9.0).
        raw = {}
        for m in re.finditer(r'^(?:  |\t)\(symbol "([^"]+)"', text, re.M):
            start = m.start()
            depth, i, in_str = 0, start, False
            while i < len(text):
                ch = text[i]
                if in_str:
                    if ch == "\\":
                        i += 2
                        continue
                    if ch == '"':
                        in_str = False
                elif ch == '"':
                    in_str = True
                elif ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                    if depth == 0:
                        i += 1
                        break
                i += 1
            raw[m.group(1)] = text[start:i]
        self._raw[lib] = raw

    def symbol(self, lib_id):
        lib, name = lib_id.split(":", 1)
        self._load(lib)
        if name not in self._parsed[lib]:
            raise SystemExit("symbol not found: " + lib_id)
        return self._parsed[lib][name]

    def has(self, lib_id):
        lib, name = lib_id.split(":", 1)
        if not os.path.exists(os.path.join(self.symbol_dir, lib + ".kicad_sym")):
            return False
        self._load(lib)
        return name in self._parsed[lib]

    def extends(self, lib_id):
        ext = children(self.symbol(lib_id), "extends")
        return unquote(ext[0][1]) if ext else None

    def properties(self, lib_id):
        out = {}
        for prop in children(self.symbol(lib_id), "property"):
            out[unquote(prop[1])] = unquote(prop[2])
        return out

    def raw(self, lib_id):
        """Library source for the symbol, renamed to its full lib_id.

        A schematic's lib_symbols cache cannot express `extends`: KiCad stores
        derived symbols flattened.  KiCad's own flattening keeps the parent's
        geometry but the child's property fields verbatim (positions and text
        effects included), so the splice must swap whole property blocks or
        ERC flags the cached copy as differing from the library's.
        """
        lib, name = lib_id.split(":", 1)
        self._load(lib)
        parent = self.extends(lib_id)
        if parent is None:
            text = self._raw[lib][name]
            text = text.replace('(symbol "%s"' % name,
                                '(symbol "%s:%s"' % (lib, name), 1)
            return self._maybe_hide_numbers(lib_id, text)

        text = self._raw[lib][parent]
        child = self._raw[lib][name]
        pspans = _property_spans(text)
        child_props = [child[a:b] for a, b in _property_spans(child)]
        if pspans and child_props:
            first, last = pspans[0][0], pspans[-1][1]
            indent = text[:first].rsplit("\n", 1)[-1]
            text = text[:first] + ("\n" + indent).join(child_props) + text[last:]
        # Sub-symbol names must follow the derived symbol, e.g. FOO_1_1.
        text = text.replace('(symbol "%s_' % parent, '(symbol "%s_' % name)
        text = text.replace('(symbol "%s"' % parent,
                            '(symbol "%s:%s"' % (lib, name), 1)
        return self._maybe_hide_numbers(lib_id, text)

    def _maybe_hide_numbers(self, lib_id, text):
        visible = [q for q in self.pins(lib_id) if not q[5]]
        return hide_pin_numbers(text) if len(visible) == 2 else text


    def pins(self, lib_id):
        """[(number, name, local_x, local_y, angle, hidden)] resolving `extends`.

        Hidden pins matter: the ESP32 module symbol carries its GND pin 40 and
        exposed pad 41 as hidden pins that KiCad ties to GND by name.  We record
        them so the netlist documents the connection, but never draw a stub to
        an invisible pin.
        """
        parent = self.extends(lib_id)
        if parent:
            lib = lib_id.split(":", 1)[0]
            return self.pins(lib + ":" + parent)
        out = []
        for unit in children(self.symbol(lib_id), "symbol"):
            for pin in children(unit, "pin"):
                at = children(pin, "at")[0]
                num = unquote(children(pin, "number")[0][1])
                nam = unquote(children(pin, "name")[0][1])
                out.append((num, nam, float(at[1]), float(at[2]),
                            int(float(at[3])), "hide" in pin))
        return out


# --------------------------------------------------------------------------
# Geometry helpers
# --------------------------------------------------------------------------

def rotate(theta, vx, vy):
    """Rotate a sheet-space vector by the symbol placement angle (CCW, Y down)."""
    theta %= 360
    if theta == 0:
        return (vx, vy)
    if theta == 90:
        return (vy, -vx)
    if theta == 180:
        return (-vx, -vy)
    if theta == 270:
        return (-vy, vx)
    raise ValueError("unsupported rotation %r" % theta)


def pin_geometry(local_x, local_y, angle, theta):
    """Return (offset_from_origin, outward_unit_vector) in sheet space."""
    # Symbol space has Y up; the sheet has Y down.
    off = rotate(theta, local_x, -local_y)
    # A pin's `angle` points from its connection end *into* the body, so the
    # free (wire) direction is the opposite.
    out_ang = math.radians(angle + 180)
    d = rotate(theta, round(math.cos(out_ang)), -round(math.sin(out_ang)))
    return off, d


# Rails get a power symbol rather than a net-name label. It is what every
# schematic does, it makes a rail readable at a glance, and it removes the
# single largest source of labels on the page -- GND alone accounted for
# hundreds. Where KiCad has no stock symbol for a rail (+5VS, SD_VDD,
# OBD_VBAT)
# a generic one is instantiated and its Value overridden: for a power symbol
# KiCad takes the net name from the Value field, so the rail is named
# correctly and drawn correctly. gen/validate.py re-extracts the netlist
# through KiCad and compares it node-for-node, so if that were wrong the
# build would fail rather than quietly merge two rails.
RAILS = {
    "GND":      ("power:GND",   "GND"),
    "+3V3":     ("power:+3V3",  "+3V3"),
    "+5V":      ("power:+5V",   "+5V"),
    "+5VS":     ("power:+BATT", "+5VS"),
    # Not a rail the board runs on -- OBD-II pin 16, sense only. It is drawn
    # as a power symbol anyway because it behaves like one on the sheet:
    # one source, several consumers, no point wiring it.
    "OBD_VBAT": ("power:+BATT", "OBD_VBAT"),
    "SD_VDD":   ("power:+BATT", "SD_VDD"),
}


def power_placement(libs, lib_id, ex, ey, d):
    """Where to put a power symbol so its pin lands at (ex, ey) facing -d."""
    angle = libs.pins(lib_id)[0][4]
    want = (-d[0], -d[1])
    for theta in (0, 90, 180, 270):
        off, ds = pin_geometry(0.0, 0.0, angle, theta)
        if ds == want:
            return snap(ex - off[0]), snap(ey - off[1]), theta
    return snap(ex), snap(ey), 0


# --------------------------------------------------------------- wiring ----
# A net drawn as two name labels is correct and unreadable. Where a net has
# exactly two pins in the whole design and both are on one sheet, the two
# parts can simply be placed next to each other and joined with a wire --
# which is what the connection actually is. Everything else (rails, shared
# nodes, anything crossing a sheet) keeps a symbol or a label, because those
# genuinely are one-to-many.

def pin_count(net):
    n = 0
    for sh in SHEETS:
        for p in sh["parts"]:
            n += sum(1 for v in p["pins"].values() if v == net)
    return n


def wire_pairs(sh):
    """[(partA, pinA, partB, pinB, net)] for this sheet's two-pin nets."""
    here = [p for p in sh["parts"] if not p["prefix"].startswith("#")]
    out, used = [], set()
    for net in sorted({v for p in here for v in p["pins"].values()}):
        if net in RAILS or pin_count(net) != 2:
            continue
        ends = [(p, num) for p in here for num, v in p["pins"].items() if v == net]
        if len(ends) != 2:
            continue                      # the other end is on another sheet
        (pa, na), (pb, nb) = ends
        if pa["ref"] in used or pb["ref"] in used:
            continue                      # one cluster per part keeps it simple
        used.add(pa["ref"])
        used.add(pb["ref"])
        out.append((pa, na, pb, nb, net))
    return out


def justify_for(angle):
    """Which side of its anchor a label's text runs, given its rotation.

    Measured, not assumed: plotting the sheets and reading back the extent of
    every label KiCad drew gives one rule -- `justify left` puts the text to
    the RIGHT of the anchor and `justify right` puts it to the LEFT, at
    rotation 0 and 180 alike. The rotation does not flip the justification.

    So a label at 180 needs `right` to run its text away from the wire it
    came in on. Eight were emitted with a hardcoded `left` from the block
    tables and ran backwards over the very part they named: "AGND_SENSE"
    printed through the ADS1115's pin 1, "I2C_SDA" and "I2C_SCL" through the
    socket pins beside them.
    """
    return "right" if int(angle) % 360 in (180, 270) else "left"


def label_rotation(direction):
    return {(1, 0): 0, (-1, 0): 180, (0, -1): 90, (0, 1): 270}[direction]


def label_justify(direction):
    """Which way the text runs from the anchor.

    Every label used to be justified left, so one pointing back at its own
    component ran its text straight over the body -- RON_5V across R4,
    SW_5V across L1. Text has to run away from the part, not into it.
    """
    return "right" if direction in ((-1, 0), (0, 1)) else "left"


def mm(v):
    v = round(v, 4)
    return ("%f" % v).rstrip("0").rstrip(".") or "0"


NS = uuid.UUID("6f1d7d1e-6d3e-5a2b-9c44-2b6f0f0a1c77")


def det_uuid(key):
    return str(uuid.uuid5(NS, key))


# --------------------------------------------------------------------------
# Board description
# --------------------------------------------------------------------------

PROJECT = "r53-kline-can-carrier"
TITLE = "R53 K-line + CAN Carrier for XIAO ESP32-S3"
REV = "C"
DATE = "2026-09-02"   # the date of the last electrical change, not of the
                      # last regeneration -- update it when the netlist moves
COMPANY = "geekopolis"

R0805 = "Resistor_SMD:R_0805_2012Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"
SOT23 = "Package_TO_SOT_SMD:SOT-23"
SOT236 = "Package_TO_SOT_SMD:SOT-23-6"
# NOTE: confirm the exposed-pad size against TI's DDA package drawing before layout.
# TI DDA0008B (SO PowerPAD-8): pad max 2.71x3.4mm, TI land 2.95x4.9mm copper
# with a 2.71x3.4mm solder-mask-defined opening -- this footprint matches it.
SO8EP = ("Package_SO:SOIC-8-1EP_3.9x4.9mm_P1.27mm_"
         "EP2.95x4.9mm_Mask2.71x3.4mm_ThermalVias")
SOIC8 = "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"
R1206 = "Resistor_SMD:R_1206_3216Metric"
C1210 = "Capacitor_SMD:C_1210_3225Metric"
# The shift-light bulk. An SMD aluminium can, not a ceramic chip: see the note
# on C8 for why 100 uF of ceramic is the wrong part at any price, and the
# price is not small either. 6.3 mm across and 5.4 mm tall, which keeps it
# under the 8 mm audit_mechanical cares about and makes it the tallest thing
# on the board after the trim pot on the buck module.
CPELEC = "Capacitor_SMD:CP_Elec_6.3x5.4"
# 1 W in a 2512: the K-line pull-up sits across 12 V for the whole of a
# dominant bit and a 0805 would be running at four times its rating.
R2512 = "Resistor_SMD:R_2512_6332Metric"
# Rev B solders the XIAO flat instead of standing it in sockets: one land
# per edge, seven plated holes on the module's own centres in oblong pads
# running outward past the body. Generated by gen/make_xiao_fp.py.
XIAO_L = "R53:XIAO_ROW_L"
XIAO_R = "R53:XIAO_ROW_R"
SOT355 = "Package_TO_SOT_SMD:SOT-353_SC-70-5"
# Screw clamp, not pluggable: the wire goes under a screw and stays there.
# Rev B drops from the 5.0 mm MaiXu block to Xinya's XY308 at 2.54 mm, the
# same terminal the shift-light carrier uses: the six harness wires are
# 22-24 AWG signal and a fused 12 V at under an amp, which XY308 takes.
TERM6 = ("TerminalBlock:TerminalBlock_Xinya_XY308-2.54-6P_1x06_P2.54mm"
         "_Horizontal")
TERM3 = ("TerminalBlock:TerminalBlock_Xinya_XY308-2.54-3P_1x03_P2.54mm"
         "_Horizontal")
HDR8 = "Connector_PinHeader_2.54mm:PinHeader_1x08_P2.54mm_Vertical"
# The D-SUN MP1584 buck module, soldered on top through its eight corner
# holes. Generated by gen/make_mp1584_fp.py; the courtyard is the module's
# 22.34 x 16.94 mm body, so nothing can be placed under it.
MP1584 = "R53:MP1584_DSUN_TH"
SMC = "Diode_SMD:D_SMC"
SMA = "Diode_SMD:D_SMA"
SOD123 = "Diode_SMD:D_SOD-123"
LED0805 = "LED_SMD:LED_0805_2012Metric"
JST4 = "Connector_JST:JST_PH_B4B-PH-K_1x04_P2.00mm_Vertical"
JST10 = "Connector_JST:JST_PH_B10B-PH-K_1x10_P2.00mm_Vertical"
SOIC14 = "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm"
XTAL4 = "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm"
HDR3 = "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical"
HDR4 = "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical"
HDR6 = "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical"
# Sockets, not headers: the DevKitC-1 ships with male pins soldered pointing
# down, so the shield presents receptacles facing up and the dev board drops in.
SOCK22 = "Connector_PinSocket_2.54mm:PinSocket_1x22_P2.54mm_Vertical"
HDR8 = "Connector_PinHeader_2.54mm:PinHeader_1x08_P2.54mm_Vertical"
SOT235 = "Package_TO_SOT_SMD:SOT-23-5"
SOT23 = "Package_TO_SOT_SMD:SOT-23"
SOT223 = "Package_TO_SOT_SMD:SOT-223-3_TabPin2"
SMA = "Diode_SMD:D_SMA"
HDR10 = "Connector_PinHeader_2.54mm:PinHeader_1x10_P2.54mm_Vertical"
HDR6 = "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical"
# The microSD module solders straight in on its own header in rev B (rev A
# stood it in a 1x6 socket). Same land either way.
# J5 uses a custom footprint, not the stock socket. A stock PinSocket_1x06
# describes the SOCKET; the thing that occupies the space is the microSD
# module standing in it, and both the size and the direction were wrong in
# an earlier revision -- corrected against a photo of the actual part with a
# ruler on it: 18 x 18 mm PCB, up to 20 mm across with the card-slot shell,
# not the guessed 15 x 15.
#
# It faces +X, OUTWARD toward the board edge, on purpose. A revision briefly
# turned it to face inward to make it fit under the (wrongly small) envelope
# -- which buried the card slot over the board interior where a card cannot
# be removed. The module is MEANT to overhang the edge: the enclosure is cut
# away above it so the card stays reachable with the case closed. Do not
# "fix" that overhang; it is the reason J5 sits this close to the edge.
#
# The module outline is on F.Fab rather than the courtyard, because it stands
# 8.5 mm up: a short capacitor underneath is not a collision. That is the
# opposite call to PWRMOD_SIP3_Socket, whose body sits near the board.
SDMOD6 = "R53:SDMOD_1x06_Socket"
SOCK6 = "Connector_PinSocket_2.54mm:PinSocket_1x06_P2.54mm_Vertical"
# Bridged 1-2 as made, so the expansion rail comes from the XIAO unless
# someone deliberately cuts it and fits the LDO.
SJ3B12 = "Jumper:SolderJumper-3_P1.3mm_Bridged12_Pad1.0x1.5mm"
SOT233 = "Package_TO_SOT_SMD:SOT-23"   # TLV431 is a 3-pin SOT-23
SJ2 = "Jumper:SolderJumper-2_P1.3mm_Open_Pad1.0x1.5mm"
SJ2B = "Jumper:SolderJumper-2_P1.3mm_Bridged_Pad1.0x1.5mm"
SJ3 = "Jumper:SolderJumper-3_P1.3mm_Open_Pad1.0x1.5mm"
SJ3B12 = "Jumper:SolderJumper-3_P1.3mm_Bridged12_Pad1.0x1.5mm"
# Signal test points. These were SMD round pads, on the reasoning that a
# scope tip only needs somewhere to touch. The board then carried two visibly
# different kinds of test point -- round SMD pads for signals, square drilled
# pads for rails -- which reads as duplication in a photo and is a distinction
# nobody wants to have to remember at the bench.
#
# A drilled test point does everything the SMD one did and also takes a probe
# hook or a soldered wire, so there is no reason to have both. One kind now.
# Smaller than TAP because a signal point does not need to take a stripped
# 20 AWG lead, only a probe.
TP = "TestPoint:TestPoint_THTPad_1.5x1.5mm_Drill0.7mm"

# Solder-a-wire power taps. 1.0 mm drill takes a stripped lead without a
# fight -- these are for hanging something off the board, not just probing.
TAP = "TestPoint:TestPoint_THTPad_2.0x2.0mm_Drill1.0mm"
MH = "MountingHole:MountingHole_3.2mm_M3"

# Each entry: (lib_id, value, footprint, {pin: net}, mpn, note)
SHEETS = []


def sheet(name, filename, description):
    s = {"name": name, "file": filename, "desc": description, "parts": []}
    SHEETS.append(s)
    return s


_TOL_RE = re.compile(r"\s+(\d+(?:\.\d+)?\s*%)$")
_VOLT_RE = re.compile(r"\s+(\d+(?:\.\d+)?\s*V)$")


def split_value(value):
    """'100nF 16V' -> ('100nF', '16V', ''), '1k 0.1%' -> ('1k', '', '0.1%').

    A rating packed into the VALUE field is invisible to anything that
    parses the schematic: a review tool reading "1k 0.1%" sees no usable
    resistance and reports the part as unvalued, which is what happened to
    34 capacitors and 16 resistors here. Only a trailing voltage or
    tolerance token is peeled off, so "600R" and
    "0.2A PTC" are left exactly as they are.
    """
    tol = volt = ""
    m = _TOL_RE.search(value)
    if m:
        tol = m.group(1).replace(" ", "")
        value = value[:m.start()]
    m = _VOLT_RE.search(value)
    if m:
        volt = m.group(1).replace(" ", "")
        value = value[:m.start()]
    return value.strip(), volt, tol


# Part numbers for the generic passives and the two ferrites.
#
# These used to be left blank on the theory that JLC's order flow auto-matches
# an 0805 resistor from value + package, which it does. That stopped being good
# enough the moment the boards were going to be hand-assembled: buying the
# parts loose needs a real number for every line, not just the interesting
# ones. Every entry below is the part JLCPCB's own matcher chose on a live
# order run (2026-08-13), so ordering from LCSC gets the same component the
# assembly house would have fitted.
#
# Keyed on the Comment string export_fab.py writes, which is value + voltage +
# tolerance -- so 100nF100V and 100nF16V stay distinct. That distinction is
# load-bearing: the OBD 12 V decoupler must be the 100 V part, not the 16 V
# one that shares its value.
GENERIC_LCSC = {
    # Filled in from live JLCPCB assembly stock, 2026-08-27, so every line of
    # the BOM can actually be bought. Stock at the time of checking is in the
    # comment -- it is a snapshot, not a guarantee; gen/check_stock.py re-asks.
    ("0R", "0805"): "C17477",            # 0805W8F0000T5E      3.1 M
    ("330R", "0805"): "C17630",          # 0805W8F3300T5E      789 k
    ("20k", "0805"): "C4328",            # 0805W8F2002T5E      1.4 M
    ("62R", "0805"): "C7468576",         # FRQ0805F62R0TS      179 k
    ("1k", "2512"): "C54315",            # 25121WF1001T4E      65 k, 1 W

    # C13585 and C49678 briefly went to Extended alternates (C100122,
    # C476766) on a misdiagnosis: JLC's BOM tool showed Qty 0 and a warning
    # icon on both, read as 0 assembly stock. It was not that -- checking the
    # Select checkbox populated a real Qty (12, 40) and a real cost with the
    # SAME warning icon still showing on the now-fully-priced row. The icon
    # is JLC's routine "alternates available" notice, not a stock error; the
    # actual issue was an unchecked box. Reverted to the Basic parts to avoid
    # paying an Extended-part setup fee for a problem that did not exist.
    ("10uF50V", "1206"): "C13585",       # CL31A106KBHNNNE     1.9 M, Basic
    ("22uF16V", "1206"): "C90146",       # CL31A226KOHNNNE     36 k
    ("100nF50V", "0805"): "C49678",      # CC0805KRX7R9BB104   7.3 M, Basic
    # ("100uF16V", "1210"): "C49066" was here. It was the wrong part -- C49066
    # is a 6.3 V cap answering a 16 V key -- and it is now the wrong package
    # too, since C8 is an aluminium can. Deleted rather than corrected,
    # because a GENERIC_LCSC key nothing looks up is indistinguishable from
    # one that is working.

    # Verified against JLCPCB's basic-parts list, 2026-08-12. Package is part
    # of the key -- see generic_lcsc() for why that is not optional.
    ("100", "1206"): "C17901",      # 1/4 W, the supercap charge resistor
    ("15pF50V", "0805"): "C107110",  # NP0. C1794 is dead at LCSC
    ("470nF50V", "0805"): "C13967",  # CL21B474KBFNNNE, X7R
    ("18k1%", "0805"): "C17506",
    ("20", "1206"): "C17955",       # 1/4 W, K-line series
    ("22k", "0805"): "C17560",
    ("43k1%", "0805"): "C17695",
    ("750", "1206"): "C17985",      # 1/4 W, K-line tester pull-up
    ("0466002.NR", "1206"): "C187595",
    ("100", "0805"): "C17408",
    ("100k", "0805"): "C149504",
    ("100k1%", "0805"): "C5713386",
    ("100nF100V", "0805"): "C28233",
    ("100nF16V", "0805"): "C49678",      # see the note above
    ("10k", "0805"): "C17414",
    ("10k0.1%", "0805"): "C5159707",  # C856630 is down to 11 in stock
    ("10nF100V", "0805"): "C128805",
    ("10uF100V", "1206"): "C35689855",  # C6872041 is not in the catalogue
    ("10uF16V", "1206"): "C13585",       # see the note above
    ("12.7k1%", "0805"): "C2933300",
    ("121k", "0805"): "C17438",
    ("15k0.1%", "0805"): "C728642",
    ("1M", "0805"): "C17514",
    ("1k", "0805"): "C17513",
    ("1k0.1%", "0805"): "C864177",
    ("1nF50V", "0805"): "C46653",
    ("1uF16V", "0805"): "C28323",
    ("1uF50V", "0805"): "C28323",
    ("2.21k0.1%", "0805"): "C865368",
    ("2.2nF50V", "0805"): "C28260",
    ("2.49k", "0805"): "C2930178",
    ("20.5k", "0805"): "C2933365",
    ("22uF16V", "1206"): "C12891",
    ("27.4k1%", "0805"): "C2930188",
    ("270pF50V", "0805"): "C1732",
    ("31.6k", "0805"): "C49254250",
    ("33", "0805"): "C17634",
    ("4.7k", "0805"): "C17673",
    ("4.7nF50V", "0805"): "C1744",
    ("44.2k", "0805"): "C2960780",
    ("47k", "0805"): "C17713",
    ("5.1k", "0805"): "C27834",
    ("57.6k", "0805"): "C163405",
    ("60.4", "0805"): "C72998",
    # Was C2661452, which LCSC does not recognise. SBH2012S600RSP
    # is a 600R/0805 bead, which is what the schematic asks for.
    ("742792022", "0805"): "C81034",
    ("742792625", "1206"): "C1533835",
    ("8.2k", "0805"): "C17828",
    ("95.3k", "0805"): "C2930435",
}


_SIZE_RE = re.compile(r"_(0402|0603|0805|1206|1210|1812|2010|2512)_")


def package_size(footprint):
    """'Resistor_SMD:R_1206_3216Metric' -> '1206'. Empty if not a chip part."""
    m = _SIZE_RE.search(footprint)
    return m.group(1) if m else ""


def generic_lcsc(comment, mpn, footprint):
    """Look up a jellybean part number by value AND package.

    Keyed on package as well as value, which it was not. A 33 ohm resistor is
    a 33 ohm resistor, but C17634 is specifically an 0805 one -- and this
    board has 33 ohm on a 1206 land as well, for the K-line driver's fault
    current. Keyed on value alone, the 1206 position ordered the 0805 part:
    the right resistance, on a footprint it does not fit, on every board.
    Nothing downstream could have caught it. The fab BOM would have looked
    complete, JLC would have shipped, and it would have shown up at reflow.

    Returning "" is the safe failure. An unmatched line has no part number,
    export_order.py refuses to write it, and somebody has to go and look.
    """
    size = package_size(footprint)
    if not size:
        return ""
    for key in (comment, mpn, mpn.split()[-1] if mpn else ""):
        if key:
            hit = GENERIC_LCSC.get((key, size))
            if hit:
                return hit
    return ""


# Physical pin order of discrete transistors, per package, read from the
# datasheet -- the one fact no schematic tool can check for itself. The
# generic Q_* symbols encode a pin order in their suffix, and the suffix
# must match the legs of the actual part in the actual package, or every
# downstream check (ERC, netlist, polarity, DRC) validates a lie -- they
# all inherit their truth from the symbol. gatecontrol's through-hole
# board shipped its 2N7000s with the G-S-D symbol inherited from an
# AO3400A (really G-S-D in SOT-23); a TO-92 2N7000 is S-G-D, so the gate
# was grounded and both relays were dead, with every audit green.
#
# This board places no discrete transistors today. The gate exists for the
# day one is added: without an entry here, taken from the datasheet, the
# generator refuses to emit it.
#
# Key: (value, footprint) -> required symbol-order suffix.
TRANSISTOR_PINOUT = {
    ("2N7000", "Package_TO_SOT_THT:TO-92_Inline"): "SGD",
    ("BS170", "Package_TO_SOT_THT:TO-92_Inline"): "DGS",
    ("AO3400A", "Package_TO_SOT_SMD:SOT-23"): "GSD",
    ("2N7002", "Package_TO_SOT_SMD:SOT-23"): "GSD",
}


def check_transistor_pinout(lib_id, value, footprint):
    want = TRANSISTOR_PINOUT.get((value, footprint))
    if want is None:
        if lib_id.startswith(("Device:Q_", "Transistor_FET:Q_",
                              "Transistor_BJT:Q_")):
            raise SystemExit(
                "part %s (%s on %s) uses a generic transistor symbol but has "
                "no TRANSISTOR_PINOUT entry -- add one from the datasheet "
                "before trusting any audit downstream of this symbol"
                % (value, lib_id, footprint))
        return
    suffix = lib_id.rsplit("_", 1)[-1]
    if suffix != want:
        raise SystemExit(
            "TRANSISTOR PINOUT: %s in %s is %s across its pins, but the "
            "symbol %s wires the pads as %s. This is the defect that shipped "
            "gatecontrol's relay drivers dead. Use Q_*_%s."
            % (value, footprint.split(":")[-1], want, lib_id, suffix, want))


def part(sh, prefix, lib_id, value, footprint, pins, mpn="", note="", nc=(),
         lcsc=""):
    # The argument order here is (mpn, note, nc, lcsc), which is not the order
    # anyone guesses -- a part number passed positionally after mpn lands in
    # `note`, and the note text then lands in `nc`. `nc` is iterated for pin
    # numbers, and iterating a STRING yields characters, so every pin whose
    # number appeared anywhere in the sentence got a no-connect flag. J5
    # plotted with five dead pins and ERC passed, because drawing a no-connect
    # is legal. Only the plotted sheet was wrong; the netlist and the board
    # come from `pins` and were always right, which is why nothing caught it.
    # Pass mpn/note/nc/lcsc by KEYWORD.
    if isinstance(nc, str):
        raise TypeError(
            "%s %r: nc must be a collection of pin numbers, not a string "
            "(%r). Pass note=/nc=/lcsc= by keyword -- a positional argument "
            "in this slot silently becomes a set of characters."
            % (prefix, value, nc[:40]))
    if lcsc and not re.fullmatch(r"C\d+", str(lcsc)):
        raise ValueError("%s %r: lcsc=%r is not an LCSC code"
                         % (prefix, value, lcsc))
    base, volt, tol = split_value(value)
    check_transistor_pinout(lib_id, base, footprint)
    sh["parts"].append(
        {
            "prefix": prefix,
            "lib_id": lib_id,
            "value": base,
            "voltage": volt,
            "tolerance": tol,
            "footprint": footprint,
            "pins": pins,
            "mpn": mpn,
            "note": note,
            "nc": set(nc),
            # Fall back to the generic table, keyed the same way export_fab.py
            # builds its Comment column (value + voltage + tolerance).
            # ...or by bare MPN. export_fab.py drops the manufacturer from
            # the Comment ("Wurth 742792022" -> "742792022"), so match the
            # last token too.
            "lcsc": lcsc or generic_lcsc(base + volt + tol, mpn, footprint),
        }
    )


def R(sh, value, a, b, mpn="", note="", fp=R0805):
    part(sh, "R", "Device:R", value, fp, {"1": a, "2": b}, mpn, note)


def C(sh, value, a, b, fp=C0805, mpn="", note="", polarized=False, lcsc=""):
    """`a` is pin 1. For a polarized part that is the + terminal, and the
    symbol must say so: a plain Device:C on an electrolytic land is right
    by luck rather than by construction, and neither ERC nor a reader can
    tell it from a reversed one.

    `lcsc` is forwarded because generic_lcsc() keys on package_size(), which
    only understands chip packages -- an electrolytic can has no _NNNN_Metric
    in its footprint name, so it resolves to "" and the line ships with no
    part number. part() has always taken lcsc=; this wrapper just did not
    pass it on."""
    lib = "Device:C_Polarized" if polarized else "Device:C"
    part(sh, "C", lib, value, fp, {"1": a, "2": b}, mpn, note, lcsc=lcsc)


def flag(sh, net):
    part(sh, "#FLG", "power:PWR_FLAG", "PWR_FLAG", "", {"1": net}, note="ERC power-source flag")


# ---------------------------------------------------------------- power ----
# The harness arrives here and nothing downstream sees the car directly.
#
# Order matters and is deliberate: fuse first, then clamp, then the module.
# The fuse is not there to protect the board -- it is there so that whatever
# the clamp does, the 12 V wire back to the OBD socket cannot become the
# fusible link. Pin 16 is permanent battery and is not fused by the car.
pw = sheet(
    "Carrier",
    "carrier.kicad_sch",
    "OBD2 harness, K-line and CAN front ends, XIAO ESP32-S3, microSD, WS2812B out",
)
# One board, one page, in titled sections. The handles below all point at
# it; they survive so the part table still reads circuit by circuit.
lg = pw

# ---- the car harness ------------------------------------------------------
# Six wires, in the pigtail's own colours. Positions are grouped by function
# rather than by OBD pin number so a mis-seated plug is one wire out of place
# and not a supply landing on a signal.
part(pw, "J", "Connector_Generic:Conn_01x06", "OBD2 harness", TERM6,
     {"1": "OBD_VBAT", "2": "GND", "3": "GND",
      "4": "K_LINE", "5": "CANH", "6": "CANL"},
     "XY308-2.54-6P",
     "1 red pin16 +12V / 2 orange pin4 chassis gnd / 3 lt blue pin5 signal "
     "gnd / 4 black pin7 K-line / 5 green pin6 CAN H / 6 green-white pin14 "
     "CAN L. Screw clamp, 2.54 mm Xinya XY308: the wire goes under a screw "
     "and stays there. 22-24 AWG harness wire, not car-gauge")

# Both grounds land on the same net on purpose: they are joined in the car,
# and bonding them here gives the 12 V side a lower-impedance return than
# the signal ground alone.

# ---- fuse, then clamp -----------------------------------------------------
part(pw, "F", "Device:Polyfuse", "0.5A", R1206,
     {"1": "OBD_VBAT", "2": "VBAT_FUSED"},
     # Third part found wrong against JLC's live catalog, same evening: C883104
     # is genuinely BSMD0805-020-24V -- an 0805 part, not the 1206 this board
     # routes for. Same fitted-part-in-a-mismatched-footprint failure as U4,
     # just quieter, because a fuse landing wrong doesn't look wrong the way a
     # wrong logic buffer does. JK-nSMD050-30: 500 mA hold, 1206, 30 V --
     # matches the design intent (0.5 A) and beats the old part's 24 V rating.
     "JK-nSMD050-30",
     "Hold 0.5 A, trip 1 A. Sized above the 0.35 A the board draws at 14 V "
     "with the strip white, and below what the clamp will pass", lcsc="C720075")

# Reverse polarity, and the order is the point: fuse, THEN this, THEN the
# clamp. The harness lands on a screw terminal -- red and black are one slip
# apart, in a footwell, probably in the dark. Without this the reversed case
# is a forward-biased TVS across the battery with only a polyfuse to save it,
# and a polyfuse is a thermal device that takes seconds.
#
# Put ahead of the clamp so reverse voltage never reaches it. Costs 0.4 V,
# and the module needs 8 V minimum from a 12-14 V system, so there is room.
part(pw, "D", "Device:D_Schottky", "SS34", SMA,
     {"2": "VBAT_FUSED", "1": "VBAT_F"}, "SS34",
     "40 V 3 A. Anode to the fuse, cathode to the board -- so the board is "
     "fed and a reversed harness is simply an open circuit", lcsc="C8678")

# A unidirectional TVS drawn as a Zener, because KiCad has no unidirectional
# TVS symbol and Device:D_TVS is the bidirectional one. Polarity is the whole
# point of this part -- band to +12 V -- so the symbol has to show a cathode.
# Fitted backwards it conducts at 0.7 V on the first key-on and becomes a dead
# short across the battery, which is why it is not drawn as a two-anode part
# that reads the same either way round.
part(pw, "D", "Device:D_Zener", "SMCJ26A", SMC,
     {"1": "VBAT_F", "2": "GND"}, "SMCJ26A",
     "1500 W unidirectional TVS, cathode (band) to +12 V. The SMD equivalent "
     "of the 1.5KE27A the through-hole build specified -- SMC not SMB, "
     "because 600 W clamps too high for the module's 36 V input",
     lcsc="C310042")

# ---- the 5 V module -------------------------------------------------------
# Rev B: a D-SUN MP1584EN module soldered on top through its eight corner
# holes, in place of rev A's socketed Mornsun K7805. Same reasoning as the
# shift-light carrier: the module is a dollar against six, its 3 A rating
# is three times the K7805's, and a soldered part does not walk out of a
# socket in a footwell. Pins 1/2 are IN+/IN-, 3/4 are OUT+/OUT-.
part(pw, "U", "R53:MP1584_Module", "MP1584 buck", MP1584,
     {"1": "VBAT_F", "2": "GND", "3": "+5V", "4": "GND"},
     "D-SUN MP1584EN",
     "Soldered on the TOP through eight corner holes -- drop the module on "
     "the pads and flow solder from the component side. Pin 1 IN+ and pin 2 "
     "IN- are the fuse/clamp end; pin 3 OUT+ and pin 4 OUT- face the XIAO. "
     "Two holes per corner, measured off a module 2026-09-03 "
     "(gen/make_mp1584_fp.py); print at 1:1 before ordering. Trim pot faces up: set 5.0 V before "
     "fitting the XIAO")

# Input side. The bulk cap is on the board rather than trusted to the module
# so the loop from clamp to module input stays short whichever module goes in.
C(pw, "10uF 50V", "VBAT_F", "GND", fp=C1206)
C(pw, "100nF 50V", "VBAT_F", "GND")

# Output side.
C(pw, "22uF 16V", "+5V", "GND", fp=C1206)
C(pw, "100nF 16V", "+5V", "GND")

# 3.3 V is not generated here. It comes back out of the XIAO's own regulator
# through its 3V3 pad, and feeds only the CAN transceiver.
# +5V needs a flag in rev B. The K7805 symbol had a real power-output pin;
# the MP1584 is drawn as a four-pin connector, whose pins are passive, so
# nothing on the sheet drives the rail without one.
#
# VBAT_F needs one too. Nothing on the board drives it -- it arrives through
# a connector and a fuse, both passive -- so without a flag the module's IN+
# reads as an undriven power input.
flag(pw, "VBAT_F")
flag(pw, "GND")

part(pw, "TP", "Connector:TestPoint", "VBAT_F", TP, {"1": "VBAT_F"},
     note="Battery in, after the fuse")
# No SMD probe pad on +5V or GND. The drilled taps below sit on both rails
# and a 1 mm hole takes a probe hook as happily as a pad does -- so two pads
# here would be the same job done twice, on a board that already carries
# seventeen of these.
#
# VBAT_F keeps its pad because nothing else reaches that net: it is upstream
# of the module, and the taps are deliberately only on the regulated rails.

# ---- power taps ----------------------------------------------------------
# Drilled, solderable pads on the rails, for whatever gets added later --
# an SD card, a GPS, an IMU. Two rails and plenty of ground, because ground
# is the one you always want another of and a 1 mm hole costs nothing.
#
# Deliberately NOT on the expansion header: a flying lead soldered into a
# hole survives a car, and a jumper wire pushed onto a header pin does not.
#
# NOTE the 3V3 budget before hanging much off it. That rail is the XIAO's
# own onboard regulator, reached back through the socket, and it is already
# carrying the ESP32-S3 and the CAN transceiver. It is fine for an IMU; an
# SD card mid-write plus a GPS acquiring is asking a lot of it.
# Two on the XIAO's 3V3, one on the LDO's. It was three and none: the rail
# you should NOT load had three solder taps and EXT_3V3 -- the regulated rail
# that exists precisely so something can be hung off it -- had no hole at all,
# reachable only through a header pin. That is backwards, and it is the rail
# anything added later should be fed from.
for _n in range(2):
    part(pw, "TP", "Connector:TestPoint", "3V3 tap", TAP, {"1": "+3V3"},
         note="Solder tap, 1.0 mm drill. XIAO's own regulator -- see budget above")
part(pw, "TP", "Connector:TestPoint", "EXT 3V3 tap", TAP, {"1": "EXT_3V3"},
     note="Solder tap, 1.0 mm drill. The AMS1117 rail -- feed added sensors "
          "from here, not from the XIAO's 3V3")
for _n in range(4):
    part(pw, "TP", "Connector:TestPoint", "GND tap", TAP, {"1": "GND"},
         note="Solder tap, 1.0 mm drill")
for _n in range(2):
    part(pw, "TP", "Connector:TestPoint", "5V tap", TAP, {"1": "+5V"},
         note="Solder tap, 1.0 mm drill. A GPS module often wants 5 V in "
              "even when its logic is 3.3")

part(pw, "H", "Mechanical:MountingHole", "M3", MH, {})
part(pw, "H", "Mechanical:MountingHole", "M3", MH, {})
part(pw, "H", "Mechanical:MountingHole", "M3", MH, {})
part(pw, "H", "Mechanical:MountingHole", "M3", MH, {})


# --------------------------------------------------------------- K-line ----
# K-line is one wire, bidirectional, idling at battery voltage. That is why
# there is a transceiver here and not a transistor: the receiver has to be
# 12 V tolerant and the driver has to be open-collector, and a logic-level
# breakout is neither.
kl = lg

part(kl, "U", "R53:L9637D", "L9637D", SOIC8,
     {"1": "KL_RX_5V", "3": "+5V", "4": "KL_TX",
      "5": "GND", "6": "K_LINE", "7": "VBAT_F"},
     "E-L9637D013TR",
     "ISO 9141 transceiver. VS on pin 7 is the fused battery rail, not 5 V",
     nc=("2", "8"), lcsc="C153038")

# The L-line half is unused. It is a second, obsolete wire that the R53 does
# not use, and leaving LI and LO open is what the datasheet asks for.

C(kl, "100nF 16V", "+5V", "GND", note="Sit it at pin 3")

# ---- the pull-up ----------------------------------------------------------
# This is the part that idles the bus high, and it sits across 12 V for as
# long as anything holds the line down. At 13.8 V that is 190 mW average and
# nearly 200 mW continuous during a long dominant, which is why it is a 1 W
# part in a 2512 and not a 0805.
R(kl, "1k", "VBAT_F", "K_LINE", mpn="", fp=R2512,
  note="K-line pull-up, 1 W. Fit R2 as well for the 500 ohm fallback")

# A second, parallel position. Not fitted. If the 62500-baud bench test shows
# framing errors the fix is a stiffer pull-up, and two 1 k in parallel is
# 500 ohm without ordering a different part or cutting a track.
R(kl, "1k", "VBAT_F", "K_LINE", mpn="", fp=R2512,
  note="NOT FITTED. Parallels R1 to make 500 ohm if 62500 baud will not "
       "frame cleanly")

# ---- transmit -------------------------------------------------------------
# Pin 4 is an open-drain input with no internal pull-up, so it needs one or
# the bus sits dominant whenever the XIAO is not driving.
R(kl, "4.7k", "+5V", "KL_TX", note="TX open-drain pull-up")

# ---- receive --------------------------------------------------------------
# Pin 1 swings to 5 V and the XIAO's pin does not want that. 10 k / 20 k puts
# 5 V x 20/30 = 3.33 V on it, which is inside the ESP32-S3's rating and above
# its high threshold with margin.
R(kl, "10k", "KL_RX_5V", "KL_RX", note="Receive divider, upper leg")
R(kl, "20k", "KL_RX", "GND", note="Receive divider, lower leg")

part(kl, "TP", "Connector:TestPoint", "K_LINE", TP, {"1": "K_LINE"},
     note="The bus itself, at the board")
part(kl, "TP", "Connector:TestPoint", "KL_RX", TP, {"1": "KL_RX"},
     note="What the XIAO actually sees")


# ------------------------------------------------------------------ CAN ----
# Listen-only. The transceiver is here to hear the car's bus and the AEM
# gauge's lambda frames on the same pair; it never asserts dominant, so it
# cannot disturb a bus the engine is relying on.
cn = lg

part(cn, "U", "Interface_CAN_LIN:SN65HVD230", "SN65HVD230", SOIC8,
     {"1": "CAN_TXD", "2": "GND", "3": "+3V3", "4": "CAN_RXD",
      "6": "CANL", "7": "CANH", "8": "CAN_RS"},
     "SN65HVD230DR",
     "3.3 V part, supplied from the XIAO's own regulator. TXD is an input "
     "the ESP drives and RXD an output back to it -- straight across, not "
     "crossed",
     nc=("5",), lcsc="C12084")

C(cn, "100nF 16V", "+3V3", "GND", note="Sit it at pin 3")

# Rs to ground is high-speed mode, which 500 kbit/s needs. The resistor is a
# footprint rather than a track so slope limiting is a part change and not a
# board change if this ever radiates.
R(cn, "0R", "CAN_RS", "GND",
  note="Rs = 0 ohm is high-speed mode. Fit 10k here instead to slew-limit")

# ---- termination, deliberately absent -------------------------------------
# The car terminates both ends of its own bus and the AEM gauge carries none
# by design. A third terminator here would put 40 ohm across a bus that
# should read 60. The footprints exist so that a bench setup -- where there
# is no car to terminate anything -- is a soldering job and not a respin.
R(cn, "62R", "CANH", "CAN_SPLIT",
  note="NOT FITTED. Split termination upper half, bench use only")
R(cn, "62R", "CAN_SPLIT", "CANL",
  note="NOT FITTED. Split termination lower half, bench use only")
C(cn, "4.7nF 50V", "CAN_SPLIT", "GND",
  note="NOT FITTED. Split-termination common-mode cap")

# The CAN pair leaves the box and runs the length of the car, and nothing on
# this board was clamping it. One SOT-23 holds both lines to ground.
part(cn, "D", "Device:D_TVS_Dual_ACA", "PESD1CAN", SOT23,
     {"1": "CANH", "2": "GND", "3": "CANL"}, "PESD1CAN",
     "Two TVS with a common ground, sized for CAN's common-mode range so it "
     "clamps transients without loading the bus", lcsc="C2687121")

part(cn, "TP", "Connector:TestPoint", "CANH", TP, {"1": "CANH"})
part(cn, "TP", "Connector:TestPoint", "CANL", TP, {"1": "CANL"})


# ------------------------------------------------------------------ MCU ----
# The XIAO is socketed. Nothing on this board reflows a module, and a dead
# MCU is a two-minute swap rather than a rework station.
mc = lg

# Left-hand row, USB-C end up. D0 through D6.
#
# Only D3 is used: it is the one CAN pin that lands on this side, which is
# also why the transceiver sits to the left of the module on the board.
part(mc, "J", "R53:XIAO_ESP32S3_L", "XIAO left", XIAO_L,
     {"1": "SD_CS", "2": "LED_DIN_3V3", "3": "SD_MOSI",
      "4": "CAN_TXD", "5": "SP_GPIO5", "6": "SP_GPIO6", "7": "SD_CLK"},
     "XIAO ESP32-S3",
     "D0 GPIO1 / D1 GPIO2 / D2 GPIO3 / D3 GPIO4 / D4 GPIO5 / D5 GPIO6 / "
     "D6 GPIO43. D1 drives the shift light, D3 is CAN TXD, D0/D2/D6 are "
     "the microSD SPI bus, and D4/D5 stay free as the I2C pair. Not a "
     "bought part: this is the module's left edge, soldered flat")

# Right-hand row: the supplies and the rest of the signals.
part(mc, "J", "R53:XIAO_ESP32S3_R", "XIAO right", XIAO_R,
     {"1": "+5V", "2": "GND", "3": "+3V3",
      "4": "KL_RX", "5": "KL_TX", "6": "CAN_RXD", "7": "SD_MISO"},
     "XIAO ESP32-S3",
     "5V / GND / 3V3 / D10 GPIO9 / D9 GPIO8 / D8 GPIO7 / D7 GPIO44. 5V is "
     "an input here -- the module feeds it; 3V3 is an output, from the "
     "XIAO's own regulator. D7 is microSD MISO. The module's right edge, "
     "soldered flat")

# ---- shift-light output ---------------------------------------------------
# Rev A put a 74AHCT1G125 here, because a WS2812B's datasheet wants a data
# high of 0.7 x VDD and the XIAO puts out 3.3 V. Rev B drives the strip
# from the GPIO through the series resistor, the way the shift-light
# carrier and every breadboard build of this project do, and the eight
# LEDs have never missed a bit. The buffer, its bypass and the LED_DIN_5V
# net are gone with it.
R(mc, "330R", "LED_DIN_3V3", "LED_DOUT",
  note="Series terminator at the driver, the usual WS2812B ringing fix")

# Bulk at the strip's own feed. Eight LEDs switching together is a 480 mA
# step and the module is 300 mm of wire away from it.
C(mc, "100uF 35V", "+5V", "GND", fp=CPELEC, polarized=True,
  mpn="VT100UF35V34RV0158", lcsc="C2887272",
  note="Shift-light bulk, and an aluminium can rather than ceramic. The "
       "1210 X5R this replaced was specified 100 uF 16 V and ordered as "
       "C49066, which is a 6.3 V part -- 79 % of rating on a 5 V rail, and "
       "DC bias leaves about a fifth of the marked value, so the 100 uF was "
       "really 20. Correcting the number rather than the part costs 40 cents "
       "against 4 and still buys derated capacitance: an X5R at 16 V keeps "
       "maybe two thirds of its value at 5 V. An electrolytic keeps all of "
       "it. 35 V is 7x margin, the can is 6.3 x 5.4 mm, and there are over "
       "100 k in stock at LCSC")

part(mc, "J", "Connector_Generic:Conn_01x03", "Shift light", TERM3,
     {"1": "+5V", "2": "LED_DOUT", "3": "GND"},
     "XY308-2.54-3P",
     "5V / DIN / GND to the WS2812B strip. A screw terminal in rev B, not a "
     "pin header: three wires under screws stay put in a car")

# ---- expansion rail ------------------------------------------------------
# The 3.3 V on the expansion header can come from either the XIAO's own
# regulator or from an LDO of ours. NOT FITTED as built, and the jumper is
# bridged 1-2 as made, so out of the box it behaves exactly as before.
#
# It exists because the XIAO's onboard regulator is already carrying the
# ESP32-S3 and the CAN transceiver. That is fine for an IMU. An SD card
# mid-write plus a GPS acquiring is another ~200 mA on top of a WiFi TX
# burst, and that is asking too much of it.
#
# Fed from 5 V, not from 12: 5 -> 3.3 at 300 mA is 0.5 W and SOT-223 with
# pour handles it. From VBAT_F it would be 2.6 W and would cook.
part(mc, "U", "Regulator_Linear:AMS1117-3.3", "AMS1117-3.3", SOT223,
     {"3": "+5V", "2": "EXT_3V3", "1": "GND"}, "AMS1117-3.3",
     "FITTED. The microSD module is 3.3 V only -- its header says 3v3, not "
     "VCC, so it has no regulator of its own and no level shifter either. "
     "That load has to come from somewhere, and the XIAO's onboard regulator "
     "is already carrying the ESP32-S3 and the CAN transceiver",
     lcsc="C6186")
C(mc, "10uF 16V", "EXT_3V3", "GND", fp=C1206,
  note="AMS1117 output, required for stability")
C(mc, "100nF 16V", "EXT_3V3", "GND", note="Sit it at the module's 3v3 pin")

# ---- microSD ------------------------------------------------------------
# The breakout module solders straight in on the header it ships with; no
# socket in rev B. Pin order is read off the module itself, not assumed:
# 3v3, CS, MOSI, CLK, MISO, GND, in that order along its edge. Two other orders ship on similar-looking boards and they
# are not compatible -- one of them puts the supply where MISO is.
#
# 3.3 V logic throughout, so nothing needs shifting: the XIAO is a 3.3 V
# part and so is the card.
part(mc, "J", "Connector_Generic:Conn_01x06", "microSD", SDMOD6,
     {"1": "EXT_3V3", "2": "SD_CS", "3": "SD_MOSI", "4": "SD_CLK",
      "5": "SD_MISO", "6": "GND"},
     # KEYWORDS, not positions. part() takes (mpn, note, nc, lcsc) and a
     # positional part number landed in `note`, pushing the note text into
     # `nc` -- where set() of a string is a set of CHARACTERS, so every pin
     # whose number appeared anywhere in that sentence got a no-connect flag.
     # J5 plotted with pins 2-6 dead and ERC passed, because a no-connect is
     # a legal thing to draw. The netlist and the board were never affected.
     mpn="microSD SPI module",
     note="3v3 / CS / MOSI / CLK / MISO / GND -- the order printed on the "
          "module. SPI on D0, D2, D6 and D7; D4/D5 stay free as I2C. "
          "Soldered in on its own straight header, card slot over the edge")

part(mc, "TP", "Connector:TestPoint", "LED_DOUT", TP, {"1": "LED_DOUT"})

# ---- spare pins, brought out ---------------------------------------------
# Six GPIO the board does not use, plus the two rails you need to do anything
# with them. Unused pins on a soldered module are free until the board is
# made, at which point they are unreachable: the XIAO's own pads are under
# it and nothing can get at them.
#
# D4/D5 are GPIO5/GPIO6, which are the XIAO's I2C pair -- so this doubles as
# a sensor bus without anything on the board having to know about it.
part(mc, "J", "Connector_Generic:Conn_01x06", "Spare", HDR6,
     {"1": "+5V", "2": "EXT_3V3", "3": "GND", "4": "GND",
      "5": "SP_GPIO5", "6": "SP_GPIO6"},
     "BX-PM2.54-1-40PY",
     "5V / 3V3 / GND / GND / D4 GPIO5 (SDA) / D5 GPIO6 (SCL). What is left "
     "after the microSD takes the SPI bus: the I2C pair and both rails, "
     "which is an IMU or any I2C sensor. Snapped off a 40-way strip",
     lcsc="C18078141")


# --------------------------------------------------------------------------
# Reference designators
# --------------------------------------------------------------------------

def assign_refs():
    counters = {}
    for sh in SHEETS:
        for p in sh["parts"]:
            pre = p["prefix"]
            counters[pre] = counters.get(pre, 0) + 1
            p["ref"] = "%s%d" % (pre, counters[pre])


# --------------------------------------------------------------------------
# Placement
# --------------------------------------------------------------------------

# The column packer fills to PAGE_H before wrapping, so this is really "how
# tall may a column get", not "how big is the paper" -- the paper is chosen
# afterwards from what the layout actually needed.
#
# The parent board used the full A3 height because its sheets had sixty parts
# on them. This one has ten. Left at 297 every sheet came out as a single
# ribbon of parts down the left edge of an A3 page, correct and unreadable.
# 165 wraps them into two or three short columns and the paper drops to A4.
PAGE_W, PAGE_H = 420.0, 165.0
MARGIN_X, MARGIN_TOP, MARGIN_BOT = 12.0, 18.0, 22.0
STUB = 7.62
LABEL_ALLOWANCE = 15.0   # rails are power symbols and pairs are wired now
# Breathing room. The packer used to fill each column to the bottom of the
# page before starting the next, which reads as a dense stripe down the left
# with the rest of an A3 sheet empty. ROW_PAD and COL_GAP set the minimum,
# and any height a column does not need is then shared out between its parts.
ROW_PAD, ROW_MIN, COL_GAP, ROW_SLACK_MAX = 10.16, 17.78, 12.7, 15.24
# Sheets are packed against A3 and then given the smallest standard page the
# drawing actually fits on. A CAN transceiver and its bus is a 130 x 70 mm
# drawing; left on A3 it is a stamp in the corner of an empty page, and
# "fit to window" then renders it too small to read.
PAPERS = [("A5", 210.0, 148.0), ("A4", 297.0, 210.0), ("A3", 420.0, 297.0),
          ("A2", 594.0, 420.0)]
# A2 is here because the Power sheet outgrew A3 when the ride-through bank,
# the power-fail detector and the sensor-rail switch went on it. The
# alternative was splitting Power in two, which would put the front end and
# the rails it feeds on different pages -- worse to read than a wide page.
GRID = 1.27


def snap(v):
    return round(v / GRID) * GRID


def graphic_extent(libs, lib_id):
    """The symbol's drawn body in library coordinates, or None.

    Field placement used to work from the box around the PINS, which for a
    connector is smaller than the part: a Conn_01x06's rectangle runs half a
    pitch past its end pins, so "J5" printed on the body's top corner. The
    graphics are what a reader sees, so they are what the text has to clear.
    """
    xs, ys = [], []

    def take(node, *tags):
        for tag in tags:
            for c in children(node, tag):
                xs.append(float(c[1])); ys.append(float(c[2]))

    for sub in children(libs.symbol(lib_id), "symbol"):
        for r in children(sub, "rectangle"):
            take(r, "start", "end")
        for p in children(sub, "polyline"):
            for pts in children(p, "pts"):
                take(pts, "xy")
        for a in children(sub, "arc"):
            take(a, "start", "mid", "end")
        for c in children(sub, "circle"):
            cx, cy = float(children(c, "center")[0][1]), float(children(c, "center")[0][2])
            rad = float(children(c, "radius")[0][1])
            xs += [cx - rad, cx + rad]; ys += [cy - rad, cy + rad]
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def symbol_extent(libs, lib_id, theta):
    xs, ys = [0.0], [0.0]
    for _, _, lx, ly, ang, hidden in libs.pins(lib_id):
        if hidden:
            continue
        off, d = pin_geometry(lx, ly, ang, theta)
        xs += [off[0], off[0] + d[0] * STUB]
        ys += [off[1], off[1] + d[1] * STUB]
    return min(xs), max(xs), min(ys), max(ys)


def body_extent(libs, lib_id, theta):
    """Like symbol_extent, but the drawn body rather than the pin reach."""
    box = graphic_extent(libs, lib_id)
    if box is None:
        return symbol_extent(libs, lib_id, theta)
    x0, y0, x1, y1 = box
    pts = [rotate(theta, x, -y) for x in (x0, x1) for y in (y0, y1)]
    return (min(p[0] for p in pts), max(p[0] for p in pts),
            min(p[1] for p in pts), max(p[1] for p in pts))


WIRE_GAP = 8.89          # host pin to satellite pin, with room for the
                         # net name to sit on the wire between them


def match_part(sh, value, nets, taken):
    """Find a part on this sheet by value and the exact nets it touches.

    Same identification the PCB placement tables use, and for the same
    reason: it survives reference renumbering, which happens on every run.
    """
    for p in sh["parts"]:
        if p["ref"] in taken or p["value"] != value:
            continue
        if nets is not None and set(p["pins"].values()) != set(nets):
            continue
        taken.add(p["ref"])
        return p
    return None


def pin_clearance(libs, part):
    """How far the text has to stand off, so it clears any vertical stub."""
    up = down = 0.0
    for _n, _nm, lx, ly, ang, hid in libs.pins(part["lib_id"]):
        if hid:
            continue
        _o, dv = pin_geometry(lx, ly, ang, part["theta"])
        if dv == (0, -1):
            up = STUB + 3.81
        elif dv == (0, 1):
            down = STUB + 3.81
    part["_bup"], part["_bdown"] = up, down


# --------------------------------------------------------------------------
# Rail ladders
# --------------------------------------------------------------------------

LADDER_PITCH = 7.62      # between rungs; two grid squares
LADDER_MIN = 2           # two rungs already beat two islands


def build_ladders(libs, sh, claimed):
    """Turn loose two-pin parts that share a rail pair into a drawn ladder.

    A decoupling capacitor is a two-pin part with a rail on each pin, and the
    column packer has no reason to put one next to another. Each therefore
    came out as its own island with a net label at both ends -- twenty-odd of
    them down one edge of the power sheet, electrically perfect and visually
    a parts bin. The netlist is the same either way; what is missing is the
    drawing.

    So: group the leftovers by which pair of rails they sit across, and for
    any group big enough to be worth it, emit a block. One horizontal wire
    along the top pins, one along the bottom, a junction at every rung and a
    power symbol at each end -- which is what a bypass bank looks like when a
    person draws it, and it removes two labels per part into the bargain.

    Returns block dicts in the same shape as gen/sch_blocks.py's, so the rest
    of the machinery -- wire splitting at junctions, label ownership, rail
    placement -- applies to them unchanged.
    """
    by_pair = {}
    for part in sh["parts"]:
        if part["ref"] in claimed or part["prefix"].startswith("#"):
            continue
        pins = [(num, net) for num, net in part["pins"].items()]
        if len(pins) != 2:
            continue
        nets = {net for _n, net in pins}
        if len(nets) != 2:
            continue
        visible = [q for q in libs.pins(part["lib_id"]) if not q[5]]
        if len(visible) != 2:
            continue
        # Signature is the actual pin geometry, not the symbol name. A ladder
        # is two straight wires with rungs between them, so all that matters
        # is that the rungs put their pins in the same two places -- which
        # lets a resistor share a ladder with a capacitor (the supercap
        # bank's balancing resistors do exactly that) while keeping out the
        # TVS diode whose pins are 1.3 mm closer together and which ERC
        # caught as two unconnected wire endpoints.
        sig = tuple(sorted(
            tuple(round(c, 3) for c in pin_geometry(q[2], q[3], q[4], 0)[0])
            for q in visible))
        by_pair.setdefault((frozenset(nets), sig), []).append(part)

    out = []
    for (pair, _sig), parts in sorted(by_pair.items(), key=lambda kv: -len(kv[1])):
        if len(parts) < LADDER_MIN:
            continue
        # Which rail goes on top: the non-ground one, so the ladder reads the
        # way every schematic draws a bypass bank.
        a, b = sorted(pair, key=lambda n: (n == "GND", n))
        top_net, bot_net = a, b

        # Pin offsets for an unrotated part, and the rotation that puts
        # top_net's pin above the other one.
        def offsets(part, theta):
            got = {}
            for num, _nm, lx, ly, ang, hid in libs.pins(part["lib_id"]):
                if hid:
                    continue
                off, _d = pin_geometry(lx, ly, ang, theta)
                got[num] = off
            return got

        first = parts[0]
        theta = 0
        off = offsets(first, 0)
        num_top = next(n for n, v in first["pins"].items() if v == top_net)
        num_bot = next(n for n, v in first["pins"].items() if v == bot_net)
        if off[num_top][1] > off[num_bot][1]:
            theta = 180
            off = offsets(first, 180)
        y_top = off[num_top][1]
        y_bot = off[num_bot][1]

        members, junctions = [], []
        for i, part in enumerate(parts):
            part["theta"] = theta
            part["ext"] = symbol_extent(libs, part["lib_id"], theta)
            part["_up"] = part["_down"] = 0.0
            pin_clearance(libs, part)
            if i:
                members.append((part, i * LADDER_PITCH, 0.0))
            junctions.append((i * LADDER_PITCH, y_top))
            junctions.append((i * LADDER_PITCH, y_bot))
        span = (len(parts) - 1) * LADDER_PITCH
        # The rails hang off the left end, one grid square clear of the first
        # rung so the power symbol has somewhere to sit.
        x0 = -2.54
        # A junction at every rung the wire runs THROUGH. Only the last one
        # is a true wire end; the first is not, because the wire carries on
        # past it to reach the power symbol -- and a pin sitting mid-segment
        # with no junction is not connected, which is exactly how the first
        # ladder came out with its anchor capacitor floating.
        junctions = [j for j in junctions if j[0] < span - 0.01]
        print("    ladder %-14s %-9s x%d: %s"
              % (sh["file"], "/".join(sorted(pair)), len(parts),
                 " ".join(q["ref"] for q in parts)))
        out.append({
            "sheet": sh["name"],
            "_ladder": True,
            "anchor": (first["value"], set(first["pins"].values())),
            "_anchor_part": first,
            "parts": [],
            "_members": members,
            "wires": [[(x0, y_top), (span, y_top)],
                      [(x0, y_bot), (span, y_bot)]],
            "junctions": junctions,
            "labels": {n: (x0, y, 180) for n, y in
                       ((top_net, y_top), (bot_net, y_bot))
                       if n not in RAILS},
            "rails": [(n, x0, y, d) for n, y, d in
                      ((top_net, y_top, (0, -1)), (bot_net, y_bot, (0, 1)))
                      if n in RAILS],
        })
    return out


def apply_blocks(libs, sh):
    """Place the hand-drawn blocks that live on this sheet.

    Returns the parts the blocks own, so the column packer leaves them
    alone -- a block travels as one drawing, not as loose symbols.
    """
    import sch_blocks
    owned, taken, placed = {}, set(), []
    for blk in sch_blocks.BLOCKS:
        if blk["sheet"] != sh["name"]:
            continue
        anchor = match_part(sh, blk["anchor"][0], blk["anchor"][1], taken)
        if anchor is None:
            continue
        BLOCKS_PLACED.add(id(blk))
        # The anchor's rotation is the block's business too. It used to keep
        # whatever the packer gave it, so every wire drawn to an anchor pin
        # was betting on that default -- and a connector that came out at 0
        # instead of 180 put its pins on the opposite side of the symbol from
        # the wire waiting for them. Three dangling endpoints and an ERC
        # error, from a coordinate table that was itself correct.
        if "anchor_rot" in blk:
            anchor["theta"] = blk["anchor_rot"]
            anchor["ext"] = symbol_extent(libs, anchor["lib_id"],
                                          blk["anchor_rot"])
        # A block may also say where the anchor's reference and value go,
        # relative to the anchor, when the engine's guess lands them on a
        # wire or floats them off above the rail symbol.
        if "fields" in blk:
            anchor["_fields"] = blk["fields"]
        anchor["_block"] = True
        anchor["_own_ext"] = anchor["ext"]
        pin_clearance(libs, anchor)
        members = []
        for value, nets, dx, dy, rot, *extra in blk["parts"]:
            part = match_part(sh, value, nets, taken)
            if part is None:
                raise SystemExit(
                    "block %r wants a %r on %s and this sheet has none left"
                    % (blk["anchor"][0], value, sorted(nets or [])))
            part["theta"] = rot
            part["ext"] = symbol_extent(libs, part["lib_id"], rot)
            part["_up"] = part["_down"] = 0.0
            part["_block"] = True
            if extra:
                part["_fields"] = extra[0]
            pin_clearance(libs, part)
            members.append((part, dx, dy))
        placed.append({"blk": blk, "anchor": anchor, "members": members})
        for part, dx, dy in members:
            owned[part["ref"]] = (anchor, dx, dy)
    # Generated ladders, after the hand-drawn blocks have taken what they
    # want. Everything they claim stops being a loose part.
    for blk in build_ladders(libs, sh, set(owned) | {p["ref"] for p in
                                                     [e["anchor"] for e in placed]}):
        anchor_part = blk.pop("_anchor_part")
        members = blk.pop("_members")
        anchor_part["_block"] = True
        anchor_part["_own_ext"] = anchor_part["ext"]
        for part, _dx, _dy in members:
            part["_block"] = True
        placed.append({"blk": blk, "anchor": anchor_part, "members": members})
        for part, dx, dy in members:
            owned[part["ref"]] = (anchor_part, dx, dy)

    sh["_blocks"] = placed
    return owned


# Which BLOCKS entries actually got drawn. A block whose sheet was renamed or
# whose anchor part was deleted used to be skipped in silence, and the only
# symptom was a schematic that quietly got worse -- five of them had stopped
# drawing before anyone noticed. The hand-drawn layout is the whole reason
# this file is 2000 lines, so an orphan is a build failure now.
BLOCKS_PLACED = set()


def check_all_blocks_placed():
    import sch_blocks
    names = {sh["name"] for sh in SHEETS}
    orphans = []
    for blk in sch_blocks.BLOCKS:
        if id(blk) in BLOCKS_PLACED:
            continue
        why = ("no sheet named %r" % blk["sheet"] if blk["sheet"] not in names
               else "no unclaimed %r on that sheet" % (blk["anchor"][0],))
        orphans.append("  %-18s %s" % (blk["anchor"][0], why))
    if orphans:
        raise SystemExit(
            "sch_blocks: %d block(s) were never drawn --\n%s\n"
            "Either repoint them or take them out of BLOCKS."
            % (len(orphans), "\n".join(orphans)))


def orient_two_pin(libs, p, num, want):
    """Rotation that makes pin `num` of a two-pin part face `want`."""
    for theta in (0, 90, 180, 270):
        for n, _nm, lx, ly, ang, hid in libs.pins(p["lib_id"]):
            if hid or n != num:
                continue
            _off, d = pin_geometry(lx, ly, ang, theta)
            if d == want:
                return theta
    return p.get("theta", 0)


def attach_satellites(libs, sh, owned=()):
    """Park each two-pin partner right on the pin it serves.

    The satellite sits WIRE_GAP beyond the host pin, facing back at it, so
    the connection is a single straight wire rather than a pair of labels.

    Parts a block already owns are off limits -- ANCHORS AS WELL AS MEMBERS.
    This runs after apply_blocks and writes position and rotation last, so
    without the guard it quietly re-parks block parts: the 5 V bootstrap cap
    ended up rotated and 6 mm from where the block drew its wire, and the
    only symptom was two nets KiCad could no longer name.

    The anchor half of that guard was missing until the generated rail
    ladders exposed it. A block's wires are drawn relative to its anchor, so
    moving the anchor moves the whole drawing and leaves nothing where the
    members are -- the first ladder built came out with its anchor
    capacitor floating with both pins unconnected, and ERC was the only
    thing that noticed.
    """
    sats = {}
    for pa, na, pb, nb, net in wire_pairs(sh):
        if pa["ref"] in owned or pb["ref"] in owned:
            continue
        host, hnum, sat, snum = pa, na, pb, nb
        if len(pa["pins"]) < len(pb["pins"]):
            host, hnum, sat, snum = pb, nb, pa, na
        if len(sat["pins"]) != 2:
            continue                       # only two-pin parts travel
        hoff = hd = None
        for n, _nm, lx, ly, ang, hid in libs.pins(host["lib_id"]):
            if not hid and n == hnum:
                hoff, hd = pin_geometry(lx, ly, ang, host["theta"])
        if hd is None:
            continue
        theta = orient_two_pin(libs, sat, snum, (-hd[0], -hd[1]))
        soff = None
        for n, _nm, lx, ly, ang, hid in libs.pins(sat["lib_id"]):
            if not hid and n == snum:
                soff, _ = pin_geometry(lx, ly, ang, theta)
        if soff is None:
            continue
        sat["theta"] = theta
        sat["ext"] = symbol_extent(libs, sat["lib_id"], theta)
        sats[sat["ref"]] = {
            "host": host["ref"], "theta": theta,
            "dx": hoff[0] + hd[0] * WIRE_GAP - soff[0],
            "dy": hoff[1] + hd[1] * WIRE_GAP - soff[1],
            "wire": (hoff, hd, soff),
            "host_pin": hnum, "sat_pin": snum, "net": net,
        }
    sh["_sats"] = sats
    return sats


def place(libs):
    """Lay parts out in columns, sized to the widest symbol in each column."""
    for sh in SHEETS:
        for p in sh["parts"]:
            # Two-pin parts read best lying horizontally, but KiCad draws some
            # of them vertically and others horizontally, so ask the symbol
            # which way its pins point rather than hard-coding a list.
            visible = [pin for pin in libs.pins(p["lib_id"]) if not pin[5]]
            p["theta"] = 0
            if len(visible) == 2:
                dirs = {pin_geometry(x, y, a, 0)[1] for _, _, x, y, a, _ in visible}
                if dirs <= {(0, 1), (0, -1)}:
                    p["theta"] = 90
            p["ext"] = symbol_extent(libs, p["lib_id"], p["theta"])
            up = down = 0.0
            for _n, _nm, lx, ly, ang, hid in libs.pins(p["lib_id"]):
                if hid:
                    continue
                _o, dv = pin_geometry(lx, ly, ang, p["theta"])
                if dv == (0, -1):
                    up = STUB + 3.81
                elif dv == (0, 1):
                    down = STUB + 3.81
            p["_up"], p["_down"] = up, down

        blocks = apply_blocks(libs, sh)
        # Grow the anchor so the packer reserves room for the whole drawing.
        for ref, (anchor, dx, dy) in blocks.items():
            part = next(q for q in sh["parts"] if q["ref"] == ref)
            px0, px1, py0, py1 = part["ext"]
            ax0, ax1, ay0, ay1 = anchor["ext"]
            anchor["ext"] = (min(ax0, px0 + dx), max(ax1, px1 + dx),
                             min(ay0, py0 + dy), max(ay1, py1 + dy))
        # ...and for the wires, which reach past the parts they connect.
        for entry in sh.get("_blocks", []):
            anchor, blk = entry["anchor"], entry["blk"]
            pts = [q for poly in blk["wires"] for q in poly]
            if not pts:
                continue
            ax0, ax1, ay0, ay1 = anchor["ext"]
            anchor["ext"] = (min([ax0] + [q[0] for q in pts]),
                             max([ax1] + [q[0] for q in pts]),
                             min([ay0] + [q[1] for q in pts]),
                             max([ay1] + [q[1] for q in pts]))

        # Satellites ride with their host, so they are not packed separately.
        # Every part any block owns, anchors included.
        claimed = set(blocks) | {e["anchor"]["ref"] for e in sh.get("_blocks", [])}
        sats = attach_satellites(libs, sh, claimed)
        for ref, info in sats.items():
            host = next(q for q in sh["parts"] if q["ref"] == info["host"])
            sx0, sx1, sy0, sy1 = next(q for q in sh["parts"]
                                      if q["ref"] == ref)["ext"]
            hx0, hx1, hy0, hy1 = host["ext"]
            host["ext"] = (min(hx0, sx0 + info["dx"]), max(hx1, sx1 + info["dx"]),
                           min(hy0, sy0 + info["dy"]), max(hy1, sy1 + info["dy"]))

        # A block that says where it goes on the page ("at") is put there and
        # the packer never sees it. A sheet drawn entirely this way is laid
        # out like a page -- input top left, the rest where a reader looks
        # for it -- instead of one column of drawings down the left edge
        # with the rail flags and bypass caps scattered after them.
        fixed = {e["anchor"]["ref"]: e["blk"]["at"]
                 for e in sh.get("_blocks", []) if "at" in e["blk"]}
        columns, col, y = [], [], MARGIN_TOP
        usable = PAGE_H - MARGIN_TOP - MARGIN_BOT
        for p in sh["parts"]:
            if p["ref"] in sats or p["ref"] in blocks or p["ref"] in fixed:
                continue
            x0, x1, y0, y1 = p["ext"]
            # Leave room for the reference and value text above and below the
            # body, otherwise adjacent rows of passives print on top of each
            # other.
            h = max((y1 - y0) + ROW_PAD + p["_up"] + p["_down"], ROW_MIN)
            if col and y + h > MARGIN_TOP + usable:
                columns.append(col)
                col, y = [], MARGIN_TOP
            p["_h"], p["_y"] = h, y
            col.append(p)
            y += h
        if col:
            columns.append(col)
        # Share out whatever height the column did not need.
        for col in columns:
            spare = usable - sum(p["_h"] for p in col)
            slack = min(spare / max(len(col), 1), ROW_SLACK_MAX)
            if slack <= 0:
                continue
            for i, p in enumerate(col):
                p["_y"] += slack * i
        x = MARGIN_X
        for col in columns:
            left = min(p["ext"][0] for p in col)
            right = max(p["ext"][1] for p in col)
            cx = x - left + LABEL_ALLOWANCE
            for p in col:
                p["x"] = snap(cx)
                p["y"] = snap(p["_y"] - p["ext"][2])
            x = cx + right + LABEL_ALLOWANCE + COL_GAP
        for p in sh["parts"]:
            if p["ref"] in fixed:
                p["x"], p["y"] = snap(fixed[p["ref"]][0]), snap(fixed[p["ref"]][1])
                x = max(x, p["x"] + p["ext"][1] + LABEL_ALLOWANCE)
        for ref, (anchor, dx, dy) in blocks.items():
            part = next(q for q in sh["parts"] if q["ref"] == ref)
            part["x"], part["y"] = snap(anchor["x"] + dx), snap(anchor["y"] + dy)
        # Satellites take their position from the host they hang off.
        for ref, info in sats.items():
            host = next(q for q in sh["parts"] if q["ref"] == info["host"])
            sat = next(q for q in sh["parts"] if q["ref"] == ref)
            sat["x"] = snap(host["x"] + info["dx"])
            sat["y"] = snap(host["y"] + info["dy"])
        sh["width_used"] = x
        # The title block eats the bottom right corner, so leave it clear.
        need_h = max([p["y"] + p["ext"][3] for p in sh["parts"]] or [0]) + 30.0
        sh["paper"] = next((nm for nm, pw, ph in PAPERS
                            if x <= pw and need_h <= ph), PAPERS[-1][0])
        # A sheet placed by hand also names its paper; the drawing was
        # composed for it, so the fit check below has nothing to add.
        import sch_blocks
        forced = getattr(sch_blocks, "PAPER", {}).get(sh["name"])
        if forced:
            sh["paper"] = forced
            continue
        # The packer wraps on height but never on width, so a sheet that grew
        # wide simply ran off the page: two symbols on the power sheet landed
        # at x = 422.9 on a 420 mm page, where ERC reported them unconnected
        # and nothing else complained. Fail loudly instead.
        if x > PAGE_W:
            raise SystemExit(
                "sheet %r needs %.0f mm of width but the page is %.0f mm -- "
                "%d columns. Widen the page or split the sheet."
                % (sh["name"], x, PAGE_W, len(columns)))


# --------------------------------------------------------------------------
# Serialisation
# --------------------------------------------------------------------------

FONT = "(effects (font (size 1.27 1.27)) %s)"


def inst_path(sheet_uuid):
    """Where a symbol instance lives: under the root, or the root itself
    when the whole schematic is one flat sheet."""
    if sheet_uuid == ROOT_UUID:
        return "/%s" % ROOT_UUID
    return "/%s/%s" % (ROOT_UUID, sheet_uuid)


def emit_symbol(libs, sh, p, sheet_uuid):
    lines = []
    su = det_uuid("sym:%s:%s" % (sh["file"], p["ref"]))
    x0, x1, y0, y1 = p["ext"]
    lines.append(
        '  (symbol (lib_id "%s") (at %s %s %d) (unit 1)\n'
        "    (in_bom %s) (on_board yes) (dnp no)\n"
        '    (uuid %s)'
        % (p["lib_id"], mm(p["x"]), mm(p["y"]), p["theta"],
           "no" if p["prefix"].startswith("#") else "yes", su)
    )
    # Reference sits above the body and value below -- but a pin leaving the
    # top or bottom takes a stub and then a label or power symbol with it, and
    # the text landed straight on top of that: "LM5164 (5V)" printed through
    # the GND symbol under U2. Clear the whole stub where a pin goes that way.
    up, down = p.get("_up", 0.0), p.get("_down", 0.0)
    # BODY_HALF is a floor on how far out the text goes, and it is not
    # cosmetic. The extent these offsets work from is the box around the
    # PINS, and a symbol's graphic is routinely drawn outside it: a
    # capacitor lying on its side has pins at +/-3.81 in x and a y extent of
    # exactly zero, so "C13" and "10uF" were placed 2 mm from the centreline
    # and printed straight through the plates, which stand about 1.9 mm
    # proud. Same root cause as the power symbols printing through their own
    # arrows.
    BODY_HALF = 2.4
    ref_y = p["y"] + min(y0, -BODY_HALF) - 2.0 - up
    val_y = p["y"] + max(y1, BODY_HALF) + 2.0 + down
    ref_x = val_x = p["x"]
    # Inside a hand-drawn block the parts sit a few millimetres apart, and
    # the packer's generous text offsets then print one part's value through
    # the next part's body. Tuck the fields alongside instead, the way they
    # sit in a schematic drawn by hand: beside a vertical part, above and
    # below one lying on its side.
    if p.get("_block"):
        # An anchor's extent has been grown to reserve room for the whole
        # block, so field placement has to use the part's own body -- else
        # the anchor's reference floats off at the top of the drawing.
        x0, x1, y0, y1 = p.get("_own_ext", p["ext"])
        # ...and the body, where the symbol is drawn wider than its pins.
        bx0, bx1, by0, by1 = body_extent(libs, p["lib_id"], p["theta"])
        x0, x1 = min(x0, bx0), max(x1, bx1)
        y0, y1 = min(y0, by0), max(y1, by1)
        # Beside only for a part decidedly taller than it is wide. An IC that
        # is square-ish has pins out of both sides, and its fields then print
        # over the very labels those pins carry -- "USBLC6-2SC6" straight
        # through USB_DM. Above and below is where the room is.
        if y1 - y0 <= 1.6 * (x1 - x0):
            # A pin leaving the top or bottom takes a stub and then a label
            # or a power symbol with it, and the text lands on that: the
            # buffer printed "74AHCT1G125" straight through the ground
            # symbol under it. Clear the whole stub, as the packer does.
            ref_y = p["y"] + min(y0, -BODY_HALF) - 1.4 - p.get("_bup", 0.0)
            val_y = p["y"] + max(y1, BODY_HALF) + 2.1 + p.get("_bdown", 0.0)
        else:
            # x1 is the pin box; a capacitor's plates stand 1.9 mm proud of
            # a zero-width pin box, and "C1" printed on them.
            ref_x = val_x = p["x"] + max(x1, BODY_HALF) + 1.27
            ref_y, val_y = p["y"] - 1.27, p["y"] + 1.78
        # A block can pin a field exactly, relative to the part: the IC's
        # reference beside its top-right corner, a resistor's reference under
        # the body when the wire above leaves no room over it.
        fld = p.get("_fields") or {}
        if "ref" in fld:
            ref_x, ref_y = p["x"] + fld["ref"][0], p["y"] + fld["ref"][1]
        if "value" in fld:
            val_x, val_y = p["x"] + fld["value"][0], p["y"] + fld["value"][1]
    # A power symbol's name belongs on the far side of its body from the pin
    # it hangs off, or it lands on whatever that pin belongs to: "+3V3"
    # printed over "R16" on the very resistor it was feeding.
    if p.get("_pwr_dir"):
        dx, dy = p["_pwr_dir"]
        # 3.4 mm, not 2.0. The extent these offsets work from is the pin box,
        # and a power symbol's arrow or bar is drawn OUTSIDE it -- so 2 mm of
        # clearance from the extent was about zero from the graphic, and
        # every rail on the board printed its name through its own arrow.
        # "+5VS" came out reading "+2VS" at a glance, which is exactly the
        # sort of thing that sends somebody probing the wrong rail.
        if dy < 0:
            val_y = p["y"] + y0 - 3.4
        elif dy > 0:
            val_y = p["y"] + y1 + 3.4
        else:
            # Centred on its own pin, not 1.27 mm below it. Connector pins sit
            # on a 2.54 mm pitch, so half a pitch of droop puts a rail's name
            # squarely between two pins and it collides with whatever label
            # the next one down is carrying -- "+5VS" into "AIN1_IN" on the
            # sensor harness, "SD_VDD" into "SD_CLK_C" on the card socket.
            val_y = p["y"]
            val_x = p["x"] + (x1 + 5.0 if dx > 0 else x0 - 5.0)
    # A power symbol's reference (#PWR003) is noise -- the rail name in the
    # Value field is the label. KiCad hides these by convention and so do we,
    # along with the flags'.
    anon = p["prefix"].startswith("#")
    props = [("Reference", p["ref"], ref_x, ref_y, anon),
             # A packed PWR_FLAG hides its name (its label says the net); one
             # drawn into a block stands on a wire and reads as a flag only
             # if it says so.
             ("Value", p["value"], val_x, val_y,
              p["lib_id"] == "power:PWR_FLAG" and not p.get("_block")),
             ("Footprint", p["footprint"], val_x, val_y, True),
             ("Datasheet", "~", val_x, val_y, True)]
    if p.get("voltage"):
        props.append(("Voltage", p["voltage"], val_x, val_y, True))
    if p.get("tolerance"):
        props.append(("Tolerance", p["tolerance"], val_x, val_y, True))
    if p["mpn"]:
        props.append(("MPN", p["mpn"], val_x, val_y, True))
    if p["note"]:
        props.append(("Note", p["note"], val_x, val_y, True))
    # A property's angle is applied *on top of* the symbol's rotation, so a
    # rotated part needs its text counter-rotated to stay horizontal.
    # ...except at 180, where counter-rotating would print the text upside
    # down. KiCad only ever writes field angles of 0 or 90; a part flipped
    # end for end keeps its text the right way up.
    text_angle = 0 if p["theta"] == 180 else (360 - p["theta"]) % 360
    for name, value, px, py, hide in props:
        # Text beside a part runs away from it: left-justified to the right
        # of the body, right-justified to the left. A left-facing GND on a
        # socket pin had its name start two millimetres left of the symbol
        # and run straight through it.
        side = ("left" if px > p["x"] + 0.01
                else "right" if px < p["x"] - 0.01 else "")
        # KiCad runs a field's justification through the symbol's own
        # transform, so on a part turned 180 "left" reads leftward: the GND
        # flag's name ran back over the GND symbol beside it. Say the
        # opposite and it lands where it was put.
        if side and p["theta"] == 180:
            side = "right" if side == "left" else "left"
        just = " (justify %s)" % side if side else ""
        # No control characters in a property string, ever. A literal
        # newline inside one is accepted by KiCad's loader but silently
        # breaks its connectivity pass: every symbol after it in the file
        # drops out of the netlist and ERC reports hundreds of dangling
        # wires with no hint of the cause. One "\n" in a part note cost an
        # evening of bisecting to find.
        clean = " ".join(value.replace('"', "'").split())
        lines.append(
            '    (property "%s" "%s" (at %s %s %d)\n      %s\n    )'
            % (name, clean, mm(px), mm(py), text_angle,
               "(effects (font (size 1.27 1.27))%s %s)"
               % (just, "hide" if hide else ""))
        )
    for num, _, _, _, _, _ in libs.pins(p["lib_id"]):
        lines.append('    (pin "%s" (uuid %s))'
                     % (num, det_uuid("pin:%s:%s:%s" % (sh["file"], p["ref"], num))))
    lines.append(
        '    (instances\n      (project "%s"\n        (path "%s" (reference "%s") (unit 1))\n      )\n    )'
        % (PROJECT, inst_path(sheet_uuid), p["ref"])
    )
    lines.append("  )")
    return "\n".join(lines)


def on_segment(px, py, a, b, eps=0.01):
    """Is (px, py) on the axis-aligned segment a--b?

    Block wires are drawn on the 1.27 mm grid and so are the pins they
    land on, so exact arithmetic would nearly do; eps covers the halves
    and thirds that creep in from symbol geometry.
    """
    (x1, y1), (x2, y2) = a, b
    if abs(y1 - y2) < eps:
        return (abs(py - y1) < eps
                and min(x1, x2) - eps <= px <= max(x1, x2) + eps)
    if abs(x1 - x2) < eps:
        return (abs(px - x1) < eps
                and min(y1, y2) - eps <= py <= max(y1, y2) + eps)
    dx, dy = x2 - x1, y2 - y1
    t = ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)
    return (0 <= t <= 1
            and abs(x1 + t * dx - px) < eps and abs(y1 + t * dy - py) < eps)


def wire_seg(x1, y1, x2, y2, uid):
    return ("  (wire (pts (xy %s %s) (xy %s %s))\n"
            "    (stroke (width 0) (type default))\n"
            "    (uuid %s)\n  )" % (mm(x1), mm(y1), mm(x2), mm(y2), uid))


def junction(x, y, uid):
    return ("  (junction (at %s %s) (diameter 0) (color 0 0 0 0)\n"
            "    (uuid %s)\n  )" % (mm(x), mm(y), uid))


HIER_LABEL = (
    '  (hierarchical_label "%s" (shape %s) (at %s %s %d)\n'
    "    (effects (font (size 1.27 1.27)) (justify %s))\n"
    "    (uuid %s)\n  )"
)

SHEET_PIN = (
    '    (pin "%s" %s (at %s %s 180)\n'
    "      (effects (font (size 1.27 1.27)) (justify right))\n"
    "      (uuid %s)\n    )"
)


def crossing_nets(sh):
    """Nets this sheet shares with another one, so they are its interface.

    Rails are left out: a power symbol is global by definition and does not
    belong in a sheet's signal interface. Everything else that leaves the
    sheet becomes a hierarchical label here and a pin on the sheet symbol,
    which is what makes six pages an actual hierarchy rather than six
    drawings that happen to share net names.
    """
    mine = {v for p in sh["parts"] for v in p["pins"].values()}
    others = set()
    for o in SHEETS:
        if o is sh:
            continue
        for p in o["parts"]:
            others.update(p["pins"].values())
    return sorted(n for n in mine & others if n not in RAILS)


LOCAL_LABEL = (
    '  (label "%s" (at %s %s %d)\n'
    "    (effects (font (size 1.27 1.27)) (justify %s bottom))\n"
    "    (uuid %s)\n  )"
)


PWR_COUNTER = [0]


def emit_sheet(libs, sh, sheet_uuid, page):
    used = []
    for p in sh["parts"]:
        if p["lib_id"] not in used:
            used.append(p["lib_id"])
    for p in sh["parts"]:
        for net in p["pins"].values():
            lid = RAILS.get(net, (None,))[0]
            if lid and lid not in used:
                used.append(lid)
    lib_block = [libs.raw(lib_id) for lib_id in used]

    out = [
        "(kicad_sch (version %s) (generator eeschema)" % SCH_FORMAT_VERSION,
        "",
        "  (uuid %s)" % sheet_uuid,
        "",
        '  (paper "%s")' % sh.get("paper", "A3"),
        "",
        "  (title_block",
        '    (title "%s")' % TITLE,
        '    (date "%s")' % DATE,
        '    (rev "%s")' % REV,
        '    (company "%s")' % COMPANY,
        '    (comment 1 "%s -- %s")' % (sh["name"], sh["desc"]),
        "  )",
        "",
        "  (lib_symbols",
        "\n".join(lib_block),
        "  )",
        "",
    ]

    wires, labels, syms, ncs = [], [], [], []
    crossing = set(crossing_nets(sh))
    pwr_n = [PWR_COUNTER[0]]

    # Hand-drawn blocks: a pin the block's own wires reach is already
    # connected, so it drops its label. Deciding that per pin rather than per
    # net is what lets a block share a net with the rest of the sheet -- an
    # analog channel ends on AIN2, and the ADC over in the next column still
    # needs that name on its own pin.
    # Two passes: every block has to know which pins every other block has
    # wired before any of them can decide whether a name is private.
    blk_joined = set()
    for entry in sh.get("_blocks", []):
        blk = entry["blk"]
        for part, dx, dy in [(entry["anchor"], 0.0, 0.0)] + entry["members"]:
            for num, _nm, lx, ly, ang, hid in libs.pins(part["lib_id"]):
                if hid:
                    continue
                off, _d = pin_geometry(lx, ly, ang, part["theta"])
                px, py = dx + off[0], dy + off[1]
                if any(on_segment(px, py, a, b)
                       for poly in blk["wires"]
                       for a, b in zip(poly, poly[1:])):
                    blk_joined.add((part["ref"], num))
                    entry.setdefault("_joined", set()).add((part["ref"], num))
    for entry in sh.get("_blocks", []):
        blk, anchor = entry["blk"], entry["anchor"]
        ax, ay = anchor["x"], anchor["y"]
        # A wire must END at every junction on it. KiCad's own editor splits
        # wires when a junction is dropped, and its netlister relies on that:
        # a junction sitting mid-segment left the far half of the segment on
        # a net of its own -- SW stopped at the bootstrap cap and never
        # reached the inductor. Split here so the block tables stay readable.
        for i, poly in enumerate(blk["wires"]):
            for j, ((x1, y1), (x2, y2)) in enumerate(zip(poly, poly[1:])):
                cuts = [(jx, jy) for jx, jy in blk.get("junctions", [])
                        if min(x1, x2) <= jx <= max(x1, x2)
                        and min(y1, y2) <= jy <= max(y1, y2)
                        and (jx, jy) not in ((x1, y1), (x2, y2))]
                cuts.sort(key=lambda q: (q[0] - x1) ** 2 + (q[1] - y1) ** 2)
                pts = [(x1, y1)] + cuts + [(x2, y2)]
                for k, ((sx, sy), (ex, ey)) in enumerate(zip(pts, pts[1:])):
                    wires.append(wire_seg(ax + sx, ay + sy, ax + ex, ay + ey,
                                          det_uuid("bw:%s:%s:%d:%d:%d"
                                                   % (sh["file"], anchor["ref"],
                                                      i, j, k))))
        for k, (jx, jy) in enumerate(blk.get("junctions", [])):
            wires.append(junction(ax + jx, ay + jy,
                                  det_uuid("bj:%s:%s:%d"
                                           % (sh["file"], anchor["ref"], k))))
        # A name the block invents for its own wiring is a local label. A name
        # the rest of the design also uses has to be written the way the rest
        # of the design writes it, or ERC quite rightly complains that a local
        # and a global label share a name and mean different things.
        for net, spec in blk.get("labels", {}).items():
            lx, ly, ang = spec if len(spec) == 3 else spec + (0,)
            # Owning the net means the block's wires reach every pin on it --
            # not merely that every part is a member. The microSD connector
            # belongs to the SD block, but its VDD pin is fanned out to a
            # label like its eight neighbours, so SD_VDD is still a name the
            # sheet shares and has to be written as a global.
            elsewhere = {(p["ref"], num) for s2 in SHEETS for p in s2["parts"]
                         for num, v in p["pins"].items()
                         if v == net} - entry.get("_joined", set())
            uid = det_uuid("bl:%s:%s" % (sh["file"], net))
            if not elsewhere:
                labels.append(LOCAL_LABEL
                              % (net, mm(ax + lx), mm(ay + ly), ang,
                                 justify_for(ang), uid))
            elif net in crossing:
                labels.append(HIER_LABEL % (net, "bidirectional", mm(ax + lx),
                                            mm(ay + ly), ang, justify_for(ang),
                                            uid))
            else:
                labels.append(
                    '  (global_label "%s" (shape input) (at %s %s %d) (fields_autoplaced)\n'
                    "    (effects (font (size 1.27 1.27)) (justify %s))\n"
                    "    (uuid %s)\n"
                    '    (property "Intersheet References" "${INTERSHEET_REFS}" (at %s %s 0)\n'
                    "      (effects (font (size 1.27 1.27)) (justify left) hide)\n"
                    "    )\n  )"
                    % (net, mm(ax + lx), mm(ay + ly), ang, justify_for(ang),
                       uid, mm(ax + lx), mm(ay + ly)))
        # A rail pin the block wired up has lost its own power symbol, so the
        # block says where the rail enters instead: the inductor and the
        # feedback divider share one +5 V symbol on the output node, which is
        # what the node is.
        for net, lx, ly, facing in blk.get("rails", []):
            lib_id, shown = RAILS[net]
            sx, sy, stheta = power_placement(libs, lib_id, ax + lx, ay + ly,
                                             facing)
            pwr_n[0] += 1
            syms.append(emit_symbol(libs, sh, {
                "lib_id": lib_id, "value": shown, "voltage": "",
                "tolerance": "", "footprint": "", "mpn": "", "note": "",
                "prefix": "#PWR", "ref": "#PWR%03d" % pwr_n[0],
                "x": sx, "y": sy, "theta": stheta,
                "ext": symbol_extent(libs, lib_id, stheta),
                "_pwr_dir": facing,
            }, sheet_uuid))

    # Satellite links become a drawn wire, and both ends lose their label:
    # the connection is on the page now, so naming it twice adds nothing.
    sats = sh.get("_sats", {})
    joined, by_ref = set(blk_joined), {q["ref"]: q for q in sh["parts"]}
    for ref, info in sats.items():
        host, sat = by_ref[info["host"]], by_ref[ref]
        hoff, _hd, soff = info["wire"]
        hx, hy = host["x"] + hoff[0], host["y"] + hoff[1]
        sx, sy = sat["x"] + soff[0], sat["y"] + soff[1]
        wires.append(
            "  (wire (pts (xy %s %s) (xy %s %s))\n"
            "    (stroke (width 0) (type default))\n"
            "    (uuid %s)\n  )"
            % (mm(hx), mm(hy), mm(sx), mm(sy),
               det_uuid("link:%s:%s:%s" % (sh["file"], info["host"], ref))))
        # Both pin labels go and the name moves onto the wire, which is where
        # a schematic puts it. Dropping both without naming the wire would let
        # KiCad autoname the net Net-(U2-BST) and lose the meaning.
        labels.append(
            # The anchor has to sit exactly on the wire or KiCad treats the
            # label as floating; "left bottom" lifts the text clear instead.
            LOCAL_LABEL % (info["net"], mm(hx + (sx - hx) * 0.18),
                           mm(hy + (sy - hy) * 0.18), 0, justify_for(0),
                           det_uuid("wlbl:%s:%s" % (sh["file"], ref))))
        joined.add((info["host"], info["host_pin"]))
        joined.add((ref, info["sat_pin"]))
    for p in sh["parts"]:
        syms.append(emit_symbol(libs, sh, p, sheet_uuid))
        for num, _, lx, ly, ang, hidden in libs.pins(p["lib_id"]):
            if hidden:
                continue  # KiCad bonds hidden power pins by name
            off, d = pin_geometry(lx, ly, ang, p["theta"])
            px, py = p["x"] + off[0], p["y"] + off[1]
            if num in p["nc"]:
                ncs.append("  (no_connect (at %s %s) (uuid %s))"
                           % (mm(px), mm(py), det_uuid("nc:%s:%s:%s" % (sh["file"], p["ref"], num))))
                continue
            net = p["pins"].get(num)
            if net is None:
                continue
            if (p["ref"], num) in joined:
                continue                   # already drawn as a wire
            ex, ey = px + d[0] * STUB, py + d[1] * STUB
            wires.append(
                "  (wire (pts (xy %s %s) (xy %s %s))\n"
                "    (stroke (width 0) (type default))\n"
                "    (uuid %s)\n  )"
                % (mm(px), mm(py), mm(ex), mm(ey),
                   det_uuid("wire:%s:%s:%s" % (sh["file"], p["ref"], num)))
            )
            # PWR_FLAG keeps a label. Giving it a power symbol instead pairs
            # the two into an island of their own that declares a rail and
            # connects to nothing you can see; a named label reads better and
            # joins the rail the same way.
            rail = None if p["prefix"].startswith("#") else RAILS.get(net)
            if rail:
                lib_id, shown = rail
                sx, sy, stheta = power_placement(libs, lib_id, ex, ey, d)
                pwr_n[0] += 1
                syms.append(emit_symbol(libs, sh, {
                    "lib_id": lib_id, "value": shown, "voltage": "",
                    "tolerance": "", "footprint": "", "mpn": "", "note": "",
                    "prefix": "#PWR", "ref": "#PWR%03d" % pwr_n[0],
                    "x": sx, "y": sy, "theta": stheta,
                    "ext": symbol_extent(libs, lib_id, stheta),
                    "_pwr_dir": d,
                }, sheet_uuid))
                continue
            if net in crossing:
                labels.append(
                    HIER_LABEL % (net, "bidirectional", mm(ex), mm(ey),
                                  label_rotation(d), label_justify(d),
                                  det_uuid("hlbl:%s:%s:%s"
                                           % (sh["file"], p["ref"], num))))
                continue
            labels.append(
                '  (global_label "%s" (shape input) (at %s %s %d) (fields_autoplaced)\n'
                "    (effects (font (size 1.27 1.27)) (justify %s))\n"
                "    (uuid %s)\n"
                '    (property "Intersheet References" "${INTERSHEET_REFS}" (at %s %s 0)\n'
                "      (effects (font (size 1.27 1.27)) (justify left) hide)\n"
                "    )\n  )"
                % (net, mm(ex), mm(ey), label_rotation(d), label_justify(d),
                   det_uuid("lbl:%s:%s:%s" % (sh["file"], p["ref"], num)), mm(ex), mm(ey))
            )

    PWR_COUNTER[0] = pwr_n[0]
    # Section boxes: a titled rectangle around each functional area, the way
    # a page is read -- "12 V Input", "CAN Transceiver" -- so a reader finds
    # a circuit by its name before reading a single symbol.
    import sch_blocks
    for i, (title, x0, y0, x1, y1) in enumerate(
            getattr(sch_blocks, "SECTIONS", {}).get(sh["name"], [])):
        out.append(
            "  (rectangle (start %s %s) (end %s %s)\n"
            "    (stroke (width 0.254) (type default))\n"
            "    (fill (type none))\n    (uuid %s)\n  )"
            % (mm(x0), mm(y0), mm(x1), mm(y1),
               det_uuid("sect:%s:%d" % (sh["file"], i))))
        out.append(
            '  (text "%s" (at %s %s 0)\n'
            "    (effects (font (size 2 2) (thickness 0.4) bold) (justify left bottom))\n"
            "    (uuid %s)\n  )"
            % (title, mm(x0 + 2.54), mm(y0 + 5.08),
               det_uuid("sectt:%s:%d" % (sh["file"], i))))
    out += ncs + wires + labels + syms
    out.append("")
    out.append('  (sheet_instances\n    (path "/" (page "%d"))\n  )' % page)
    out.append(")")
    return "\n".join(out) + "\n"


def emit_root(sheet_uuids):
    out = [
        "(kicad_sch (version %s) (generator eeschema)" % SCH_FORMAT_VERSION,
        "",
        "  (uuid %s)" % ROOT_UUID,
        "",
        '  (paper "A3")',
        "",
        "  (title_block",
        '    (title "%s")' % TITLE,
        '    (date "%s")' % DATE,
        '    (rev "%s")' % REV,
        '    (company "%s")' % COMPANY,
        '    (comment 1 "Root sheet -- see the block sheets below")',
        "  )",
        "",
        "  (lib_symbols\n  )",
        "",
    ]
    y = 20.32
    root_wires, root_labels = [], []
    for i, sh in enumerate(SHEETS):
        su = sheet_uuids[sh["file"]]
        iface = crossing_nets(sh)
        height = max(25.0, 2.54 * (len(iface) + 2))
        pins = []
        for k, net in enumerate(iface):
            py = snap(y + 2.54 * (k + 1))
            pins.append(SHEET_PIN % (net, "bidirectional", mm(40.64), mm(py),
                                     det_uuid("spin:%s:%s" % (sh["file"], net))))
            # A named stub off each pin, so the top level joins the sheets by
            # name while every sheet still declares what it needs.
            root_wires.append(
                "  (wire (pts (xy %s %s) (xy %s %s))\n"
                "    (stroke (width 0) (type default))\n"
                "    (uuid %s)\n  )"
                % (mm(40.64), mm(py), mm(31.75), mm(py),
                   det_uuid("swire:%s:%s" % (sh["file"], net))))
            root_labels.append(
                '  (global_label "%s" (shape bidirectional) (at %s %s 180)'
                " (fields_autoplaced)\n"
                "    (effects (font (size 1.27 1.27)) (justify right))\n"
                "    (uuid %s)\n  )"
                % (net, mm(31.75), mm(py),
                   det_uuid("slbl:%s:%s" % (sh["file"], net))))
        block = (
            "  (sheet (at 40.64 %s) (size 120.65 %s) (fields_autoplaced)\n"
            "    (stroke (width 0.1524) (type solid))\n"
            "    (fill (color 0 0 0 0.0000))\n"
            "    (uuid %s)\n"
            '    (property "Sheetname" "%s" (at 40.64 %s 0)\n'
            "      (effects (font (size 1.27 1.27)) (justify left bottom))\n    )\n"
            '    (property "Sheetfile" "%s" (at 40.64 %s 0)\n'
            "      (effects (font (size 1.27 1.27)) (justify left top))\n    )\n"
            "    (instances\n"
            '      (project "%s"\n'
            '        (path "/%s" (page "%d"))\n'
            "      )\n    )"
            % (mm(y), mm(height), su, sh["name"], mm(y - 0.6), sh["file"],
               mm(y + height + 0.6), PROJECT, ROOT_UUID, i + 2)
        )
        if pins:
            block += "\n" + "\n".join(pins)
        out.append(block + "\n  )")
        y += height + 12.0
    out += root_wires + root_labels
    out.append("")
    out.append('  (sheet_instances\n    (path "/" (page "1"))\n  )')
    out.append(")")
    return "\n".join(out) + "\n"


# Power track_width is 0.60 mm, not 0.55 and not 0.75. The thermal check wants
# 0.516 mm for the 2 A the 5 V rail is sized to -- the LED strip, the LDO and
# the card all hang off it -- and 0.75 was too fat for the clearances round the
# sockets: it routed, then failed DRC 22 times.
#
# This note lives HERE and not inside the string. It was inside it for one
# revision, which made PRO_TEMPLATE invalid JSON: KiCad could not read the
# .kicad_pro, silently reset net_settings to a lone Default class, and every
# power net quietly went back to routing at 0.2 mm. Nothing failed -- narrow
# track is legal track -- and the only symptom was audit_pcb's ampacity note.
# Do not put comments in the JSON.
# NOTE: everything below is emitted VERBATIM. It is a JSON string, not a
# Python literal, so a `#` line written inside it lands in the .kicad_pro and
# KiCad gets a file it cannot parse. Explanations go here, above the quotes.
#
# This is not hypothetical. The same block in the shift-light carrier's
# generator took a comment explaining its netclass patterns on 2026-09-03 and
# emitted it into the project file. Nothing caught it: validate.py never reads
# the .kicad_pro, so ERC and the netlist compare both passed on a project file
# that would not open.
PRO_TEMPLATE = """{
  "board": {"design_settings": {"rules": {"min_through_hole_diameter": 0.2}}},
  "boards": [],
  "cvpcb": {"equivalence_files": []},
  "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
  "meta": {"filename": "%s.kicad_pro", "version": 1},
  "net_settings": {
    "classes": [
      {"bus_width": 12, "clearance": 0.2, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25,
       "diff_pair_width": 0.2, "line_style": 0, "microvia_diameter": 0.3, "microvia_drill": 0.1,
       "name": "Default", "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)",
       "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3, "wire_width": 6},
      {"bus_width": 12, "clearance": 0.2, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25,
       "diff_pair_width": 0.2, "line_style": 0, "microvia_diameter": 0.3, "microvia_drill": 0.1,
       "name": "Power", "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)",
       "track_width": 0.60, "via_diameter": 0.85, "via_drill": 0.4, "wire_width": 6},
      {"bus_width": 12, "clearance": 0.2, "diff_pair_gap": 0.2, "diff_pair_via_gap": 0.25,
       "diff_pair_width": 0.25, "line_style": 0, "microvia_diameter": 0.3, "microvia_drill": 0.1,
       "name": "CAN", "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)",
       "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3, "wire_width": 6},
      {"bus_width": 12, "clearance": 0.2, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25,
       "diff_pair_width": 0.2, "line_style": 0, "microvia_diameter": 0.3, "microvia_drill": 0.1,
       "name": "Fine", "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)",
       "track_width": 0.2, "via_diameter": 0.5, "via_drill": 0.25, "wire_width": 6}
    ],
    "meta": {"version": 3},
    "net_colors": null,
    "netclass_assignments": null,
    "netclass_patterns": [
      {"netclass": "Power", "pattern": "+5V"},
      {"netclass": "Power", "pattern": "+3V3"},
      {"netclass": "Power", "pattern": "GND"},
      {"netclass": "Power", "pattern": "OBD_VBAT*"},
      {"comment": "The fused battery rail. It was missed the first time and",
       "comment2": "routed at 0.250 mm against the 0.255 its 1.2 A needs -- +5V",
       "comment3": "and GND were already here, which is why it was the only",
       "comment4": "narrow one. Editing the .kicad_pro by hand does not stick:",
       "comment5": "this file writes that file.",
       "comment6": "VBAT_* not VBAT_F: the reverse-protection diode splits this",
       "comment7": "rail into VBAT_F and VBAT_FUSED, and the second name carried",
       "comment8": "the same current at the Default 0.25 mm because no pattern",
       "comment9": "named it. A rail that gets renamed mid-schematic needs a glob.",
       "netclass": "Power", "pattern": "VBAT_*"},
      {"netclass": "Power", "pattern": "LED_DOUT"},
      {"comment": "The LDO output that feeds the microSD module. A rail, so it",
       "comment2": "gets rail copper even though the card's draw is modest.",
       "netclass": "Power", "pattern": "EXT_3V3"},
      {"netclass": "CAN", "pattern": "CANH"},
      {"netclass": "CAN", "pattern": "CANL"},
      {"netclass": "CAN", "pattern": "CAN_SPLIT"}
    ]
  },
  "pcbnew": {"last_paths": {}, "page_layout_descr_file": ""},
  "schematic": {
    "annotate_start_num": 0,
    "legacy_lib_dir": "",
    "legacy_lib_list": [],
    "meta": {"version": 1},
    "page_layout_descr_file": "",
    "spice_current_sheet_as_root": false,
    "spice_external_command": "spice \\"%%I\\"",
    "spice_model_current_sheet_as_root": true,
    "spice_save_all_currents": false,
    "spice_save_all_voltages": false,
    "subpart_first_id": 65,
    "subpart_id_separator": 0
  },
  "sheets": [],
  "text_variables": {}
}
"""


def write_bom(path):
    rows = []
    for sh in SHEETS:
        for p in sh["parts"]:
            if p["prefix"].startswith("#") or p["lib_id"] == "Connector:TestPoint":
                continue
            rows.append(p)
    groups = {}
    for p in rows:
        # NOT-FITTED-ness is part of the key, not just the note text. R1 and
        # R2 are identical in every other column -- same value, footprint and
        # part number, by design, since R2 has to equal R1 to make an
        # accurate parallel pair -- and used to merge into one row. The
        # writer then kept only the alphabetically-first ref's note, which
        # was R1's ("fit R2 for the fallback"), and silently discarded R2's
        # own note ("NOT FITTED"). The merged row read as an instruction to
        # fit both. Splitting NOT-FITTED into its own group, regardless of
        # what else matches, makes that impossible: a row can never mix a
        # fitted part's note with an unfitted one's designator.
        fitted = not (p["note"] or "").upper().startswith("NOT FITTED")
        key = (p["value"], p.get("voltage", ""), p.get("tolerance", ""),
               p["footprint"], p["mpn"], p["lcsc"], fitted)
        groups.setdefault(key, []).append(p["ref"])
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Qty (1 board)", "Qty (10 boards)", "References", "Value",
                    "Voltage", "Tolerance", "Footprint",
                    "Manufacturer part number", "LCSC", "Notes"])
        for (value, volt, tol, fp, mpn, lcsc, _fitted), refs in sorted(
                groups.items(), key=lambda kv: kv[1][0]):
            note = next((p["note"] for p in rows if p["ref"] == refs[0] and p["note"]), "")
            w.writerow([len(refs), len(refs) * 10, " ".join(sorted(refs)),
                        value, volt, tol, fp, mpn, lcsc, note])
    return len(rows), len(groups)


def write_netlist(path, libs):
    nets = {}
    for sh in SHEETS:
        for p in sh["parts"]:
            for num, net in p["pins"].items():
                nets.setdefault(net, []).append("%s.%s" % (p["ref"], num))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("Net connectivity for %s rev %s\n" % (TITLE, REV))
        fh.write("(%d nets)\n\n" % len(nets))
        for net in sorted(nets):
            fh.write("%-14s %s\n" % (net, " ".join(sorted(nets[net]))))
    return nets


ROOT_UUID = det_uuid("root:" + PROJECT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol-dir", default=None,
                    help="KiCad symbol library directory "
                         "(auto-detected if omitted)")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), ".."))
    args = ap.parse_args()

    if args.symbol_dir is None:
        args.symbol_dir = find_symbol_dir()
        if args.symbol_dir is None:
            raise SystemExit(
                "Could not find the KiCad symbol libraries.\n"
                "Pass --symbol-dir explicitly, e.g.\n"
                '  Windows: --symbol-dir "C:\\Program Files\\KiCad\\9.0'
                '\\share\\kicad\\symbols"\n'
                "  macOS:   --symbol-dir /Applications/KiCad/KiCad.app"
                "/Contents/SharedSupport/symbols\n"
                "  Linux:   --symbol-dir /usr/share/kicad/symbols")
        print("symbol libs : %s" % args.symbol_dir)

    proj_syms = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "symbols")
    libs = SymbolLibs(args.symbol_dir, extra_dirs=[proj_syms])
    libs.symbol("Device:R")  # force one library load so the format is known
    if libs.lib_version not in VALIDATED_SYMBOL_VERSIONS:
        print(
            "WARNING: symbol libraries in %s are format %s, but the embedded\n"
            "         definitions were validated against %s.\n"
            "         A different library generation may use syntax the emitted\n"
            "         schematic format (%s) does not accept. Run gen/validate.py\n"
            "         before trusting the output."
            % (args.symbol_dir, libs.lib_version,
               " / ".join(VALIDATED_SYMBOL_VERSIONS), SCH_FORMAT_VERSION))

    # The KiCad 9 libraries moved the generic MOSFET symbols out of Device.
    # Resolve each part against whichever library the local install has; the
    # symbols are pin-identical, so this only changes the recorded lib_id.
    alternates = {
        "Device:Q_NMOS_GSD": ("Transistor_FET:Q_NMOS_GSD",),
        "Device:Q_PMOS_GSD": ("Transistor_FET:Q_PMOS_GSD",),
        "Device:Q_PNP_BEC": ("Transistor_BJT:Q_PNP_BEC",),
    }
    resolved = {}
    for sh in SHEETS:
        for p in sh["parts"]:
            lid = p["lib_id"]
            if lid not in resolved:
                resolved[lid] = lid
                if not libs.has(lid):
                    for alt in alternates.get(lid, ()):
                        if libs.has(alt):
                            print("symbol %s not in these libraries; using %s"
                                  % (lid, alt))
                            resolved[lid] = alt
                            break
            p["lib_id"] = resolved[lid]

    assign_refs()
    place(libs)

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    sheet_uuids = {sh["file"]: det_uuid("sheet:" + sh["file"]) for sh in SHEETS}
    if len(SHEETS) == 1:
        # One sheet is the whole schematic. Write it flat as the root, the
        # way a one-page schematic is drawn: a root page holding a single
        # sheet box is a page that only says "see next page".
        open(os.path.join(out, PROJECT + ".kicad_sch"), "w", encoding="utf-8").write(
            emit_sheet(libs, SHEETS[0], ROOT_UUID, 1))
    else:
        open(os.path.join(out, PROJECT + ".kicad_sch"), "w", encoding="utf-8").write(
            emit_root(sheet_uuids))
        for i, sh in enumerate(SHEETS):
            open(os.path.join(out, sh["file"]), "w", encoding="utf-8").write(
                emit_sheet(libs, sh, sheet_uuids[sh["file"]], i + 2))
    check_all_blocks_placed()
    open(os.path.join(out, PROJECT + ".kicad_pro"), "w", encoding="utf-8").write(
        PRO_TEMPLATE % PROJECT)

    n_parts, n_lines = write_bom(os.path.join(out, "bom.csv"))
    nets = write_netlist(os.path.join(out, "netlist.txt"), libs)

    print("sheets      : %d" % (len(SHEETS) + 1))
    print("components  : %d (%d distinct BOM lines)" % (n_parts, n_lines))
    print("nets        : %d" % len(nets))
    singles = [n for n, v in nets.items() if len(v) < 2]
    if singles:
        print("single-node nets (check these): %s" % ", ".join(sorted(singles)))


if __name__ == "__main__":
    main()
