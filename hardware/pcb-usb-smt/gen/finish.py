#!/usr/bin/env python3
"""After routing: top ground pour, stitching vias, fill. Run with kicad-python.

  kicad-python gen/finish.py
"""
import math, sys
from pathlib import Path
import pcbnew as k
import wx
wx.DisableAsserts()
sys.path.insert(0, str(Path(__file__).resolve().parent))
from design import *

PCB = ROOT / f'{NAME}.kicad_pcb'; PRO = ROOT / f'{NAME}.kicad_pro'
keep = PRO.read_text()
B = k.LoadBoard(str(PCB))
MM = k.FromMM
gnd = B.FindNet('GND')
have = {z.GetLayer() for z in B.Zones() if not z.GetIsRuleArea()}
if k.F_Cu not in have:
    z = k.ZONE(B); z.SetLayer(k.F_Cu); z.SetNet(gnd); z.SetZoneName('GND F.Cu')
    o = z.Outline(); o.NewOutline()
    for x, y in ((0, 0), (BOARD_W, 0), (BOARD_W, BOARD_H), (0, BOARD_H)): o.Append(MM(x), MM(y))
    z.SetLocalClearance(MM(.25)); z.SetMinThickness(MM(.25)); z.SetPadConnection(k.ZONE_CONNECTION_FULL)
    z.SetIslandRemovalMode(k.ISLAND_REMOVAL_MODE_ALWAYS); B.Add(z)
filler = k.ZONE_FILLER(B)
filler.Fill(B.Zones())
zones = {z.GetLayer(): z for z in B.Zones() if not z.GetIsRuleArea()}
pads = [(p.GetBoundingBox(), p) for fp in B.GetFootprints() for p in fp.Pads()]
vias = [(k.ToMM(t.GetPosition().x), k.ToMM(t.GetPosition().y)) for t in B.GetTracks() if isinstance(t, k.PCB_VIA)]


def free(x, y, r=0.75):
    """True when a 0.6 mm via at (x, y) sits in ground copper on both layers with room round it."""
    pts = [(x, y)] + [(x + r * math.cos(a * math.pi / 6), y + r * math.sin(a * math.pi / 6)) for a in range(12)]
    for layer in (k.F_Cu, k.B_Cu):
        for px, py in pts:
            if not zones[layer].HitTestFilledArea(layer, k.VECTOR2I(MM(px), MM(py)), 0): return False
    for box, _ in pads:
        b = k.BOX2I(box.GetPosition(), box.GetSize()); b.Inflate(MM(0.45))
        if b.Contains(k.VECTOR2I(MM(x), MM(y))): return False
    return all(math.dist((x, y), v) > 1.2 for v in vias)


def add_via(x, y, dia=.6, drill=.3):
    v = k.PCB_VIA(B); v.SetPosition(k.VECTOR2I(MM(x), MM(y))); v.SetWidth(MM(dia)); v.SetDrill(MM(drill))
    v.SetViaType(k.VIATYPE_THROUGH); v.SetLayerPair(k.F_Cu, k.B_Cu); v.SetNet(gnd); B.Add(v)
    vias.append((x, y))


# 1. Join the pour islands. Bottom tracks cut the bottom pour into pieces and parts
#    cut the top one; a piece that reaches the rest only through one via is one
#    cracked joint from floating. Every via that would join two separate groups goes in.
polys = {L: zones[L].GetFilledPolysList(L) for L in zones}


def island(L, x, y):
    pt = k.VECTOR2I(MM(x), MM(y)); ps = polys[L]
    for i in range(ps.OutlineCount()):
        if ps.Outline(i).PointInside(pt) and not any(ps.Hole(i, h).PointInside(pt) for h in range(ps.HoleCount(i))):
            return (L, i)
    return None


parent = {}
def find(a):
    parent.setdefault(a, a)
    while parent[a] != a:
        parent[a] = parent[parent[a]]; a = parent[a]
    return a
def union(a, b):
    if a is not None and b is not None: parent[find(a)] = find(b)

