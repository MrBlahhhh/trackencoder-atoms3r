"""Emit the D-SUN MP1584EN buck-module land pattern, measured, the right way up.

    python gen/make_mp1584_fp.py   ->  footprints/AtomCarrier.pretty/MP1584_DSUN_TH.kicad_mod

Replaces the copy from the R53 tree, which got two things wrong:

  * Geometry. Its 18.4 mm between the IN and OUT rows was scaled off a photo,
    and its 15.24 / 10.16 across the short side assumed the module sat on a
    0.1" grid. Real modules did not quite drop on.
  * Polarity. It placed IN+ top-left and IN- bottom-left "viewed from top",
    which is the module's printed silk as read on its SOLDER side. The module
    sits component side up, so seen from the top it is mirrored: every pad
    swapped + for -. Those boards only worked with the module upside down.

Measured 2026-10-01 (Matt's calipers):
  body 22.34 x 16.94 mm
  IN row to OUT row, hole centres: 19.0 mm
  across the short side, hole centres: 14 outer / 9 inner, read; drawn
    14.04 / 8.96 so each pair sits on 2.54 mm (Matt: the pairs are 0.1")

The module's own markings, from photos of the part:
  solder side, IN on the left:    IN+ top-left,  IN- bottom-left,
                                  OUT+ top-right, OUT- bottom-right
  component side, IN on the left: IN- top-left,  IN+ bottom-left,
                                  OUT- top-right, OUT+ bottom-right
  The component side carries a (+) and (-) beside the OUT pairs, at the
  inductor end, in the positions the second line predicts.

This footprint is the component-side view, because that is the view from
the top of the carrier. Print gen/make_fit_test.py's sheet at 1:1 and lay a
module on it, solder side up, before this goes near an order: its printed
IN+ / IN- / OUT+ / OUT- must land on the same names in the solder-side panel.

Pad numbering, both holes of a pair on the same number so the netlist puts
them on one net:
  1 IN+    2 IN-    3 OUT+    4 OUT-
"""

import os

BODY_L = 22.34        # IN end to OUT end, mm (measured)
BODY_W = 16.94        # across, mm (measured)
ROW_PITCH = 19.0      # IN hole row to OUT hole row, centres (measured)
ACROSS_OUTER = 14.04  # outer holes across the short side, centres (14.0 read)
ACROSS_INNER = 8.96   # inner holes across the short side, centres (9.0 read)
PAD_D = 1.8           # copper; leaves 0.74 mm between a pair's pads
DRILL = 1.0           # takes a 0.64 mm square header pin (0.9 mm across corners)
COURTYARD_BODY = 0.25
LIB = "footprints/AtomCarrier.pretty"

# Seen from the top with IN on the left (KiCad y grows downward): the minus
# pads are on the top row, the plus pads on the bottom row, at both ends.
PADS = (
    (1, "IN+", -1, +1),
    (2, "IN-", -1, -1),
    (3, "OUT+", +1, +1),
    (4, "OUT-", +1, -1),
)


def pad_positions():
    """[(number, name, x, y)] for every hole, both holes of each pair."""
    out = []
    for num, name, side, sign in PADS:
        x = side * ROW_PITCH / 2.0
        for across in (ACROSS_OUTER, ACROSS_INNER):
            out.append((num, name, x, sign * across / 2.0))
    return out


