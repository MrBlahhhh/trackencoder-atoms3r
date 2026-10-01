#!/usr/bin/env python3
"""
Assembly sheet: a KiCad 3D render of the board with a callout on every part,
for laying the bags out and fitting parts by hand.

  python gen/export_assembly_sheet.py

Writes fab/assembly-top.png, which fab/BUILD-SHEET.md shows. The raw render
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
PCB = os.path.join(PROJ, "r53-kline-can-carrier.kicad_pcb")
RENDER = os.path.join(PROJ, "plots", "assembly-render.png")
PARTS_JSON = os.path.join(PROJ, "plots", "assembly-parts.json")
OUT = os.path.join(PROJ, "fab", "assembly-top.png")

TITLE = "R53 K-LINE + CAN rev C  \u00b7  ASSEMBLY / TOP VIEW"

# Colour = function. Keys are designators, or a name from TARGETS for a
# callout that points at more than one footprint.
GROUPS = {
    "Power in / 5 V":   ("#d1495b", ["F1", "D1", "D2", "C1", "C2", "U1", "C3"]),
    "K-line":           ("#00798c", ["U2", "C5", "R1", "R3", "R4", "R5"]),
    "CAN":              ("#3d5a80", ["U3", "C6", "D3", "R6"]),
    "MCU / microSD":    ("#e09f3e", ["XIAO", "U4", "C4", "C9", "C10", "J5"]),
    "Shift light out":  ("#6a4c93", ["J4", "R9", "C8"]),
    "Harness / spare":  ("#495057", ["J1", "J6"]),
    "Leave empty":      ("#9aa0a6", ["DNP_R2", "DNP_SPLIT"]),
}

# The XIAO is two footprints (one per castellated edge) and one module; the
# four empty positions share two labels.
TARGETS = {"XIAO": ["J2", "J3"], "DNP_R2": ["R2"], "DNP_SPLIT": ["R7", "R8", "C7"]}

# Not on the BOM. The render still draws them because their footprints carry
# models, so the sheet crosses them out.
DNP = ["R2", "R7", "R8", "C7"]

# Parts with nothing to fit: bare test holes and M3 holes.
NO_CALLOUT_PREFIXES = ("TP", "H")

# callout: (designator text, description, which way round or None)
LABEL = {
    "J1":  ("J1", "OBD2 harness, 6-way", "12V GND GND K H L"),
    "XIAO": ("J2 J3", "XIAO ESP32-S3, flat", "USB-C OVER TOP EDGE"),
    "J4":  ("J4", "Shift light, 3-way", "+5V DATA GND"),
    "J5":  ("J5", "microSD module, flat", "3V3 ON SQUARE PAD"),
    "J6":  ("J6", "Spare header 1x6", None),
    # The MP1584 footprint is the module seen from its back (found on the
    # shift-light carrier, same generator): printed side up is correct.
    "U1":  ("U1", "MP1584 buck module", "LABELS UP, ARROW UP"),
    "U2":  ("U2", "L9637D K-line xcvr", "PIN 1 BOTTOM RIGHT"),
    "U3":  ("U3", "SN65HVD230 CAN xcvr", "PIN 1 TOP LEFT"),
    "U4":  ("U4", "AMS1117-3.3, card rail", "TAB RIGHT"),
    "D1":  ("D1", "SS34 reverse block", "BAND LEFT"),
    "D2":  ("D2", "SMCJ26A TVS", "BAND LEFT"),
    "D3":  ("D3", "PESD1CAN CAN clamp", "SINGLE LEG RIGHT"),
    "F1":  ("F1", "0.5 A PTC, 1206", None),
    "C1":  ("C1", "10 \u00b5F 1206", None),
    "C2":  ("C2", "100 nF 0805", None),
    "C3":  ("C3", "22 \u00b5F 1206", None),
    "C4":  ("C4", "100 nF 0805", None),
    "C5":  ("C5", "100 nF 0805", None),
    "C6":  ("C6", "100 nF 0805", None),
    "C8":  ("C8", "100 \u00b5F 35 V can", "STRIPE RIGHT"),
    "C9":  ("C9", "10 \u00b5F 1206", None),
    "C10": ("C10", "100 nF 0805", None),
    "R1":  ("R1", "1 k\u03a9 2512, K pull-up", None),
    "R3":  ("R3", "4.7 k\u03a9 0805", None),
    "R4":  ("R4", "10 k\u03a9 0805", None),
    "R5":  ("R5", "20 k\u03a9 0805", None),
    "R6":  ("R6", "0 \u03a9 0805", None),
    "R9":  ("R9", "330 \u03a9 0805", None),
    "DNP_R2":    ("R2", "500 \u03a9 option", "LEAVE EMPTY"),
    "DNP_SPLIT": ("R7 R8 C7", "split termination", "LEAVE EMPTY"),
}

NOTES = [
    "Board {w:.1f} x {h:.1f} mm, 2 layer, 1.6 mm. M3 holes H1-H4 in the corners. "
    "Test points TP1-TP15 are bare holes: nothing to fit.",
    "The render draws U1 component side up. Fit it LABELS UP (component side down) "
    "on a ~4 mm stand-off: the footprint is the module's back.",
    "Crossed-out parts (R2, R7, R8, C7) are not on the BOM. "
    "The car's CAN bus is already terminated at both ends.",
    "J2/J3 are one XIAO ESP32-S3 soldered flat on its castellations. "
    "J5's module overhangs the right edge on purpose: that is the card slot.",
    "Render: KiCad raytracer, orthographic, top. Drawing scaled to page; "
    "use the source CAD for dimensions.",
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
    on_board = {p["ref"] for p in parts if not p["ref"].startswith(NO_CALLOUT_PREFIXES)}
    labelled = {ref for key in LABEL for ref in TARGETS.get(key, [key])}
    unlabelled = sorted(on_board - labelled)
    gone = sorted(labelled - on_board)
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

    # mm -> render pixels. Orthographic, so linear. The USB-C plug overhangs
    # the top edge and the microSD card the right, so the width comes from a
    # row low on the board and the height from a column on the 12 V side,
    # where nothing overhangs.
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
        # The XIAO gets one leader to the module's middle, not one per edge.
        if key == "XIAO":
            return [sheet_xy(*centre(key))]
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
        # Parts level with each other (C8/R9, J1/J4) have no natural order, and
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
                    d.text((text_right - ref_w - 16 - cue_w, label_y - 30), cue, font=cue_f, fill=CUE_RED)
                desc_w = d.textlength(desc, font=desc_f)
                d.text((text_right - desc_w, label_y + 4), desc, font=desc_f, fill="#333")
            else:
                text_left = ax + 20
                d.text((text_left, label_y - 44), ref_text, font=ref_f, fill=colour)
                if cue:
                    d.text((text_left + ref_w + 16, label_y - 30), cue, font=cue_f, fill=CUE_RED)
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
