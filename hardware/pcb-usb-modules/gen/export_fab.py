#!/usr/bin/env python3
"""
Export the JLCPCB manufacturing package: Gerbers, drill files, and the
assembly BOM / component-position files in the column layout JLC expects.

  python gen/export_fab.py

Everything lands in fab/ :

  fab/gerbers/           Gerber + Excellon, zipped as fab/<project>-gerbers.zip
  fab/bom.csv            Comment, Designator, Footprint, LCSC  (JLC order)
  fab/positions.csv      Designator, Mid X, Mid Y, Layer, Rotation

Parts with no LCSC number are left out of the assembly BOM and listed on
stdout -- those are the ones to pick in JLC's catalogue at order time.
"""

from __future__ import annotations

import csv
import glob
import os
import re
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

PROJECT = "trackencoder-usb-modules"
BOARD = os.path.join(PROJ, PROJECT + ".kicad_pcb")
FAB = os.path.join(PROJ, "fab")

# Two layers from rev C.
LAYERS = ("F.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,"
          "F.Mask,B.Mask,Edge.Cuts")


def _kicad_version_key(path):
    """Sort KiCad install paths by version NUMBER, not by string.

    sorted() puts "10.0" before "9.0", so glob+[-1] picks KiCad 9 on a
    machine with both installed. A KiCad 9 kicad-cli cannot even load a
    board saved by 10 -- it just says "Failed to load board".
    """
    m = re.search(r"KiCad[/\\]([0-9]+)\.([0-9]+)", path)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def find_cli():
    found = shutil.which("kicad-cli")
    if found:
        return found
    for pat in (r"C:\Program Files\KiCad\*\bin\kicad-cli.exe",
                "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli",
                "/usr/bin/kicad-cli"):
        hits = sorted(glob.glob(pat), key=_kicad_version_key)
        if hits:
            return hits[-1]
    raise SystemExit("kicad-cli not found")


CLI = None


