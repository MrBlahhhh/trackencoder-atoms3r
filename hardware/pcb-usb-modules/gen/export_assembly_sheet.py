#!/usr/bin/env python3
"""
Assembly sheet: a KiCad 3D render of the board with a callout on every part,
for laying the bags out and fitting parts by hand.

  python gen/export_assembly_sheet.py

Writes fab/assembly-top.png. The raw render
and the part positions land in plots/ (gitignored) on the way.

Run it with any Python 3 that has Pillow. Part positions need pcbnew, so it
re-invokes itself under KiCad's bundled Python for that one step.

The callout text below is written by hand. A part on the board with no
callout, or a callout for a part that is gone, fails the run.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
PCB = os.path.join(PROJ, "trackencoder-usb-modules.kicad_pcb")
RENDER = os.path.join(PROJ, "plots", "assembly-render.png")
PARTS_JSON = os.path.join(PROJ, "plots", "assembly-parts.json")
OUT = os.path.join(PROJ, "fab", "assembly-top.png")

TITLE = "TRACKENCODER USB CARRIER (MODULES) rev B  \u00b7  ASSEMBLY / TOP VIEW"

# Colour = function. Keys are designators, or a name from TARGETS for a
# callout that points at more than one footprint.
GROUPS = {
    "CAN":              ("#3d5a80", ["U1", "C1", "D1", "R1"]),
    "Atom / GPS":       ("#e09f3e", ["J2", "J3", "C2", "C3"]),
    "Terminal":         ("#495057", ["J1"]),
}

# A callout that points at more than one footprint. None on this board.
TARGETS = {}

# On the board but not on the BOM, crossed out on the sheet. None on this
# board: the AtomS3R carrier's K-line option is not here.
DNP = []
DNP_CUE = "LEAVE EMPTY"
CUE_GREY = "#6c737a"
GREY_CUES = set(DNP)

# Parts with nothing to fit: bare test pads, M3 holes, the silkscreen logo.
NO_CALLOUT_PREFIXES = ("TP", "H", "LOGO")

# callout: (designator text, description, which way round or None). The
# orientation cues are read off the placed pads, top view (gen/
# audit_polarity.py prints them): U1 is at 0, its pin 1 top left; D1 is
# turned 270, pins 1 and 2 side by side at the top, pin 3 alone at the bottom.
LABEL = {
    "J1":  ("J1", "CAN terminal, 3-way", "WIRES FROM BOTTOM, CANH LEFT"),
    "J2":  ("J2", "AtomS3R: 1x5 + 1x4 male headers", "SCREEN UP, GROVE TO BOTTOM"),
    "J3":  ("J3", "MAX-M10S: 1x5 female socket", "FIT LAST. MODULE DOWN, V ON SQUARE"),
    "U1":  ("U1", "SN65HVD230 CAN xcvr", "PIN 1 TOP LEFT"),
    "D1":  ("D1", "PESD1CAN CAN clamp", "SINGLE LEG DOWN"),
    "C1":  ("C1", "100 nF 0805", None),
    "C2":  ("C2", "10 \u00b5F 1206", None),
    "C3":  ("C3", "100 nF 0805", None),
    "R1":  ("R1", "0 \u03a9 0805", None),
}

NOTES = [
    "Board {w:.1f} x {h:.1f} mm, 2 layer, 1.6 mm. Three 3.2 mm holes H1-H3 for case pegs. Bare pads, "
    "nothing to fit: 5V 3V3 GND G39 PPS CANH CANL.",
    "NO POWER INPUT on this board: a USB PD hub cable goes straight into the Atom's own USB-C. "
    "5V pad = the Atom's USB 5 V out; feed nothing INTO it.",
    "U1, D1, R1, C1-C3 sit UNDER the GPS board: solder them, then the J3 socket. The GPS board "
    "stands 11 mm up on its socket, 6.8 mm over the tallest of them.",
    "J2: the Atom plugs on screen up, Grove port and USB-C toward the bottom edge. "
    "J3: the GPS breakout plugs in module side DOWN, u.FL up; its lead leaves over the top edge.",
    "J1: CANH / CANL / GND, no +12V. No CAN termination on the board: the car terminates its own bus.",
    "RYAN logo on the back, between the Atom's header rows. Render: KiCad raytracer, orthographic, top. "
    "Drawing scaled to page; use the source CAD for dimensions.",
]

CUE_RED = "#b3001b"
FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
# Where Windows' Bahnschrift and Consolas are not installed (Linux): the
# nearest stock faces, so the sheet is not set in Pillow's bitmap default.
FONT_FALLBACK = {
    "bahnschrift.ttf": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "consola.ttf": "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
}


def dump_parts(out_path):
    """Runs under KiCad's Python: board outline and part centres, in mm."""
    import pcbnew

    board = pcbnew.LoadBoard(PCB)
    edge = board.GetBoardEdgesBoundingBox()
    parts = []
    for fp in board.GetFootprints():
        pads = list(fp.Pads())
        # Aim at the middle of the pads: a footprint's origin is often pin 1.
        if pads:
            xs = [pcbnew.ToMM(p.GetPosition().x) for p in pads]
            ys = [pcbnew.ToMM(p.GetPosition().y) for p in pads]
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        else:
            cx, cy = pcbnew.ToMM(fp.GetPosition().x), pcbnew.ToMM(fp.GetPosition().y)
        box = fp.GetBoundingBox(False)
        parts.append({"ref": fp.GetReference(), "cx": cx, "cy": cy,
                      "w": pcbnew.ToMM(box.GetWidth()), "h": pcbnew.ToMM(box.GetHeight())})
    outline = [pcbnew.ToMM(edge.GetX()), pcbnew.ToMM(edge.GetY()),
               pcbnew.ToMM(edge.GetWidth()), pcbnew.ToMM(edge.GetHeight())]
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump({"edge": outline, "parts": parts}, fh, indent=1)


