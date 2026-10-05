"""Emit VRML models for the parts on this carrier that KiCad has no model for.

Without them the biggest things on the board, the AtomS3R, the MP1584, the
GPS on its socket and both screw terminals, render as silk outlines round
some holes, and the STL a housing is drawn from has holes where they stand.

- AtomS3R: M5Stack's own shell mesh (M5_Hardware, Products/C126_AtomS3R/
  Structures/AtomS3R.stl, MIT licence), vendored in AtomCarrier.3dshapes/src.
  The file holds the assembled shell (x 0..24) and its loose parts laid out
  beside it; only the shell is used. Its bottom face carries the two header
  slots 15.15 mm apart starting 2.56 mm from the Grove edge, which is how it
  is oriented here: the long 5-pin slot lands on the footprint's +7.62 mm
  row and the slot centre on the rows' centre, no mirroring needed.
- MP1584, GPS and terminals: boxes from the measured sizes the footprints
  use. Not pretty up close; right where a clearance or an opening is decided.

Heights above the carrier: the Atom stands on 2.5 mm header plastic; the
MP1584 lies flat, component side up, as rev D boards fit it; the GPS sits on a 8.5 mm female socket plus its own 2.5 mm header,
module side down; an XY308-2.54 is 8.5 mm tall (Xinya, JLC C557685).

VRML units are 0.1 inch, KiCad's convention, so every figure is mm / 2.54,
and model Y is the NEGATIVE of footprint Y.

    python gen/make_models.py
"""

import os
import struct

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(HERE, "footprints", "AtomCarrier.3dshapes")
ATOM_STL = os.path.join(LIB, "src", "AtomS3R.stl")

GREEN_PCB = (0.10, 0.35, 0.18)
BLUE_PCB = (0.12, 0.25, 0.55)
METAL = (0.78, 0.79, 0.81)
GOLD = (0.83, 0.69, 0.22)
CHIP = (0.10, 0.10, 0.10)
FERRITE = (0.26, 0.26, 0.28)
CERAMIC = (0.60, 0.48, 0.36)
TERMINAL_BLUE = (0.16, 0.36, 0.72)
ATOM_GREY = (0.20, 0.20, 0.22)

HEADER_PLASTIC = 2.5   # mm, a 2.54 mm male header's spacer
SOCKET_HIGH = 8.5      # mm, a 2.54 mm female socket's body
XY308_HIGH = 8.5       # mm


def material(rgb):
    spec = tuple(min(1.0, c + 0.25) for c in rgb)
    return ("appearance Appearance { material Material {"
            " diffuseColor %.2f %.2f %.2f specularColor %.2f %.2f %.2f"
            " shininess 0.3 } }" % (rgb + spec))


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
    return ("Shape {\n  %s\n  geometry IndexedFaceSet {\n"
            "    coord Coordinate { point [ %s ] }\n"
            "    coordIndex [ %s ]\n  }\n}\n"
            % (material(rgb), ", ".join("%.4f %.4f %.4f" % p for p in pts), faces))


