"""Print-at-1:1 fit test for the parts whose geometry was measured by hand.

    python gen/make_fit_test.py        ->  docs/fit-test-1to1.pdf

Print at 100 % ("Actual size", never "Fit to page"), measure the 100 mm bar
with calipers, then lay each module on its drawing and look down through the
holes. A footprint that does not line up on paper will not line up on copper.

MP1584: two candidate hole patterns, because the numbers disagree. Pairs on
2.54 mm in both (Matt), so outer minus inner is 5.08.
  A  Matt's calipers, 2026-10-01: 14 outer and 9 inner across the short side,
     split to 14.04 / 8.96 so the pairs land on 2.54; 19 mm between the IN and
     OUT rows.
  B  hole centres located in a straight-on photo, scaled by the 16.94 mm body
     measured in the same photo: about 13.08 / 8.00.
  The R53 tree's footprint has 15.24 / 10.16 across and 18.4 between rows,
  which is why its boards did not quite fit.

AtomS3R: the two bottom header rows, 16 mm centre to centre (Matt's calipers),
5 and 4 pins on 2.54 mm, aligned at the Grove end. Where the rows sit along
the body is not measured yet, so this checks the spacing only.
"""

import os
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "docs", "fit-test-1to1.pdf")

PAGE_W, PAGE_H = 215.9, 279.4  # US Letter, mm
HOLE_D = 1.0                    # drawn hole, mm

MP1584_BODY = (22.34, 16.94)    # long x short, measured
MP1584_ROWS = 19.0              # IN row to OUT row, centre to centre (Matt)
# Pattern A is not redrawn from numbers: it is read out of the footprint file,
# so the paper shows exactly what goes on copper, pad names and all.
MP1584_FP = os.path.join(HERE, "..", "footprints", "AtomCarrier.pretty", "MP1584_DSUN_TH.kicad_mod")
MP1584_NAMES = {"1": "IN+", "2": "IN-", "3": "OUT+", "4": "OUT-"}
MP1584_ALT = (13.08, 8.00)      # B: photo estimate, holes only, in case A does not line up

ATOM_BODY = 24.0
ATOM_FP = os.path.join(HERE, "..", "footprints", "AtomCarrier.pretty", "AtomS3R_Header.kicad_mod")
ATOM_NAMES = {"1": "3V3", "2": "G5", "3": "G6", "4": "G7", "5": "G8",
              "6": "G39", "7": "G38", "8": "5V", "9": "GND"}
ATOM_ALT_ROWS = 16.0            # calipers, jaws in the end sockets: the alternative
ATOM_PITCH = 2.54
ATOM_GROVE_EDGE_TO_PIN = 4.28   # same as make_atom_fp.py, from M5Stack's STL


def hole(ax, x, y):
    ax.add_patch(Circle((x, y), HOLE_D / 2, fill=False, lw=0.3, color="black"))
    ax.plot([x - 1.2, x + 1.2], [y, y], lw=0.15, color="black")
    ax.plot([x, x], [y - 1.2, y + 1.2], lw=0.15, color="black")


def footprint_pads(path, names=MP1584_NAMES):
    """[(name, x, y)] from a .kicad_mod, in KiCad's frame (y grows downward)."""
    text = open(path, encoding="utf-8").read()
    pads = re.findall(r'\(pad "(\d+)" thru_hole \w+ \(at ([-\d.]+) ([-\d.]+)', text)
    return [(names[n], float(x), float(y)) for n, x, y in pads]


def mp1584_named(ax, cx, cy, solder_side):
    """The footprint's pads with their names. The top view is the carrier as
    it is drawn; the solder-side view flips it over the long axis, which is
    what the module looks like lying solder side up with IN still on the left."""
    long_, short = MP1584_BODY
    ax.add_patch(Rectangle((cx - long_ / 2, cy - short / 2), long_, short,
                           fill=False, lw=0.3, ls="--", color="gray"))
    for name, x, y in footprint_pads(MP1584_FP):
        # KiCad y grows downward and the page's grows upward, so the top
        # view negates y. The flip over the long axis then cancels it.
        py = y if solder_side else -y
        hole(ax, cx + x, cy + py)
        if abs(abs(y) - max(abs(p[2]) for p in footprint_pads(MP1584_FP))) < 1e-6:
            ax.text(cx + x + (2.0 if x < 0 else -2.0), cy + py, name,
                    ha="left" if x < 0 else "right", va="center", fontsize=5)
    ax.text(cx, cy, "IN  ->  OUT", ha="center", va="center", fontsize=5)
    if solder_side:
        title = "Solder side up: the module's printed labels must sit on these"
    else:
        title = "Carrier top view: module component side up (the footprint)"
    ax.text(cx, cy - short / 2 - 4, title, ha="center", va="top", fontsize=6)


