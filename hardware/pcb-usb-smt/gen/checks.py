#!/usr/bin/env python3
"""The gates. Run with kicad-python after routing; exits non-zero on any FAIL.

  kicad-python gen/checks.py

Reads the schematic netlist (build/netlist.xml), the ERC and DRC reports
(build/erc.json, build/drc.json) and the routed board, and writes
build/checks.txt. The expected pin map below is written out from the design
brief on purpose, not taken from design.py, so a slip in the tables shows.
"""
import json, math, sys
import xml.etree.ElementTree as ET
from pathlib import Path
import pcbnew as k
import wx
wx.DisableAsserts()
sys.path.insert(0, str(Path(__file__).resolve().parent))
from design import (ROOT, NAME, BOARD_W, BOARD_H, HOLE_INSET, ANT_KEEPOUT_Y, NETCLASS, NET_CLASS, BOARD_MIN, PARTS)

OUT = []
FAILS = 0


def say(ok, what, detail=''):
    global FAILS
    if not ok: FAILS += 1
    OUT.append(f'{"PASS" if ok else "FAIL"}  {what}' + (f'  [{detail}]' if detail else ''))


def note(s): OUT.append('      ' + s)


mm = k.ToMM
B = k.LoadBoard(str(ROOT / f'{NAME}.kicad_pcb'))
FP = {f.GetReference(): f for f in B.GetFootprints()}

# ------------------------------------------------------------ 1. ERC / DRC
erc = json.load(open(ROOT / 'build/erc.json'))
ev = [x for s in erc.get('sheets', []) for x in s.get('violations', [])]
say(len(ev) == 0, 'ERC, every severity', f'{len(ev)} violations')
drc = json.load(open(ROOT / 'build/drc.json'))
nv, nu, npar = len(drc['violations']), len(drc['unconnected_items']), len(drc.get('schematic_parity', []))
say(nv == 0 and nu == 0 and npar == 0, 'DRC, every severity, with schematic parity',
    f'{nv} violations, {nu} unconnected, {npar} parity')

# ------------------------------------------------------------ 2. pin map, schematic and copper
ESP_PIN = {0: 27, 1: 39, 2: 38, 4: 4, 5: 5, 6: 6, 7: 7, 8: 12, 14: 22, 15: 8, 16: 9, 19: 13, 20: 14, 21: 23,
           35: 28, 36: 29, 37: 30, 38: 31, 39: 32, 41: 34, 42: 35, 47: 24, 48: 25}      # GPIO -> module pin (datasheet table 3)
