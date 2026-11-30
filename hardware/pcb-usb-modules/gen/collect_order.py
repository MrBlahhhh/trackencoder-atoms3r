#!/usr/bin/env python3
"""
Copy the files an order is placed from into order/, beside the renders
export_3d.py writes there, so one folder holds everything to review and send.

  python gen/export_fab.py && python gen/export_assembly_sheet.py
  python gen/export_3d.py
  python gen/collect_order.py

Copies, not links: GitHub shows order/ as one page (order/README.md), and the
files in it are the ones that were reviewed. Rerun after any fab change.
"""

from __future__ import annotations

import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
ORDER = os.path.join(PROJ, "order")
sys.path.insert(0, HERE)

FILES = [
    "fab/assembly-top.png",
    "fab/trackencoder-usb-modules-gerbers.zip",
    "fab/bom.csv",
    "fab/positions.csv",
    "stl/trackencoder-usb-modules.stl",
]


def main():
    os.makedirs(ORDER, exist_ok=True)
    for rel in FILES:
        src = os.path.join(PROJ, rel)
        if not os.path.exists(src):
            raise SystemExit("missing %s: run the export it comes from first" % rel)
        dst = os.path.join(ORDER, os.path.basename(rel))
        shutil.copy2(src, dst)
        print("  %-34s -> order/%s" % (rel, os.path.basename(rel)))
    for name in ("board-top.png", "board-bottom.png", "board-iso.png"):
        if not os.path.exists(os.path.join(ORDER, name)):
            raise SystemExit("missing order/%s: run gen/export_3d.py first" % name)

    # The schematic as a PDF, in docs/ (plots/ is gitignored) and in order/,
    # and the two renders the top-level README shows, copied to docs/.
    import subprocess
    from export_plots import find_cli
    docs = os.path.join(PROJ, "docs")
    os.makedirs(docs, exist_ok=True)
    pdf = os.path.join(docs, "schematic.pdf")
    res = subprocess.run([find_cli(), "sch", "export", "pdf", "--output", pdf,
                          os.path.join(PROJ, "trackencoder-usb-modules.kicad_sch")],
                         capture_output=True, text=True)
    if res.returncode != 0 or not os.path.exists(pdf):
        raise SystemExit("schematic PDF export failed: " + (res.stdout + res.stderr)[-800:])
    print("  %-34s -> docs/schematic.pdf" % "trackencoder-usb-modules.kicad_sch")
    shutil.copy2(pdf, os.path.join(ORDER, "schematic.pdf"))
    print("  %-34s -> order/schematic.pdf" % "docs/schematic.pdf")
    for name in ("board-top.png", "board-bottom.png"):
        shutil.copy2(os.path.join(ORDER, name), os.path.join(docs, name))
        print("  %-34s -> docs/%s" % ("order/" + name, name))


if __name__ == "__main__":
    main()
