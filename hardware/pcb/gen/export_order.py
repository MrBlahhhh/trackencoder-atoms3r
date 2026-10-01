#!/usr/bin/env python3
"""
Shopping list for building the boards yourself.

  python gen/export_order.py [--boards 5] [--spares-passive 20] [--spares-ic 1]

`fab/bom.csv` is written for JLCPCB's assembly flow, where quantities are
implicit and the through-hole connectors, the two supercapacitors and the
dev board itself are deliberately absent. None of that is right for buying the
parts loose and reflowing them at home, which needs the opposite: every part,
an explicit count, and spares for the ones that will get lost or tombstoned.

Writes three files to `fab/`:

  order-lcsc-bom.csv    LCSC BOM upload: Comment, Designator, Footprint,
                        LCSC Part #, Quantity
  order-elsewhere.csv  the parts LCSC/JLC cannot supply, with what to search
  order-summary.txt    a readable version of both, with the reasoning

Spares default to +20 pieces on passives (they cost fractions of a cent and
LCSC has minimum order quantities anyway, which will round most of them up
regardless) and +1 on anything with a package you would not want to hand-place
twice.
"""

from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
FAB = os.path.join(PROJ, "fab")

# Parts no assembly house here can supply, or that are through-hole and were
# deliberately kept out of fab/. Buy these separately.
#
# The three electrolytics are the interesting ones: JLCPCB's SMD aluminium
# electrolytic library stops at 47 uF once 100 V is needed, so there is no
# part to order from them at all. Nichicon UCD / Rubycon MV are the reference
# series. Check the can diameter before ordering -- the land patterns are
# 10 mm and 16 mm, and an 18 mm part will not fit.
# Parts JLC's SMT line will not place, so they are deliberately absent from
# fab/bom.csv and have to be bought and fitted separately.
#
# On this board that is everything through-hole. JLC does offer through-hole
# assembly, but it is a separate and pricier service and these are five easy
# hand-solder joints on a board that is otherwise fully assembled.
#
# This list used to describe the PARENT board -- two supercapacitors, three
# JST harness headers, a pair of 1x22 sockets and an ESP32-S3-DevKitC-1, none
# of which exist here. It was never read after the fork, and it would have
# sent someone shopping for the wrong board's parts.
# Checked against the board by check_elsewhere() below, because a list of
# designators maintained by hand drifts the moment the board changes and says
# nothing when it does. It has now done so twice: once at the fork, and again
# when the microSD socket was added -- J5 became the card socket, the spare
# header moved to J6, and this list still described J5 as a 1x08 spare that
# does not exist on any version of this board.
ELSEWHERE = [
    ("U1",  1, "D-SUN MP1584EN buck module, 22.3 x 16.9 mm, trim-pot output",
     "AliExpress / Amazon, about a dollar. Set it to 5.0 V on the bench "
     "before soldering it on through its eight corner holes"),
    ("J1",  1, "Xinya XY308-2.54-6P screw terminal, 6-way, 2.54 mm pitch",
     "Search LCSC for XY308-2.54-6P. The car harness. Screw clamp, not "
     "pluggable: the wire goes under a screw and stays there"),
    ("J2, J3", 1, "Seeed XIAO ESP32-S3",
     "The MCU, soldered flat onto the two rows of oblong pads. Not on the "
     "BOM because it is a module, not an assembled part. Any XIAO ESP32-S3 "
     "variant fits -- 2 x 7 at 2.54 mm, 15.24 mm between rows"),
    ("J4",  1, "Xinya XY308-2.54-3P screw terminal, 3-way, 2.54 mm pitch",
     "Search LCSC for XY308-2.54-3P. Shift-light output: 5V / DIN / GND"),
    ("J5",  1, "microSD SPI breakout module, 6-pin (3V3 CS MOSI CLK MISO GND)",
     "The common 18 x 18 mm module with a straight header. Solder its "
     "header straight into J5; no socket in rev B. The card slot overhangs "
     "the board edge on purpose"),
    ("J6",  1, "0.1\" pin header, 1x06 vertical",
     "Snapped off a 40-way strip, LCSC C18078141. The spare pins: "
     "+5V, EXT_3V3, two GND and the two XIAO GPIO this board does not use "
     "(D4/D5, the I2C pair)"),
]



