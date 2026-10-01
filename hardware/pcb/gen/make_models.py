"""Emit box-built VRML models for the modules KiCad has no model for.

Two parts on these carriers have no published model: the D-SUN MP1584
buck and the 6-pin microSD breakout. Without one each renders as a silk
outline round some holes, and a render whose biggest parts are missing is
a render nobody can check a clearance on. So this draws each as a handful
of boxes -- PCB, inductor, pot, card cage -- from the measured dimensions
the footprints use, in the colours the real parts are.

The two ESP32 modules use real STEP models instead: Seeed's own for the
XIAO ESP32-S3 (their wiki's 3D-model zip) and Ulf Hille's GrabCAD model of
the ESP32-C3 SuperMini. The footprint generators carry their placement.

Not STEP, and not pretty up close. Good enough that a plug corridor, a
module overhang or a part under a module shows up in a picture.

VRML units are 0.1 inch, KiCad's convention, so every figure is mm / 2.54,
and model Y is the NEGATIVE of footprint Y. Each model is drawn in the
frame of the footprint that carries it (see the notes per model).

    python gen/make_models.py
"""

import os

LIB = "footprints/R53.3dshapes"

GREEN_PCB = (0.10, 0.35, 0.18)
BLUE_PCB = (0.12, 0.25, 0.55)
METAL = (0.78, 0.79, 0.81)
CHIP = (0.10, 0.10, 0.10)
FERRITE = (0.26, 0.26, 0.28)
CERAMIC = (0.60, 0.48, 0.36)


def box(cx, cy, w, d, z0, z1, rgb):
    """A block centred at (cx, cy) mm in the footprint frame, w across X,
    d across Y, from z0 to z1 mm above the board."""
    s = 1 / 2.54
    x0, x1 = (cx - w / 2) * s, (cx + w / 2) * s
    # footprint +Y is model -Y
    ya, yb = -(cy + d / 2) * s, -(cy - d / 2) * s
    za, zb = z0 * s, z1 * s
    pts = [(x0, ya, za), (x1, ya, za), (x1, yb, za), (x0, yb, za),
           (x0, ya, zb), (x1, ya, zb), (x1, yb, zb), (x0, yb, zb)]
    faces = "0 3 2 1 -1  4 5 6 7 -1  0 1 5 4 -1  1 2 6 5 -1  2 3 7 6 -1  3 0 4 7 -1"
    spec = tuple(min(1.0, c + 0.25) for c in rgb)
    return ("Shape {\n  appearance Appearance { material Material {"
            " diffuseColor %.2f %.2f %.2f specularColor %.2f %.2f %.2f"
            " shininess 0.3 } }\n  geometry IndexedFaceSet {\n"
            "    coord Coordinate { point [ %s ] }\n"
            "    coordIndex [ %s ]\n  }\n}\n"
            % (rgb + spec + (", ".join("%.4f %.4f %.4f" % p for p in pts),
                             faces)))


def vrml(comment, shapes):
    return "#VRML V2.0 utf8\n# " + comment.replace("\n", "\n# ") + "\n\n" + "".join(shapes)


def mp1584():
    """D-SUN MP1584EN. Frame: footprint centre, IN pairs at -X. Measured
    22.34 x 16.94 mm; inductor left, MP1584 SOIC-8 right, pot at OUT."""
    w, l = 22.34, 16.94
    return vrml("D-SUN MP1584EN buck, measured 2026-09-03: %.2f x %.2f mm, "
                "4R7 inductor, SOIC-8, trim pot." % (w, l), [
        box(0, 0, w, l, 0, 1.0, GREEN_PCB),
        box(-3.2, 0.8, 7.0, 7.0, 1.0, 5.0, FERRITE),      # 4R7
        box(4.6, 0.0, 4.9, 3.9, 1.0, 2.5, CHIP),          # MP1584EN
        box(7.6, 4.6, 3.8, 3.6, 1.0, 3.6, CHIP),          # trim pot
        box(7.9, 4.6, 1.2, 1.2, 3.6, 3.8, METAL),         # its screw
        box(-1.5, -5.5, 2.0, 1.25, 1.0, 1.9, CERAMIC),    # input cap
        box(3.5, -5.5, 2.0, 1.25, 1.0, 1.9, CERAMIC),     # output cap
        box(5.2, -3.0, 2.5, 1.5, 1.0, 2.1, CHIP),         # diode
        box(-7.5, -5.5, 1.6, 0.8, 1.0, 1.5, CERAMIC),     # 0603
    ])


def sdmod():
    """6-pin microSD breakout lying FLAT on the carrier (rev C). Frame: the
    SDMOD footprint, pin 1 at the origin, pins +Y, body +X toward the board
    edge: PCB x 0..18, y -2.65..15.35, card cage to x 20."""
    return vrml("microSD SPI breakout, 18 x 18 mm PCB, lying flat on the carrier "
                "with the card cage over the board edge. Rev A stood it 8.5 mm "
                "up on a socket; this is the rev C pin-soldered version.", [
        box(9.0, 6.35, 18.0, 18.0, 0, 1.0, BLUE_PCB),
        box(13.0, 6.35, 14.0, 15.5, 1.0, 3.0, METAL),     # card cage
        box(2.6, 2.0, 1.6, 0.8, 1.0, 1.5, CHIP),          # pull-ups
        box(2.6, 4.5, 1.6, 0.8, 1.0, 1.5, CHIP),
        box(2.6, 7.0, 1.6, 0.8, 1.0, 1.5, CHIP),
        box(2.6, 9.5, 1.6, 0.8, 1.0, 1.5, CERAMIC),
    ])


MODELS = {
    "MP1584_DSUN.wrl": mp1584,
    "SDMOD.wrl": sdmod,
}


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    d = os.path.join(here, LIB)
    os.makedirs(d, exist_ok=True)
    for name, fn in MODELS.items():
        path = os.path.join(d, name)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(fn())
        print("wrote", path)


if __name__ == "__main__":
    main()