SAME = [  # each row: pins that must share one net; 'Gn' is the module pin of GPIOn
    ('CAN TX GPIO6 -> SN65HVD230 D', ['G6', 'U2.1']), ('CAN RX GPIO5 <- SN65HVD230 R', ['G5', 'U2.4']),
    ('CANH: transceiver 7, PESD pin 1, J1 pin 1, probe', ['U2.7', 'D1.1', 'J1.1', 'TP4.1']),
    ('CANL: transceiver 6, PESD pin 2, J1 pin 2, probe', ['U2.6', 'D1.2', 'J1.2', 'TP5.1']),
    ('GPS: ESP TX GPIO38 -> module RXD', ['G38', 'U4.3', 'TP9.1']),
    ('GPS: ESP RX GPIO8 <- module TXD', ['G8', 'U4.2', 'TP8.1']),
    ('GPS TIMEPULSE -> GPIO7, probe', ['G7', 'U4.4', 'TP6.1']),
    ('GPS RF_IN -> SMA centre -> bias inductor', ['U4.11', 'J3.5', 'L1.1']),
    ('bias: 27 nH - 10R / 10 nF node', ['L1.2', 'R5.1', 'C9.1']), ('bias: 10R - VCC_RF', ['R5.2', 'U4.14']),
    ('GPS RESET_N on its test pad only', ['U4.9', 'TP10.1']), ('GPS SAFEBOOT_N on its test pad only', ['U4.18', 'TP11.1']),
    ('GPS V_BCKP on its test pad only', ['U4.6', 'TP12.1']),
    ('IMU SDA GPIO1, pull-up', ['G1', 'U6.14', 'R6.2']), ('IMU SCL GPIO2, pull-up', ['G2', 'U6.13', 'R7.2']),
    ('IMU INT1 -> GPIO4', ['G4', 'U6.4']),
    ('LED: GPIO47 -> 330R', ['G47', 'R8.1']), ('LED: 330R -> WS2812B DIN', ['R8.2', 'D2.3']),
    ('user button GPIO41', ['G41', 'SW2.1']), ('BOOT button GPIO0', ['G0', 'SW3.1']),
    ('EN: reset button, 10k, 1 uF', ['U1.3', 'SW1.1', 'R1.2', 'C3.1']),
    ('spare GPIO39 -> J4 pin 2, probe', ['G39', 'J4.2', 'TP7.1']),
    ('USB D- GPIO19 -> USBLC6 I/O2', ['G19', 'U5.3']), ('USB D+ GPIO20 -> USBLC6 I/O1', ['G20', 'U5.1']),
    ('USB-C D- (A7, B7) -> USBLC6 I/O2', ['J2.A7', 'J2.B7', 'U5.4']), ('USB-C D+ (A6, B6) -> USBLC6 I/O1', ['J2.A6', 'J2.B6', 'U5.6']),
    ('CC1 5.1k', ['J2.A5', 'R2.1']), ('CC2 5.1k', ['J2.B5', 'R3.1']),
    ('VBUS -> fuse, USBLC6 VBUS', ['J2.A4', 'J2.A9', 'J2.B4', 'J2.B9', 'F1.1', 'U5.5']),
    ('+5V: fuse -> LDO IN and EN, LED, backlight resistor, probe', ['F1.2', 'U3.6', 'U3.4', 'D2.4', 'R9.1', 'TP1.1', 'C4.1', 'C12.1']),
    ('+3V3: LDO OUT and SNS, module, CAN, GPS VCC and V_IO, IMU VDD/VDDIO/CSB, LCD VDD, J4 pin 1, probe',
     ['U3.1', 'U3.2', 'U1.2', 'U2.3', 'U4.8', 'U4.7', 'U6.8', 'U6.5', 'U6.12', 'LCD1.4', 'J4.1', 'TP2.1', 'R1.1', 'R6.1', 'R7.1']),
    ('GND: IMU SDO (0x68), PESD pin 3, Rs resistor, CC resistors, USB shell, SMA legs, terminals',
     ['U6.1', 'U6.6', 'U6.7', 'D1.3', 'R4.2', 'R2.2', 'R3.2', 'J2.SH', 'J2.A1', 'J2.B12', 'J3.1', 'J3.2', 'J3.3', 'J3.4',
      'J1.3', 'J4.3', 'U1.1', 'U1.40', 'U1.41', 'U3.3', 'U3.5', 'U3.7', 'U4.1', 'U4.10', 'U4.12', 'U2.2', 'U5.2', 'D2.2',
      'Q1.2', 'R10.2', 'LCD1.1', 'LCD1.5', 'LCD1.6', 'LCD1.12', 'SW1.2', 'SW2.2', 'SW3.2', 'TP3.1']),
    ('SN65HVD230 Rs -> 0R', ['U2.8', 'R4.1']),
    ('LCD MOSI GPIO21 -> panel SDA (pin 10)', ['G21', 'LCD1.10']), ('LCD SCK GPIO15 -> panel SCL (pin 9)', ['G15', 'LCD1.9']),
    ('LCD CS GPIO14 -> panel CS (pin 8)', ['G14', 'LCD1.8']), ('LCD DC GPIO42 -> panel D/C (pin 7)', ['G42', 'LCD1.7']),
    ('LCD RST GPIO48 -> panel RESET (pin 11)', ['G48', 'LCD1.11']),
    ('backlight: GPIO16 -> gate, pull-down', ['G16', 'Q1.1', 'R10.1']),
    ('backlight: drain -> LEDK (pin 2)', ['Q1.3', 'LCD1.2']), ('backlight: 100R -> LEDA (pin 3)', ['R9.2', 'LCD1.3']),
]
OPEN = ['G35', 'G36', 'G37', 'U4.5', 'U4.13', 'U4.15', 'U4.16', 'U4.17', 'U6.2', 'U6.3', 'U6.9', 'U6.10', 'U6.11', 'U2.5']
pin = lambda s: ('U1', str(ESP_PIN[int(s[1:])])) if s[0] == 'G' and s[1:].isdigit() else tuple(s.split('.'))
sch = {}
for net in ET.parse(ROOT / 'build/netlist.xml').getroot().findall('nets/net'):
    for node in net.findall('node'): sch[(node.attrib['ref'], node.attrib['pin'])] = net.attrib['name']
