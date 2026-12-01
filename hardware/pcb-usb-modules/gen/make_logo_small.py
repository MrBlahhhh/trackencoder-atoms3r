#!/usr/bin/env python3
"""Scale the RYAN shield down to fit behind the Atom.

    python3 gen/make_logo_small.py [width_mm]
        -> footprints/AtomCarrier.pretty/Logo_Ryan_Small.kicad_mod

Rev B's board is too small for the 26.5 mm shield: the only patch of the back
with no through-hole pad in it is between the AtomS3R's two header rows,
13.5 mm from pad edge to pad edge. This takes the traced footprint
(Logo_Ryan.kicad_mod, gen/make_logo_fp.py, ink 26.45 x 28.4 mm) and scales
every polygon about the ink's centre, so nothing is re-traced and the two
stay the same drawing. No extra Python packages.

At 12.5 mm the lettering "3D PRINTING & DESIGN" is about 0.4 mm tall and
will fill in at the fab; the shield, the R and RYAN read. That is the
owner's call (Matt, 2026-11-30: at least about 12 mm wide, or leave it off).
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(HERE, "footprints", "AtomCarrier.pretty")
SRC = os.path.join(LIB, "Logo_Ryan.kicad_mod")
OUT = os.path.join(LIB, "Logo_Ryan_Small.kicad_mod")
WIDTH = 12.5

XY = re.compile(r"\(xy (-?[\d.]+) (-?[\d.]+)\)")


def main():
    width = float(sys.argv[1]) if len(sys.argv) > 1 else WIDTH
    text = open(SRC, encoding="utf-8").read()
    pts = [(float(a), float(b)) for a, b in XY.findall(text)]
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    k = width / (x1 - x0)

    def scale(m):
        return "(xy %.4f %.4f)" % ((float(m.group(1)) - cx) * k, (float(m.group(2)) - cy) * k)

    out = XY.sub(scale, text)
    out = out.replace('(footprint "Logo_Ryan"', '(footprint "Logo_Ryan_Small"')
    out = out.replace('(generator "make_logo_fp")', '(generator "make_logo_small")')
    out = re.sub(r'\(descr "[^"]*"\)',
                 '(descr "RYAN 3D Printing & Design shield, ink %.2f x %.2f mm, '
                 'Logo_Ryan scaled by %.4f about its centre")'
                 % (width, (y1 - y0) * k, k), out)
    out = out.replace('"Logo_Ryan" (at 0 0)', '"Logo_Ryan_Small" (at 0 0)')
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(out)
    print("wrote %s: ink %.2f x %.2f mm (x%.4f of %.2f x %.2f), centred on the origin"
          % (OUT, width, (y1 - y0) * k, k, x1 - x0, y1 - y0))


if __name__ == "__main__":
    main()
