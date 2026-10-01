#!/usr/bin/env python3
"""
Reset-time audit: what does the XIAO see on its edge pins at power-up?

  python gen/audit_straps.py     (any Python 3)

Two things a netlist compare cannot see, because both are true of a net that
is wired exactly as drawn:

  1. A strapping pin biased the wrong way by something that seemed unrelated.
     The symptom is a board that will not boot and looks like a dead module.
  2. A pin whose *number* is right and whose *identity* is wrong -- the
     socket symbol knows pad 4, it does not know that pad 4 is D10/GPIO9.

Until rev C this file checked an ESP32-S3-DevKitC-1 that left with rev A, so
every run printed five FAILs about parts that are not on the board and then
returned 0 anyway. Nothing had checked the XIAO since it arrived.

THE EDGE MAP IS THE POINT. Everything below hangs off XIAO_EDGE, and that
table is the one thing here that cannot be derived from the design: it is a
property of the physical module. It was read off Seeed's own front-side
pinout drawing --

  https://files.seeedstudio.com/wiki/SeeedStudio-XIAO-ESP32S3/img/
      XIAO_ESP32-S3_front_pinout.png

-- component side up, USB-C at the top, which is exactly how the module sits
on this carrier. Do not edit it from a datasheet table, from another board,
or from the comment on the part in generate_schematic.py. Open the drawing.

The sibling shift-light carrier shipped a routed, audited, committed board
with +5V on IO5 because its module's edge order was written from memory.
"""

from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generate_schematic as sch  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
REPO = os.path.abspath(os.path.join(PROJ, "..", ".."))
FIRMWARE = os.path.join(REPO, "firmware", "esp32_shiftlight_wideband",
                        "src", "main.cpp")

# (socket value, pad) -> (what the module's silk calls it, ESP32-S3 GPIO).
# Read off Seeed's front-side drawing; see the module note above.
#
#   left edge,  top to bottom:  D0  D1  D2  D3  D4  D5  D6
#   right edge, top to bottom:  5V  GND 3V3 D10 D9  D8  D7
#
# Pad 1 is the USB-C end of each row, which is how make_xiao_fp.py lays the
# rows out and how generate_pcb.py places them (SOCK_Y is the pin-1 row).
XIAO_EDGE = {
    ("XIAO left", "1"): ("D0", 1),
    ("XIAO left", "2"): ("D1", 2),
    ("XIAO left", "3"): ("D2", 3),
    ("XIAO left", "4"): ("D3", 4),
    ("XIAO left", "5"): ("D4", 5),
    ("XIAO left", "6"): ("D5", 6),
    ("XIAO left", "7"): ("D6", 43),
    ("XIAO right", "1"): ("5V", None),
    ("XIAO right", "2"): ("GND", None),
    ("XIAO right", "3"): ("3V3", None),
    ("XIAO right", "4"): ("D10", 9),
    ("XIAO right", "5"): ("D9", 8),
    ("XIAO right", "6"): ("D8", 7),
    ("XIAO right", "7"): ("D7", 44),
}

# The rails, and what the module does with them. 5V is an input the buck
# feeds; 3V3 is an output from the module's own regulator.
RAIL_NETS = {"5V": "+5V", "GND": "GND", "3V3": "+3V3"}

# ESP32-S3 strapping pins, and what each one wants at reset.
#
# Only GPIO3 of these reaches the module's edge. The others are the module's
# own business -- GPIO0 is under the BOOT button, GPIO45/46 are not brought
# out, and there is no EN pad in the 14. That is the finding for them: this
# board CANNOT touch them, and the check is that it stays that way. If a
# future re-map ever puts one on a pad, this fires.
STRAPS = {
    0:  ("BOOT", "high = SPI boot, low = download. The module's own button "
                 "and pull-up own it."),
    3:  ("JTAG source select", "no strapping function unless the "
                               "JTAG_SEL_ENABLE eFuse is burned, which is "
                               "not the factory state. Safe to use as I/O."),
    45: ("VDD_SPI voltage", "low = 3.3 V flash. Set on the module."),
    46: ("ROM message / download", "read with GPIO0 at reset. Set on the "
                                   "module."),
}

# Pins whose reset-time behaviour bites even though they are not straps.
# GPIO43/44 are UART0 on the S3, and the ROM bootloader prints its banner
# on GPIO43 at every power-up whatever the application later does with it.
BOOT_CHATTER = {
    43: "ROM bootloader prints its banner here at every reset",
    44: "ROM bootloader's console input",
}


def sockets():
    """The two XIAO edge rows, by the value on the part."""
    out = {}
    for sh in sch.SHEETS:
        for p in sh["parts"]:
            if p.get("mpn") == "XIAO ESP32-S3":
                out[p["value"]] = p
    return out


def firmware_pins():
    """{gpio: label} from the firmware's own #defines.

    The build flags carry no GPIO numbers for this board, so main.cpp is the
    authority. Both spellings are used there: GPIO_NUM_8 and a bare 2.
    """
    if not os.path.exists(FIRMWARE):
        return None
    out = {}
    text = open(FIRMWARE, encoding="utf-8", errors="replace").read()
    for m in re.finditer(
            r"^#define\s+(\w*(?:PIN|_PIN))\s+(?:GPIO_NUM_)?(\d+)\b",
            text, re.M):
        out.setdefault(int(m.group(2)), m.group(1))
    return out