pcb = {}
for ref, f in FP.items():
    for p in f.Pads():
        if p.GetNumber(): pcb.setdefault((ref, p.GetNumber()), set()).add(p.GetNetname())
bad = []
for what, pins in SAME:
    for src, table in (('schematic', sch), ('board', pcb)):
        nets = set()
        for s in pins:
            v = table.get(pin(s))
            nets |= (v if isinstance(v, set) else {v})
        if len(nets) != 1 or None in nets or any(n.startswith('unconnected') for n in nets):
            bad.append(f'{what}: {src} has {sorted(map(str, nets))}')
# nets must also be distinct from each other (no two rows merged)
first = {}
for what, pins in SAME:
    n = sch.get(pin(pins[0]))
    if n in first: bad.append(f'{what} shares net {n} with {first[n]}')
    first[n] = what
say(not bad, f'pin map: {len(SAME)} nets, schematic netlist and board pads agree with the brief', '; '.join(bad))
bad = [s for s in OPEN if not str(sch.get(pin(s), '')).startswith('unconnected') or
       not all(n.startswith('unconnected') for n in pcb.get(pin(s), {'x'}))]
say(not bad, 'pins that must stay open are open (GPIO35/36/37, unused GPS and IMU pins)', ' '.join(bad))
members = {}
for (ref, p), n in sch.items(): members.setdefault(n, []).append(f'{ref}.{p}')
for n, want in (('GPS_RESET_N', 2), ('GPS_SAFEBOOT_N', 2), ('GPS_VBCKP', 2), ('CC1', 2), ('CC2', 2)):
    say(len(members.get(n, [])) == want, f'{n} goes nowhere else', ' '.join(sorted(members.get(n, []))))

# ------------------------------------------------------------ 3. general layout rules
say(BOARD_W <= 100 and BOARD_H <= 100, 'board inside the JLC 100 x 100 mm tier', f'{BOARD_W:g} x {BOARD_H:g} mm')
bb = B.GetBoardEdgesBoundingBox()
say(abs(mm(bb.GetWidth()) - BOARD_W) < 0.2 and abs(mm(bb.GetHeight()) - BOARD_H) < 0.2, 'outline is the rectangle in design.py',
    f'{mm(bb.GetWidth()):.2f} x {mm(bb.GetHeight()):.2f} incl. 0.1 line')
say(B.GetCopperLayerCount() == 2, 'two copper layers')
back = [r for r, f in FP.items() if f.GetLayer() != k.F_Cu]
say(not back, 'every part on the top side', ' '.join(back))
holes = sorted((mm(f.GetPosition().x), mm(f.GetPosition().y)) for r, f in FP.items() if r.startswith('H'))
want = sorted([(HOLE_INSET, HOLE_INSET), (BOARD_W - HOLE_INSET, HOLE_INSET), (HOLE_INSET, BOARD_H - HOLE_INSET), (BOARD_W - HOLE_INSET, BOARD_H - HOLE_INSET)])
say(holes == want, 'an M3 hole in each corner, 3.5 mm in', str(holes))
HEAD = 3.0      # M3 pan head radius, with a little to spare
worst = (99, '')
for hx, hy in holes:
    for r, f in FP.items():
        if r.startswith('H'): continue
        for p in f.Pads():
            box = p.GetBoundingBox()
            dx = max(mm(box.GetLeft()) - hx, 0, hx - mm(box.GetRight())); dy = max(mm(box.GetTop()) - hy, 0, hy - mm(box.GetBottom()))
            d = math.hypot(dx, dy)
            if d < worst[0]: worst = (d, f'{r} pad {p.GetNumber()} to hole at ({hx:g},{hy:g})')
        cy = f.GetCourtyard(k.F_CrtYd)
        if cy.OutlineCount():
            box = cy.BBox()
            dx = max(mm(box.GetLeft()) - hx, 0, hx - mm(box.GetRight())); dy = max(mm(box.GetTop()) - hy, 0, hy - mm(box.GetBottom()))
            d = math.hypot(dx, dy)
            if d < worst[0]: worst = (d, f'{r} courtyard to hole at ({hx:g},{hy:g})')
