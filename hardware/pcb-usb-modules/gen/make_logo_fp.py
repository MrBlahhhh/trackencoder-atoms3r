"""Trace the RYAN 3D Printing & Design shield into a silkscreen footprint.

    python gen/make_logo_fp.py   ->  footprints/AtomCarrier.pretty/Logo_Ryan.kicad_mod
                                     docs/logo-trace.png (what will print)

Source: art/logo-v6.png, a 900 px copy of trackencoder/design/logo-v6.png,
the shield TrackEncoder's HUD medallion is built from.

Silkscreen is one colour, so the shield's grey and white (outline, the winged
R, RYAN, the small line, the chevrons, the flag's light squares) and its gold
gem print; the blue face, the red ground and the flag's dark squares do not.

Size is set by the smallest feature. "3D PRINTING & DESIGN" is about a
fortieth of the logo's height, and JLC's silkscreen minimum is about 0.15 mm.
At 30 mm wide its letters are about 1 mm tall with 0.18 mm strokes; at 20 mm
they would drop under the minimum and fill in. So 30 mm, on the BACK of the
board, which is empty: generate_pcb.py flips this footprint there, and KiCad
mirrors it so it reads correctly from below.

KiCad footprint polygons cannot carry holes, so each traced shape with holes
is cut vertically through every hole until none is left.
"""

import os

import numpy as np
from PIL import Image
from shapely.geometry import LineString, MultiPolygon, Polygon, box
from shapely.ops import split, unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
SRC = os.path.join(PROJ, "art", "logo-v6.png")
LIB = os.path.join(PROJ, "footprints", "AtomCarrier.pretty")
PREVIEW = os.path.join(PROJ, "docs", "logo-trace.png")

WIDTH_MM = 30.0
RES_MM = 0.05            # one traced pixel; finer than any feature that prints
MIN_FEATURE_MM = 0.15    # anything narrower than this is dropped, not printed
SIMPLIFY_MM = 0.02


def ink_mask(rgb):
    """True where the shield prints: low-saturation light grey/white, or gold."""
    r, g, b = (rgb[..., i].astype(int) for i in range(3))
    hi, lo = np.maximum(np.maximum(r, g), b), np.minimum(np.minimum(r, g), b)
    grey_or_white = (hi - lo < 45) & (hi > 140)
    gold = (r > 150) & (g > 115) & (b < 110) & (r - b > 70)
    return grey_or_white | gold


def raster(width_px):
    im = Image.open(SRC).convert("RGB")
    full = ink_mask(np.asarray(im))
    h_px = round(full.shape[0] * width_px / full.shape[1])
    # Average the mask down to the trace grid, then threshold at half.
    small = Image.fromarray((full * 255).astype(np.uint8)).resize((width_px, h_px), Image.BOX)
    return np.asarray(small) >= 128


def shapes(mask):
    """Union of one rectangle per horizontal run of ink, in pixel units."""
    rects = []
    for y, row in enumerate(mask):
        edges = np.flatnonzero(np.diff(np.concatenate(([0], row.astype(np.int8), [0]))))
        for x0, x1 in zip(edges[::2], edges[1::2]):
            rects.append(box(x0, y, x1, y + 1))
    merged = unary_union(rects)
    return list(merged.geoms) if isinstance(merged, MultiPolygon) else [merged]


def without_holes(poly):
    """Cut a polygon vertically through its holes until none remain."""
    if not poly.interiors:
        return [poly]
    hole = Polygon(poly.interiors[0])
    minx, miny, maxx, maxy = poly.bounds
    x = hole.centroid.x
    for nudge in (0.0, 0.013, -0.017, 0.029):
        pieces = split(poly, LineString([(x + nudge, miny - 1), (x + nudge, maxy + 1)]))
        if len(pieces.geoms) > 1:
            break
    out = []
    for piece in pieces.geoms:
        if isinstance(piece, Polygon) and piece.area > 0:
            out += without_holes(piece)
    return out


def main():
    width_px = round(WIDTH_MM / RES_MM)
    mask = raster(width_px)
    h_px = mask.shape[0]
    min_px = MIN_FEATURE_MM / RES_MM
    polys = []
    for shp in shapes(mask):
        # An opening then closing by half the minimum feature removes slivers
        # the fab could not print, and smooths the pixel staircase with it.
        clean = shp.buffer(-min_px / 2).buffer(min_px / 2).simplify(SIMPLIFY_MM / RES_MM)
        geoms = clean.geoms if isinstance(clean, MultiPolygon) else [clean]
        for g in geoms:
            if isinstance(g, Polygon) and not g.is_empty and g.area > min_px * min_px:
                polys += without_holes(g)

    def mm(x, y):
        return (x - width_px / 2) * RES_MM, (y - h_px / 2) * RES_MM

    out = [
        '(footprint "Logo_Ryan"',
        '  (version 20240108) (generator "make_logo_fp") (layer "F.Cu")',
        '  (descr "RYAN 3D Printing & Design shield, %.0f x %.1f mm, traced from art/logo-v6.png")'
        % (WIDTH_MM, h_px * RES_MM),
        '  (tags "logo")',
        '  (attr board_only exclude_from_pos_files exclude_from_bom)',
        '  (fp_text reference "REF**" (at 0 0) (layer "F.SilkS") hide '
        '(effects (font (size 1 1) (thickness 0.15))))',
        '  (fp_text value "Logo_Ryan" (at 0 0) (layer "F.Fab") hide '
        '(effects (font (size 1 1) (thickness 0.15))))',
    ]
    n_pts = 0
    for p in polys:
        coords = list(p.exterior.coords)[:-1]
        n_pts += len(coords)
        pts = " ".join("(xy %.3f %.3f)" % mm(x, y) for x, y in coords)
        out.append('  (fp_poly (pts %s) (stroke (width 0) (type solid)) (fill solid) (layer "F.SilkS"))' % pts)
    out.append(")")
    os.makedirs(LIB, exist_ok=True)
    path = os.path.join(LIB, "Logo_Ryan.kicad_mod")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")

    # What will print, at 10 px per mm, to look at before it goes to a fab.
    from PIL import ImageDraw
    s = 10.0
    img = Image.new("RGB", (int(WIDTH_MM * s), int(h_px * RES_MM * s)), (20, 60, 140))
    d = ImageDraw.Draw(img)
    for p in polys:
        d.polygon([(x * RES_MM * s, y * RES_MM * s) for x, y in p.exterior.coords], fill=(240, 240, 240))
    os.makedirs(os.path.dirname(PREVIEW), exist_ok=True)
    img.save(PREVIEW)
    print("wrote %s: %d polygons, %d points, %.0f x %.1f mm" % (path, len(polys), n_pts, WIDTH_MM, h_px * RES_MM))
    print("preview", PREVIEW)


if __name__ == "__main__":
    main()
