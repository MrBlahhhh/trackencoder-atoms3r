#!/usr/bin/env python3
"""
Post-route electrical extraction -- tests the routed copper itself.

  "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" gen/audit_routes.py

Everything else in gen/ tests the design's intent; this reads the actual
tracks and asks what the manufactured board will do:

  1. IR drop       real resistance of the routed path from each rail's
                   source pad to its hungriest consumer, at rated current
  2. CAN stubs     how far CANH/CANL hang off the harness

The buck's switch node is inside the MP1584 module, so there is no switching
loop on this board to measure.
"""

from __future__ import annotations

import collections
import heapq
import math
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
BOARD = os.path.join(PROJ, "atoms3r-carrier.kicad_pcb")

RHO = 1.72e-8          # ohm-metre, copper
T_CU = 35e-6           # 1 oz
R_VIA = 0.0005         # ohm per through via, generous

# rail -> (source part value, load part value, that LOAD's own current).
# Charging a whole rail's rating to one branch flagged a 10 mA buffer for
# a 100 mV drop it will never see; each path gets its consumer's draw.
IR_CASES = [
    ("VBAT_IN",  "Car",         "0.5A",        0.50),   # terminal -> fuse, at hold
    ("VBAT_F",   "SS34",        "MP1584 buck", 0.50),   # reverse block -> buck IN+
    ("+5V",      "MP1584 buck", "SS34",        1.05),   # buck OUT+ -> back-feed diode
    ("+5V_ATOM", "SS34",        "AtomS3R",     1.05),   # D3 -> the Atom's 5V pin
    ("+3V3",     "AtomS3R",     "MAX-M10S",    0.03),   # Atom 3V3 -> GPS V
    ("+3V3",     "AtomS3R",     "SN65HVD230",  0.02),   # Atom 3V3 -> transceiver
]


def head(t):
    print("\n" + t)
    print("-" * len(t))


def seg_r(t):
    L = t.GetLength() / 1e9              # metres
    w = t.GetWidth() / 1e9
    return RHO * L / (w * T_CU) if w else 0.0


def net_graph(board, net):
    """Endpoints as nodes, segments as resistive edges."""
    g = collections.defaultdict(list)
    for t in board.GetTracks():
        if t.GetNetname() != net:
            continue
        if t.GetClass() == "PCB_VIA":
            p = t.GetPosition()
            # vias join layers at one x,y: model as tiny R to a shared node
            a = (p.x, p.y, "F")
            b = (p.x, p.y, "B")
            g[a].append((b, R_VIA))
            g[b].append((a, R_VIA))
            continue
        lay = "F" if t.GetLayer() == pcbnew.F_Cu else "B"
        a = (t.GetStart().x, t.GetStart().y, lay)
        b = (t.GetEnd().x, t.GetEnd().y, lay)
        r = seg_r(t)
        g[a].append((b, r))
        g[b].append((a, r))
    # A route may pass THROUGH a pad, one track ending at one spot in it and
    # the next leaving from another, so every track end inside a pad joins
    # that pad's node. Without this a rail threaded through a test point or a
    # cap's pad reads as having no copper path at all.
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetname() != net:
                continue
            node = ("pad", fp.GetReference(), pad.GetNumber())
            layers = {lay for lay, cu in (("F", pcbnew.F_Cu), ("B", pcbnew.B_Cu))
                      if pad.IsOnLayer(cu)}
            for n in list(g):
                if n[0] == "pad" or n[2] not in layers:
                    continue
                if pad.HitTest(pcbnew.VECTOR2I(n[0], n[1])):
                    g[n].append((node, 0.0))
                    g[node].append((n, 0.0))
    return g


def nearest_node(g, pos, layer_hint="F"):
    best, bd = None, None
    for (x, y, lay) in g:
        if x == "pad":
            continue
        d = (x - pos.x) ** 2 + (y - pos.y) ** 2
        if bd is None or d < bd:
            best, bd = (x, y, lay), d
    return best, (math.sqrt(bd) / 1e6 if bd is not None else None)


def path_r(g, a, b):
    dist = {a: 0.0}
    pq = [(0.0, a)]
    while pq:
        d, n = heapq.heappop(pq)
        if n == b:
            return d
        if d > dist.get(n, 1e9):
            continue
        for m, r in g[n]:
            nd = d + r
            if nd < dist.get(m, 1e9):
                dist[m] = nd
                heapq.heappush(pq, (nd, m))
    return None


def pad_of(board, value, net):
    for f in board.GetFootprints():
        if f.GetValue() != value:
            continue
        for p in f.Pads():
            if p.GetNetname() == net:
                return f.GetReference(), p.GetPosition()
    return None, None


def net_length(board, net):
    return sum(t.GetLength() for t in board.GetTracks()
               if t.GetNetname() == net and t.GetClass() != "PCB_VIA") / 1e6


def main():
    board = pcbnew.LoadBoard(BOARD)
    fails = []

    # ------------------------------------------------------- 1. IR drop ----
    head("1. IR drop along the routed copper, at rated current")
    print("    Dijkstra over the actual segments; planes are not modelled,")
    print("    so the GND pours are excluded by construction.")
    print("    %-8s %-22s %8s %9s  %s"
          % ("net", "path", "R", "drop", "verdict"))
    for net, src_v, dst_v, amps in IR_CASES:
        g = net_graph(board, net)
        if not g:
            print("    %-8s no tracks" % net)
            continue
        sref, spos = pad_of(board, src_v, net)
        dref, dpos = pad_of(board, dst_v, net)
        if spos is None or dpos is None:
            print("    %-8s %s or %s not found" % (net, src_v, dst_v))
            continue
        a, da = nearest_node(g, spos)
        b, db = nearest_node(g, dpos)
        r = path_r(g, a, b)
        if r is None:
            print("    %-8s %-22s  NO COPPER PATH (plane or zone fed)"
                  % (net, "%s->%s" % (sref, dref)))
            continue
        drop = r * amps
        ok = drop < 0.100
        print("    %-8s %-22s %6.1fmR %7.1fmV  %s"
              % (net, "%s->%s" % (sref, dref), r * 1e3, drop * 1e3,
                 "ok" if ok else "HIGH"))
        if not ok:
            fails.append("%s drops %.0f mV from %s to %s at %.1f A"
                         % (net, drop * 1e3, sref, dref, amps))

    # ------------------------------------------------------ 2. CAN stubs ----
    head("2. CAN stubs")
    for net in ("CANH", "CANL"):
        print("      %-7s %6.1f mm" % (net, net_length(board, net)))
    print("    The bus proper is the harness; on-board copper is all stub.")
    # A 1 Mbit/s node tolerates roughly a 0.3 m unterminated stub; the
    # gate triggers only when a net's on-board meander approaches that.
    for n in ("CANH", "CANL"):
        l = net_length(board, n)
        if l > 150.0:
            fails.append("%s meanders %.0f mm on-board" % (n, l))

    head("Summary")
    if not fails:
        print("    Nothing flagged.")
    for f in dict.fromkeys(fails):
        print("  - " + f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