say(worst[0] >= HEAD, f'mounting holes clear of every part by a screw head ({HEAD} mm from the hole centre)',
    f'nearest: {worst[1]}, {worst[0]:.2f} mm')

# track widths against the net classes
tracks = [t for t in B.GetTracks() if not isinstance(t, k.PCB_VIA)]
vias = [t for t in B.GetTracks() if isinstance(t, k.PCB_VIA)]
narrow = {}
for t in tracks:
    cls = NET_CLASS.get(t.GetNetname(), 'Default'); w = mm(t.GetWidth())
    if w + 1e-6 < NETCLASS[cls]['track']:
        narrow.setdefault((t.GetNetname(), cls), []).append((round(w, 3), mm(t.GetLength()), t.IsLocked()))
say(min(mm(t.GetWidth()) for t in tracks) >= BOARD_MIN['track'] - 1e-6, 'no track under the 0.2 mm board minimum',
    f'narrowest {min(mm(t.GetWidth()) for t in tracks):.3f} mm over {len(tracks)} segments')
unlocked = {key: v for key, v in narrow.items() if any(not l for _, _, l in v)}
say(not unlocked, 'the router kept every net at its class width', str(unlocked) if unlocked else '')
for (net, cls), v in sorted(narrow.items()):
    note(f'hand-laid escape narrower than class {cls} ({NETCLASS[cls]["track"]} mm): {net}: {len(v)} segments, '
         f'{sum(l for _, l, _ in v):.2f} mm total, narrowest {min(w for w, _, _ in v)} mm (fine-pitch package pins)')
vsz = sorted({(round(mm(v.GetWidth(k.F_Cu)), 2), round(mm(v.GetDrill()), 2)) for v in vias})
say(all(d >= 0.5 and h >= 0.25 for d, h in vsz), 'vias are 0.6/0.3 (0.5/0.25 at the least)', f'{len(vias)} vias, sizes {vsz}')
small = []
for d in B.GetDrawings():
    if isinstance(d, k.PCB_TEXT) and d.GetLayer() in (k.F_SilkS, k.B_SilkS) and mm(d.GetTextHeight()) < BOARD_MIN['text'] - 1e-6:
        small.append(d.GetText())
for f in FP.values():
    for g in list(f.GraphicalItems()) + [f.Reference(), f.Value()]:
        if isinstance(g, (k.PCB_TEXT, k.PCB_FIELD)) and g.GetLayer() in (k.F_SilkS, k.B_SilkS) and g.IsVisible() and mm(g.GetTextHeight()) < BOARD_MIN['text'] - 1e-6:
            small.append(f.GetReference() + ':' + g.GetText())
say(not small, 'silk text is 0.8 mm or taller', ' '.join(small))
zones = {z.GetLayer(): z for z in B.Zones() if not z.GetIsRuleArea()}
say(set(zones) == {k.F_Cu, k.B_Cu} and all(z.GetNetname() == 'GND' for z in zones.values()), 'ground pours on both layers')
gv = [v for v in vias if v.GetNetname() == 'GND']
say(len(gv) >= 40, 'ground pours stitched', f'{len(gv)} ground vias')

# ------------------------------------------------------------ 4. ESP32 antenna
u1 = FP['U1']; ux, uy = mm(u1.GetPosition().x), mm(u1.GetPosition().y)
ant_top, ant_bottom = uy - 12.75, uy - 6.75
say(abs(ant_top) < 0.01 and u1.GetOrientationDegrees() == 0, 'module antenna end on the top board edge',
    f'antenna area y {ant_top:.2f}..{ant_bottom:.2f} mm, x {ux-9:.2f}..{ux+9:.2f} mm; board edge y 0')