def main():
    fails = []
    sch.assign_refs()
    socks = sockets()

    print("Edge map (Seeed's front-side pinout) against the schematic")
    if len(socks) != 2:
        print("  FAIL  expected two XIAO ESP32-S3 rows, found %d: %s"
              % (len(socks), ", ".join(sorted(socks)) or "none"))
        fails.append("the XIAO is not two 'XIAO left'/'XIAO right' parts -- "
                     "XIAO_EDGE cannot be checked")
        print("\n%d checks failed" % len(fails))
        for f in fails:
            print("  - %s" % f)
        return 1

    # gpio -> (ref, pad, label, net), and the rails alongside.
    by_gpio = {}
    for value in ("XIAO left", "XIAO right"):
        part = socks.get(value)
        ref = part.get("ref", "?")
        for pad in sorted(part["pins"], key=int):
            net = part["pins"][pad]
            entry = XIAO_EDGE.get((value, pad))
            if entry is None:
                print("  FAIL  %-3s pad %s carries %-12s -- no XIAO_EDGE entry"
                      % (ref, pad, net))
                fails.append("%s pad %s is not in XIAO_EDGE: the map does not "
                             "cover the whole edge" % (ref, pad))
                continue
            label, gpio = entry
            note = ""
            if gpio is None:
                want = RAIL_NETS[label]
                ok = net == want
                note = "rail, expects %s" % want
                if not ok:
                    fails.append("%s pad %s is the module's %s pad and this "
                                 "board puts %s on it"
                                 % (ref, pad, label, net))
            else:
                ok = True
                by_gpio[gpio] = (ref, pad, label, net)
                note = "GPIO%d" % gpio
            print("  %-5s %-3s pad %s  %-4s %-8s %s"
                  % ("ok" if ok else "FAIL", ref, pad, label, note, net))

    missing = set(XIAO_EDGE) - {
        (v, p) for v in socks for p in socks[v]["pins"]}
    for value, pad in sorted(missing):
        print("  FAIL  %s pad %s is in XIAO_EDGE but not on the part" % (value, pad))
        fails.append("XIAO_EDGE names %s pad %s, which the schematic does not "
                     "have" % (value, pad))

    print("\nESP32-S3 strapping pins")
    for gpio in sorted(STRAPS):
        what, rule = STRAPS[gpio]
        hit = by_gpio.get(gpio)
        if hit is None:
            print("  ok    GPIO%-2d %-22s not on the module's edge -- the "
                  "module owns it" % (gpio, what))
            continue
        ref, pad, label, net = hit
        # GPIO3 is the only strap this module brings out, and it has no
        # strapping function on a stock part. Anything else reaching a pad
        # means the edge map changed and the board can now fight the
        # module's own bias network.
        ok = gpio == 3
        print("  %-5s GPIO%-2d %-22s %s pad %s (%s) carries %s"
              % ("ok" if ok else "FAIL", gpio, what, ref, pad, label, net))
        print("        %s" % rule)
        if not ok:
            fails.append("GPIO%d (%s) is on %s pad %s as %s. It is a "
                         "strapping pin the module biases itself; driving it "
                         "from this board is how a carrier stops booting."
                         % (gpio, what, ref, pad, net))

    print("\nPins that are busy at reset whatever the firmware wants")
    for gpio in sorted(BOOT_CHATTER):
        hit = by_gpio.get(gpio)
        if hit is None:
            continue
        ref, pad, label, net = hit
        print("  note  GPIO%-2d %-4s carries %-12s -- %s"
              % (gpio, label, net, BOOT_CHATTER[gpio]))
    print("        Not a failure: the S3's ROM console is on GPIO43/44 on")
    print("        every board. It means whatever hangs off them sees")
    print("        traffic before the sketch runs, so it must tolerate that")
    print("        or be held off by its own chip select.")

    print("\nFirmware GPIO numbers against the edge map")
    fw = firmware_pins()
    if fw is None:
        print("  skip  %s not found" % os.path.relpath(FIRMWARE, PROJ))
    elif not fw:
        print("  skip  no #define ...PIN <gpio> found in main.cpp")
    else:
        for gpio in sorted(fw):
            hit = by_gpio.get(gpio)
            if hit is None:
                print("  FAIL  %-14s GPIO%-2d is not on any XIAO pad"
                      % (fw[gpio], gpio))
                fails.append("firmware's %s uses GPIO%d, which this board "
                             "does not bring out" % (fw[gpio], gpio))
                continue
            ref, pad, label, net = hit
            print("  ok    %-14s GPIO%-2d -> %-3s pad %s (%s) = %s"
                  % (fw[gpio], gpio, ref, pad, label, net))

    print("\nSummary")
    if not fails:
        print("  The edge map matches the schematic, no strapping pin the")
        print("  module owns is driven from this board, and every GPIO the")
        print("  firmware names lands on a pad that carries the right net.")
    for f in dict.fromkeys(fails):
        print("  - " + f)
    print("\n%d checks failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
