"""Emit the AtomS3R header land pattern: the carrier's male pins under the Atom.

    python gen/make_atom_fp.py   ->  footprints/AtomCarrier.pretty/AtomS3R_Header.kicad_mod

The Atom's bottom has two rows of female sockets on 2.54 mm. The carrier gets
a 1x5 and a 1x4 male header in these pads and the Atom plugs on top of them,
screen up.

Pin order, read off the part (Matt, 2026-10-01), screen up, Grove port toward
you, which is the carrier's top view with the Grove end at the bottom:

  right row, 5 pins, far end to Grove end:  3V3  G5  G6  G7  G8
  left row,  4 pins, far end to Grove end:  G39  G38  5V  GND
  both rows end level at the Grove end, so G8 faces GND

M5Stack's pin map (C126_PinMap_01.jpg) draws the BACK of the unit and shows
the 5-pin row on the left. That is the same part seen from the other side;
this file is the screen-up view, because that is the view from the top of
the carrier. Getting this backwards is the shift-light board's +5V-on-IO5
fault and the MP1584's upside-down one, so the fit test prints both views.

Row spacing and position on the body come from M5Stack's own shell model
(M5_Hardware/Products/C126_AtomS3R/Structures/AtomS3R.stl). Its bottom face
has a slot per row, 2.95 mm wide: 11.07 mm long for the 4-pin row and 13.61
for the 5-pin, both starting 2.56 mm from the Grove-end edge, centred across
the body, slot centres 15.15 mm apart. That puts the Grove-end pins 4.28 mm
from the Grove edge and the rows on 15.24 mm (0.6"), the nearest grid value.

Calipers read 15.97 with the jaws in the end socket of each row. That spans
the far walls of two socket openings, so it is the centre distance plus about
one opening; 16.0 would not clear M5Stack's slot edges. The fit test prints
16.0 beside this footprint as the alternative.

Pads, numbered round the part:
  1 3V3   2 G5   3 G6   4 G7   5 G8      (right row)
  6 G39   7 G38  8 5V   9 GND           (left row)
"""

import os

ROW_SPACING = 15.24  # left row to right row, centres (M5Stack STL slots: 15.15)
PITCH = 2.54
PAD_D = 1.7
DRILL = 1.0
BODY = 24.0          # AtomS3R is 24 x 24 mm
CORNER_R = 2.5       # body corner radius, off the STL's bottom face
GROVE_EDGE_TO_PIN = 4.28  # Grove-end edge of the body to the G8 / GND pin centres (STL)
LIB = "footprints/AtomCarrier.pretty"

# (number, name, x, y) in KiCad's frame, y growing toward the Grove end. The
# Grove-end pins (G8, GND) are at y = +2 pitches so the origin sits mid-row.
RIGHT = ("3V3", "G5", "G6", "G7", "G8")
LEFT = ("G39", "G38", "5V", "GND")


def pins():
    out = []
    near = 2 * PITCH
    for i, name in enumerate(RIGHT):
        out.append((i + 1, name, ROW_SPACING / 2.0, near - (len(RIGHT) - 1 - i) * PITCH))
    for i, name in enumerate(LEFT):
        out.append((len(RIGHT) + i + 1, name, -ROW_SPACING / 2.0, near - (len(LEFT) - 1 - i) * PITCH))
    return out


def rect(layer, x0, y0, x1, y1, width):
    corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    return ['  (fp_line (start %.3f %.3f) (end %.3f %.3f) (stroke (width %.2f) (type solid)) (layer "%s"))'
            % (a[0], a[1], b[0], b[1], width, layer)
            for a, b in zip(corners, corners[1:] + corners[:1])]