def rect(x0, x1, y0, y1, z0, z1, rgb):
    """box() from edges rather than a centre, footprint frame."""
    return box((x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0, z0, z1, rgb)


def vrml(comment, shapes):
    return "#VRML V2.0 utf8\n# " + comment.replace("\n", "\n# ") + "\n\n" + "".join(shapes)


def mp1584():
    """D-SUN MP1584EN, component side up and flat on the carrier, the same
    model as the R53 K-line carrier's rev D (its 4c43cc3). Frame: the
    footprint's centre, IN pairs at -X, OUT at +X, OUT- / IN- at -Y. Measured
    22.34 x 16.94 mm; parts placed off r53-shiftlight-pcb's
    fab/u1-module-front.jpg: the 4R7 inductor at the OUT end, the MP1584EN and
    the SS34 toward IN, a ceramic between each end's hole pairs. Fixed-output,
    so no trim pot."""
    w, l = 22.34, 16.94
    return vrml("D-SUN MP1584EN buck, fixed output, measured 2026-09-03, parts "
                "placed from a photo 2026-10-05: %.2f x %.2f mm, 4R7 inductor at "
                "OUT, SOIC-8 and SS34 toward IN." % (w, l), [
        box(0, 0, w, l, 0, 1.0, GREEN_PCB),
        box(3.2, -2.3, 7.5, 7.7, 1.0, 5.0, FERRITE),      # 4R7
        box(-3.45, -0.1, 5.0, 4.0, 1.0, 2.5, CHIP),       # MP1584EN
        box(-3.45, -0.1, 4.0, 6.2, 1.0, 1.4, METAL),      # its leads
        box(-4.25, -6.2, 6.0, 2.7, 1.0, 3.3, CHIP),       # SS34
        box(9.45, -0.55, 1.9, 4.7, 1.0, 2.6, CERAMIC),    # output cap
        box(-9.5, 0.0, 1.9, 4.7, 1.0, 2.6, CERAMIC),      # input cap
    ])


def xy308(pins):
    """Xinya XY308-2.54 screw terminal. Frame: KiCad's footprint, pin 1 at the
    origin, pins along +X, body x -1.52..(n-1)*2.54+1.52, y -3.10..3.40 (its
    F.Fab), wire entries on the +Y face, screws on top."""
    x0, x1 = -1.52, (pins - 1) * 2.54 + 1.52
    shapes = [rect(x0, x1, -3.10, 3.40, 0, XY308_HIGH, TERMINAL_BLUE)]
    for i in range(pins):
        x = i * 2.54
        shapes.append(box(x, -0.6, 1.9, 1.9, XY308_HIGH, XY308_HIGH + 0.15, METAL))  # screw head
        shapes.append(rect(x - 0.9, x + 0.9, 3.40, 3.45, 1.2, 3.8, CHIP))            # wire entry
    return vrml("Xinya XY308-2.54-%dP screw terminal, %.1f mm tall." % (pins, XY308_HIGH), shapes)


def max_m10s():
    """GOOUUU-style MAX-M10S board on a 1x5 female socket, module side down,
    u.FL up. Frame: the MAX-M10S_Socket footprint, pin V at the origin, pins
    along +X, the board x -1.4..11.97, y -1.5..14.12, u.FL at (9.44, 12.68)."""
    socket_top = SOCKET_HIGH
    board_low = socket_top + HEADER_PLASTIC
    board_high = board_low + 1.0
    return vrml("MAX-M10S breakout, 13.37 x 15.62 mm, module side down on a "
                "%.1f mm socket and its %.1f mm header." % (SOCKET_HIGH, HEADER_PLASTIC), [
        rect(-1.27, 11.43, -1.27, 1.27, 0, socket_top, CHIP),            # socket
        rect(-1.27, 11.43, -1.27, 1.27, socket_top, board_low, CHIP),    # header plastic
        rect(-1.40, 11.97, -1.50, 14.12, board_low, board_high, BLUE_PCB),
        rect(0.43, 10.13, 3.0, 13.1, board_low - 2.4, board_low, METAL),  # MAX-M10S, hanging under
        box(9.44, 12.68, 3.0, 3.0, board_high, board_high + 1.25, GOLD),   # u.FL
    ])


def atoms3r():
    """M5Stack's AtomS3R shell on the carrier's 1x5 + 1x4 male headers. Frame:
    the AtomS3R_Header footprint, rows at x = +/-7.62 (5-pin at +X), Grove
    edge at footprint y = +9.36."""
    data = open(ATOM_STL, "rb").read()
    count = struct.unpack("<I", data[80:84])[0]
    s = 1 / 2.54
    z_bottom = -9.51   # the shell's header face in the STL
    index, points, faces = {}, [], []
    for i in range(count):
        # 50-byte records: normal, three vertices, attribute word
        v = struct.unpack("<9f", data[84 + i * 50 + 12:84 + i * 50 + 48])
        tri = (v[0:3], v[3:6], v[6:9])
        if any(p[0] > 30 for p in tri):
            continue   # the loose parts laid out beside the shell
        ids = []
        for x, y, z in tri:
            # STL x 12 is the body centre and y 0 the Grove edge, which is
            # footprint y +9.36, model y -9.36. A translation, no mirror.
            p = ((x - 12.0) * s, (y - 9.36) * s, (z - z_bottom + HEADER_PLASTIC) * s)
            key = tuple(round(c, 4) for c in p)
            if key not in index:
                index[key] = len(points)
                points.append(key)
            ids.append(index[key])
        faces.append("%d %d %d -1" % tuple(ids))
    mesh = ("Shape {\n  %s\n  geometry IndexedFaceSet {\n    creaseAngle 0.5\n"
            "    coord Coordinate { point [ %s ] }\n    coordIndex [ %s ]\n  }\n}\n"
            % (material(ATOM_GREY), ", ".join("%.4f %.4f %.4f" % p for p in points),
               " ".join(faces)))
    headers = [
        rect(6.35, 8.89, -6.35, 6.35, 0, HEADER_PLASTIC, CHIP),     # 1x5 at +X
        rect(-8.89, -6.35, -3.81, 6.35, 0, HEADER_PLASTIC, CHIP),   # 1x4 at -X
    ]
    # The mesh is the shell alone, open over the screen: its top face has an
    # opening from 4.3 to 19.7 mm on both axes. A dark plate 0.15 mm under
    # the rim closes it, or the Atom renders as an empty box. STL y 4..20 is
    # footprint y 5.36..-10.64.
    top = 3.39 - z_bottom + HEADER_PLASTIC
    screen = rect(-8.0, 8.0, -10.64, 5.36, top - 1.5, top - 0.15, CHIP)
    return vrml("M5Stack AtomS3R, shell from M5Stack's M5_Hardware AtomS3R.stl (MIT), "
                "24 x 24 x 12.9 mm, on 2.5 mm male header plastic.", headers + [mesh, screen])


MODELS = {
    "MP1584_DSUN.wrl": mp1584,
    "XY308_3P.wrl": lambda: xy308(3),
    "XY308_5P.wrl": lambda: xy308(5),
    "MAX-M10S.wrl": max_m10s,
    "AtomS3R.wrl": atoms3r,
}


def main():
    os.makedirs(LIB, exist_ok=True)
    for name, fn in MODELS.items():
        path = os.path.join(LIB, name)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(fn())
        print("wrote", path)


if __name__ == "__main__":
    main()