def check_labels(parts):
    every = {p["ref"] for p in parts}
    on_board = {ref for ref in every if not ref.startswith(NO_CALLOUT_PREFIXES)}
    labelled = {ref for key in LABEL for ref in TARGETS.get(key, [key])}
    unlabelled = sorted(on_board - labelled)
    # Against every part, so a callout may name a bare pad (the KTX / KRX pair).
    gone = sorted(labelled - every)
    ungrouped = sorted(k for k in LABEL if not any(k in refs for _, refs in GROUPS.values()))
    if unlabelled or gone or ungrouped:
        raise SystemExit("callout table is stale: no label for %s, label for missing %s, "
                         "no colour group for %s" % (unlabelled, gone, ungrouped))


def compose(render, data):
    from PIL import Image, ImageDraw, ImageFont   # not needed under KiCad's Python

    def font(name, size):
        for path in (os.path.join(FONT_DIR, name), FONT_FALLBACK.get(name, "")):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
        return ImageFont.load_default(size)

    title_f, sub_f = font("bahnschrift.ttf", 84), font("bahnschrift.ttf", 34)
    ref_f, desc_f = font("bahnschrift.ttf", 42), font("bahnschrift.ttf", 27)
    cue_f, note_f = font("bahnschrift.ttf", 24), font("consola.ttf", 30)

    ex, ey, ew, eh = data["edge"]
    by_ref = {p["ref"]: p for p in data["parts"]}
    colour_of = {key: colour for colour, keys in GROUPS.values() for key in keys}

    # mm -> render pixels. Orthographic, so linear. The width comes from a
    # row low on the board and the height from a column on the 12 V side,
    # clear of the rounded corners and of any model that overhangs an edge.
    alpha = render.getchannel("A")
    bbox = alpha.getbbox()
    row = bbox[1] + int((bbox[3] - bbox[1]) * 0.80)
    opaque_x = [x for x in range(render.width) if alpha.getpixel((x, row)) > 128]
    left_px, right_px = opaque_x[0], opaque_x[-1]
    col = left_px + int((right_px - left_px) * 0.25)
    opaque_y = [y for y in range(render.height) if alpha.getpixel((col, y)) > 128]
    top_px, bottom_px = opaque_y[0], opaque_y[-1]
    px_per_mm_x = (right_px - left_px + 1) / ew
    px_per_mm_y = (bottom_px - top_px + 1) / eh

    margin = 20
    crop = render.crop((bbox[0] - margin, bbox[1] - margin, bbox[2] + margin, bbox[3] + margin))
    board_w = 2000
    scale = board_w / crop.width
    board_img = crop.resize((board_w, round(crop.height * scale)), Image.LANCZOS)

    col_w, margin_top = 640, 250
    sheet_w = col_w * 2 + board_w + 200
    sheet_h = margin_top + board_img.height + 520
    sheet = Image.new("RGB", (sheet_w, sheet_h), "white")
    board_x, board_y = col_w + 100, margin_top
    sheet.paste(board_img, (board_x, board_y), board_img)

    def sheet_xy(x_mm, y_mm):
        px = left_px + (x_mm - ex) * px_per_mm_x
        py = top_px + (y_mm - ey) * px_per_mm_y
        return (board_x + (px - bbox[0] + margin) * scale,
                board_y + (py - bbox[1] + margin) * scale)

    def centre(key):
        refs = TARGETS.get(key, [key])
        return (sum(by_ref[r]["cx"] for r in refs) / len(refs),
                sum(by_ref[r]["cy"] for r in refs) / len(refs))

    def leader_ends(key):
        return [sheet_xy(by_ref[r]["cx"], by_ref[r]["cy"]) for r in TARGETS.get(key, [key])]

    overlay = Image.new("RGBA", sheet.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for ref in DNP:
        p = by_ref[ref]
        x0, y0 = sheet_xy(p["cx"] - p["w"] / 2, p["cy"] - p["h"] / 2)
        x1, y1 = sheet_xy(p["cx"] + p["w"] / 2, p["cy"] + p["h"] / 2)
        od.rectangle([x0, y0, x1, y1], fill=(255, 255, 255, 150), outline=(154, 160, 166, 255), width=3)
        od.line([(x0, y0), (x1, y1)], fill=(120, 124, 128, 255), width=4)
        od.line([(x0, y1), (x1, y0)], fill=(120, 124, 128, 255), width=4)
    sheet = Image.alpha_composite(sheet.convert("RGBA"), overlay).convert("RGB")
    d = ImageDraw.Draw(sheet)

    d.text(((sheet_w - d.textlength(TITLE, font=title_f)) / 2, 55), TITLE, font=title_f, fill="#111")
    sub = ("KiCad 3D render of %s. Callouts end at part centres, colour = function, "
           "red caps = which way round." % os.path.basename(PCB))
    d.text(((sheet_w - d.textlength(sub, font=sub_f)) / 2, 160), sub, font=sub_f, fill="#444")

    label_top, label_bottom = board_y + 10, board_y + board_img.height - 10
    label_gap = 92

    def anchor_x(side):
        return col_w + 40 if side == "L" else board_x + board_img.width + 60

    def label_rows(keys):
        # Each label starts level with its part, gets pushed down past the one
        # above, then back up off the bottom. Leaders stay near horizontal.
        ys = [min(max(sheet_xy(*centre(k))[1], label_top), label_bottom) for k in keys]
        for i in range(1, len(ys)):
            ys[i] = max(ys[i], ys[i - 1] + label_gap)
        ys[-1] = min(ys[-1], label_bottom)
        for i in range(len(ys) - 2, -1, -1):
            ys[i] = min(ys[i], ys[i + 1] - label_gap)
        if ys[0] < label_top - 1:
            raise SystemExit("too many callouts for one column: widen the board image or cut the gap")
        return ys

    def crosses(seg_a, seg_b):
        (a, b), (c, e) = seg_a, seg_b
        def side_of(p, q, r):
            return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return (side_of(c, e, a) * side_of(c, e, b) < 0
                and side_of(a, b, c) * side_of(a, b, e) < 0)

    def crossings(key_a, y_a, key_b, y_b, side):
        segs_a = [((anchor_x(side), y_a), end) for end in leader_ends(key_a)]
        segs_b = [((anchor_x(side), y_b), end) for end in leader_ends(key_b)]
        return sum(crosses(s, t) for s in segs_a for t in segs_b)

    def uncross(keys, ys, side):
        # Parts level with each other (C3/C5, D1/D2) have no natural order, and
        # a label pushed below its part wants the opposite order to one above.
        # Swap neighbours whenever that removes a crossing.
        keys = list(keys)
        for _ in range(40):
            swapped = False
            for i in range(len(keys) - 1):
                a, b = keys[i], keys[i + 1]
                if crossings(b, ys[i], a, ys[i + 1], side) < crossings(a, ys[i], b, ys[i + 1], side):
                    keys[i], keys[i + 1] = b, a
                    swapped = True
            if not swapped:
                break
        return keys

    def draw_column(keys, side):
        ys = label_rows(keys)
        for key, label_y in zip(uncross(keys, ys, side), ys):
            colour = colour_of[key]
            ref_text, desc, cue = LABEL[key]
            ax = anchor_x(side)
            for tx, ty in leader_ends(key):
                d.line([(ax, label_y), (tx, ty)], fill=colour, width=4)
                d.ellipse([tx - 11, ty - 11, tx + 11, ty + 11], fill=colour, outline="white", width=3)
            d.ellipse([ax - 6, label_y - 6, ax + 6, label_y + 6], fill=colour)
            ref_w = d.textlength(ref_text, font=ref_f)
            if side == "L":
                text_right = ax - 20
                d.text((text_right - ref_w, label_y - 44), ref_text, font=ref_f, fill=colour)
                if cue:
                    cue_w = d.textlength(cue, font=cue_f)
                    d.text((text_right - ref_w - 16 - cue_w, label_y - 30), cue, font=cue_f,
                           fill=CUE_GREY if key in GREY_CUES else CUE_RED)
                desc_w = d.textlength(desc, font=desc_f)
                d.text((text_right - desc_w, label_y + 4), desc, font=desc_f, fill="#333")
            else:
                text_left = ax + 20
                d.text((text_left, label_y - 44), ref_text, font=ref_f, fill=colour)
                if cue:
                    d.text((text_left + ref_w + 16, label_y - 30), cue, font=cue_f,
                           fill=CUE_GREY if key in GREY_CUES else CUE_RED)
                d.text((text_left, label_y + 4), desc, font=desc_f, fill="#333")

    # Half the callouts per side, split by x; each side ordered by y.
    by_x = sorted(LABEL, key=lambda k: centre(k)[0])
    half = (len(by_x) + 1) // 2
    draw_column(sorted(by_x[:half], key=lambda k: (round(centre(k)[1], 1), -centre(k)[0])), "L")
    draw_column(sorted(by_x[half:], key=lambda k: (round(centre(k)[1], 1), centre(k)[0])), "R")

    legend_y = board_y + board_img.height + 50
    x = 60
    for name, (colour, _) in GROUPS.items():
        d.rounded_rectangle([x, legend_y, x + 36, legend_y + 36], radius=6, fill=colour)
        d.text((x + 50, legend_y - 2), name, font=sub_f, fill="#222")
        x += 100 + d.textlength(name, font=sub_f)
    for i, note in enumerate(NOTES):
        d.text((60, legend_y + 90 + i * 46), note.format(w=ew - 0.1, h=eh - 0.1), font=note_f, fill="#222")
    return sheet


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--parts":
        dump_parts(sys.argv[2])
        return

    from PIL import Image
    from build_board import kicad_python
    from export_plots import find_cli, run

    cli = find_cli()
    print("kicad-cli   : %s" % cli)
    os.makedirs(os.path.dirname(RENDER), exist_ok=True)
    run(cli, ["pcb", "render", "--side", "top", "--quality", "high",
              "--background", "transparent", "-w", "2400", "-h", "1900",
              "-o", RENDER, PCB], "render top")
    subprocess.run([kicad_python(), os.path.abspath(__file__), "--parts", PARTS_JSON], check=True)

    with open(PARTS_JSON, encoding="utf-8") as fh:
        data = json.load(fh)
    check_labels(data["parts"])
    sheet = compose(Image.open(RENDER).convert("RGBA"), data)
    sheet.save(OUT)
    print("wrote %s (%d x %d)" % (os.path.relpath(OUT, PROJ), sheet.width, sheet.height))


if __name__ == "__main__":
    main()
