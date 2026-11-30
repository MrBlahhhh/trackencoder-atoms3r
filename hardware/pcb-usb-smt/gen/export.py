#!/usr/bin/env python3
"""Fab outputs from the routed board. Run with kicad-python.

  kicad-python gen/export.py

  fab/gerbers/ + fab/trackencoder-smt-gerbers.zip   gerbers and drill files
  fab/bom-jlc.csv                                   Comment, Designator, Footprint, LCSC Part #
  fab/cpl-jlc.csv                                   Designator, Mid X, Mid Y, Layer, Rotation
  fab/bom-full.csv                                  the same lines with class, stock, price, how each is fitted
  fab/cpl-check.txt                                 how each rotation and placement point was arrived at
  docs/schematic.pdf, docs/board-top.png, docs/board-bottom.png, docs/assembly-top.png

JLC places a part with its EasyEDA footprint, whose zero angle and origin are
whatever its author drew. For every polarised part the EasyEDA footprint is
fetched (by LCSC number), its numbered pads are fitted onto ours at the four
angles, and the CPL carries the angle and point that fit (the pressure node's
gen/jlc_orient.py method). build/stock.json comes from gen/check_stock.py.
"""
import csv, json, math, os, shutil, subprocess, sys, time, zipfile
from pathlib import Path
import pcbnew as k
import wx
wx.DisableAsserts()
sys.path.insert(0, str(Path(__file__).resolve().parent))
from design import *

PCB = ROOT / f'{NAME}.kicad_pcb'; SCH = ROOT / f'{NAME}.kicad_sch'
FAB = ROOT / 'fab'; DOCS = ROOT / 'docs'; CACHE = ROOT / 'build/easyeda'
for d in (FAB, DOCS, CACHE): d.mkdir(parents=True, exist_ok=True)
CLI = os.path.expanduser('~/.local/bin/kicad-cli')
B = k.LoadBoard(str(PCB))
FP = {f.GetReference(): f for f in B.GetFootprints()}


def run(*a):
    r = subprocess.run([CLI, *map(str, a)], capture_output=True, text=True)
    if r.returncode: raise SystemExit(f'kicad-cli {" ".join(map(str, a))}\n{r.stdout}{r.stderr}')


# ---------------------------------------------------------------- gerbers and drill
g = FAB / 'gerbers'
if g.exists(): shutil.rmtree(g)
g.mkdir()
run('pcb', 'export', 'gerbers', '--layers', 'F.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts',
    '--no-protel-ext', '--subtract-soldermask', '-o', str(g) + '/', PCB)
run('pcb', 'export', 'drill', '--format', 'excellon', '--excellon-separate-th', '--excellon-units', 'mm',
    '--generate-map', '--map-format', 'pdf', '-o', str(g) + '/', PCB)
for f in list(g.glob('*.pdf')) + list(g.glob('*.gbrjob')):
    if f.suffix == '.pdf': shutil.move(str(f), str(FAB / f.name))
zp = FAB / f'{NAME}-gerbers.zip'
with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
    for f in sorted(g.iterdir()): z.write(f, f.name)

# ---------------------------------------------------------------- EasyEDA fit
def rotate(pt, deg):
    a = math.radians(deg); x, y = pt
    return (x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a))


def easyeda_pads(lcsc):
    f = CACHE / f'{lcsc}.json'
    if not f.exists():
        out = subprocess.run(['curl', '-s', '-m', '30', f'https://easyeda.com/api/products/{lcsc}/components?version=6.4.19.5'],
                             capture_output=True, text=True).stdout
        try:
            if json.loads(out).get('result'): f.write_text(out)
        except Exception: pass
        time.sleep(1.5)
    try: comp = json.loads(f.read_text())['result']; pk = comp['packageDetail']
    except Exception: return None, {}
    ox, oy = float(pk['dataStr']['head']['x']), float(pk['dataStr']['head']['y'])
    pads = {}
    for s in pk['dataStr']['shape']:
        if s.startswith('PAD~'):
            q = s.split('~'); pads.setdefault(q[8], []).append(((float(q[2]) - ox) * 0.254, (float(q[3]) - oy) * 0.254))
    return pk.get('title', ''), pads