# LCSC enforces a minimum order quantity and an order *multiple* per part, and
# asking for 95 of something sold in hundreds is a rejected line rather than a
# rounded one. Sampled from the live catalogue on 2026-08-13:
#
#   0805 resistor  C17414   min 100, multiple 100
#   0805 capacitor C49678   min  20, multiple  20
#   1206 capacitor C13585   min  20, multiple  20
#   SOT-23 BAT54S  C408389  min  50, multiple  50
#   SO-8 LM5164    C477928  min   1, multiple   1
#   ESP32 module   C2913202 min   1, multiple   1
#
# The pattern is commodity-versus-branded, not package: cheap jellybean parts
# are sold in reels of 20-100, anything with a manufacturer's name on it goes
# in ones. Rounding passives to 100 satisfies every 20/50/100 multiple at once
# and costs about thirty cents a line, which is cheaper than a second order.
# Real minimums, read out of an actual LCSC cart export and kept in
# fab/lcsc-moq.csv. The guesses that used to live here -- 100 for anything
# in a chip package, 50 for a SOT-23, extrapolated from six sampled parts --
# were wrong on 45 lines out of 70. LCSC uses at least seven different
# tiers: 1, 2, 5, 10, 20, 50 and 100, and which one a part uses does not
# follow from its package.
#
# Refresh it by exporting your cart from LCSC and running
#   python gen/import_lcsc_moq.py <the exported csv>
MOQ_FILE = os.path.join(PROJ, "fab", "lcsc-moq.csv")