def rounded_rect(layer, x0, y0, x1, y1, r, width):
    """The body as it is: square corners would print past the board's own
    rounded corner where the Atom sits in it."""
    stroke = '(stroke (width %.2f) (type solid)) (layer "%s")' % (width, layer)
    out = []
    for ax, ay, bx, by in ((x0 + r, y0, x1 - r, y0), (x1, y0 + r, x1, y1 - r),
                           (x1 - r, y1, x0 + r, y1), (x0, y1 - r, x0, y0 + r)):
        out.append('  (fp_line (start %.3f %.3f) (end %.3f %.3f) %s)' % (ax, ay, bx, by, stroke))
    k = r * (1 - 0.5 ** 0.5)       # 45-degree point of a corner arc, in from the corner
    for (sx, sy), (mx, my), (ex, ey) in (
            ((x0, y0 + r), (x0 + k, y0 + k), (x0 + r, y0)),
            ((x1 - r, y0), (x1 - k, y0 + k), (x1, y0 + r)),
            ((x1, y1 - r), (x1 - k, y1 - k), (x1 - r, y1)),
            ((x0 + r, y1), (x0 + k, y1 - k), (x0, y1 - r))):
        out.append('  (fp_arc (start %.3f %.3f) (mid %.3f %.3f) (end %.3f %.3f) %s)'
                   % (sx, sy, mx, my, ex, ey, stroke))
    return out


def emit():
    out = [
        '(footprint "AtomS3R_Header"',
        '  (version 20240108) (generator "make_atom_fp") (layer "F.Cu")',
        '  (descr "M5Stack AtomS3R bottom headers, screen-up view: 1x5 (3V3 G5-G8) right, '
        '1x4 (G39 G38 5V GND) left, rows 15.24 mm apart, 2.54 pitch, from M5Stack AtomS3R.stl")',
        '  (tags "m5stack atom atoms3r header socket")',
        '  (attr through_hole)',
    ]
    for num, name, x, y in pins():
        shape = "rect" if num == 1 else "circle"
        out.append('  (pad "%d" thru_hole %s (at %.3f %.3f) (size %.2f %.2f) (drill %.2f) '
                   '(layers "*.Cu" "*.Mask"))' % (num, shape, x, y, PAD_D, PAD_D, DRILL))
        # Names outside the rows, on silk: with the Atom unplugged they are
        # the probe points for every signal on the board.
        tx = x + (1.4 if x > 0 else -1.4)
        out.append('  (fp_text user "%s" (at %.3f %.3f) (layer "F.SilkS") '
                   '(effects (font (size 0.8 0.8) (thickness 0.12)) (justify %s)))'
                   % (name, tx, y, "left" if x > 0 else "right"))
    # The body, from the STL: centred across, Grove edge GROVE_EDGE_TO_PIN
    # beyond the Grove-end pins. Silk shows where the Atom lands; the
    # courtyard keeps every other part out from under it.
    h = BODY / 2.0
    grove_y = 2 * PITCH + GROVE_EDGE_TO_PIN
    top_y = grove_y - BODY
    out += rounded_rect("F.SilkS", -h, top_y, h, grove_y, CORNER_R, 0.12)
    out += rect("F.CrtYd", -h - 0.25, top_y - 0.25, h + 0.25, grove_y + 0.25, 0.05)
    out.append('  (fp_text user "GROVE END" (at 0 %.2f) (layer "F.SilkS") '
               '(effects (font (size 0.8 0.8) (thickness 0.12))))' % (grove_y + 1.2))
    out.append('  (fp_text reference "REF**" (at 0 %.2f) (layer "F.SilkS") '
               '(effects (font (size 1 1) (thickness 0.15))))' % (top_y - 1.4))
    out.append('  (fp_text value "AtomS3R" (at 0 %.2f) (layer "F.Fab") '
               '(effects (font (size 1 1) (thickness 0.15))))' % (grove_y + 1.4))
    out.append(')')
    return "\n".join(out) + "\n"


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    d = os.path.join(here, LIB)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "AtomS3R_Header.kicad_mod")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(emit())
    print("wrote", path)
    for num, name, x, y in pins():
        print(f"  pad {num} {name:4s} at ({x:6.2f}, {y:6.2f})")


if __name__ == "__main__":
    main()