def run(*args):
    res = subprocess.run([CLI] + list(args), capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit("kicad-cli %s failed:\n%s" %
                         (args[0] + " " + args[1], res.stdout + res.stderr))
    return res.stdout


def gerbers():
    out = os.path.join(FAB, "gerbers")
    os.makedirs(out, exist_ok=True)
    for f in glob.glob(os.path.join(out, "*")):
        os.remove(f)
    run("pcb", "export", "gerbers", "--output", out, "--layers", LAYERS,
        "--no-protel-ext", "--subtract-soldermask", BOARD)
    run("pcb", "export", "drill", "--output", out, "--format", "excellon",
        "--excellon-separate-th", "--generate-map", BOARD)
    zip_path = os.path.join(FAB, PROJECT + "-gerbers.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(glob.glob(os.path.join(out, "*"))):
            z.write(f, os.path.basename(f))
    return zip_path, len(glob.glob(os.path.join(out, "*")))


def through_hole_refs():
    """References JLC should not be asked to assemble.

    The JST harness connectors and the 0.1" headers are through-hole, and
    through-hole assembly is a separate and pricier service, so they are
    hand-soldered. Leaving them in the BOM and the position file means
    eight lines to mark "do not place" by hand in JLC's UI, and an
    auto-matcher that cheerfully offers real parts for them -- it matched
    an actual WS2812 LED to the header named WS2812. Cleaner to drop them
    from both files, consistently, so the two still agree.
    """
    # This used to `return set()` when pcbnew was missing, which meant running
    # under the system Python produced fab files that looked perfect -- BOM and
    # CPL still agreed, designator counts still matched -- and quietly asked
    # JLC to assemble all eight through-hole connectors. Silence is the wrong
    # failure here: the files are only wrong at the point somebody is spending
    # money. main() now re-execs under KiCad's Python, so this is unreachable;
    # if it ever is reached, say so instead of shipping a bad BOM.
    import pcbnew
    board = pcbnew.LoadBoard(BOARD)
    return ({fp.GetReference() for fp in board.GetFootprints()
             if fp.GetAttributes() & pcbnew.FP_THROUGH_HOLE}
            | HAND_FIT_SMD)


# SMD parts JLC cannot supply, so they must not appear in either file.
#
# EMPTY ON THIS BOARD, and the reason it is worth a comment: it used to say
# {"C3", "C6", "C7"} -- the parent board's three aluminium electrolytics, which
# JLC's catalogue could not match at 100 V. Those are REFERENCE DESIGNATORS.
# On this board C3 is the 5 V module's output bulk, C6 is the CAN
# transceiver's bypass and C7 is the split-termination cap: entirely different
# parts, all of them ordinary ceramics JLC stocks by the million.
#
# Carried over unread, it silently dropped the module's output capacitor and
# the CAN bypass from the assembly BOM -- so the boards would have arrived
# built, correct-looking, and missing two capacitors that nothing downstream
# would have flagged.
#
# A designator list is the wrong shape for this. If a part genuinely cannot be
# supplied, say so in its netlist note and let it fall out of DNP_NOTE below.
HAND_FIT_SMD = set()


# Parts the design says to leave off the board.
#
# "Not fitted" is a real state and the assembly BOM has to honour it, in both
# directions. Fitting them is not a wasted component, it is a WRONG BOARD:
# R2 in parallel with R1 makes the K-line pull-up 500 ohm instead of 1 k, and
# R7/R8 put ~124 ohm across a CAN bus that the car already terminates at both
# ends. The board would come back measuring 40 ohm and looking fine.
#
# Keyed on the note rather than on designators, so it cannot rot the way
# HAND_FIT_SMD above did.
DNP_NOTE = "NOT FITTED"


def dnp_refs():
    """Designators whose netlist note marks them not fitted."""
    import generate_schematic as sch
    # positions() reaches here before bom() has numbered anything, and
    # assign_refs is idempotent, so number them now rather than depend on
    # which exporter ran first.
    sch.assign_refs()
    out = set()
    for sh in sch.SHEETS:
        for p in sh["parts"]:
            if DNP_NOTE.lower() in (p.get("note") or "").lower():
                out.add(p["ref"])
    return out


def reexec_under_kicad_python():
    """pcbnew only exists inside KiCad's interpreter. Rather than ask the
    caller to remember that, find it and hand the script over."""
    try:
        import pcbnew  # noqa: F401
        return
    except ImportError:
        pass
    for pat in (os.path.expanduser("~/.local/bin/kicad-python"),
                r"C:\Program Files\KiCad\*\bin\python.exe",
                "/Applications/KiCad/KiCad.app/Contents/Frameworks/"
                "Python.framework/Versions/*/bin/python3",
                "/usr/bin/python3"):
        hits = sorted(glob.glob(pat), key=_kicad_version_key)
        if hits and os.path.abspath(hits[-1]) != os.path.abspath(sys.executable):
            print("re-running under KiCad's Python: %s" % hits[-1])
            # subprocess, not os.execv: on Windows execv flattens argv into a
            # command line and the space in "C:\Program Files" splits it.
            sys.exit(subprocess.run(
                [hits[-1], os.path.abspath(__file__)] + sys.argv[1:]).returncode)
    raise SystemExit(
        "export_fab.py needs KiCad's Python (pcbnew) to know which parts are\n"
        "through-hole. Without it the fab files would silently include the\n"
        "eight hand-soldered connectors. Run it with, e.g.:\n"
        '  "C:\\Program Files\\KiCad\\9.0\\bin\\python.exe" gen/export_fab.py')


def lcsc_refs():
    """Map ref -> LCSC number, from the generator's own part table."""
    import generate_schematic as sch
    sch.assign_refs()
    out = {}
    for sh in sch.SHEETS:
        for p in sh["parts"]:
            if p.get("lcsc"):
                out[p["ref"]] = p["lcsc"]
    return out


# Rotation JLC's assembly-placement library wants for a given LCSC part,
# where KiCad's own rotation (what pcbnew stores, and what kicad-cli exports
# unmodified) is not what JLC's matched-part image actually sits at. Found by
# Matt eyeballing JLC's placement preview -- clicked "Rotate Right" (clockwise)
# until each part's pin 1 / polarity marker actually lined up -- not derived
# from a datasheet, because this is JLC's OWN library reference orientation
# for that specific LCSC number, which nothing outside their tool exposes.
#
# JLC's placement tool has no numeric rotation readout, only rotate-left /
# rotate-right buttons in 90-degree steps, so there is no field to read the
# confirmed value from. What is recorded is "clicked right N times," converted
# to JLC's file convention (same as KiCad's: counterclockwise positive, so a
# clockwise on-screen click subtracts 90) under the untested assumption that
# kicad-cli's raw export and JLC's rotation field agree on that convention --
# which is the industry-standard one, but not something this board has
# independently confirmed the way the checksum/framing on the DS2 side was
# confirmed against a live ECU.
#
# These are DELTAS added to KiCad's own rotation, not absolute values. They
# were absolutes until rev C, and that is a trap: the correction belongs to
# the LCSC part, the placement angle belongs to the board, and an absolute
# entry silently discards the second. U2 was placed at 0 when its entry was
# recorded and is at 180 now, so the absolute 270 shipped a CPL that stood
# the L9637D 180 degrees out -- 12 V onto the chip's 5 V pin, which is the
# one failure README.md names as expensive. The other three parts are still
# at 0, so only U2's shipped angle changes (270 -> 90).
#
# VERIFY BEFORE ORDERING: re-upload with this applied and confirm each part
# in JLC's preview matches the orientation already hand-fixed. If any of
# them is now backwards, the sign assumption above was wrong for that part;
# flip its entry (-90 <-> +90) rather than the whole table, since each part's
# correction is independent of the others'.
ROTATION_CORRECTION = {
    # Carried over from the R53 carrier, where both were checked in JLC's
    # preview. The correction belongs to the LCSC part, so it carries; it is
    # still to be confirmed in this board's preview.
    "C12084":  -90,    # SN65HVD230 -- one click right
    "C2687121": -90,   # PESD1CAN   -- one click right
}


def positions():
    """kicad-cli position file -> JLC's column names, with the rotation
    corrections in ROTATION_CORRECTION applied on top of KiCad's own value."""
    raw = os.path.join(FAB, "pos-raw.csv")
    run("pcb", "export", "pos", "--output", raw, "--format", "csv",
        "--units", "mm", "--side", "both", "--use-drill-file-origin", BOARD)
    out = os.path.join(FAB, "positions.csv")
    lcsc = lcsc_refs()
    n = 0
    applied = []
    with open(raw, encoding="utf-8") as fh, \
            open(out, "w", newline="", encoding="utf-8") as wfh:
        r = csv.DictReader(fh)
        w = csv.writer(wfh)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        # The position file must agree with the BOM: a designator placed but
        # not in the BOM is not "choose it later", it is a part JLC will try
        # to fit and cannot.
        skip = through_hole_refs() | dnp_refs()
        for row in r:
            ref = row.get("Ref") or row.get("Designator")
            if ref in skip:
                continue
            side = (row.get("Side") or "").lower()
            rot = row.get("Rot")
            delta = ROTATION_CORRECTION.get(lcsc.get(ref))
            if delta is not None:
                was = float(rot or 0)
                rot = "%g" % ((was + delta) % 360)
                applied.append("%s %g%+d -> %s deg" % (ref, was, delta, rot))
            w.writerow([ref, row.get("PosX"), row.get("PosY"),
                        "Top" if side.startswith("t") else "Bottom", rot])
            n += 1
    os.remove(raw)
    if applied:
        print("rotation corrections applied (verify against JLC's preview "
              "before ordering): %s" % ", ".join(applied))
    return out, n


def bom():
    """Assembly BOM from the generator's own table, JLC column order.

    Every part that gets placed goes in the file, whether or not it
    already has an LCSC number -- the ones without simply have an empty
    LCSC cell, which is what JLC's parts-matching screen expects you to
    fill in.

    Leaving them out instead is the obvious-looking shortcut and it is
    wrong: JLC matches BOM to placement by designator, so a designator
    that appears in positions.csv but in no BOM line is not "to be
    chosen later", it is *not assembled*. That silently drops most of
    the board.

    Excluded here are the things that are not parts at all -- mounting
    holes, test points, solder jumpers and the logo -- which is the same set
    kicad-cli leaves out of the position file, so the two agree.
    """
    import generate_schematic as sch
    sch.assign_refs()
    hand = through_hole_refs() | dnp_refs()
    groups, unpicked = {}, {}
    for sh in sch.SHEETS:
        for p in sh["parts"]:
            if p["prefix"].startswith("#"):
                continue
            if p["ref"] in hand:
                continue
            if p["lib_id"] in ("Connector:TestPoint",):
                continue
            if p["footprint"].startswith(("MountingHole", "Jumper:")):
                continue
            if p["prefix"] == "LOGO":
                continue        # silkscreen, printed with the board
            # JLC fuzzy-matches on Comment, so give it the manufacturer
            # part number when there is one. Matching on a bare value is
            # how "40V 1A" became a mechanical limit switch and "WS2812"
            # became an actual WS2812 LED.
            #
            # Bare part number only, though. The tables here store the
            # maker alongside it ("Littelfuse SMCJ33A"), JLC strips the
            # space, and "LittelfuseSMCJ33A" matches nothing at all --
            # eleven lines that had matched perfectly well on the plain
            # value went to "no matches" when the maker was left on.
            if p["mpn"]:
                comment = p["mpn"].split()[-1]
            else:
                # Rebuild the full rating for the matcher. The VALUE field is
                # now just "100nF"; handing JLC that alone would collapse the
                # 16V and 100V parts onto one line and match the wrong one.
                comment = " ".join(x for x in (p["value"], p.get("voltage", ""),
                                               p.get("tolerance", "")) if x)
            key = (comment, p["footprint"], p["lcsc"])
            groups.setdefault(key, []).append(p["ref"])
    out = os.path.join(FAB, "bom.csv")
    placed = 0
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Comment", "Designator", "Footprint", "JLCPCB Part #"])
        for (value, fp, lcsc), refs in sorted(groups.items(),
                                              key=lambda kv: kv[1][0]):
            w.writerow([value, ",".join(sorted(refs)),
                        fp.split(":", 1)[-1], lcsc])
            placed += len(refs)
            if not lcsc:
                unpicked[value] = sorted(refs)
    return out, placed, unpicked


def main():
    reexec_under_kicad_python()
    global CLI
    CLI = find_cli()
    os.makedirs(FAB, exist_ok=True)
    print("kicad-cli   : %s" % CLI)

    zip_path, n_files = gerbers()
    print("gerbers     : %s (%d files)" % (zip_path, n_files))

    pos_path, n_pos = positions()
    print("positions   : %s (%d parts)" % (pos_path, n_pos))

    bom_path, n_bom, unpicked = bom()
    n_unpicked = sum(len(r) for r in unpicked.values())
    print("bom         : %s (%d parts, %d already have an LCSC number)"
          % (bom_path, n_bom, n_bom - n_unpicked))

    if n_bom != n_pos:
        print("WARNING: %d parts in the BOM but %d in the position file -- "
              "JLC matches the two by designator, so any designator that is "
              "in one and not the other will not be assembled" % (n_bom, n_pos))

    if unpicked:
        print("\nThese %d are in the BOM with an empty LCSC cell; pick them on "
              "JLC's parts-matching screen:" % n_unpicked)
        for value, refs in sorted(unpicked.items()):
            print("  %-22s %s" % (value, " ".join(refs)))


if __name__ == "__main__":
    main()
