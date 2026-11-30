#!/usr/bin/env python3
"""Specctra export and import around Freerouting. Run with kicad-python.

  kicad-python gen/route.py export      -> build/board.dsn
  kicad-python gen/route.py import      <- build/board.ses

The bottom ground pour goes out as a plane, so the router ties every ground pad
to it with a via and spends no tracks on ground. Import restores the via drills
(KiCad 10 loses them on session import) and removes dangling router stubs.
"""
import os, random, re, sys
from pathlib import Path
import pcbnew as k
import wx
wx.DisableAsserts()
sys.path.insert(0, str(Path(__file__).resolve().parent))
from design import ROOT, NAME

PCB = ROOT / f'{NAME}.kicad_pcb'; PRO = ROOT / f'{NAME}.kicad_pro'
keep = PRO.read_text()
B = k.LoadBoard(str(PCB))


def shuffle_nets(dsn, seed):
    start = dsn.index('(network'); blocks = []; i = dsn.index('(net ', start)
    while True:
        depth = 0; j = i
        while True:
            if dsn[j] == '(': depth += 1
            elif dsn[j] == ')':
                depth -= 1
                if depth == 0: break
            j += 1
        blocks.append((i, j + 1))
        nxt = dsn.find('(', j + 1)
        if nxt < 0 or not dsn.startswith('(net ', nxt): break
        i = nxt
    texts = [dsn[a:b] for a, b in blocks]
    random.Random(seed).shuffle(texts)
    head, tail = dsn[:blocks[0][0]], dsn[blocks[-1][1]:]
    gaps = [dsn[blocks[n][1]:blocks[n + 1][0]] for n in range(len(blocks) - 1)]
    return head + ''.join(t + g for t, g in zip(texts, gaps + [''])) + tail


def drop(uuids):
    """Delete segments and vias by uuid in the saved file (B.Remove is not safe in kicad-python 10.0.8)."""
    uuids = set(uuids)
    if not uuids: return 0
    text = PCB.read_text(); out = []; i = 0; n = 0
    for m in re.finditer(r'\n\t\((segment|arc|via)\b', text):
        if m.start() < i: continue
        depth = 0; j = m.start() + 1
        while True:
            ch = text[j]
            if ch == '(': depth += 1
            elif ch == ')':
                depth -= 1
                if depth == 0: break
            j += 1
        u = re.search(r'\(uuid "([^"]+)"\)', text[m.start():j + 1])
        if u and u.group(1) in uuids: out.append(text[i:m.start()]); i = j + 1; n += 1
    out.append(text[i:]); PCB.write_text(''.join(out)); return n


if sys.argv[1] == 'export':
    out = ROOT / 'build/board.dsn'
    assert k.ExportSpecctraDSN(B, str(out))
    s = out.read_text()
    # 5 um of slack on every clearance, so nothing lands on the limit after rounding
    s = re.sub(r'\(clearance (\d+)(\.\d+)?\)', lambda m: f'(clearance {int(m.group(1)) + 5})', s)
    s = re.sub(r'\(clearance\s+50\s+\(type\s+smd_smd\)\)', '(clearance 205 (type smd_smd))', s)
    seed = os.environ.get('DSN_SEED')
    if seed and seed != '0': s = shuffle_nets(s, int(seed))
    out.write_text(s); print(out)
