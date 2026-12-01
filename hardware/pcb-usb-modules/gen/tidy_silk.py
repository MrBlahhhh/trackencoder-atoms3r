#!/usr/bin/env python3
"""
Make the silkscreen legible on a dense board.

Straight out of the placer every footprint carries two pieces of text at
the library's default size, sitting wherever the library put them.  At
168 parts on 84 x 74 mm that is 128 labels overlapping each other and 96
sitting on pads -- none of it wrong electrically, all of it useless when
you are looking for R29 with a meter.

Three things fix most of it:

  * Hide the value field.  "100nF" is schematic information; the board
    already says C24, and the BOM says what C24 is.
  * Shrink references to 0.8 mm.  That is the floor -- both the
    board's own minimum text rule and the smallest silkscreen JLC
    prints legibly -- but it is well under the library default and
    frees up a lot of room.
  * Put each reference in the first free spot around its own part, trying
    the same spots in the same order for every part -- right, left,
    above, below, then the corners -- testing against pads, silk outlines,
    the board edge and the labels already placed. The old rule was "the
    least crowded spot", which on a board with room everywhere meant the
    library's default position, and those differ per footprint: refs
    ended up above one part, beside the next, rotated with a third.
  * Read every reference horizontally, whatever the part's rotation.
  * Print the two soldered-on modules' refs inside their own outlines,
    where a carrier board normally has them, and print nothing for the
    mounting holes or the screw terminals: "H3" says nothing a hole does
    not, and the terminals already carry a net name over every pin.

Anything that genuinely has nowhere to go is hidden and reported, rather
than being dropped somewhere worse.

  "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" gen/tidy_silk.py

Copper is not touched, so this is safe to run on a finished board.
"""

from __future__ import annotations

import os

try:
    import wx
    wx.DisableAsserts()
except Exception:
    pass

# KiCad's bundled Python on Linux (the AppImage) has no numpy and its launcher
# overwrites PYTHONPATH, so a directory holding a numpy built for that Python
# is taken from KICAD_PY_EXTRA instead. Windows' KiCad Python ships numpy.
import os as _os, sys as _sys
# Default on hermes: ~/Applications/kicad-py311-extra (numpy 2.2.6 for Python 3.11).
_extra = _os.environ.get("KICAD_PY_EXTRA") or _os.path.expanduser("~/Applications/kicad-py311-extra")
for _p in filter(None, _extra.split(_os.pathsep)):
    if _p not in _sys.path:
        _sys.path.append(_p)
import numpy as np
import pcbnew
from pcbnew import FromMM, ToMM, VECTOR2I

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
BOARD_PATH = os.path.join(PROJ, "trackencoder-usb-modules.kicad_pcb")

TEXT_H = 0.8          # reference height, mm -- the board's minimum,
TEXT_W = 0.8          # and the smallest JLC prints reliably
TEXT_PEN = 0.15       # stroke width, mm -- JLC's minimum silk line
RES = 0.2             # occupancy grid pitch, mm
GAP = 0.4             # clearance from the part's own body. The grid
                      # rounds boxes outward by a cell, so under about
                      # 0.3 a spot touching a neighbour's outline is
                      # charged for it and skipped.
CHAR_W = 0.75         # glyph advance as a fraction of text height
EDGE_KEEP = 0.2       # silk-to-edge-cut clearance, mm
OFF_BOARD = 10 ** 6   # sentinel cost: this spot is not a spot

# No reference printed: the holes, the connectors and the test points,
# whose pins are already labelled by net in gen/generate_pcb.py or by the
# module outline, and the logo on the back.
UNLABELLED = ("H", "J", "TP", "LOGO")
# Refs printed inside the part's own outline rather than beside it: the
# buck module, whose outline is big enough to read as a box with a name.
INSIDE = ("SN65HVD230",)   # U1: between its pin rows, under the GPS board where room is short


def mm(v):
    return FromMM(v)


