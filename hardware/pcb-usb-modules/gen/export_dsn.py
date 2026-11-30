#!/usr/bin/env python3
"""
Export the board as Specctra DSN for an external autorouter.

Three things this does that a plain export does not:

  * On a four-layer board In1.Cu and In2.Cu are re-declared as `power`
    layers; on a two-layer board (rev C) the pours are stripped instead,
    so the router lays real tracks for GND. See strip_planes(). KiCad exports
    every copper layer as `signal`, so an autorouter happily runs traces
    straight through what are meant to be solid GND and +3V3 planes --
    which then fragments the pour and orphans everything that relied on
    it.  Marking them `power` keeps routing on F.Cu and B.Cu.

  * The per-class width rules are read back and printed, and the build
    warns if the Power class did not arrive at 0.60 mm.  KiCad 10 exports
    one Specctra class per netclass correctly; what breaks the widths is an
    unreadable .kicad_pro, after which KiCad resets net_settings to a lone
    Default class and every rail routes thin without a single error.

  * KiCad's debug asserts are silenced, so the export does not stop on a
    modal dialog when run headless.

  "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" gen/export_dsn.py [out.dsn]
"""

from __future__ import annotations

import fnmatch
import os
import re
import sys

try:
    import wx
    wx.DisableAsserts()
except Exception:
    pass

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
BOARD_PATH = os.path.join(PROJ, "trackencoder-usb-modules.kicad_pcb")


def plane_layers(board):
    """Copper layers the router must keep its signals off.

    Only inner planes qualify. Rev C is two-layer: the GND pours share
    F.Cu and B.Cu with the signals, which is simply how a two-layer board
    works. Naming B.Cu and F.Cu here would mark both copper layers as
    power and leave the autorouter nowhere to put a track.
    """
    if board.GetCopperLayerCount() <= 2:
        return ()
    return ("In1.Cu", "In2.Cu")


def strip_planes(path):
    """Remove the copper pours from the DSN, so the router routes their nets.

    KiCad exports every filled zone as a Specctra `(plane <net> ...)`, and a
    plane is a promise: the router believes that net is already connected
    everywhere and never lays a track for it. On the four-layer revs the
    promise was true -- In1/In2 really were solid. On a two-layer board the
    "planes" are pours on the two signal layers, and the router's own
    traces slice them up as it works. Whether the refilled pour still forms
    one piece is luck, and on gatecontrol twice it did not: three GND
    islands on the first routed board, and a rebuild that left the module's
    3V3 pin on a 1 mm sliver feeding nothing.

    With the planes gone the router must route GND like any other net, at
    its netclass width. The pours still exist in the .kicad_pcb and refill
    around whatever is routed: copper in parallel with copper, a bonus
    instead of a single point of failure.
    """
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    out = []
    i = 0
    removed = 0
    while True:
        j = text.find("(plane ", i)
        if j < 0:
            out.append(text[i:])
            break
        out.append(text[i:j])
        depth = 0
        k = j
        while k < len(text):
            if text[k] == "(":
                depth += 1
            elif text[k] == ")":
                depth -= 1
                if depth == 0:
                    break
            k += 1
        removed += 1
        i = k + 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("".join(out))
    return removed


# A DSN works in micrometres.
CLASS_RE = re.compile(
    r"\(class\s+kicad_default\s+(?P<nets>[^()]*?)\s*"
    r"(?P<body>\(circuit.*?)\s*\)\s*\)",
    re.S)


def netclass_of(net, patterns, classes):
    """KiCad matches a net to a class by glob, first match winning."""
    for glob, name in patterns:
        if fnmatch.fnmatchcase(net, glob) and name in classes:
            return name
    return "Default"


def verify_netclasses(path):
    r"""Report the width rule the router is actually given, per class.

    Read-only. KiCad 10 exports one Specctra class per netclass with its own
    width rule, so nothing needs rewriting -- an earlier version of this file
    rewrote it anyway, on the KiCad 9 belief that the exporter flattened
    everything into one class, and corrupted the parens doing it.

    What DID silently drop the widths was the .kicad_pro being invalid JSON:
    KiCad cannot read it, resets net_settings to a lone Default class, and
    every rail routes at the default without a single error. So this checks
    the widths reached the DSN and says so, rather than assuming.

    Scans parens rather than matching a regex. The first version used
    `(?:[^()]|\([^()]*\))*?` for the class body, which cannot cross the
    nested `(circuit (use_via ...))` block every class carries -- so it found
    no classes at all and warned that Power had not reached the router while
    Power was sitting in the file with the right width. A checker that cries
    wolf gets ignored, which is worse than not having one.
    """
    with open(path, encoding="utf-8") as fh:
        text = fh.read()

    out = []
    for m in re.finditer(r"\(class\s+(\S+)", text):
        name = m.group(1)
        i, depth = m.start(), 0
        while i < len(text):                    # find this class's extent
            if text[i] == "(":
                depth += 1
            elif text[i] == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        body = text[m.start():i]
        wm = re.search(r"\(width\s+(\d+)\)", body)
        # The nets are everything between the class name and the first
        # sub-expression, however many lines they wrap onto. Cutting at the
        # first "(" avoids caring where the line breaks fall.
        after = body[m.end() - m.start():]
        nets = after.split("(")[0].split()
        out.append((name, len(nets), int(wm.group(1)) if wm else 0))
    return out


def patch_layer_types(path, layers):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    n = 0
    for layer in layers:
        pat = re.compile(r"(\(layer\s+" + re.escape(layer) +
                         r"\s*\(type\s+)signal(\s*\))")
        text, k = pat.subn(r"\1power\2", text)
        if k == 0:                      # multi-line form
            pat2 = re.compile(r"(\(layer\s+" + re.escape(layer) +
                              r"\s*\n\s*\(type\s+)signal(\s*\))")
            text, k = pat2.subn(r"\1power\2", text)
        n += k
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return n


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(PROJ, "fab",
                                                             "board.dsn")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    board = pcbnew.LoadBoard(BOARD_PATH)
    if not pcbnew.ExportSpecctraDSN(board, out):
        raise SystemExit("Specctra export failed")
    layers = plane_layers(board)
    n = patch_layer_types(out, layers)
    stripped = strip_planes(out) if not layers else 0
    written = verify_netclasses(out)
    print("dsn         : %s" % out)
    if layers:
        print("plane layers: %d marked as power (routing stays on F.Cu/B.Cu)" % n)
    else:
        print("plane layers: none -- %d copper layers, both carry signals"
              % board.GetCopperLayerCount())
        print("pours stripped from dsn: %d -- GND routes as tracks" % stripped)
    print("netclasses  : %s" % (", ".join(
        "%s x%d @ %.2f mm" % (c, k, w / 1000.0) for c, k, w in written)
        or "NONE FOUND"))
    thin = [c for c, k, w in written if c in ("Power",) and w < 600]
    if thin or not any(c == "Power" for c, k, w in written):
        print("WARNING: the Power class did not reach the router at 0.60 mm. "
              "Check the .kicad_pro parses as JSON -- when it does not, KiCad "
              "resets net_settings to a lone Default and every rail routes "
              "at 0.25 mm without complaining.")
    if n != len(layers):
        print("WARNING: expected %d, got %d -- check the layer syntax"
              % (len(layers), n))


if __name__ == "__main__":
    main()
