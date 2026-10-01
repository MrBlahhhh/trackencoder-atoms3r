#!/usr/bin/env python3
"""
Check that the prose still describes the board the generator builds.

  python gen/audit_docs.py

`gen/validate.py` proves the schematic matches `netlist.txt`. Nothing proved
that **the documentation** matches either, and it drifted badly: rev B inserted
parts (the two USBLC6 arrays, the USB OVP, the card-slot SRV05s), the generator
assigns designators sequentially as parts are added, and every reference-by-
designator in README.md written before that silently came to mean a different
component. `U7` went from the CAN transceiver to an ESD array; `U8` from the
ADS1115 to another one; the two bucks slid from U2/U3 to U3/U4.

None of it is caught by ERC, DRC or a netlist compare, because the netlist is
right — only the prose is wrong. It surfaces when somebody follows the docs at a
bench: probing `U7` for CAN traffic, or checking `C2` for the bulk electrolytic.

Two checks:

  1. Every designator the docs name in backticks exists, as a designator or a
     net name, in `netlist.txt`.
  2. Designators the docs identify by part type still carry that part in
     `bom.csv`. That table is curated -- prose is not machine-readable, so each
     claim is pinned here by hand once and then held.

Exit status is non-zero if anything fails, so this can gate a commit.
"""

from __future__ import annotations

import csv
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))

DOCS = ["README.md"]

# References the docs name that are deliberately not on this board. Each one
# needs a reason: the point of the dangling check is that an unknown
# designator is a typo or a rename, and a blanket exemption would defeat it.
OFF_BOARD = {
    "ANT1": "the U.FL connector in Seeed's own PCB file for the XIAO, cited "
            "to settle whether there is a PCB antenna to keep copper away "
            "from. It is on the module, not on this board.",
}

# "the docs say this designator is this part" -- substring match against the
# BOM Value.
#
# Rewritten for rev C on 2026-09-03. It had held the rev A design's parts
# since 2026-08-12 -- TLV431, MCP2518FD, two ADS1115s, three MOSFETs, a
# 40 MHz crystal, three polyfuses -- none of which have been on this board
# for two revisions. Every line failed, so the check reported 29 findings
# per run and proved nothing, which is worse than not running: a check that
# always fails is a check nobody reads.
#
# This is the whole board now, not a curated subset, because the README
# names every one of these. The table is hand-written and static while
# bom.csv regenerates, which is the point -- if adding a part renumbers U3
# from the CAN transceiver to something else, this fires and the netlist
# compare does not.
CLAIMS = {
    "C1": "10uF",             # VBAT_F bulk, 50 V
    "C2": "100nF",            # VBAT_F bypass
    "C3": "22uF",             # 5 V bulk
    "C7": "4.7nF",            # NOT FITTED, split-termination common-mode
    "C8": "100uF",            # shift-light bulk
    "C9": "10uF",             # AMS1117 output
    "D1": "SS34",             # reverse-polarity block
    "D2": "SMCJ26A",          # 1500 W input clamp
    "D3": "PESD1CAN",         # CAN pair clamp
    "F1": "0.5A",             # polyfuse, hold 0.5 A / trip 1 A
    "J1": "OBD2 harness",     # 6-way screw terminal
    "J2": "XIAO left",        # module edge, D0-D6
    "J3": "XIAO right",       # module edge, rails + D10-D7
    "J4": "Shift light",      # 3-way screw terminal
    "J5": "microSD",          # the flat 6-pin module
    "J6": "Spare",            # 1x06 header
    "R1": "1k",               # K-line pull-up, 1 W
    "R2": "1k",               # NOT FITTED, parallels R1 for 500 R
    "R3": "4.7k",             # TX pull-up
    "R4": "10k",              # receive divider, upper
    "R5": "20k",              # receive divider, lower
    "R6": "0R",               # Rs to GND = high-speed mode
    "R7": "62R",              # NOT FITTED, split termination
    "R8": "62R",              # NOT FITTED, split termination
    "R9": "330R",             # WS2812B series terminator
    "U1": "MP1584",           # D-SUN buck module
    "U2": "L9637D",           # K-line transceiver
    "U3": "SN65HVD230",       # CAN transceiver
    "U4": "AMS1117",          # card's 3.3 V
}