def text_box(ref, x, y):
    """Modelled bounding box of a reference drawn centred at x, y.

    Kept for the initial sizing only. It is an UNDER-estimate: KiCad draws a
    2-character reference at 0.8 mm in a box 1.67 x 1.47, where this returns
    1.35 x 0.95. Half a millimetre of height does not sound like much until
    the difference is the board edge -- the clipping penalty in cost() never
    fired, and J1, J2 and J3 were placed hanging off the bottom of the board
    through a run that reported "still crowded: 0". Anything deciding a
    position calls real_box() and asks KiCad.
    """
    w = max(len(ref), 1) * TEXT_W * CHAR_W + TEXT_PEN
    h = TEXT_H + TEXT_PEN
    return (x - w / 2.0, y - h / 2.0, x + w / 2.0, y + h / 2.0)


def real_box(ref, x, y):
    """Where KiCad will actually put ink, with the text moved to (x, y)."""
    ref.SetPosition(VECTOR2I(mm(x), mm(y)))
    bb = ref.GetBoundingBox()
    return (ToMM(bb.GetLeft()), ToMM(bb.GetTop()),
            ToMM(bb.GetRight()), ToMM(bb.GetBottom()))


class Occupancy:
    """What the silkscreen has to keep off, at RES resolution."""

    def __init__(self, board):
        box = board.GetBoardEdgesBoundingBox()
        # The real edge, so a spot that runs off it can be refused outright
        # rather than merely charged for. EDGE_KEEP is the fab's silk-to-edge
        # rule: ink that crosses the route is ink that gets cut in half.
        self.ex0, self.ey0 = ToMM(box.GetLeft()), ToMM(box.GetTop())
        self.ex1, self.ey1 = ToMM(box.GetRight()), ToMM(box.GetBottom())
        self.x0, self.y0 = ToMM(box.GetLeft()), ToMM(box.GetTop())
        self.nx = int(ToMM(box.GetWidth()) / RES) + 2
        self.ny = int(ToMM(box.GetHeight()) / RES) + 2
        self.grid = np.zeros((self.ny, self.nx), np.int32)

    def _slice(self, x0, y0, x1, y1):
        j0 = max(0, int((x0 - self.x0) / RES))
        j1 = min(self.nx, int((x1 - self.x0) / RES) + 1)
        i0 = max(0, int((y0 - self.y0) / RES))
        i1 = min(self.ny, int((y1 - self.y0) / RES) + 1)
        return i0, i1, j0, j1

    def block(self, x0, y0, x1, y1):
        i0, i1, j0, j1 = self._slice(x0, y0, x1, y1)
        if i0 < i1 and j0 < j1:
            self.grid[i0:i1, j0:j1] += 1

    def offboard(self, x0, y0, x1, y1):
        """True if any of the box is outside the edge cut, or too near it."""
        return (x0 < self.ex0 + EDGE_KEEP or y0 < self.ey0 + EDGE_KEEP or
                x1 > self.ex1 - EDGE_KEEP or y1 > self.ey1 - EDGE_KEEP)

    def cost(self, x0, y0, x1, y1):
        """How crowded a box is. Off the board is not a cost, it is a no."""
        if self.offboard(x0, y0, x1, y1):
            return OFF_BOARD
        i0, i1, j0, j1 = self._slice(x0, y0, x1, y1)
        if i0 >= i1 or j0 >= j1:
            return OFF_BOARD
        return int(self.grid[i0:i1, j0:j1].sum())