cu = []
for t in tracks:
    top = min(mm(t.GetStart().y), mm(t.GetEnd().y)) - mm(t.GetWidth()) / 2
    if top < ANT_KEEPOUT_Y: cu.append(f'track {t.GetNetname()} y {top:.2f}')
for v in vias:
    if mm(v.GetPosition().y) - mm(v.GetWidth(k.F_Cu)) / 2 < ANT_KEEPOUT_Y: cu.append(f'via {v.GetNetname()}')
for f in FP.values():
    for p in f.Pads():
        if p.GetAttribute() != k.PAD_ATTRIB_NPTH and mm(p.GetBoundingBox().GetTop()) < ANT_KEEPOUT_Y: cu.append(f'pad {f.GetReference()}.{p.GetNumber()}')
ztop = {}
for L, z in zones.items():
    ps = z.GetFilledPolysList(L)
    ztop[B.GetLayerName(L)] = round(mm(ps.BBox().GetTop()), 3)
    if mm(ps.BBox().GetTop()) < ANT_KEEPOUT_Y - 1e-3: cu.append(f'pour on {B.GetLayerName(L)}')
say(not cu, f'antenna keep-out: no copper on either layer above y = {ANT_KEEPOUT_Y} mm, across the whole board width',
    '; '.join(cu) if cu else f'highest pour copper: {ztop}; clear strip {ux-9:.1f} mm left and {BOARD_W-ux-9:.1f} mm right of the antenna')

# ------------------------------------------------------------ 5. GPS RF
u4p = [p for p in FP['U4'].Pads() if p.GetNumber() == '11'][0]; j3p = [p for p in FP['J3'].Pads() if p.GetNumber() == '5'][0]
rf = [t for t in tracks if t.GetNetname() == 'GPS_RF']
gap = mm(j3p.GetBoundingBox().GetTop()) - mm(u4p.GetBoundingBox().GetBottom())
cc = math.dist((mm(u4p.GetPosition().x), mm(u4p.GetPosition().y)), (mm(j3p.GetPosition().x), mm(j3p.GetPosition().y)))
say(len(rf) == 1 and rf[0].GetLayer() == k.F_Cu and abs(mm(rf[0].GetStart().x) - mm(rf[0].GetEnd().x)) < 1e-3 and not [v for v in vias if v.GetNetname() == 'GPS_RF'],
    'GPS RF: one straight top-layer track, no vias', f'{len(rf)} segment, width {mm(rf[0].GetWidth()):.2f} mm')
say(gap < 6.0, 'GPS RF track under 6 mm', f'{gap:.2f} mm of track between the RF_IN pad and the SMA centre land ({cc:.2f} mm pad centre to pad centre)')
rx = mm(u4p.GetPosition().x); y0, y1 = mm(u4p.GetBoundingBox().GetBottom()), mm(j3p.GetBoundingBox().GetTop())
near = [(round(mm(v.GetPosition().x) - rx, 2), round(mm(v.GetPosition().y), 2)) for v in gv
        if abs(mm(v.GetPosition().x) - rx) < 2.0 and y0 - 1.5 < mm(v.GetPosition().y) < y1 + 0.5]
say(any(dx < 0 for dx, _ in near) and any(dx > 0 for dx, _ in near), 'GPS RF: ground vias on both sides of the track', f'offsets from the track (dx, y): {near}')
sides = {}
ymid = (y0 + y1) / 2
for name, dx in (('left', -0.95), ('right', 0.95)):
    sides[name] = any(zones[k.F_Cu].HitTestFilledArea(k.F_Cu, k.VECTOR2I(k.FromMM(rx + dx), k.FromMM(yy)), 0) for yy in (y0 + 0.15, ymid, y1 - 0.15))
say(all(sides.values()), 'GPS RF: top ground pour beside the track on both sides', str(sides))
def crosses(t, x0, y0_, x1, y1_):
    ax, ay, bx, by = mm(t.GetStart().x), mm(t.GetStart().y), mm(t.GetEnd().x), mm(t.GetEnd().y)
    n = max(2, int(math.hypot(bx - ax, by - ay) / 0.05))
    h = mm(t.GetWidth()) / 2
    return any(x0 - h <= ax + (bx - ax) * i / n <= x1 + h and y0_ - h <= ay + (by - ay) * i / n <= y1_ + h for i in range(n + 1))