def mp1584(ax, cx, cy, outer, inner, label):
    long_, short = MP1584_BODY
    # Long axis horizontal: IN row on the left, OUT row on the right.
    ax.add_patch(Rectangle((cx - long_ / 2, cy - short / 2), long_, short,
                           fill=False, lw=0.3, ls="--", color="gray"))
    for row_x, row_name in ((-MP1584_ROWS / 2, "IN"), (MP1584_ROWS / 2, "OUT")):
        for y in (-outer / 2, -inner / 2, inner / 2, outer / 2):
            hole(ax, cx + row_x, cy + y)
        ax.text(cx + row_x, cy, row_name, ha="center", va="center", fontsize=5, rotation=90)
    ax.text(cx, cy - short / 2 - 4, label, ha="center", va="top", fontsize=7)
    ax.text(cx, cy - short / 2 - 8,
            f"across {outer:g} / {inner:g} mm, rows {MP1584_ROWS:g} mm, pair pitch {(outer - inner) / 2:g} mm",
            ha="center", va="top", fontsize=5)


def atom_body(ax, cx, cy):
    """The 24 mm body in the footprint's frame: Grove-end pins at KiCad y = +2
    pitches, the Grove edge ATOM_GROVE_EDGE_TO_PIN beyond them, at the bottom
    of the page."""
    grove_y = cy - (2 * ATOM_PITCH + ATOM_GROVE_EDGE_TO_PIN)
    ax.add_patch(Rectangle((cx - ATOM_BODY / 2, grove_y), ATOM_BODY, ATOM_BODY,
                           fill=False, lw=0.3, ls="--", color="gray"))
    ax.text(cx, grove_y - 1.5, "Grove end", ha="center", va="top", fontsize=5)
    return grove_y


def atom_named(ax, cx, cy, face_down):
    """The footprint's pads with their names. Face down flips the Atom over
    the axis pointing at the Grove port, so the Grove end stays at the bottom
    and the rows swap sides: that is the back as the sticker shows it."""
    grove_y = atom_body(ax, cx, cy)
    for name, x, y in footprint_pads(ATOM_FP, ATOM_NAMES):
        px = -x if face_down else x
        hole(ax, cx + px, cy - y)
        ax.text(cx + px + (1.6 if px > 0 else -1.6), cy - y, name,
                ha="left" if px > 0 else "right", va="center", fontsize=5)
    if face_down:
        title = "Face down: names must match its back"
    else:
        title = "Carrier view: screen up (15.24 rows)"
    ax.text(cx, grove_y - 5, title, ha="center", va="top", fontsize=6)


def atom_alt(ax, cx, cy):
    """Holes only, at the calipers' 16.0 mm, in case the footprint does not line up."""
    grove_y = atom_body(ax, cx, cy)
    for x, count in ((-ATOM_ALT_ROWS / 2, 4), (ATOM_ALT_ROWS / 2, 5)):
        for i in range(count):
            hole(ax, cx + x, cy - (2 * ATOM_PITCH - i * ATOM_PITCH))
    ax.text(cx, grove_y - 5, f"Alternative: {ATOM_ALT_ROWS:g} mm rows (calipers)",
            ha="center", va="top", fontsize=6)


def main():
    fig = plt.figure(figsize=(PAGE_W / 25.4, PAGE_H / 25.4))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, PAGE_W)
    ax.set_ylim(0, PAGE_H)
    ax.set_aspect("equal")
    ax.axis("off")

    ax.text(PAGE_W / 2, PAGE_H - 15, "AtomS3R carrier: 1:1 fit test", ha="center", fontsize=12)
    ax.text(PAGE_W / 2, PAGE_H - 22,
            'Print at 100 % ("Actual size"). The bar below must measure 100.0 mm, or nothing on this page means anything.',
            ha="center", fontsize=6)
    bar_y = PAGE_H - 32
    ax.plot([PAGE_W / 2 - 50, PAGE_W / 2 + 50], [bar_y, bar_y], lw=0.6, color="black")
    for x in range(0, 101, 10):
        ax.plot([PAGE_W / 2 - 50 + x] * 2, [bar_y - 1.5, bar_y + 1.5], lw=0.4, color="black")
    ax.text(PAGE_W / 2, bar_y - 4, "100 mm", ha="center", va="top", fontsize=6)

    mp1584_named(ax, PAGE_W / 2 - 50, PAGE_H - 75, solder_side=False)
    mp1584_named(ax, PAGE_W / 2 + 50, PAGE_H - 75, solder_side=True)
    ax.text(PAGE_W / 2, PAGE_H - 100,
            "MP1584 (A, calipers 14.04 / 8.96 across, 19 rows). Holes must line up on both, and on the right "
            "every printed label must land on its own name. A mismatch there is the upside-down fault.",
            ha="center", fontsize=6)
    mp1584(ax, PAGE_W / 2, PAGE_H - 135, *MP1584_ALT, "B: photo estimate (13.08 / 8.00): only if A does not line up")

    atom_named(ax, PAGE_W / 2 - 65, PAGE_H - 195, face_down=False)
    atom_named(ax, PAGE_W / 2, PAGE_H - 195, face_down=True)
    atom_alt(ax, PAGE_W / 2 + 65, PAGE_H - 195)
    ax.text(PAGE_W / 2, PAGE_H - 230,
            "AtomS3R: rows and body from M5Stack's AtomS3R.stl. The sockets must line up on the left two, and on the "
            "middle one every name must match the back of the unit.",
            ha="center", fontsize=6)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    fig.savefig(OUT)
    print("wrote", os.path.normpath(OUT))


if __name__ == "__main__":
    main()