def fit(ours, theirs):
    matched = [n for n in ours if len(theirs.get(n, [])) == len(ours[n])]
    if len(matched) < 2 or len(matched) < 0.6 * len(ours): return None
    best = None
    for ang in (0, 90, 180, 270):
        err = []
        for n in matched:
            for o, t in zip(sorted(ours[n]), sorted(rotate(p, ang) for p in theirs[n])): err.append((t[0] - o[0], t[1] - o[1]))
        mx = sum(e[0] for e in err) / len(err); my = sum(e[1] for e in err) / len(err)
        sc = math.sqrt(sum((e[0] - mx) ** 2 + (e[1] - my) ** 2 for e in err) / len(err))
        if best is None or sc < best[1] - 1e-6: best = (ang, sc, (mx, my), len(matched))
    return best


# Parts whose EasyEDA pads are named differently, with the placement the owner's other
# boards arrived at on JLC's preview: lcsc -> (angle to add, origin offset in the footprint frame, source)
KNOWN = {'C165948': (0, (0.0, -1.57), "from pressure-can-node gen/exports.py (CPL_OFFSET, measured on the OBD dongle's JLC preview)")}
POLARISED = [p for p in PARTS if p['jlc'] and p['ref'][0] in 'UDQJ']
SYMMETRIC = [p for p in PARTS if p['jlc'] and p['ref'][0] not in 'UDQJ']
cpl = {}; log = []
for p in PARTS:
    if not p['jlc']: continue
    f = FP[p['ref']]; pos = f.GetPosition(); rot = f.GetOrientationDegrees() % 360
    x, y = k.ToMM(pos.x), k.ToMM(pos.y)
    how = 'two-terminal or symmetric part: KiCad angle and origin'
    if p in POLARISED:
        ours = {}
        for pad in f.Pads():
            if pad.GetNumber():
                d = pad.GetPosition() - pos
                ours.setdefault(pad.GetNumber(), []).append(rotate((k.ToMM(d.x), k.ToMM(d.y)), -rot))
        name, theirs = easyeda_pads(p['lcsc'])
        r = fit(ours, theirs) if theirs else None
        if p['lcsc'] in KNOWN:
            ang, (ox_, oy_), why = KNOWN[p['lcsc']]
            dx, dy = rotate((ox_, oy_), rot)
            x, y, rot = x + dx, y + dy, (rot + ang) % 360
            how = f'EasyEDA pad names differ from ours, so not fitted: angle +{ang}, point ({ox_:+.2f}, {oy_:+.2f}) mm in the footprint frame, {why}. CHECK IN THE JLC PREVIEW'
        elif r and r[1] < 0.35:
            ang, sc, (ex, ey), n = r
            dx, dy = rotate((-ex, -ey), rot)
            x, y, rot = x + dx, y + dy, (rot + ang) % 360
            how = (f'fitted to EasyEDA footprint "{name}": {n} pad numbers land on ours within {sc:.2f} mm rms at +{ang} deg, '
                   f'its origin {math.hypot(ex, ey):.2f} mm from ours')
        else:
            how = ('NOT FITTED (' + ('no EasyEDA footprint fetched' if not theirs else
                   f'pad numbers differ: theirs {sorted(theirs)[:8]}' if not r else f'best fit {r[1]:.2f} mm rms') +
                   '): KiCad angle and origin sent. CHECK IN THE JLC PREVIEW')
    cpl[p['ref']] = (x, y, rot); log.append(f'{p["ref"]:5} {p["lcsc"]:10} {p["mpn"][:26]:26} KiCad {f.GetOrientationDegrees()%360:5.0f}  CPL {rot:5.0f}  {how}')