joins = [(k.ToMM(t.GetPosition().x), k.ToMM(t.GetPosition().y)) for t in B.GetTracks()
         if isinstance(t, k.PCB_VIA) and t.GetNetname() == 'GND']
joins += [(k.ToMM(p.GetPosition().x), k.ToMM(p.GetPosition().y)) for fp in B.GetFootprints() for p in fp.Pads()
          if p.GetNetname() == 'GND' and p.GetAttribute() == k.PAD_ATTRIB_PTH]
for x, y in joins: union(island(k.F_Cu, x, y), island(k.B_Cu, x, y))
bridged = 0
step = 0.4
yy = ANT_KEEPOUT_Y + 0.9
while yy < BOARD_H - 1.0:
    xx = 1.0
    while xx < BOARD_W - 1.0:
        t, b = island(k.F_Cu, xx, yy), island(k.B_Cu, xx, yy)
        if t and b and find(t) != find(b) and free(xx, yy, 0.72):
            add_via(xx, yy); union(t, b); bridged += 1
        xx += step
    yy += step
#     (A point whose 0.34 mm circle is inside both fills is at least 0.34 + 0.25 mm from
#     any other net, which is the via's 0.3 mm radius plus more than the 0.2 mm clearance.)
# 1b. A top island with a ground pad in it and no via of its own (the router found no
#     room beside the pad): look harder, on a fine grid, right up to the pad if need be.
def room(x, y, r, pad_margin):
    pts = [(x, y)] + [(x + r * math.cos(a * math.pi / 8), y + r * math.sin(a * math.pi / 8)) for a in range(16)]
    for layer in (k.F_Cu, k.B_Cu):
        for px, py in pts:
            if not zones[layer].HitTestFilledArea(layer, k.VECTOR2I(MM(px), MM(py)), 0): return False
    for box, pad in pads:
        if pad.GetNetname() == 'GND' and pad_margin is None: continue
        b = k.BOX2I(box.GetPosition(), box.GetSize()); b.Inflate(MM(pad_margin if pad_margin is not None else 0.45))
        if b.Contains(k.VECTOR2I(MM(x), MM(y))): return False
    return all(math.dist((x, y), v) > 0.9 for v in vias)


rescued = 0
for margin in (0.45, 0.32, None):       # None: the via may sit on a ground pad's edge
    yy = ANT_KEEPOUT_Y + 0.9
    while yy < BOARD_H - 0.9:
        xx = 0.9
        while xx < BOARD_W - 0.9:
            t = island(k.F_Cu, xx, yy); b = island(k.B_Cu, xx, yy)
            if t and b and find(t) != find(b) and room(xx, yy, 0.34, margin):
                add_via(xx, yy); union(t, b); rescued += 1
            xx += 0.15
        yy += 0.15
# 1c. Last resort for a group still on its own: the Fine class via, 0.5 / 0.25 mm, which
#     fits where a 0.24 mm circle is inside both fills (0.24 + 0.25 >= 0.25 + 0.2).
fine = 0
yy = ANT_KEEPOUT_Y + 0.9
while yy < BOARD_H - 0.9:
    xx = 0.9
    while xx < BOARD_W - 0.9:
        t = island(k.F_Cu, xx, yy); b = island(k.B_Cu, xx, yy)
        if t and b and find(t) != find(b) and room(xx, yy, 0.24, None):
            add_via(xx, yy, .5, .25); union(t, b); fine += 1
        xx += 0.1
    yy += 0.1
# 2. Ordinary stitching on a 3 mm grid wherever both pours are open.
added = 0
PITCH = 3.0
y = 8.4
while y < BOARD_H - 1.0:
    x = 1.5
    while x < BOARD_W - 1.0:
        if free(x, y): add_via(x, y); added += 1
        x += PITCH
    y += PITCH
filler = k.ZONE_FILLER(B)
filler.Fill(B.Zones())
k.SaveBoard(str(PCB), B); PRO.write_text(keep)
print(f'top pour added, {bridged}+{rescued}+{fine} vias joining pour islands, {added} stitching vias, zones filled')
