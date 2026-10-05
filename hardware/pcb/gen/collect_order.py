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

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
ORDER = os.path.join(PROJ, "order")

FILES = [
    "fab/assembly-top.png",
    "fab/atoms3r-carrier-gerbers.zip",
    "fab/bom.csv",
    "fab/positions.csv",
    "stl/atoms3r-carrier.stl",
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


if __name__ == "__main__":
    main()
