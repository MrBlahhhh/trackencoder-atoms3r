#!/usr/bin/env python3
"""
Fail the build if the routed board has ANY unconnected items.

This check exists because it was read past. kicad-cli DRC prints
"Found 0 violations" first and "Found 3 unconnected items" second, and a
routed board with three dead GND islands sat here looking finished — the
zone-to-zone breaks report at (0.0, 0.0) with no location, and "Zone [GND]
<-> Zone [GND]" reads like bookkeeping, not like "this pour is in pieces".
The rebuild after it stranded the XIAO's 3V3 pin, the source of the whole
rail, on a 1 mm island. Nothing downstream — audits, fab export, ordering —
asks this question again, so it has to be a gate, not a count.

Run standalone or as build_board.py's last step:

  python gen/verify_connected.py
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
BOARDS = glob.glob(os.path.join(PROJ, "*.kicad_pcb"))


def find_kicad_cli():
    found = shutil.which("kicad-cli")
    if found:
        return found
    candidates = []
    for pat in (r"C:\Program Files\KiCad\*\bin\kicad-cli.exe",
                r"C:\Program Files (x86)\KiCad\*\bin\kicad-cli.exe",
                "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli",
                "/usr/bin/kicad-cli", "/usr/local/bin/kicad-cli"):
        candidates.extend(glob.glob(pat))
    if not candidates:
        return None

    def version_key(path):
        # Numeric, not lexicographic: sorted() as strings puts "9.0" after
        # "10.0" and quietly picks an old CLI that cannot load a board saved
        # by a newer one ("Failed to load board", nothing more).
        return [int(n) for n in re.findall(r"\d+", path)]

    return max(candidates, key=version_key)


def main():
    cli = find_kicad_cli()
    if cli is None:
        raise SystemExit("verify_connected: kicad-cli not found")
    if len(BOARDS) != 1:
        raise SystemExit("verify_connected: expected one .kicad_pcb, found %d"
                         % len(BOARDS))
    board = BOARDS[0]
    with tempfile.TemporaryDirectory() as td:
        rpt = os.path.join(td, "drc.rpt")
        res = subprocess.run([cli, "pcb", "drc", "--severity-error", board,
                              "-o", rpt], capture_output=True, text=True)
        text = ""
        if os.path.exists(rpt):
            with open(rpt, encoding="utf-8") as fh:
                text = fh.read()
    viol = re.search(r"Found (\d+) violations", res.stdout + text)
    unconn = re.search(r"Found (\d+) unconnected", res.stdout + text)
    nv = int(viol.group(1)) if viol else -1
    nu = int(unconn.group(1)) if unconn else -1
    print("   violations  : %d" % nv)
    print("   unconnected : %d" % nu)
    if nv != 0 or nu != 0:
        # Print the report body so the failure names its items instead of
        # sending someone to re-run DRC by hand.
        for line in text.splitlines():
            if line.strip():
                print("   " + line)
        raise SystemExit("verify_connected: the board is not done")
    print("   connected: every net, no violations")


if __name__ == "__main__":
    main()