def load_bom():
    values = {}
    with open(os.path.join(PROJ, "bom.csv"), encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            for ref in row["References"].split():
                values[ref] = row["Value"]
    return values


_PIN_RE = re.compile(r"([A-Za-z#]{1,4}\d{1,3})\.\w+")


def load_netlist():
    """{designators}, {nets} from netlist.txt.

    A net row is a name followed by at least one REF.PIN token. Testing only
    for "two or more whitespace-separated fields" also swallowed the file's
    own header -- "Net connectivity for R53 ..." and "(25 nets)" -- so the
    net count came back as 27 for a 25-net board and the README's correct
    figure was reported as drift. Two lines of prose, two phantom nets.
    """
    designators, nets = set(), set()
    with open(os.path.join(PROJ, "netlist.txt"), encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) < 2:
                continue
            pins = [_PIN_RE.fullmatch(p) for p in parts[1:]]
            if not any(pins):
                continue
            nets.add(parts[0])
            for m in pins:
                if m:
                    designators.add(m.group(1))
    return designators, nets


def xiao_geometry(pcb):
    """The XIAO's placed row spacing and pad pitch, in mm.

    README.md's "Geometry that was measured, not assumed" block quotes both,
    taken out of Seeed's own KiCad file for the module, and make_xiao_fp.py
    plus generate_pcb.py build the land pattern from them. So they can be read
    back off the board instead of believed.

    The sibling shift-light carrier is why this exists: it quotes four
    measured module dimensions and generates its footprint from the same
    numbers, and nothing compared the two until 2026-09-03. A regeneration
    with a different row pitch leaves the prose describing a module the board
    has no pads for -- and a module that does not fit its pads is the failure
    this board family has already had once.
    """
    g = {}
    rows = {}
    for name in ("XIAO_ROW_L", "XIAO_ROW_R"):
        m = re.search(r'\(footprint "%s".*?\(at ([-\d.]+) ([-\d.]+)' % name,
                      pcb, re.S)
        if m:
            rows[name] = (float(m.group(1)), float(m.group(2)))
    if len(rows) == 2:
        g["row_spacing"] = round(abs(rows["XIAO_ROW_R"][0]
                                     - rows["XIAO_ROW_L"][0]), 3)

    fp = os.path.join(PROJ, "footprints", "R53.pretty", "XIAO_ROW_L.kicad_mod")
    if os.path.exists(fp):
        ys = sorted({round(float(y), 3) for _x, y in re.findall(
            r'\(pad "\d+".*?\(at (-?[\d.]+) (-?[\d.]+)\)',
            open(fp, encoding="utf-8").read())})
        if len(ys) > 1:
            g["pad_pitch"] = round(ys[1] - ys[0], 3)
            g["pads_per_row"] = len(ys)
    return g


def measure():
    """Every number the README quotes, recomputed from the artefacts."""
    m = {}
    pcb = open(os.path.join(PROJ, "r53-kline-can-carrier.kicad_pcb"), encoding="utf-8").read()
    m["tracks"] = len(re.findall(r"\n\t\(segment", pcb))
    m["vias"] = len(re.findall(r"\n\t\(via", pcb))
    m["footprints"] = pcb.count("(footprint ")
    m["nets"] = len(set(re.findall(r'\(net \d+ "([^"]*)"', pcb)))
    pts = []
    for blk in re.finditer(r"\(gr_(?:line|rect|arc)(.*?)\(layer \"Edge\.Cuts\"\)", pcb, re.S):
        pts += [(float(x), float(y)) for x, y in
                re.findall(r"\((?:start|end|mid|xy) ([-\d.]+) ([-\d.]+)\)", blk.group(1))]
    if pts:
        m["board_x"] = round(max(p[0] for p in pts) - min(p[0] for p in pts))
        m["board_y"] = round(max(p[1] for p in pts) - min(p[1] for p in pts))

    rows = list(csv.DictReader(open(os.path.join(PROJ, "bom.csv"), encoding="utf-8")))
    m["bom_lines"] = len(rows)
    m["instances"] = sum(len(r["References"].split()) for r in rows)

    fb = list(csv.DictReader(open(os.path.join(PROJ, "fab", "bom.csv"), encoding="utf-8")))
    m["fab_lines"] = len(fb)
    m["fab_with_pn"] = sum(1 for r in fb if r["JLCPCB Part #"].strip())
    blank = [r for r in fb if not r["JLCPCB Part #"].strip()]
    gen = [r for r in blank
           if re.search(r"_(0402|0603|0805|1206|1210)_", r["Footprint"])
           and re.match(r"^[\d.]", r["Comment"])]
    m["fab_generic"] = len(gen)
    m["fab_handmatch"] = len(blank) - len(gen)
    m["fab_unpicked"] = len(blank)
    d = set()
    for r in fb:
        d |= {x.strip() for x in r["Designator"].split(",") if x.strip()}
    m["fab_designators"] = len(d)
    m["nets_txt"] = len(load_netlist()[1])

    # Surface-mount positions, and how many of them are actually fitted.
    # The README's Parts row quotes both, and "fitted" is the number JLC
    # assembles -- it must agree with the fab BOM's designator count.
    smd = re.compile(r"^(Capacitor_SMD|Resistor_SMD|Diode_SMD|Package_SO|"
                     r"Package_TO_SOT_SMD):")
    positions, fitted, holes = 0, 0, 0
    for r in rows:
        refs = r["References"].split()
        if smd.match(r["Footprint"]):
            positions += len(refs)
            if "NOT FITTED" not in r["Notes"].upper():
                fitted += len(refs)
        if r["Footprint"].startswith("MountingHole:"):
            holes += len(refs)
    m["smd_positions"] = positions
    m["smd_fitted"] = fitted
    m["mounting_holes"] = holes
    # Not `d`: that name already holds the fab BOM's designator set, which
    # bom_cpl_agree compares against the CPL a dozen lines below.
    m["test_points"] = len([ref for ref in load_netlist()[0]
                            if re.fullmatch(r"TP\d+", ref)])

    other = os.path.join(PROJ, "fab", "order-elsewhere.csv")
    m["elsewhere_lines"] = (
        len(list(csv.DictReader(open(other, encoding="utf-8"))))
        if os.path.exists(other) else -1)

    m.update(xiao_geometry(pcb))

    cpl = {r["Designator"].strip() for r in
           csv.DictReader(open(os.path.join(PROJ, "fab", "positions.csv"), encoding="utf-8"))}
    m["cpl_designators"] = len(cpl)
    m["bom_cpl_agree"] = (d == cpl)
    return m


# Each entry: label, regex over README.md (one capture group per key), keys.
# Prose is not machine-readable, so the patterns are pinned by hand -- but the
# *values* come from the artefacts, so the numbers can never quietly rot again.
#
# Reworded for rev C on 2026-09-03. Four of the six patterns matched nothing
# and reported "prose reworded?" on every run: the Parts and Assembly rows
# were rewritten two revisions ago, the "Every one of the N fab BOM lines"
# sentence is gone, and the firmware-check claim went with the fwsim tree.
# A pattern that cannot match is not a check, it is a permanent FAIL that
# trains you to skip the section -- which is how the nets row hid a real
# parser bug in plain sight.
NUMBER_CLAIMS = [
    ("board size", r"\| Board \| (\d+) [x\u00d7] (\d+) mm, 2 layer",
     ["board_x", "board_y"]),
    ("parts row",
     r"\| Parts \| (\d+) surface-mount positions \((\d+) fitted",
     ["smd_positions", "smd_fitted"]),
    ("test points and holes",
     r"(\d+) test points, (\d+) mounting holes",
     ["test_points", "mounting_holes"]),
    ("BOM row",
     r"\| BOM \| (\d+) assembly lines / (\d+) placements, plus (\d+) items "
     r"bought separately",
     ["fab_lines", "fab_designators", "elsewhere_lines"]),
    ("nets row", r"\| Nets \| (\d+) \|", ["nets_txt"]),
    # The module geometry, read back off the board and the footprint rather
    # than trusted. See xiao_geometry().
    ("XIAO row spacing", r"ROW SPACING = ([\d.]+) mm", ["row_spacing"]),
    ("XIAO pads per row and pitch",
     r"column x =\s+1\.260\s+(\d+) pads, ([\d.]+) mm pitch",
     ["pads_per_row", "pad_pitch"]),
]



def check_numbers(failures):
    m = measure()
    text = open(os.path.join(PROJ, "README.md"), encoding="utf-8").read()
    print("\nNumbers the README quotes, against the artefacts")
    for label, pat, keys in NUMBER_CLAIMS:
        hit = re.search(pat, text)
        if not hit:
            failures.append("%s: no line in README matches %r" % (label, pat))
            print("  FAIL  %-30s pattern not found -- prose reworded?" % label)
            continue
        # int() was enough while every claim was a count. The XIAO geometry is
        # millimetres to three places, so parse both and compare numerically:
        # 15 and 15.24 are not the same claim.
        got = [float(g) if "." in g else int(g) for g in hit.groups()]
        want = [m.get(k) for k in keys]
        if None in want:
            print("  skip  %-30s artefact not available" % label)
            continue
        # -1 means the artefact that would answer this has not been produced.
        # sim/fw/ is gitignored, so a fresh clone has no firmware-suite result
        # to compare against, and failing an audit because a suite has not
        # been run yet is noise rather than a finding.
        if -1 in want:
            print("  skip  %-30s no artefact yet -- run the suite that makes it"
                  % label)
            continue
        ok = all(abs(a - b) < 1e-6 for a, b in zip(got, want))
        if not ok:
            failures.append("%s: README says %s, artefacts say %s" % (label, got, want))
        print("  %-5s %-30s README %-22s actual %s"
              % ("ok" if ok else "FAIL", label, got, want))
    if not m["bom_cpl_agree"]:
        failures.append("fab BOM and CPL designator sets differ")
    print("  %-5s %-30s %d designators each"
          % ("ok" if m["bom_cpl_agree"] else "FAIL", "fab BOM == CPL", m["fab_designators"]))

    # Read off the artefact, not out of a sentence. This used to be a regex
    # over a README line that no longer exists, so the one claim that
    # actually matters at order time was reported as "prose reworded?".
    ok = m["fab_unpicked"] == 0
    if not ok:
        failures.append("%d of %d fab BOM lines carry no LCSC part number"
                        % (m["fab_unpicked"], m["fab_lines"]))
    print("  %-5s %-30s %d of %d lines"
          % ("ok" if ok else "FAIL", "every fab line has a part number",
             m["fab_with_pn"], m["fab_lines"]))

    # The fitted count and the count JLC is handed are the same number said
    # two ways. They drifted apart once already, when the split termination
    # was marked NOT FITTED in the BOM and left in the CPL.
    ok = m["smd_fitted"] == m["fab_designators"]
    if not ok:
        failures.append("%d surface-mount positions are marked fitted but the "
                        "fab BOM names %d designators"
                        % (m["smd_fitted"], m["fab_designators"]))
    print("  %-5s %-30s %d fitted, %d in fab BOM"
          % ("ok" if ok else "FAIL", "fitted == assembled",
             m["smd_fitted"], m["fab_designators"]))
    return m


def main():
    values = load_bom()
    designators, nets = load_netlist()
    failures = []

    print("Designator claims (docs -> bom.csv)")
    for ref, want in sorted(CLAIMS.items(), key=lambda kv: (kv[0][0], int(re.sub(r"\D", "", kv[0])))):
        got = values.get(ref)
        ok = got is not None and want.lower() in got.lower()
        if not ok:
            failures.append("%s: docs say %s, bom.csv says %s" % (ref, want, got or "(absent)"))
        print("  %-5s %-6s %-22s %s" % ("ok" if ok else "FAIL", ref, want, got or "(absent)"))

    print("\nDangling references in the docs")
    dangling = 0
    for doc in DOCS:
        path = os.path.join(PROJ, doc)
        if not os.path.exists(path):
            continue
        text = open(path, encoding="utf-8").read()
        for tok in sorted(set(re.findall(r"`([A-Z]{1,3}\d{1,3})`", text))):
            if tok in designators or tok in nets:
                continue
            if tok in OFF_BOARD:
                print("  ok    %s names `%s`, off-board by declaration: %s"
                      % (doc, tok, OFF_BOARD[tok]))
                continue
            dangling += 1
            failures.append("%s: `%s` is neither a designator nor a net" % (doc, tok))
            print("  FAIL  %s names `%s`, which is in neither netlist column" % (doc, tok))
    if not dangling:
        print("  ok    every designator named in the docs exists")

    check_numbers(failures)

    print("\n%d checks failed" % len(failures))
    for f in failures:
        print("  %s" % f)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
