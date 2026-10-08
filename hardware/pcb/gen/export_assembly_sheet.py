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
PCB = os.path.join(PROJ, "atoms3r-carrier.kicad_pcb")
RENDER = os.path.join(PROJ, "plots", "assembly-render.png")
PARTS_JSON = os.path.join(PROJ, "plots", "assembly-parts.json")
OUT = os.path.join(PROJ, "fab", "assembly-top.png")

TITLE = "ATOMS3R CARRIER rev A  \u00b7  ASSEMBLY / TOP VIEW"

# Colour = function. Keys are designators, or a name from TARGETS for a
# callout that points at more than one footprint.
GROUPS = {
    "Power in / 5 V":   ("#d1495b", ["F1", "D1", "D2", "C1", "C2", "U1",
                                     "C3", "C4", "D3", "C5", "C6"]),
    "CAN":              ("#3d5a80", ["U2", "C7", "D4", "R1"]),
    "Atom / GPS":       ("#e09f3e", ["J2", "J3", "C8", "C9"]),
    "Terminals":        ("#495057", ["J1", "J4"]),
    "K-line option, Ext only": ("#9aa0a6", ["U3", "C10", "R2", "R3", "R4", "R5", "KTX/KRX"]),
}

# A callout that points at more than one footprint. The two wire pads the AtomS3R Ext's flying leads land on: one callout for
# both, since what matters is which proto pin goes where.
TARGETS = {"KTX/KRX": ["TP10", "TP11"]}

# Not on the BOM but on the board, crossed out on the sheet: the K-line
# option, fitted only for an AtomS3R Ext and then beside CAN, not instead.
DNP = ["U3", "C10", "R2", "R3", "R4", "R5"]
DNP_CUE = "LEAVE EMPTY"
CUE_GREY = "#6c737a"
# Grey cues: the K-line option's parts, and its wire pads.
GREY_CUES = set(DNP) | {"KTX/KRX"}

# Parts with nothing to fit: bare test pads, M3 holes, the silkscreen logo.
NO_CALLOUT_PREFIXES = ("TP", "H", "LOGO")

# callout: (designator text, description, which way round or None). The
# orientation cues are read off the placed pads, top view: pin 1 of D1 / D2
# is left of centre, D3's is below, U2's bottom right, D4 has pins 1 and 2 on
# the left and 3 alone on the right.
LABEL = {
    "J1":  ("J1", "Harness terminal, 5-way", "WIRES FROM BOTTOM, +12V LEFT"),
    "J2":  ("J2", "AtomS3R: 1x5 + 1x4 male headers", "SCREEN UP, GROVE TO BOTTOM"),
    "J3":  ("J3", "MAX-M10S: 1x5 female socket", "MODULE DOWN, V ON SQUARE"),
    "J4":  ("J4", "Spare terminal, 3-way", "WIRES FROM BOTTOM, 3V3 LEFT"),
    "U1":  ("U1", "MP1584 buck module", "COMPONENTS UP, IN LEFT"),
    "U2":  ("U2", "SN65HVD230 CAN xcvr", "PIN 1 BOTTOM RIGHT"),
    "D1":  ("D1", "SS34 reverse block", "BAND LEFT"),
    "D2":  ("D2", "SMCJ26A TVS", "BAND LEFT"),
    "D3":  ("D3", "SS34 back-feed block", "BAND DOWN"),
    "D4":  ("D4", "PESD1CAN CAN clamp", "SINGLE LEG RIGHT"),
    "F1":  ("F1", "0.75 A PTC, 1812", None),
    "C1":  ("C1", "10 \u00b5F 50 V 1206", None),
    "C2":  ("C2", "100 nF 50 V 0805", None),
    "C3":  ("C3", "22 \u00b5F 1206", None),
    "C4":  ("C4", "100 nF 0805", None),
    "C5":  ("C5", "22 \u00b5F 1206", None),
    "C6":  ("C6", "100 nF 0805", None),
    "C7":  ("C7", "100 nF 0805", None),
    "C8":  ("C8", "10 \u00b5F 1206", None),
    "C9":  ("C9", "100 nF 0805", None),
    "R1":  ("R1", "0 \u03a9 0805", None),
    "U3":  ("U3", "L9637D K-line xcvr", DNP_CUE),
    "C10": ("C10", "100 nF 0805, U3 VCC", DNP_CUE),
    "R2":  ("R2", "10 k\u03a9 0805, RX divider to KRX", DNP_CUE),
    "R3":  ("R3", "20 k\u03a9 0805, RX divider to KRX", DNP_CUE),
    "R4":  ("R4", "4.7 k\u03a9 0805, KTX pull-up to 3V3", DNP_CUE),
    "R5":  ("R5", "1 k\u03a9 2512 1 W, K pull-up", DNP_CUE),
    "KTX/KRX": ("KTX KRX", "Wire pads: KTX to Ext G17, KRX to G21", "EXT ONLY"),
}

NOTES = [
    "Board {w:.1f} x {h:.1f} mm, 2 layer, 1.6 mm. M3 holes H1-H4. Bare pads, nothing to fit: "
    "VBAT CANH CANL G39 PPS to probe, 5V 3V3 GND taps to solder to, KTX KRX for the Ext's leads.",
    "U1: components UP, IN on the left. Match the IN+/OUT+ printed on its underside to the + "
    "marks on the carrier, flat on the board. Fixed 5 V, no pot: read 5.0 V on the bench BEFORE "
    "an Atom goes on.",
    "J2: the Atom plugs on screen up, Grove port and USB-C toward the bottom edge. "
    "J3: the GPS breakout plugs in module side DOWN, u.FL up.",
    "J4: spare terminal, 3V3 / G39 / GND. G39 is a 3.3 V GPIO: nothing over 3.3 V on it. "
    "No CAN termination on the board: the car terminates its own bus.",
    "Grey = K-line, AtomS3R Ext only: leave U3, C10, R2-R5 empty. For K-line fit all six too (CAN stays),",
    "wire KTX to the Ext's G17 proto pin and KRX to G21, and the K wire to J1's K screw.",
    "RYAN logo on the back. Render: KiCad raytracer, orthographic, top. "
    "Drawing scaled to page; use the source CAD for dimensions.",
]

CUE_RED = "#b3001b"
FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")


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
        try:
            return ImageFont.truetype(os.path.join(FONT_DIR, name), size)
        except OSError:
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
        d.text((60, legend_y + 90 + i * 46), note.format(w=ew, h=eh), font=note_f, fill="#222")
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
