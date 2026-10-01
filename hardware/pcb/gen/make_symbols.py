#!/usr/bin/env python3
"""
Author the project-local symbol library, symbols/R53.kicad_sym.

The L9637D is in no KiCad library, and the rest of this pipeline refuses
to let a pin number be hand-typed into the netlist -- pin numbering comes
from a library and is checked against it. Its numbering is from the ST
L9637 datasheet (SO-8), counted counter-clockwise from the dot:

    1 RX   receiver output to the MCU        5 GND
    2 LO   L-line output                     6 K    K-line bus
    3 VCC  5 V logic supply                  7 VS   battery supply
    4 TX   transmit input from the MCU       8 LI   L-line input

The modules are here for a different reason. Drawn as generic connectors
(two 7-pin headers, a 4-pin box) the schematic read as numbers nobody could
follow. Pin NUMBERS still match the footprints; the NAMES are what the
module prints on its silkscreen.

  XIAO_ESP32S3_L/_R  the XIAO's two solder rows, each half a box so the
                     two placed on one origin draw as one module: left row
                     D0..D6 (GPIO1,2,3,4,5,6,43), right row 5V, GND, 3V3,
                     D10..D7 (GPIO9,8,7,44). Pins 1..7 top to bottom on
                     each row, as the footprints XIAO_ROW_L/R are numbered.
  MP1584_Module      IN+ / IN- on the left, OUT+ / OUT- on the right, the
                     way a DC-DC module is drawn; pads 1..4 in the module's
                     own order IN+, IN-, OUT+, OUT-.

Coordinates below are KiCad LIBRARY coordinates (Y up). A pin's angle is
the direction it points INTO the body: 0 from the left edge, 180 from the
right, 270 from the top, 90 from the bottom.

  python gen/make_symbols.py
"""

from __future__ import annotations

import os

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
OUT_DIR = os.path.join(PROJECT, "symbols")
OUT = os.path.join(OUT_DIR, "R53.kicad_sym")

LIB_VERSION = "20251024"
TAB = "\t"


def ind(n):
    return TAB * n


def effects(n, *extra):
    out = [f"{ind(n)}(effects", f"{ind(n+1)}(font", f"{ind(n+2)}(size 1.27 1.27)",
           f"{ind(n+1)})"]
    for e in extra:
        out.append(f"{ind(n+1)}{e}")
    out.append(f"{ind(n)})")
    return out


def prop(n, name, value, at, hide=False, justify=None):
    out = [f'{ind(n)}(property "{name}" "{value}"',
           f"{ind(n+1)}(at {at})",
           f"{ind(n+1)}(show_name no)",
           f"{ind(n+1)}(do_not_autoplace no)"]
    if hide:
        out.append(f"{ind(n+1)}(hide yes)")
    out += effects(n + 1, *([f"(justify {justify})"] if justify else []))
    out.append(f"{ind(n)})")
    return out


def pin(n, etype, at, name, number, length=2.54):
    return ([f"{ind(n)}(pin {etype} line",
             f"{ind(n+1)}(at {at})",
             f"{ind(n+1)}(length {length})",
             f'{ind(n+1)}(name "{name}"'] + effects(n + 2) + [f"{ind(n+1)})",
             f'{ind(n+1)}(number "{number}"'] + effects(n + 2) + [f"{ind(n+1)})",
             f"{ind(n)})"])


def box_symbol(name, ref, footprint, description, keywords, rect, pins,
               ref_at, value_at):
    """A rectangular body with named pins. rect = (x0, y0, x1, y1) in
    library coordinates, y up; pins = [(name, number, etype, "x y angle")]."""
    x0, y0, x1, y1 = rect
    L = [f'{ind(1)}(symbol "{name}"',
         f"{ind(2)}(pin_names", f"{ind(3)}(offset 1.016)", f"{ind(2)})",
         f"{ind(2)}(exclude_from_sim no)", f"{ind(2)}(in_bom yes)",
         f"{ind(2)}(on_board yes)", f"{ind(2)}(in_pos_files yes)",
         f"{ind(2)}(duplicate_pin_numbers_are_jumpers no)"]
    L += prop(2, "Reference", ref, ref_at, justify="left")
    L += prop(2, "Value", name, value_at)
    L += prop(2, "Footprint", footprint, "0 -25.4 0", hide=True)
    L += prop(2, "Datasheet", "", "0 -27.94 0", hide=True)
    L += prop(2, "Description", description, "0 -30.48 0", hide=True)
    L += prop(2, "ki_keywords", keywords, "0 -33.02 0", hide=True)
    L += [f'{ind(2)}(symbol "{name}_0_1"', f"{ind(3)}(rectangle",
          f"{ind(4)}(start {x0} {y1})", f"{ind(4)}(end {x1} {y0})",
          f"{ind(4)}(stroke", f"{ind(5)}(width 0.254)", f"{ind(5)}(type default)",
          f"{ind(4)})", f"{ind(4)}(fill", f"{ind(5)}(type background)",
          f"{ind(4)})", f"{ind(3)})", f"{ind(2)})"]
    L.append(f'{ind(2)}(symbol "{name}_1_1"')
    for pname, number, etype, at in pins:
        L += pin(3, etype, at, pname, number)
    L.append(f"{ind(2)})")
    L.append(f"{ind(2)}(embedded_fonts no)")
    L.append(f"{ind(1)})")
    return L