key = lambda r: (''.join(c for c in r if c.isalpha()), int(''.join(c for c in r if c.isdigit())))
with open(FAB / 'cpl-jlc.csv', 'w', newline='') as fh:
    w = csv.writer(fh, lineterminator='\n'); w.writerow(['Designator', 'Mid X', 'Mid Y', 'Layer', 'Rotation'])
    for ref in sorted(cpl, key=key):
        x, y, rot = cpl[ref]; w.writerow([ref, f'{x:.4f}mm', f'{BOARD_H - y:.4f}mm', 'top', f'{rot:g}'])
(FAB / 'cpl-check.txt').write_text('CPL origin: bottom-left board corner, Y up. Angles counter-clockwise seen from the top.\n\n' + '\n'.join(sorted(log)) + '\n')

# ---------------------------------------------------------------- BOMs
try: stock = json.load(open(ROOT / 'build/stock.json'))
except Exception: stock = {'checked': 'not run', 'parts': {}}
lines = {}
for p in PARTS:
    if not p['bom']: continue
    lines.setdefault((p['mpn'], p['footprint'], p['lcsc']), []).append(p)
with open(FAB / 'bom-jlc.csv', 'w', newline='') as fh:
    w = csv.writer(fh, lineterminator='\n'); w.writerow(['Comment', 'Designator', 'Footprint', 'LCSC Part #'])
    for (mpn, fp, lcsc), ps in sorted(lines.items(), key=lambda kv: key(kv[1][0]['ref'])):
        if not ps[0]['jlc']: continue
        w.writerow([mpn, ','.join(sorted((p['ref'] for p in ps), key=key)), fp.split(':')[1], lcsc])
total = 0.0
with open(FAB / 'bom-full.csv', 'w', newline='') as fh:
    w = csv.writer(fh, lineterminator='\n')
    w.writerow(['Qty', 'Designator', 'Value', 'MPN', 'Footprint', 'LCSC Part #', 'JLC class', 'JLC stock', 'LCSC stock',
                'Unit price USD (qty 1 break)', 'Line USD', 'Fitted by', 'Notes', f'stock checked {stock["checked"]}'])
    for (mpn, fp, lcsc), ps in sorted(lines.items(), key=lambda kv: key(kv[1][0]['ref'])):
        s = stock['parts'].get(lcsc, {})
        price = s.get('jlc_price') if s.get('jlc_price') is not None else s.get('lcsc_price')
        how = ('BY HAND after assembly (not placed by JLC)' if not ps[0]['jlc'] else
               'JLC through-hole hand soldering' if ps[0]['ref'] in ('J1', 'J4') else
               'JLC, hand soldered on both faces (edge launch)' if ps[0]['ref'] == 'J3' else 'JLC SMT')
        if price is not None and ps[0]['jlc']: total += price * len(ps)
        w.writerow([len(ps), ','.join(sorted((p['ref'] for p in ps), key=key)), ps[0]['value'], mpn, fp.split(':')[1], lcsc,
                    s.get('cls', '?'), s.get('jlc_stock') if s.get('jlc_stock') is not None else 'no figure',
                    s.get('lcsc_stock') if s.get('lcsc_stock') is not None else 'no figure',
                    f'{price:.4f}' if price is not None else '?', f'{price*len(ps):.4f}' if price is not None else '?', how,
                    '; '.join(sorted({p['note'] for p in ps if p['note']}))])

# ---------------------------------------------------------------- drawings
run('sch', 'export', 'pdf', '-o', DOCS / 'schematic.pdf', SCH)
for side in ('top', 'bottom'):
    run('pcb', 'render', '--side', side, '-w', '1800', '-h', '1560', '--quality', 'high', '-o', DOCS / f'board-{side}.png', PCB)
run('pcb', 'export', 'svg', '--layers', 'F.Fab,F.Silkscreen,Edge.Cuts,F.Mask', '--mode-single', '--page-size-mode', '2',
    '--exclude-drawing-sheet', '-o', ROOT / 'build/assembly-top.svg', PCB)
print(f'fab outputs written: {len(cpl)} placements, {sum(1 for kv in lines.values() if kv[0]["jlc"])} JLC BOM lines, '
      f'parts about ${total:.2f} a board at qty-1 prices; gerbers {zp.name} ({zp.stat().st_size//1024} kB)')