under = [t.GetNetname() for t in tracks if t.GetLayer() == k.B_Cu and crosses(t, rx - 1.5, y0, rx + 1.5, BOARD_H)]
solid = all(zones[k.B_Cu].HitTestFilledArea(k.B_Cu, k.VECTOR2I(k.FromMM(rx + dx), k.FromMM(yy)), 0) for dx in (-0.6, 0, 0.6) for yy in (y0 + 0.2, ymid, y1 - 0.2))
say(not under and solid, 'GPS RF: unbroken bottom ground under the track, no bottom tracks across it', ' '.join(under))
box = (rx - 0.4 - 0.2, y0, rx + 0.4 + 0.2, y1)
other = [t.GetNetname() for t in tracks if t.GetLayer() == k.F_Cu and t.GetNetname() not in ('GPS_RF', 'GND') and crosses(t, *box)]
say(not other, 'GPS RF: no other top-layer track at the RF track (only the bias inductor pad lands on it)', ' '.join(other))

# ------------------------------------------------------------ 6. IMU
u6 = FP['U6']; ix, iy = mm(u6.GetPosition().x), mm(u6.GetPosition().y)
dc = math.dist((ix, iy), (BOARD_W / 2, BOARD_H / 2)); dh = min(math.dist((ix, iy), h) for h in holes)
de = min(ix, iy, BOARD_W - ix, BOARD_H - iy); j2 = FP['J2']; du = math.dist((ix, iy), (mm(j2.GetPosition().x), mm(j2.GetPosition().y)))
say(dc <= 8 and dh >= 20 and de >= 15 and du >= 15 and u6.GetOrientationDegrees() % 90 == 0,
    'IMU near the board centre, square to the edges, away from holes, USB and edges',
    f'at ({ix:.2f}, {iy:.2f}) rot {u6.GetOrientationDegrees():g}: {dc:.1f} mm from centre, nearest hole {dh:.1f} mm, nearest edge {de:.1f} mm, USB-C {du:.1f} mm')
note('IMU axes with the cable edge at the bottom (BMI270 datasheet 8.2, pin 1 top-left): +X towards the top edge, +Y towards the left edge, +Z up out of the board')

# ------------------------------------------------------------ 7. connectors
conn = {r: f for r, f in FP.items() if r.startswith('J')}
say(set(conn) == {'J1', 'J2', 'J3', 'J4'}, 'connectors: J1 CAN, J2 USB-C, J3 SMA, J4 spare')
far = {r: round(BOARD_H - max(mm(p.GetPosition().y) for p in f.Pads()), 2) for r, f in conn.items()}
say(all(v <= 7.5 for v in far.values()), 'every cable on the bottom edge', f'pad row to edge, mm: {far}')
DESIGNED = {'J1': 0.0, 'J4': 0.0, 'J2': 0.30, 'J3': 9.40}   # body past the board edge, by footprint design
over = {}
for r, f in conn.items():
    ys = [mm(g.GetBoundingBox().GetBottom()) for g in f.GraphicalItems() if isinstance(g, k.PCB_SHAPE) and g.GetLayer() == k.F_Fab]
    over[r] = round(max(ys) - BOARD_H - 0.05, 2)
say(all(over[r] <= DESIGNED[r] + 0.02 for r in conn), 'no connector hangs past the edge further than its footprint is designed to',
    f'body past the edge, mm: {over}; designed: {DESIGNED}')
anchor = []
for r in ('J1', 'J4'):
    th = [p for p in conn[r].Pads() if p.GetAttribute() == k.PAD_ATTRIB_PTH]
    ok = len(th) == 3 and all(abs(mm(p.GetSize().x) - 2.0) < 0.01 and abs(mm(p.GetDrillSize().x) - 1.2) < 0.01 and p.GetNetname() and not p.GetNetname().startswith('unconnected') for p in th)
    g = [p for p in th if p.GetNetname() == 'GND']
    ok = ok and len(g) == 1 and g[0].GetLocalZoneConnection() == k.ZONE_CONNECTION_FULL
    anchor.append((r, ok, f'{len(th)} plated holes 1.2 mm in 2.0 mm pads (0.4 mm ring), ground pin joined solid to both pours (no spokes)'))
