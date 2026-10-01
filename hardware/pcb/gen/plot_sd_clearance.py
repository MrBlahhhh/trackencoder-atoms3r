#!/usr/bin/env python3
"""
Draw the space a microSD module has around J5, to scale, with the obstacles.

This exists because J5 is a bare `PinSocket_1x06` footprint: it describes the
socket, not the module standing in it. That is the same gap that let five
parts be placed underneath the 5 V module until its footprint was given the
module's body as a courtyard -- DRC cannot object to a collision with a part
that is not on the board.

Until the module's real outline is known this draws the envelope it has to fit
inside, at scale, so a physical part can be measured against it.

Two interpreters, because neither has both halves: KiCad's Python has pcbnew
and no matplotlib, the system Python has matplotlib and no pcbnew. So the
geometry is dumped to JSON by one and drawn by the other.

  "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" gen/dump_geom.py
  python gen/plot_sd_clearance.py
"""

from __future__ import annotations

import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
GEOM = os.path.join(os.environ.get("TEMP", "/tmp"), "board_geom.json")
OUT = os.path.join(PROJ, "plots", "sd-module-clearance.png")

# Common sizes for a 6-pin microSD breakout, drawn dashed for comparison.
# These are GUESSES. Measure the real part -- that is the whole point.
CANDIDATES = [
    ("Catalex style, approx 25 x 15 mm", 25.0, 15.0, "#ff6b6b"),
    ("compact, approx 15 x 15 mm",       15.0, 15.0, "#4dabf7"),
]


def main():
    d = json.load(open(GEOM))
    bx0, by0, bw, bh = d["board"]
    bx1, by1 = bx0 + bw, by0 + bh
    pads = d["j5"]
    px = pads[0][0]
    ytop, ybot = pads[0][1], pads[-1][1]

    fig, ax = plt.subplots(figsize=(12, 8))
    ax.add_patch(Rectangle((bx0, by0), bw, bh, facecolor="#12452e",
                           edgecolor="#7fd4a8", lw=2.5, zorder=0))

    for ref, val, x, y, w, h in d["parts"]:
        if ref == "J5":
            continue
        near = (x < px + 32 and x + w > px - 32
                and y < ybot + 22 and y + h > ytop - 22)
        ax.add_patch(Rectangle((x, y), w, h,
                               facecolor="#f0c674" if near else "#3f5c4d",
                               edgecolor="#111", lw=0.6,
                               alpha=1.0 if near else 0.45, zorder=2))
        if near and w > 2.2 and h > 1.4:
            ax.text(x + w / 2, y + h / 2, ref, ha="center", va="center",
                    fontsize=7.5, zorder=4, color="#111", weight="bold")

    for x, y, n in pads:
        ax.plot(x, y, "s", ms=10, color="#ffd23f", mec="#111", mew=1.2, zorder=6)
    ax.annotate("J5  microSD socket", xy=(px, ytop), xytext=(px - 34, ytop - 11),
                color="#ffd23f", fontsize=12, weight="bold", zorder=8,
                arrowprops=dict(arrowstyle="->", color="#ffd23f", lw=1.8))

    right = bx1 - px
    ax.annotate("", xy=(bx1, ybot + 3.5), xytext=(px, ybot + 3.5),
                arrowprops=dict(arrowstyle="<->", color="#ffffff", lw=1.8))
    ax.text((px + bx1) / 2, ybot + 6.0,
            "%.1f mm from the pin row to the board edge" % right,
            ha="center", color="#ffffff", fontsize=11, weight="bold")

    ax.annotate("", xy=(px + 2.2, ytop), xytext=(px + 2.2, ybot),
                arrowprops=dict(arrowstyle="<->", color="#ffd23f", lw=1.6))
    ax.text(px + 3.2, (ytop + ybot) / 2, "%.1f mm\n6 pins" % (ybot - ytop),
            color="#ffd23f", fontsize=10, va="center", ha="left", weight="bold")

    mod = d.get("module")
    if mod:
        mx, my, mw, mh = mod
        ax.add_patch(Rectangle((mx, my), mw, mh, facecolor="#4dabf7",
                               alpha=0.22, edgecolor="#4dabf7", ls="--",
                               lw=2.6, zorder=6))
        ax.text(mx + mw / 2, my + mh / 2,
                "microSD module\n%.0f x %.0f mm\nstands 8.5 mm up" % (mw, mh),
                ha="center", va="center", color="#ffffff", fontsize=11,
                weight="bold", zorder=8)
        over = (mx + mw) - bx1
        ax.text(bx0 + 2.0, by1 + 6.0,
                "Module faces OUTWARD on purpose: overhangs the board edge\n"
                "by %.1f mm so the card stays reachable with the case on."
                % over,
                color="#4dabf7", fontsize=12, weight="bold", va="center")
        under = [r for r, v, x, y, w, h in d["parts"]
                 if r not in ("J5",) and x < mx + mw and x + w > mx
                 and y < my + mh and y + h > my and not r.startswith("H")]
        ax.text(bx0 + 2.0, by1 + 12.5,
                "Underneath it, clearing by ~6 mm: %s" % (", ".join(sorted(under)) or "nothing"),
                color="#f0c674", fontsize=11, weight="bold", va="center")

    ax.set_xlim(bx0 - 12, bx1 + 14)
    ax.set_ylim(by1 + 20, by0 - 14)
    ax.set_aspect("equal")
    ax.set_xlabel("mm", color="#ddd")
    ax.tick_params(colors="#aaa")
    ax.set_facecolor("#1b1b1b")
    ax.set_title("microSD module at J5, as placed  —  board 90 x 64 mm\n"
                 "outline read off the board's F.Fab layer, not assumed",
                 fontsize=13, weight="bold", color="#fff")
    ax.grid(alpha=0.12)
    fig.tight_layout()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    fig.savefig(OUT, dpi=150, facecolor="#1b1b1b")
    print("wrote %s" % OUT)
    print("J5 pin row x=%.2f, y=%.2f..%.2f" % (px, ytop, ybot))
    print("clear to the right: %.2f mm (edge at x=%.2f)" % (right, bx1))


if __name__ == "__main__":
    sys.exit(main())
