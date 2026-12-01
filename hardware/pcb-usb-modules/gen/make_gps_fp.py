"""Emit the MAX-M10S socket: a 1x5 female header, and the GPS board's outline.

    python gen/make_gps_fp.py   ->  footprints/AtomCarrier.pretty/MAX-M10S_Socket.kicad_mod

The GOOUUU MAX-M10S board (13.37 x 15.62 mm, Matt's calipers 2026-10-01)
ships with a straight 1x5 2.54 mm header, printed V G T R P with V on the
square pad. It plugs into a stock-pitch female socket, so the pads are the
standard ones; what this footprint adds is where the board goes.

It sits MODULE SIDE DOWN (decided 2026-10-01: the u.FL has to face up so the
antenna pigtail clips on). Seen from the top of the carrier it then looks like
the photo of its back: header along the top edge, V at the left end, the board
running down 14.1 mm from the header row, the u.FL near the far right corner.

Header row 1.5 mm in from the board's near edge and V about 1.4 mm from its
left edge, read off photos with the 13.37 mm width as the scale (two photos
disagreed by 0.3 mm). That only places the outline, which is for clearance:
the board stands on the socket's 8.5 mm plus the header's 2.5 mm spacer, so
low parts under it are fine and the courtyard is the socket alone.
"""

import os

PITCH = 2.54
PINS = ("V", "G", "T", "R", "P")
PAD_D = 1.7
DRILL = 1.0
BOARD_W = 13.37        # along the header row (measured)
BOARD_H = 15.62        # away from it (measured)
ROW_IN = 1.5           # header row centre to the board's near edge (photo)
V_FROM_LEFT = 1.4      # V centre to the board's left edge (photo)
UFL = (9.44, 12.68)    # u.FL centre from V, x right, y away from the row (photo)
LIB = "footprints/AtomCarrier.pretty"


def line(layer, x0, y0, x1, y1, width):
    return ('  (fp_line (start %.3f %.3f) (end %.3f %.3f) (stroke (width %.2f) (type solid)) '
            '(layer "%s"))' % (x0, y0, x1, y1, width, layer))


def rect(layer, x0, y0, x1, y1, width):
    corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    return [line(layer, a[0], a[1], b[0], b[1], width)
            for a, b in zip(corners, corners[1:] + corners[:1])]


def emit():
    out = [
        '(footprint "MAX-M10S_Socket"',
        '  (version 20240108) (generator "make_gps_fp") (layer "F.Cu")',
        '  (descr "1x5 2.54 mm female socket for the GOOUUU MAX-M10S board, V G T R P, '
        'board outline module-side-down, 13.37 x 15.62 mm")',
        '  (tags "gps max-m10s u-blox socket")',
        '  (attr through_hole)',
    ]
    for i, name in enumerate(PINS):
        x = i * PITCH
        shape = "rect" if i == 0 else "circle"
        out.append('  (pad "%d" thru_hole %s (at %.3f 0) (size %.2f %.2f) (drill %.2f) '
                   '(layers "*.Cu" "*.Mask"))' % (i + 1, shape, x, PAD_D, PAD_D, DRILL))
        # The board's own letters, above the row and outside its outline, so
        # they read with the GPS plugged in.
        out.append('  (fp_text user "%s" (at %.3f -2.6) (layer "F.SilkS") '
                   '(effects (font (size 0.9 0.9) (thickness 0.14))))' % (name, x))

    x0, x1 = -V_FROM_LEFT, BOARD_W - V_FROM_LEFT
    y0, y1 = -ROW_IN, BOARD_H - ROW_IN
    out += rect("F.SilkS", x0, y0, x1, y1, 0.12)
    out += rect("F.Fab", x0, y0, x1, y1, 0.1)
    ux, uy = UFL
    out.append('  (fp_circle (center %.3f %.3f) (end %.3f %.3f) (stroke (width 0.12) (type solid)) '
               '(layer "F.SilkS"))' % (ux, uy, ux + 1.3, uy))
    out.append('  (fp_text user "u.FL" (at %.3f %.3f) (layer "F.SilkS") '
               '(effects (font (size 0.8 0.8) (thickness 0.12))))' % (ux - 3.6, uy))
    # Near the far end, by the u.FL, so the middle of the outline stays free
    # for the GPS's own bypass caps under the board.
    # On F.Fab since rev B of the USB carrier: parts stand under the GPS
    # board there, and silk across their pads is clipped at the fab. The
    # u.FL circle and the V G T R P letters still say which way round.
    out.append('  (fp_text user "module side down" (at %.3f %.3f) (layer "F.Fab") '
               '(effects (font (size 0.8 0.8) (thickness 0.12))))' % ((x0 + x1) / 2, y1 - 5.0))

    # Courtyard: the socket body only. The GPS board stands about 11 mm up.
    out += rect("F.CrtYd", -1.27 - 0.5, -1.27 - 0.5, 4 * PITCH + 1.27 + 0.5, 1.27 + 0.5, 0.05)
    out += rect("F.SilkS", -1.27, -1.27, 4 * PITCH + 1.27, 1.27, 0.12)
    out.append('  (fp_text reference "REF**" (at %.2f %.2f) (layer "F.SilkS") '
               '(effects (font (size 1 1) (thickness 0.15))))' % (x1 + 2.5, 0))
    out.append('  (fp_text value "MAX-M10S" (at %.2f %.2f) (layer "F.Fab") '
               '(effects (font (size 1 1) (thickness 0.15))))' % ((x0 + x1) / 2, y1 + 1.4))
    out.append(')')
    return "\n".join(out) + "\n"


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    d = os.path.join(here, LIB)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "MAX-M10S_Socket.kicad_mod")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(emit())
    print("wrote", path)


if __name__ == "__main__":
    main()
