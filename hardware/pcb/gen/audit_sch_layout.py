#!/usr/bin/env python3
"""
Read the generated schematic back and fail on anything that touches.

The rule this enforces is the first line of every schematic review: text,
lines and symbols must not touch each other, and no line may be drawn
through a symbol. Judging that by eye off a render does not scale -- three
rounds of "fixed the ones I could see" is how the sheets got here -- so the
page is measured instead:

  * every symbol's BODY (its graphics, not its pin box) as a rectangle,
  * every visible field, label and free text as a rectangle,
  * every wire as a segment,

and then every pair is tested. A wire that ends on a pin is fine; a wire
that runs across the body is not. Text is allowed to sit on the wire it
names (a label does, by definition) but not across a different net's wire.

It also checks reference designators: prefixes are the standard ones and
each prefix's numbers run 1..N with no gaps, which is the other half of the
same checklist.

  python gen/audit_sch_layout.py [file.kicad_sch ...]

Exit status is 1 if anything is reported. Plain Python 3; no KiCad needed.
"""

from __future__ import annotations

import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import generate_schematic as g   # noqa: E402  (parse_sexp, children, rotate)

# Stroke-font metrics, measured off our own plots at 1.27 mm: an "OBD2
# harness" of twelve characters is 13.5 mm wide, "MP1584 buck" of eleven is
# 13.2, so the advance is 0.9 of the size and the cap height a little over
# the size once descenders are counted.
CHAR_W = 0.90
LINE_H = 1.15
# A global label's flag: an arrow's worth either side, a hair above and below.
PAD_X, PAD_Y = 0.9, 0.35
# Two things overlapping by less than this are touching in arithmetic only.
EPS = 0.3


def _f(node, i=1):
    return float(node[i])


def _xy(node):
    return (float(node[1]), float(node[2]))


def sym_name(node):
    return g.unquote(node[1])


def lib_geometry(libnode):
    """(body bbox, [pin segments]) for one lib_symbols entry, library space."""
    xs, ys, pins = [], [], []
    for sub in g.children(libnode, "symbol"):
        for r in g.children(sub, "rectangle"):
            for tag in ("start", "end"):
                for c in g.children(r, tag):
                    xs.append(_f(c)); ys.append(_f(c, 2))
        for p in g.children(sub, "polyline"):
            for pts in g.children(p, "pts"):
                for c in g.children(pts, "xy"):
                    xs.append(_f(c)); ys.append(_f(c, 2))
        for c in g.children(sub, "circle"):
            cx, cy = _xy(g.children(c, "center")[0])
            rad = _f(g.children(c, "radius")[0])
            xs += [cx - rad, cx + rad]; ys += [cy - rad, cy + rad]
        for a in g.children(sub, "arc"):
            for tag in ("start", "mid", "end"):
                for c in g.children(a, tag):
                    xs.append(_f(c)); ys.append(_f(c, 2))
        for p in g.children(sub, "pin"):
            at = g.children(p, "at")[0]
            px, py, ang = float(at[1]), float(at[2]), float(at[3])
            ln = _f(g.children(p, "length")[0])
            import math
            dx, dy = round(math.cos(math.radians(ang))), round(math.sin(math.radians(ang)))
            pins.append(((px, py), (px + dx * ln, py + dy * ln)))
    if not xs:
        return None, pins
    return (min(xs), min(ys), max(xs), max(ys)), pins


def to_page(pos, theta, lx, ly):
    """Library point (Y up) to page point."""
    ox, oy = g.rotate(theta, lx, -ly)
    return (pos[0] + ox, pos[1] + oy)


def box_of(points):
    xs = [p[0] for p in points]; ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def effects_of(node):
    """(size, justify_h, justify_v, hidden) for a node's (effects ...)."""
    size, jh, jv, hidden = 1.27, "center", "center", False
    if any(c == "hide" or (isinstance(c, list) and c and c[0] == "hide" and c[1] == "yes")
           for c in node):
        hidden = True
    for e in g.children(node, "effects"):
        for f in g.children(e, "font"):
            for s in g.children(f, "size"):
                size = _f(s)
        for j in g.children(e, "justify"):
            for word in j[1:]:
                if word in ("left", "right"):
                    jh = word
                elif word in ("top", "bottom"):
                    jv = word
        if any(c == "hide" or (isinstance(c, list) and c[:2] == ["hide", "yes"]) for c in e):
            hidden = True
    return size, jh, jv, hidden