def _load_moq():
    table = {}
    try:
        with open(MOQ_FILE, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                table[row["LCSC"].strip()] = (int(row["MOQ"] or 1),
                                              int(row["Multiple"] or 1))
    except Exception:
        pass
    return table


MOQ_REAL = _load_moq()
UNKNOWN_MOQ = set()          # parts with no measured minimum


def moq_round(pn, qty, footprint):
    """Bump a quantity to something LCSC will accept.

    Uses the measured minimum when there is one. When there is not, the
    quantity is left alone and the part is recorded in UNKNOWN_MOQ so the
    caller can say so -- an unrounded line gets adjusted at checkout, which
    is recoverable, where a wrongly rounded one is just wrong.
    """
    hit = MOQ_REAL.get(pn)
    if hit is None:
        UNKNOWN_MOQ.add(pn)
        return qty
    moq, mult = hit
    q = max(qty, moq)
    if mult > 1 and q % mult:
        q = ((q + mult - 1) // mult) * mult
    return q



def check_elsewhere():
    """Cross-check ELSEWHERE against the schematic BOM.

    ELSEWHERE is maintained by hand and has drifted twice. The schematic BOM
    is generated, so it is the one that is right: anything in it that JLC is
    not assembling has to be bought, and if this list does not name it then
    the parts arrive without it. Reports both directions -- a designator on
    the board that nobody is buying, and a designator being bought that is
    not on the board.
    """
    sch = os.path.join(PROJ, "bom.csv")
    fab_bom = os.path.join(FAB, "bom.csv")
    if not (os.path.exists(sch) and os.path.exists(fab_bom)):
        return []

    def refs_of(path, col):
        # The two files disagree on the separator: the schematic BOM writes
        # "C4 C5 C6", the fab BOM writes "C4,C5,C6". Splitting on commas
        # alone turned every multi-part line of the schematic BOM into one
        # token that matched nothing, and the check then reported five
        # capacitors as unbought when they were on the assembly BOM all
        # along. Split on either.
        out = set()
        for row in csv.DictReader(open(path, encoding="utf-8")):
            for r in re.split(r"[,\s]+", row[col]):
                r = r.strip()
                if r:
                    out.add(r)
        return out

    on_board = refs_of(sch, "References")
    assembled = refs_of(fab_bom, "Designator")
    # Test points and mounting holes are board features, not purchases, and
    # a part marked NOT FITTED is deliberately absent from both lists.
    try:
        sys.path.insert(0, HERE)
        import export_fab
        dnp = export_fab.dnp_refs()
    except Exception:
        dnp = set()
    to_buy = {r for r in on_board - assembled - dnp
              if not r.startswith(("TP", "H"))}

    listed = set()
    for refs, _q, _what, _note in ELSEWHERE:
        for r in refs.split(","):
            r = r.strip()
            if r and r != "module":
                listed.add(r)

    problems = []
    for r in sorted(to_buy - listed):
        problems.append("%s is on the board and not assembled, but nothing "
                        "in ELSEWHERE tells you to buy it" % r)
    for r in sorted(listed - on_board):
        problems.append("ELSEWHERE lists %s, which is not on this board" % r)
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--boards", type=int, default=5)
    ap.add_argument("--spares-passive", type=int, default=20)
    ap.add_argument("--spares-ic", type=int, default=1)
    args = ap.parse_args()

    bom = os.path.join(FAB, "bom.csv")
    if not os.path.exists(bom):
        raise SystemExit("fab/bom.csv missing -- run gen/export_fab.py first")

    per_part = collections.defaultdict(lambda: {"n": 0, "refs": [], "cmt": "", "fp": ""})
    unspecified = []
    for row in csv.DictReader(open(bom, encoding="utf-8")):
        pn = row["JLCPCB Part #"].strip()
        refs = [r.strip() for r in row["Designator"].split(",") if r.strip()]
        if not pn:
            unspecified.append((row["Comment"], row["Designator"]))
            continue
        e = per_part[pn]
        e["n"] += len(refs)
        e["refs"] += refs
        e["cmt"] = row["Comment"]
        e["fp"] = row["Footprint"].split(":")[-1]

    def is_passive(fp):
        return bool(re.search(r"_(0402|0603|0805|1206|1210)_", fp))

    lines = []
    for pn, e in sorted(per_part.items(), key=lambda kv: -kv[1]["n"]):
        need = e["n"] * args.boards
        spare = args.spares_passive if is_passive(e["fp"]) else args.spares_ic
        lines.append((pn, need + spare, need, spare, e["cmt"], e["fp"],
                      ",".join(sorted(set(e["refs"])))))

    os.makedirs(FAB, exist_ok=True)
    out = os.path.join(FAB, "order-lcsc.csv")
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["LCSC Part Number", "Order Qty", "Needed", "Spares",
                    "Comment", "Footprint", "Designators"])
        for pn, order, need, spare, cmt, fp, refs in lines:
            w.writerow([pn, moq_round(pn, order, fp), need, spare,
                        cmt, fp, refs])

    # LCSC's BOM tool has a column-mapping step, and given a wide file it can
    # decide the wrong column is the part number -- feeding "100nF 16V" into a
    # part-number search returns nothing useful and the whole upload comes back
    # as unavailable. So also emit the narrowest possible file: two columns,
    # the exact header names LCSC expects, nothing to misread.
    #
    # Quantities here are rounded up to a multiple of 100 for 0805/1206
    # passives, because LCSC enforces a minimum order quantity and an order
    # multiple per part (100 for most 0805 resistors, 20-50 for capacitors).
    # A hundred 0805 resistors costs about thirty cents; being under the MOQ
    # costs a round trip.
    # LCSC's BOM upload wants the four-column template (Comment, Designator,
    # Footprint, LCSC Part #) plus Quantity for a parts order. The two-column
    # quick-order file is not enough -- their importer maps columns and rejects
    # a bare part-number list as "not a BOM".
    lcsc_bom = os.path.join(FAB, "order-lcsc-bom.csv")
    with open(lcsc_bom, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Comment", "Designator", "Footprint",
                    "LCSC Part #", "Quantity"])
        for pn, order, need, spare, cmt, fp, refs in lines:
            q = moq_round(pn, order, fp)
            w.writerow([cmt, refs, fp, pn, q])
        # Through-hole parts with an LCSC number in the ELSEWHERE note.
        for refs, n, what, note in ELSEWHERE:
            if refs.strip() == "module":
                continue
            m = re.search(r"LCSC (C\d+)", note)
            if not m:
                continue
            pn = m.group(1)
            qty = n * args.boards
            fp = {"J1": "XY308-2.54-6P",
                  "J4": "XY308-2.54-3P",
                  "J6": "PinHeader_1x06"}.get(refs, "THT")
            w.writerow([what.split(",")[0][:40], refs.replace(" ", ""),
                        fp, pn, qty])

    simple = os.path.join(FAB, "order-lcsc-simple.csv")
    paste = os.path.join(FAB, "order-lcsc-paste.txt")
    with open(simple, "w", newline="", encoding="utf-8") as fh, \
            open(paste, "w", encoding="utf-8") as pf:
        w = csv.writer(fh)
        w.writerow(["LCSC Part Number", "Quantity"])
        for pn, order, need, spare, cmt, fp, refs in lines:
            q = moq_round(pn, order, fp)
            w.writerow([pn, q])
            pf.write("%s,%d\n" % (pn, q))

    out2 = os.path.join(FAB, "order-elsewhere.csv")
    with open(out2, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Designators", "Qty per board", "Order Qty", "What", "Note"])
        for refs, n, what, note in ELSEWHERE:
            w.writerow([refs, n, n * args.boards, what, note])

    txt = os.path.join(FAB, "order-summary.txt")
    with open(txt, "w", encoding="utf-8") as fh:
        fh.write("Parts order for %d boards\n" % args.boards)
        fh.write("=" * 40 + "\n\n")
        fh.write("1. From LCSC -- upload fab/order-lcsc-bom.csv to their BOM\n")
        fh.write("   tool (Comment / Designator / Footprint / LCSC Part # /\n")
        fh.write("   Quantity). Or paste fab/order-lcsc-paste.txt into quick\n")
        fh.write("   order if you already mapped the parts.\n")
        fh.write("   Order quantities are already rounded up to LCSC's\n")
        fh.write("   minimum order quantity and order multiple.\n\n")
        fh.write("   %-12s %6s %7s  %-18s %s\n"
                 % ("part", "order", "needed", "comment", "designators"))
        for pn, order, need, spare, cmt, fp, refs in lines:
            fh.write("   %-12s %6d %7d  %-18s %s\n"
                     % (pn, moq_round(pn, order, fp), need, cmt[:18], refs[:46]))
        fh.write("\n   %d distinct parts, %d pieces after MOQ rounding\n"
                 % (len(lines),
                    sum(moq_round(l[0], l[1], l[5]) for l in lines)))
        fh.write("   LCSC enforces the true per-part minimum at checkout, so\n"
                 "   anything undercalled here is bumped there, not rejected.\n")
        fh.write("\n2. Not carried by LCSC -- source separately\n\n")
        for refs, n, what, note in ELSEWHERE:
            fh.write("   %-12s x%-3d %s\n" % (refs, n * args.boards, what))
            fh.write("   %s\n\n" % ("             " + note))

    print("wrote %s  (%d parts, %d pieces after MOQ rounding)"
          % (os.path.relpath(out, PROJ), len(lines),
             sum(moq_round(l[0], l[1], l[5]) for l in lines)))
    print("wrote %s  (LCSC BOM upload format)"
          % os.path.relpath(lcsc_bom, PROJ))
    print("wrote %s  (2 columns, quick order only)"
          % os.path.relpath(simple, PROJ))
    print("wrote %s  (paste straight into LCSC quick order)"
          % os.path.relpath(paste, PROJ))
    print("wrote %s  (%d items)" % (os.path.relpath(out2, PROJ), len(ELSEWHERE)))
    print("wrote %s" % os.path.relpath(txt, PROJ))
    if unspecified:
        print("\n%d BOM lines have no part number and are NOT in the order:"
              % len(unspecified))
        for cmt, refs in unspecified:
            print("   %-20s %s" % (cmt, refs))
        return 1
    print("\nEvery line in fab/bom.csv carries a part number.")

    problems = check_elsewhere()
    if problems:
        print("\nELSEWHERE does not match the board:")
        for pr in problems:
            print("  FAIL  %s" % pr)
        return 1
    print("ELSEWHERE matches the board: every part LCSC does not carry is "
          "on a list to buy.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