L9637D_PINS = [
    ("TX",  "4", "input",       "-10.16 5.08 0"),
    ("RX",  "1", "output",      "-10.16 2.54 0"),
    ("LI",  "8", "input",       "-10.16 -2.54 0"),
    ("LO",  "2", "output",      "-10.16 -5.08 0"),
    ("K",   "6", "bidirectional", "10.16 0 180"),
    ("VCC", "3", "power_in",    "-2.54 10.16 270"),
    ("VS",  "7", "power_in",    "2.54 10.16 270"),
    ("GND", "5", "power_in",    "0 -10.16 90"),
]

_XL = [("D0/GPIO1", "1"), ("D1/GPIO2", "2"), ("D2/GPIO3", "3"), ("D3/GPIO4", "4"),
       ("D4/GPIO5", "5"), ("D5/GPIO6", "6"), ("D6/GPIO43", "7")]
_XR = [("5V", "1", "power_in"), ("GND", "2", "power_in"), ("3V3", "3", "power_out"),
       ("D10/GPIO9", "4", "bidirectional"), ("D9/GPIO8", "5", "bidirectional"),
       ("D8/GPIO7", "6", "bidirectional"), ("D7/GPIO44", "7", "bidirectional")]
XIAO_L_PINS = [(n, num, "bidirectional", "-15.24 %s 0" % (7.62 - 2.54 * i))
               for i, (n, num) in enumerate(_XL)]
XIAO_R_PINS = [(n, num, et, "15.24 %s 180" % (7.62 - 2.54 * i))
               for i, (n, num, et) in enumerate(_XR)]

MP1584_PINS = [
    ("IN+",  "1", "power_in",  "-10.16 2.54 0"),
    ("IN-",  "2", "passive",   "-10.16 -2.54 0"),
    ("OUT+", "3", "power_out", "10.16 2.54 180"),
    ("OUT-", "4", "passive",   "10.16 -2.54 180"),
]

SYMBOLS = [
    dict(name="L9637D", ref="U", footprint="Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
         description="ISO 9141 K-line bus transceiver, SO-8",
         keywords="K-line ISO9141 KWP2000 transceiver automotive",
         rect=(-7.62, -7.62, 7.62, 7.62), pins=L9637D_PINS,
         ref_at="-7.62 12.7 0", value_at="0 12.7 0"),
    dict(name="XIAO_ESP32S3_L", ref="J", footprint="",
         description="Seeed XIAO ESP32-S3, left solder row D0..D6",
         keywords="XIAO ESP32 S3 module",
         rect=(-12.7, -10.16, 0, 10.16), pins=XIAO_L_PINS,
         ref_at="-12.7 12.7 0", value_at="-6.35 -12.7 0"),
    dict(name="XIAO_ESP32S3_R", ref="J", footprint="",
         description="Seeed XIAO ESP32-S3, right solder row 5V GND 3V3 D10..D7",
         keywords="XIAO ESP32 S3 module",
         rect=(0, -10.16, 12.7, 10.16), pins=XIAO_R_PINS,
         ref_at="7.62 12.7 0", value_at="6.35 -12.7 0"),
    dict(name="MP1584_Module", ref="U", footprint="",
         description="MP1584EN step-down module, IN+ IN- OUT+ OUT- pads",
         keywords="MP1584 buck DC-DC module",
         rect=(-7.62, -5.08, 7.62, 5.08), pins=MP1584_PINS,
         ref_at="-7.62 8.89 0", value_at="0 -8.89 0"),
]


def build():
    L = ["(kicad_symbol_lib", f"{ind(1)}(version {LIB_VERSION})",
         f'{ind(1)}(generator "r53_make_symbols")', f'{ind(1)}(generator_version "10.0")']
    for s in SYMBOLS:
        L += box_symbol(**s)
    L.append(")")
    return "\n".join(L) + "\n"


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    text = build()
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print("wrote %s (%d bytes)" % (OUT, len(text)))


if __name__ == "__main__":
    main()