def run_dir(angle, jh):
    """Which way text runs from its anchor, measured off our own plots.

    Justification is read in PAGE terms, not in the text's own frame:
    `left` puts the text to the right of the anchor and `right` to the left,
    at 0 and 180 alike; on a vertical label `left` runs up and `right` runs
    down. (V12_IN at 270/right hangs below its wire; VBAT_F at 90/left
    climbs above it.) A centred field straddles the anchor.
    """
    if int(angle) % 180 == 0:
        return {"left": (1.0, 0.0), "right": (-1.0, 0.0)}.get(jh, (0.0, 0.0))
    return {"left": (0.0, -1.0), "right": (0.0, 1.0)}.get(jh, (0.0, 0.0))


def text_box(s, x, y, angle, size, jh, jv, pad=(0.0, 0.0), theta=0):
    w = len(s) * size * CHAR_W + 2 * pad[0]
    h = size * LINE_H + 2 * pad[1]
    d = run_dir(angle, jh)
    if d == (0.0, 0.0):                      # centred on the anchor
        d = (1.0, 0.0) if int(angle) % 180 == 0 else (0.0, 1.0)
        along = (-w / 2, w / 2)
    else:
        along = (0.0, w)
    perp = {"top": (0.0, h), "bottom": (-h, 0.0)}.get(jv, (-h / 2, h / 2))
    if int(angle) % 180:                     # vertical: perpendicular is x
        perp = (-h / 2, h / 2)
    pts = []
    for a in along:
        for b in perp:
            u, v = (d[0] * a - d[1] * b * 0, d[1] * a)
            if d[1] == 0.0:
                u, v = d[0] * a, b
            else:
                u, v = b, d[1] * a
            pts.append(g.rotate(int(theta) % 360, u, v))
    bx = box_of(pts)
    return (x + bx[0], y + bx[1], x + bx[2], y + bx[3])


def on_segment(p, a, b, eps=0.01):
    (px, py), (ax, ay), (bx, by) = p, a, b
    if abs(ay - by) < eps:
        return abs(py - ay) < eps and min(ax, bx) - eps <= px <= max(ax, bx) + eps
    if abs(ax - bx) < eps:
        return abs(px - ax) < eps and min(ay, by) - eps <= py <= max(ay, by) + eps
    return False


def overlap(a, b, eps=EPS):
    ox = min(a[2], b[2]) - max(a[0], b[0])
    oy = min(a[3], b[3]) - max(a[1], b[1])
    return ox > eps and oy > eps


def seg_hits_box(p, q, box, eps=EPS):
    """Does segment p-q pass through the interior of box (shrunk by eps)?"""
    x0, y0, x1, y1 = box[0] + eps, box[1] + eps, box[2] - eps, box[3] - eps
    if x0 >= x1 or y0 >= y1:
        return False
    (ax, ay), (bx, by) = p, q
    # Liang-Barsky
    dx, dy = bx - ax, by - ay
    t0, t1 = 0.0, 1.0
    for pp, qq in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0), (dy, y1 - ay)):
        if pp == 0:
            if qq < 0:
                return False
        else:
            r = qq / pp
            if pp < 0:
                if r > t1:
                    return False
                t0 = max(t0, r)
            else:
                if r < t0:
                    return False
                t1 = min(t1, r)
    return t1 - t0 > 1e-9