def main():
    board = pcbnew.LoadBoard(BOARD_PATH)
    occ = Occupancy(board)

    # Pads and part bodies are what a label must not land on. The body is
    # taken as the footprint's own silkscreen: the terminals and the two
    # modules draw a box, and a ref inside someone else's box is a ref that
    # disappears under the part.
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            bb = pad.GetBoundingBox()
            occ.block(ToMM(bb.GetLeft()), ToMM(bb.GetTop()),
                      ToMM(bb.GetRight()), ToMM(bb.GetBottom()))
        for g in fp.GraphicalItems():
            if g.GetLayer() != pcbnew.F_SilkS or isinstance(g, pcbnew.PCB_FIELD):
                continue
            bb = g.GetBoundingBox()
            occ.block(ToMM(bb.GetLeft()), ToMM(bb.GetTop()),
                      ToMM(bb.GetRight()), ToMM(bb.GetBottom()))

    # Free silkscreen text belongs to the board, not to a footprint, so none
    # of the loops below can see it. Until this was here, the terminal pin
    # labels went down first and then J1, J2, J3 and D4 were parked straight
    # on top of them -- the designators printed over "+12V" and "CANL", and
    # both were unreadable.
    for d in board.GetDrawings():
        if isinstance(d, pcbnew.PCB_TEXT) and d.GetLayer() == pcbnew.F_SilkS:
            bb = d.GetBoundingBox()
            occ.block(ToMM(bb.GetLeft()), ToMM(bb.GetTop()),
                      ToMM(bb.GetRight()), ToMM(bb.GetBottom()))

    hidden = moved = stuck = 0
    dropped = []
    for fp in board.GetFootprints():
        val = fp.Value()
        if val.IsVisible():
            val.SetVisible(False)
            hidden += 1

        ref = fp.Reference()
        text = fp.GetReference()
        if text.startswith(UNLABELLED):
            ref.SetVisible(False)
            hidden += 1
            continue
        ref.SetVisible(True)
        ref.SetTextSize(VECTOR2I(mm(TEXT_W), mm(TEXT_H)))
        ref.SetTextThickness(mm(TEXT_PEN))
        # The text angle is relative to the footprint, so a part turned 90
        # prints its ref turned 90 with it. Undo the rotation.
        ref.SetTextAngle(pcbnew.EDA_ANGLE(-fp.GetOrientationDegrees(),
                                          pcbnew.DEGREES_T))
        ref.SetLayer(pcbnew.B_SilkS if fp.IsFlipped() else pcbnew.F_SilkS)

        body = fp.GetBoundingBox(False, False)      # pads and outline, no text
        bx0, by0 = ToMM(body.GetLeft()), ToMM(body.GetTop())
        bx1, by1 = ToMM(body.GetRight()), ToMM(body.GetBottom())
        cx, cy = (bx0 + bx1) / 2.0, (by0 + by1) / 2.0
        w = max(len(text), 1) * TEXT_W * CHAR_W + TEXT_PEN
        h = TEXT_H + TEXT_PEN

        here = ToMM(ref.GetPosition().x), ToMM(ref.GetPosition().y)
        if fp.GetValue() in INSIDE:
            # Its own outline is blocked in the grid like everyone else's,
            # so this is placed by fiat: a big empty box with its name in
            # the middle is what the outline is for.
            ref.SetPosition(VECTOR2I(mm(cx), mm(cy)))
            moved += 1
            continue

        above, below = by0 - GAP - h / 2.0, by1 + GAP + h / 2.0
        left, right = bx0 - GAP - w / 2.0, bx1 + GAP + w / 2.0
        # The same order for every part, and the first free spot wins:
        # to the right, then left, above, below, then the corners. Right
        # first because the parts stand in columns with air on that side,
        # and a column of parts with its names down one edge reads like a
        # list. A part boxed in on every side still often has a corner
        # free, and a corner beats both of the alternatives -- printing
        # over a neighbour, or not printing. The library's own position is
        # not on the list; it is different for every footprint, which is
        # the opposite of the point.
        spots = [(right, cy), (left, cy), (cx, above), (cx, below),
                 (right, above), (left, above),
                 (right, below), (left, below)]
        best, best_cost = None, None
        for x, y in spots:
            c = occ.cost(*real_box(ref, x, y))
            if best_cost is None or c < best_cost:
                best, best_cost = (x, y), c
            if c == 0:
                break

        if best_cost >= OFF_BOARD:
            # Every candidate is off the board or over something. Printing it
            # anyway is the one option that is strictly worse than not
            # printing it: silk across the edge cut comes back sliced, and
            # silk over a neighbour's label costs two labels instead of one.
            ref.SetVisible(False)
            ref.SetPosition(VECTOR2I(mm(here[0]), mm(here[1])))
            dropped.append(text)
            continue

        ref.SetPosition(VECTOR2I(mm(best[0]), mm(best[1])))
        if best != here:
            moved += 1
        if best_cost > 0:
            stuck += 1
        occ.block(*real_box(ref, best[0], best[1]))

    board.Save(BOARD_PATH)
    print("values hidden      : %d" % hidden)
    print("references resized : %d at %.1f mm" % (len(board.GetFootprints()),
                                                  TEXT_H))
    print("references moved   : %d" % moved)
    print("still crowded      : %d" % stuck)
    if dropped:
        print("references dropped : %d (nowhere legal) -- %s"
              % (len(dropped), ", ".join(sorted(dropped))))
    print("saved              : %s" % BOARD_PATH)


if __name__ == "__main__":
    main()
