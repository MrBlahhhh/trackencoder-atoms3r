#!/usr/bin/env python3
"""
Regenerate everything under plots/ from the current design.

  python gen/export_plots.py

Five outputs. plots/ is gitignored; run this to fill it:

  plots/schematic.pdf     every sheet, in hierarchy order
  plots/board-routed.png  raytraced render of the assembled board, top
  plots/board-back.png    the same board from below
  plots/board-iso.png     from an angle, where the tall parts have height
  plots/assembly-top.png  the callout sheet, copied from fab/ (made by
                          gen/export_assembly_sheet.py, which needs Pillow)

These went stale once -- the committed render still showed the USB-C facing
the wrong way two commits after it had been turned round -- so this exists to
make regenerating them one command rather than a remembered incantation.

Needs kicad-cli only; run it with any Python 3.
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
PLOTS = os.path.join(PROJ, "plots")
ASSEMBLY = os.path.join(PROJ, "fab", "assembly-top.png")
SCH = os.path.join(PROJ, "trackencoder-usb-modules.kicad_sch")
PCB = os.path.join(PROJ, "trackencoder-usb-modules.kicad_pcb")


def _kicad_version_key(path):
    """Sort KiCad install paths by version NUMBER, not by string.

    sorted() puts "10.0" before "9.0". A KiCad 9 kicad-cli cannot load a
    board saved by 10 -- it just says "Failed to load board".
    """
    m = re.search(r"KiCad[/\\]([0-9]+)\.([0-9]+)", path)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def find_cli():
    # An installed copy is preferred over whatever is on PATH: PATH order
    # says nothing about version, and a KiCad 9 kicad-cli asked to plot a
    # board saved by KiCad 10 fails with a bare "Failed to load board".
    found = shutil.which("kicad-cli") if os.name != "nt" else None
    if found:
        return found
    pats = (r"C:\Program Files\KiCad\*\bin\kicad-cli.exe",
            r"C:\Program Files (x86)\KiCad\*\bin\kicad-cli.exe",
            "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli",
            "/usr/bin/kicad-cli", "/usr/local/bin/kicad-cli")
    hits = sorted((h for p in pats for h in glob.glob(p)), key=_kicad_version_key)
    if not hits:
        raise SystemExit("kicad-cli not found; add KiCad's bin directory to PATH")
    return hits[-1] if hits else shutil.which("kicad-cli")


def run(cli, args, label):
    print("  %-16s ..." % label, end="", flush=True)
    res = subprocess.run([cli] + args, capture_output=True, text=True)
    if res.returncode != 0:
        print(" FAILED")
        print((res.stdout + res.stderr).strip()[-1500:])
        raise SystemExit(1)
    print(" ok")


def main():
    cli = find_cli()
    os.makedirs(PLOTS, exist_ok=True)
    print("kicad-cli   : %s" % cli)

    run(cli, ["sch", "export", "pdf",
              "--output", os.path.join(PLOTS, "schematic.pdf"), SCH],
        "schematic.pdf")

    # --perspective reads as a photograph of the board rather than a
    # drawing of it, which is what makes a wrongly-turned connector
    # obvious at a glance.
    common = ["--width", "1800", "--height", "1800", "--quality", "high",
              "--perspective", "--zoom", "0.9"]
    run(cli, ["pcb", "render", "--side", "top",
              "--output", os.path.join(PLOTS, "board-routed.png")]
        + common + [PCB], "board-routed.png")
    run(cli, ["pcb", "render", "--side", "bottom",
              "--output", os.path.join(PLOTS, "board-back.png")]
        + common + [PCB], "board-back.png")

    # Straight down, the tall parts are circles.  From an angle the harness
    # connectors, the USB-C and the electrolytic have height, and anything
    # facing the wrong way or overhanging an edge shows up as a shape rather
    # than as a footprint you have to already know is wrong.
    # The rotate value needs its own quotes INSIDE the argument
    # ("'-30,0,25'"): bare or =-joined, kicad-cli reads the leading minus
    # as an option and prints its help instead of rendering.
    run(cli, ["pcb", "render", "--side", "top", "--rotate", "'-30,0,25'",
              "--floor",
              "--output", os.path.join(PLOTS, "board-iso.png")]
        + common + [PCB], "board-iso.png")

    # The callout sheet is drawn by export_assembly_sheet.py and committed
    # in fab/; a copy here keeps every picture of the board in one place.
    shutil.copyfile(ASSEMBLY, os.path.join(PLOTS, "assembly-top.png"))

    for name in ("schematic.pdf", "board-routed.png", "board-back.png",
                 "board-iso.png", "assembly-top.png"):
        path = os.path.join(PLOTS, name)
        print("  %-18s %8.1f kB" % (name, os.path.getsize(path) / 1024.0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