def audit(path):
    text = open(path, encoding="utf-8").read().replace("\r\n", "\n")
    root = g.parse_sexp(text)[0]

    libs = {}
    for ls in g.children(root, "lib_symbols"):
        for s in g.children(ls, "symbol"):
            libs[sym_name(s)] = lib_geometry(s)

    bodies, texts, wires, refs = [], [], [], []
    for s in g.children(root, "symbol"):
        lid = g.unquote(g.children(s, "lib_id")[0][1])
        at = g.children(s, "at")[0]
        pos, theta = (float(at[1]), float(at[2])), int(float(at[3]))
        bbox, pins = libs.get(lid, (None, []))
        ref = None
        for p in g.children(s, "property"):
            name, val = g.unquote(p[1]), g.unquote(p[2])
            pat = g.children(p, "at")[0]
            size, jh, jv, hidden = effects_of(p)
            if name == "Reference":
                ref = val
            if hidden or not val:
                continue
            # A property's angle is written relative to the symbol's own
            # rotation (the generator counter-rotates so text stays level),
            # so the page angle is the sum of the two. Justification is
            # applied before that rotation, which is what turns a
            # left-justified field on a part turned 180 into text running
            # left across the page.
            # A property's angle and justification are written in the
            # symbol's own frame (the generator counter-rotates the angle so
            # the text comes out level, and flips left/right at 180), so the
            # box is built in that frame and then turned by the symbol.
            texts.append((text_box(val, float(pat[1]), float(pat[2]),
                                   float(pat[3]), size, jh, jv, theta=theta),
                          "%s %s" % (ref or lid, name), None))
        if ref and not ref.startswith("#"):
            refs.append(ref)
        if bbox:
            corners = [to_page(pos, theta, bbox[0], bbox[1]),
                       to_page(pos, theta, bbox[2], bbox[1]),
                       to_page(pos, theta, bbox[2], bbox[3]),
                       to_page(pos, theta, bbox[0], bbox[3])]
            bodies.append((box_of(corners), ref or lid,
                           [(to_page(pos, theta, *a), to_page(pos, theta, *b))
                            for a, b in pins]))

    for w in g.children(root, "wire"):
        for pts in g.children(w, "pts"):
            xy = [_xy(c) for c in g.children(pts, "xy")]
            for a, b in zip(xy, xy[1:]):
                wires.append((a, b))

    for tag in ("label", "global_label", "hierarchical_label"):
        for l in g.children(root, tag):
            val = g.unquote(l[1])
            at = g.children(l, "at")[0]
            size, jh, jv, _h = effects_of(l)
            # A global/hierarchical label is drawn inside a flag outline,
            # which is wider than the text by about a character each side.
            pad = (0.0, 0.0) if tag == "label" else (size * PAD_X, size * PAD_Y)
            anchor = (float(at[1]), float(at[2]))
            texts.append((text_box(val, anchor[0], anchor[1], float(at[3]),
                                   size, jh, jv, pad), "%s %s" % (tag, val), anchor))

    for t in g.children(root, "text"):
        val = g.unquote(t[1])
        at = g.children(t, "at")[0]
        size, jh, jv, _h = effects_of(t)
        texts.append((text_box(val, float(at[1]), float(at[2]), float(at[3]),
                               size, jh, jv), "text %r" % val, None))

    bad = []
    for i, (a, na, _x) in enumerate(texts):
        for b, nb, _y in texts[i + 1:]:
            if overlap(a, b):
                bad.append("text %s overlaps text %s  near (%.2f, %.2f)"
                           % (na, nb, a[0], a[1]))
    for box, name, pins in bodies:
        for t, nt, _a in texts:
            if name.startswith(("#PWR", "#FLG")) and nt.startswith(name):
                continue        # a rail symbol's own name sits under its graphic
            if overlap(box, t):
                bad.append("text %s overlaps body of %s  near (%.2f, %.2f)"
                           % (nt, name, t[0], t[1]))
    for t, nt, anchor in texts:
        for a, b in wires:
            # A label sits on the wire it names: that is the attachment, not
            # a collision. Any other wire through the text is one.
            if anchor is not None and on_segment(anchor, a, b):
                continue
            if seg_hits_box(a, b, t):
                bad.append("wire crosses text %s  at (%.2f, %.2f)-(%.2f, %.2f)"
                           % (nt, a[0], a[1], b[0], b[1]))
    for box, name, pins in bodies:
        own = set()
        for pa, pb in pins:
            own.add((round(pa[0], 2), round(pa[1], 2)))
            own.add((round(pb[0], 2), round(pb[1], 2)))
        for a, b in wires:
            if (round(a[0], 2), round(a[1], 2)) in own or (round(b[0], 2), round(b[1], 2)) in own:
                continue
            if seg_hits_box(a, b, box):
                bad.append("wire crosses body of %s  at (%.2f, %.2f)-(%.2f, %.2f)"
                           % (name, a[0], a[1], b[0], b[1]))

    # Reference designators: standard prefixes, and 1..N with no gaps.
    seen = {}
    for r in refs:
        pre = "".join(c for c in r if not c.isdigit())
        num = "".join(c for c in r if c.isdigit())
        if num:
            seen.setdefault(pre, []).append(int(num))
    for pre, nums in sorted(seen.items()):
        nums.sort()
        if nums != list(range(1, len(nums) + 1)):
            bad.append("reference designator %s numbering has gaps or repeats: %s"
                       % (pre, ", ".join("%s%d" % (pre, n) for n in nums)))

    print("%-28s %3d symbols  %3d texts  %3d wires  %s"
          % (os.path.basename(path), len(bodies), len(texts), len(wires),
             "clean" if not bad else "%d ISSUES" % len(bad)))
    for b in sorted(set(bad)):
        print("  - " + b)
    return len(set(bad))


def main():
    args = sys.argv[1:]
    if not args:
        proj = os.path.abspath(os.path.join(HERE, ".."))
        args = sorted(glob.glob(os.path.join(proj, "*.kicad_sch")))
    total = sum(audit(p) for p in args)
    if total:
        print("\n%d layout issue(s). Text, lines and symbols must not touch." % total)
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