th = [p for p in conn['J2'].Pads() if p.GetAttribute() == k.PAD_ATTRIB_PTH]
ok = len(th) == 4 and all(p.GetNetname() == 'GND' and p.GetDrillShape() == k.PAD_DRILL_SHAPE_OBLONG and p.GetLocalZoneConnection() == k.ZONE_CONNECTION_FULL for p in th)
anchor.append(('J2', ok, f'{len(th)} shell stakes in plated slots ' + ', '.join(sorted({f"{mm(p.GetDrillSize().x):.1f}x{mm(p.GetDrillSize().y):.1f}" for p in th})) + ' mm, all on GND, solid'))
top = [p for p in conn['J3'].Pads() if p.IsOnLayer(k.F_Cu)]; bot = [p for p in conn['J3'].Pads() if p.IsOnLayer(k.B_Cu)]
ok = (sorted(p.GetNumber() for p in top) == ['1', '2', '5'] and sorted(p.GetNumber() for p in bot) == ['3', '4'] and
      all(p.GetNetname() == 'GND' for p in top + bot if p.GetNumber() != '5'))
anchor.append(('J3', ok, 'two ground legs on the top face and two on the bottom face (4.8 x 1.2 mm lands), plus the centre pin'))
for r, ok, d in anchor: say(ok, f'{r} anchoring pads present and on their nets', d)
note('"connected" for these pads is the DRC result above: 0 unconnected items')

# ------------------------------------------------------------ 8. LCD seat
lcd = FP['LCD1']; lx, ly = mm(lcd.GetPosition().x), mm(lcd.GetPosition().y)
seat = (lx - 8.79, ly - 10.41, lx + 8.79, ly + 10.41)
inside = []
for r, f in FP.items():
    if r == 'LCD1': continue
    for p in f.Pads():
        b = p.GetBoundingBox()
        if mm(b.GetRight()) > seat[0] and mm(b.GetLeft()) < seat[2] and mm(b.GetBottom()) > seat[1] and mm(b.GetTop()) < seat[3]:
            inside.append(r); break
dhole = min(max(max(seat[0] - h[0], 0, h[0] - seat[2]), max(seat[1] - h[1], 0, h[1] - seat[3])) if True else 0 for h in holes)
dhole = min(math.hypot(max(seat[0] - h[0], 0, h[0] - seat[2]), max(seat[1] - h[1], 0, h[1] - seat[3])) for h in holes)
say(not inside and seat[1] >= ANT_KEEPOUT_Y and dhole >= HEAD and not (seat[0] < ix < seat[2] and seat[1] < iy < seat[3]) and seat[3] < BOARD_H - 8,
    'LCD seat: nothing under the panel, clear of the antenna keep-out, the holes, the IMU and the cable edge',
    f'seat x {seat[0]:.2f}..{seat[2]:.2f}, y {seat[1]:.2f}..{seat[3]:.2f} mm; nearest hole centre {dhole:.2f} mm; parts under it: {inside or "none"}')
note(f'panel viewing orientation: FPC tail side (panel bottom) faces the cable edge; seat bottom is {BOARD_H - seat[3]:.2f} mm above the cable edge')
order = [(p.GetNumber(), round(mm(p.GetPosition().x), 2)) for p in lcd.Pads()]
say(order[0][1] > order[-1][1], 'LCD pads: pin 1 on the right, pin 12 on the left, seen from the front with the tail down (vendor drawing)',
    f'pin 1 x {order[0][1]}, pin 12 x {order[-1][1]}')

(ROOT / 'build/checks.txt').write_text('\n'.join(OUT) + f'\n\n{FAILS} FAIL\n')
print('\n'.join(OUT)); print(f'\nchecks: {FAILS} FAIL of {sum(1 for o in OUT if o[:4] in ("PASS", "FAIL"))}')
sys.exit(1 if FAILS else 0)
