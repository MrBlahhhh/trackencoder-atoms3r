"""Emit the two land patterns the XIAO ESP32-S3 solders flat onto.

Rev A stood the XIAO in a pair of 1x7 sockets. Rev B solders it down: a
socketed module is 8.5 mm of lever arm on fourteen sprung contacts, in a
footwell, and the sockets were the one thing on the board whose job was
to let go. The XIAO is castellated along both edges for exactly this.

The schematic keeps its two Conn_01x07 parts, one per edge, so nothing
about the netlist, the pin tables or the checks that read them changes.
What changes is the footprint under each: a row of seven plated holes on
the module's own hole centres, each in an oblong pad whose copper runs
OUTWARD past the module edge, so an iron can be run down the outside and
each fillet watched as it forms. The hole is set off-centre in the pad for
that reason -- 0.8 mm of the 3.6 mm oval is inboard, under the module,
and 2.8 mm is outboard, which leaves 1.3 mm of bare copper past the edge.
A hole rather than an SMD land because some XIAO clones ship with plain
through-holes set in from the edge, and a hole on the centres works for
either kind.

Two footprints, mirror images, because "outward" is -X for the left row
and +X for the right. Pin 1 is at the origin and the row runs +Y, the
same convention as the PinSocket_1x07 these replace, so the placement
arithmetic in generate_pcb.py is unchanged.

Geometry: row pitch 15.24 mm and body 17.79 x 21.145 mm come from Seeed's
own KiCad file for the module (see generate_pcb.py); the pad centres are
1.27 mm in from each long edge. Print at 1:1 and drop a module on it
before ordering.

    python gen/make_xiao_fp.py
"""

import os

PITCH = 2.54
PINS = 7
PAD_L = 3.6         # oblong, across the row: hole inboard, copper outward
PAD_W = 1.6         # along the row, leaves 0.94 mm between neighbours
DRILL = 1.0
OFFSET = 0.8        # hole this far inboard of the pad centre
LIB = "footprints/R53.pretty"


def emit(name, outward):
    """outward: -1 for the left row (copper runs to -X), +1 for the right."""
    out = [
        '(footprint "%s"' % name,
        '  (version 20240108) (generator "make_xiao_fp") (layer "F.Cu")',
        '  (descr "One edge of a Seeed XIAO, soldered flat: 7 plated holes '
        'on 2.54 mm in oblong pads running %s past the module edge")'
        % ("left" if outward < 0 else "right"),
        '  (tags "xiao esp32s3 castellated soldered")',
        '  (attr through_hole)',
    ]
    for i in range(PINS):
        y = i * PITCH
        # The pad is centred OFFSET outboard of the hole, so the drill
        # offset (which is hole-relative-to-pad) points inboard.
        out.append(
            '  (pad "%d" thru_hole oval (at %.3f %.3f) (size %.3f %.3f) '
            '(drill %.2f (offset %.3f 0)) (layers "*.Cu" "*.Mask"))'
            % (i + 1, outward * OFFSET, y, PAD_L, PAD_W, DRILL,
               -outward * OFFSET)
        )
    # A pin-1 tick on the outboard side.
    tx = outward * (OFFSET + PAD_L / 2.0 + 0.6)
    out.append('  (fp_circle (center %.3f 0) (end %.3f 0) '
               '(stroke (width 0.12) (type solid)) (fill none) '
               '(layer "F.SilkS"))' % (tx, tx + 0.3))
    # Courtyard around the pads. The module body is drawn at board level
    # by generate_pcb.py, which knows where both rows are.
    x0, x1 = sorted((outward * (OFFSET - PAD_L / 2.0) - 0.25,
                     outward * (OFFSET + PAD_L / 2.0) + 0.25))
    y0, y1 = -PAD_W / 2.0 - 0.25, (PINS - 1) * PITCH + PAD_W / 2.0 + 0.25
    for ax, ay, bx, by in ((x0, y0, x1, y0), (x1, y0, x1, y1),
                           (x1, y1, x0, y1), (x0, y1, x0, y0)):
        out.append('  (fp_line (start %.3f %.3f) (end %.3f %.3f) '
                   '(stroke (width 0.05) (type solid)) (layer "F.CrtYd"))'
                   % (ax, ay, bx, by))
    out.append('  (fp_text reference "REF**" (at 0 %.2f) (layer "F.SilkS") '
               '(effects (font (size 1 1) (thickness 0.15))))' % (y0 - 1.2))
    out.append('  (fp_text value "%s" (at 0 %.2f) (layer "F.Fab") '
               '(effects (font (size 1 1) (thickness 0.15))))'
               % (name, y1 + 1.2))
    if outward < 0:
        # Seeed's own STEP (wiki.seeedstudio.com, seeed-studio-xiao-esp32s3-
        # 3d_model.zip) rides on the LEFT row only. It arrives standing on
        # its edge with the USB at +X; this rotation lays it flat with the
        # USB at the pin-1 end, and the offset walks its origin to the
        # module centre. Fitted by render against the pad rows, 2026-09-03.
        out.append('  (model "${KIPRJMOD}/footprints/R53.3dshapes/XIAO_ESP32S3.step" '
                   '(offset (xyz 14.3 -9.0 0)) (scale (xyz 1 1 1)) '
                   '(rotate (xyz -90 0 -90)))')
    out.append(')')
    return "\n".join(out) + "\n"


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    d = os.path.join(here, LIB)
    os.makedirs(d, exist_ok=True)
    for name, outward in (("XIAO_ROW_L", -1), ("XIAO_ROW_R", +1)):
        path = os.path.join(d, name + ".kicad_mod")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(emit(name, outward))
        print("wrote", path)
    print("  %d holes per row at %.2f mm, drill %.1f, copper %.1f mm past "
          "the hole centre outboard" % (PINS, PITCH, DRILL,
                                        OFFSET + PAD_L / 2.0))


if __name__ == "__main__":
    main()