def emit():
    hx, hy = BODY_L / 2.0, BODY_W / 2.0
    out = [
        '(footprint "MP1584_DSUN_TH"',
        '  (version 20240108) (generator "make_mp1584_fp") (layer "F.Cu")',
        '  (descr "D-SUN MP1584EN buck module, component side up: 22.34x16.94 mm, '
        'rows 19.0 mm, holes 14.04/8.96 across on 2.54 pairs, measured 2026-10-01")',
        '  (tags "mp1584 d-sun buck module through-hole")',
        '  (attr through_hole)',
    ]
    for num, _name, x, y in pad_positions():
        out.append(
            '  (pad "%d" thru_hole circle (at %.3f %.3f) (size %.3f %.3f) '
            '(drill %.2f) (layers "*.Cu" "*.Mask"))' % (num, x, y, PAD_D, PAD_D, DRILL))

    # Body outline on silk, and a + / - outside it at every pair, where they
    # stay visible with the module fitted and can be checked against the
    # module's own (+) / (-) at its OUT end.
    for ax, ay, bx, by in ((-hx, -hy, hx, -hy), (hx, -hy, hx, hy),
                           (hx, hy, -hx, hy), (-hx, hy, -hx, -hy)):
        out.append('  (fp_line (start %.3f %.3f) (end %.3f %.3f) '
                   '(stroke (width 0.12) (type solid)) (layer "F.SilkS"))' % (ax, ay, bx, by))
    for _num, name, side, sign in PADS:
        mark = "+" if name.endswith("+") else "-"
        x = side * (hx + 1.0)
        y = sign * (ACROSS_OUTER + ACROSS_INNER) / 4.0
        out.append('  (fp_text user "%s" (at %.3f %.3f) (layer "F.SilkS") '
                   '(effects (font (size 1.2 1.2) (thickness 0.2))))' % (mark, x, y))
    # IN and OUT inside the outline, and an arrow along the power flow, below
    # the centre where tidy_silk.py prints the reference.
    out.append('  (fp_text user "IN" (at %.3f 0) (layer "F.SilkS") '
               '(effects (font (size 0.8 0.8) (thickness 0.12))))' % (-ROW_PITCH / 2.0))
    out.append('  (fp_text user "OUT" (at %.3f 0) (layer "F.SilkS") '
               '(effects (font (size 0.8 0.8) (thickness 0.12))))' % (ROW_PITCH / 2.0))
    out.append('  (fp_line (start -4 2.5) (end 4 2.5) (stroke (width 0.15) (type solid)) (layer "F.SilkS"))')
    out.append('  (fp_line (start 4 2.5) (end 2.8 1.7) (stroke (width 0.15) (type solid)) (layer "F.SilkS"))')
    out.append('  (fp_line (start 4 2.5) (end 2.8 3.3) (stroke (width 0.15) (type solid)) (layer "F.SilkS"))')

    # Pad names on the fab layer: the assembly drawing reads them, the
    # silkscreen does not need them under a module that covers them.
    for num, name, x, y in pad_positions():
        if abs(abs(y) - ACROSS_OUTER / 2.0) < 1e-6:
            ty = y + (1.6 if y < 0 else -1.6)
            out.append('  (fp_text user "%s" (at %.3f %.3f) (layer "F.Fab") '
                       '(effects (font (size 0.6 0.6) (thickness 0.09))))' % (name, x + (2.2 if x < 0 else -2.2), ty))

    # The courtyard is the body: nothing goes under the module.
    cx, cy = hx + COURTYARD_BODY, hy + COURTYARD_BODY
    for ax, ay, bx, by in ((-cx, -cy, cx, -cy), (cx, -cy, cx, cy),
                           (cx, cy, -cx, cy), (-cx, cy, -cx, -cy)):
        out.append('  (fp_line (start %.3f %.3f) (end %.3f %.3f) '
                   '(stroke (width 0.05) (type solid)) (layer "F.CrtYd"))' % (ax, ay, bx, by))
    out.append('  (fp_text reference "REF**" (at 0 %.2f) (layer "F.SilkS") '
               '(effects (font (size 1 1) (thickness 0.15))))' % (-cy - 1.4))
    out.append('  (fp_text value "MP1584 buck" (at 0 %.2f) (layer "F.Fab") '
               '(effects (font (size 1 1) (thickness 0.15))))' % (cy + 1.4))
    # No 3D model yet: the R53 tree's box model puts the inductor at the IN
    # end, and the photos put it at the OUT end. make_models.py first.
    out.append(')')
    return "\n".join(out) + "\n"


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    d = os.path.join(here, LIB)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "MP1584_DSUN_TH.kicad_mod")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(emit())
    print("wrote", path)
    for num, name, x, y in pad_positions():
        print(f"  pad {num} {name:4s} at ({x:6.2f}, {y:6.2f})")


if __name__ == "__main__":
    main()