elif sys.argv[1] == 'import':
    ses = ROOT / 'build/board.ses'; s = ses.read_text()
    assert k.ImportSpecctraSES(B, str(ses))
    res = int(re.search(r'\(resolution um (\d+)\)', s).group(1)); sizes = {}
    for m in re.finditer(r'\(via "Via\[0-1\]_(\d+):(\d+)_um"\s+(-?[\d.]+)\s+(-?[\d.]+)', s):
        dia, drill, x, y = map(float, m.groups())
        sizes[(round(x / (1000 * res), 3), round(-y / (1000 * res), 3))] = (dia / 1000, drill / 1000)
    fixed = 0
    for t in B.GetTracks():
        if isinstance(t, k.PCB_VIA) and not t.IsLocked():
            p = t.GetPosition(); key = (round(k.ToMM(p.x), 3), round(k.ToMM(p.y), 3))
            dia, drill = sizes.get(key, (0.6, 0.3))
            t.SetWidth(k.FromMM(dia)); t.SetDrill(k.FromMM(drill)); fixed += 1
    B.BuildConnectivity(); conn = B.GetConnectivity()
    stubs = [t.m_Uuid.AsString() for t in B.GetTracks() if not isinstance(t, k.PCB_VIA) and not t.IsLocked()
             and t.GetLength() <= k.FromMM(.6) and conn.TestTrackEndpointDangling(t, False)]
    # fan-out vias from board.py that the router did not pick up on the bottom, and
    # their stubs when nothing else on top ends there
    import json, math
    fans = json.loads((ROOT / 'build/handroute.json').read_text()).get('fans', [])
    tr = [t for t in B.GetTracks() if not isinstance(t, k.PCB_VIA)]
    at = lambda p: (k.ToMM(p.x), k.ToMM(p.y))
    near = lambda p, q: math.dist(p, q) < 0.02
    unused = []
    for f in fans:
        v = tuple(f['via'])
        if any(t.GetLayer() == k.B_Cu and (near(at(t.GetStart()), v) or near(at(t.GetEnd()), v)) for t in tr): continue
        for t in B.GetTracks():
            if isinstance(t, k.PCB_VIA) and near(at(t.GetPosition()), v): unused.append(t.m_Uuid.AsString())
        if f['pad'] is None: continue
        pad = tuple(f['pad']); L = math.dist(pad, v)
        stub = [t for t in tr if t.GetLayer() == k.F_Cu and t.IsLocked() and {tuple(round(c, 3) for c in at(t.GetStart())), tuple(round(c, 3) for c in at(t.GetEnd()))}
                == {tuple(round(c, 3) for c in pad), tuple(round(c, 3) for c in v)}]
        def along(p):      # distance from the pad along the stub, or None when p is not on it
            ux, uy = (v[0] - pad[0]) / L, (v[1] - pad[1]) / L
            s = (p[0] - pad[0]) * ux + (p[1] - pad[1]) * uy
            off = abs((p[0] - pad[0]) * uy - (p[1] - pad[1]) * ux)
            return s if off < 0.03 and 0.05 < s <= L + 0.02 else None
        joins = [along(e) for t in tr if t.GetLayer() == k.F_Cu and not t.IsLocked() for e in (at(t.GetStart()), at(t.GetEnd()))]
        joins = [j for j in joins if j is not None]
        unused += [t.m_Uuid.AsString() for t in stub]
        if joins and stub:        # the router joined the stub part-way: keep it up to there
            s = max(joins); end = (pad[0] + (v[0] - pad[0]) * s / L, pad[1] + (v[1] - pad[1]) * s / L)
            n = k.PCB_TRACK(B); n.SetStart(k.VECTOR2I(k.FromMM(pad[0]), k.FromMM(pad[1]))); n.SetEnd(k.VECTOR2I(k.FromMM(end[0]), k.FromMM(end[1])))
            n.SetWidth(stub[0].GetWidth()); n.SetLayer(k.F_Cu); n.SetNet(stub[0].GetNet()); n.SetLocked(True); B.Add(n)
    # nets laid entirely by hand: anything the router added only doubles the locked copper
    HAND = {'GPS_RF', 'USB_DP', 'USB_DM', 'USB_DP_CONN', 'USB_DM_CONN'}
    unused += [t.m_Uuid.AsString() for t in B.GetTracks() if not t.IsLocked() and t.GetNetname() in HAND]
    k.SaveBoard(str(PCB), B); PRO.write_text(keep); n = drop(stubs); m = drop(unused)
    print(f'imported session: {fixed} router vias sized, {n} dangling stubs removed, {m} unused fan-out items removed')
