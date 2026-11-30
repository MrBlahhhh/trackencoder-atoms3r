#!/usr/bin/env python3
"""Place the board and lay the hand-shaped copper. Run with kicad-python.

  kicad-python gen/board.py

Every footprint comes from a library file; positions and nets come from
design.py. What is laid by hand here (and locked, so the router leaves it):
the USB pair, the GPS RF track with its ground vias, and the short escapes of
the two fine-pitch packages whose supply pins cannot take a 0.6 mm track.
"""
import json, math, os, sys
import xml.etree.ElementTree as ET
from pathlib import Path
import pcbnew as k
import wx
wx.DisableAsserts()
sys.path.insert(0, str(Path(__file__).resolve().parent))
from design import *
LCD_PAD_HALF = 1.6

APP = Path(os.environ.get('KICAD_APPDIR', '/home/hermes/Applications/kicad-10.0.8/AppDir'))
FPDIR = APP / 'share/kicad/footprints'
MM = k.FromMM
P = lambda x, y: k.VECTOR2I(MM(x), MM(y))
PCB = ROOT / f'{NAME}.kicad_pcb'
PRO = ROOT / f'{NAME}.kicad_pro'
keep_pro = PRO.read_text()

B = k.BOARD()
B.SetCopperLayerCount(2)
tb = B.GetTitleBlock(); tb.SetTitle('TrackEncoder logger sender, surface-mount'); tb.SetRevision(REV)
tb.SetCompany('RYAN 3D Printing & Design')
ds = B.GetDesignSettings()
ds.m_MinClearance = MM(BOARD_MIN['clearance']); ds.m_TrackMinWidth = MM(BOARD_MIN['track'])
ds.m_CopperEdgeClearance = MM(BOARD_MIN['edge']); ds.m_HoleClearance = MM(BOARD_MIN['hole_clearance'])
ds.m_HoleToHoleMin = MM(BOARD_MIN['hole_to_hole']); ds.m_MinThroughDrill = MM(BOARD_MIN['hole'])
ds.m_ViasMinSize = MM(0.5); ds.m_ViasMinAnnularWidth = MM(BOARD_MIN['via_annulus'])

# nets, with Eeschema's names for the pins that are deliberately left open
unconnected = {}
for net in ET.parse(ROOT / 'build/netlist.xml').getroot().findall('nets/net'):
    if net.attrib['name'].startswith('unconnected-('):
        for node in net.findall('node'):
            unconnected[(node.attrib['ref'], node.attrib['pin'])] = net.attrib['name']
NETS = {}
for name in sorted({v for p in PARTS for v in p['nets'].values()} | set(unconnected.values())):
    n = k.NETINFO_ITEM(B, name); B.Add(n); NETS[name] = n
smap = json.loads((ROOT / 'build/schematic-map.json').read_text())

FPS = {}
for part in PARTS:
    lib, name = part['footprint'].split(':', 1)
    path = ROOT / 'lib/SMT.pretty' if lib == 'SMT' else FPDIR / (lib + '.pretty')
    fp = k.FootprintLoad(str(path), name)
    if fp is None: raise RuntimeError(f'missing footprint {part["footprint"]}')
    fp.SetReference(part['ref']); fp.SetValue(part['value']); fp.SetFPID(k.LIB_ID(lib, name))
    fp.SetPosition(P(part['x'], part['y'])); fp.SetOrientationDegrees(part['rot'])
    B.Add(fp)
    for key, val in (('LCSC', part['lcsc']), ('MPN', part['mpn']), ('Description', part['note'])):
        fp.SetField(key, val); fp.GetField(key).SetVisible(False)
    fp.Reference().SetLayer(k.F_Fab); fp.Reference().SetTextSize(P(.8, .8)); fp.Reference().SetTextThickness(MM(.12))
    fp.Reference().SetPosition(fp.GetPosition())
    fp.Value().SetVisible(False)
    fp.SetPath(k.KIID_PATH('/' + smap['symbols'][part['ref']]))
    fp.SetSheetname('/'); fp.SetSheetfile(f'{NAME}.kicad_sch')
    seen = set()
    for pad in fp.Pads():
        num = pad.GetNumber()
        if num in part['nets']: pad.SetNet(NETS[part['nets'][num]]); seen.add(num)
        elif (part['ref'], num) in unconnected: pad.SetNet(NETS[unconnected[(part['ref'], num)]])
    missing = set(part['nets']) - seen
    if missing: raise ValueError((part['ref'], 'pads not in footprint', missing))
    FPS[part['ref']] = fp

# Connectors that take a pull: every ground pad joins the pours solid, no spokes.
for ref in ('J1', 'J2', 'J3', 'J4'):
    for pad in FPS[ref].Pads():
        pad.SetLocalZoneConnection(k.ZONE_CONNECTION_FULL)


def xy(ref, num):
    """Pad centre in mm. With several pads of one number, the first."""
    for pad in FPS[ref].Pads():
        if pad.GetNumber() == str(num):
            p = pad.GetPosition(); return (k.ToMM(p.x), k.ToMM(p.y))
    raise KeyError((ref, num))


def track(net, pts, w, layer=k.F_Cu):
    for a, b in zip(pts, pts[1:]):
        if math.dist(a, b) < 1e-6: continue
        t = k.PCB_TRACK(B); t.SetStart(P(*a)); t.SetEnd(P(*b)); t.SetWidth(MM(w)); t.SetLayer(layer)
        t.SetNet(NETS[net]); t.SetLocked(True); B.Add(t)
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def via(net, at, dia=0.6, drill=0.3):
    v = k.PCB_VIA(B); v.SetPosition(P(*at)); v.SetWidth(MM(dia)); v.SetDrill(MM(drill)); v.SetViaType(k.VIATYPE_THROUGH)
    v.SetLayerPair(k.F_Cu, k.B_Cu); v.SetNet(NETS[net]); v.SetLocked(True); B.Add(v)


def text(s, at, layer=k.F_SilkS, size=0.8, rot=0, thick=0.12, mirror=False):
    t = k.PCB_TEXT(B); t.SetText(s); t.SetPosition(P(*at)); t.SetLayer(layer)
    t.SetTextSize(P(size, size)); t.SetTextThickness(MM(thick)); t.SetTextAngleDegrees(rot)
    t.SetHorizJustify(k.GR_TEXT_H_ALIGN_CENTER); t.SetVertJustify(k.GR_TEXT_V_ALIGN_CENTER)
    if mirror: t.SetMirrored(True)
    B.Add(t)


def gline(a, b, layer=k.F_SilkS, w=0.15):
    s = k.PCB_SHAPE(B); s.SetShape(k.SHAPE_T_SEGMENT); s.SetStart(P(*a)); s.SetEnd(P(*b)); s.SetLayer(layer); s.SetWidth(MM(w)); B.Add(s)


# ---------------------------------------------------------------- outline
for a, b in (((0, 0), (BOARD_W, 0)), ((BOARD_W, 0), (BOARD_W, BOARD_H)), ((BOARD_W, BOARD_H), (0, BOARD_H)), ((0, BOARD_H), (0, 0))):
    gline(a, b, k.Edge_Cuts, 0.1)


def rule_area(name, box, layers, tracks=True, vias=True, pour=True):
    z = k.ZONE(B); z.SetIsRuleArea(True); z.SetZoneName(name)
    ls = k.LSET()
    for l in layers: ls.AddLayer(l)
    z.SetLayerSet(ls)
    z.SetDoNotAllowTracks(tracks); z.SetDoNotAllowVias(vias); z.SetDoNotAllowZoneFills(pour)
    z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
    o = z.Outline(); o.NewOutline()
    x0, y0, x1, y1 = box
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)): o.Append(MM(x), MM(y))
    B.Add(z); return z


# Espressif: nothing metallic beside or under the PCB antenna. The antenna end of
# the module is on the top edge, and the whole strip across the board is kept free
# of copper on both layers, which is more than 15 mm either side of the antenna.
rule_area('ESP32 antenna keep-out', (-0.5, -0.5, BOARD_W + 0.5, ANT_KEEPOUT_Y), (k.F_Cu, k.B_Cu))

def pour(layer):
    z = k.ZONE(B); z.SetLayer(layer); z.SetNet(NETS['GND']); z.SetZoneName('GND ' + B.GetLayerName(layer))
    o = z.Outline(); o.NewOutline()
    for x, y in ((0, 0), (BOARD_W, 0), (BOARD_W, BOARD_H), (0, BOARD_H)): o.Append(MM(x), MM(y))
    z.SetLocalClearance(MM(.25)); z.SetMinThickness(MM(.25)); z.SetPadConnection(k.ZONE_CONNECTION_FULL)
    z.SetIslandRemovalMode(k.ISLAND_REMOVAL_MODE_ALWAYS); B.Add(z)


pour(k.B_Cu)

# The router only knows its own clearance to the outline, so the 0.5 mm copper-to-edge
# margin is fenced off for tracks and vias (the pours pull back by themselves).
E = BOARD_MIN['edge']
for i, box in enumerate(((-0.5, -0.5, E, BOARD_H + 0.5), (BOARD_W - E, -0.5, BOARD_W + 0.5, BOARD_H + 0.5),
                         (-0.5, BOARD_H - E, BOARD_W + 0.5, BOARD_H + 0.5))):
    rule_area(f'edge margin {i + 1}', box, (k.F_Cu, k.B_Cu), tracks=True, vias=True, pour=False)

# ---------------------------------------------------------------- USB pair
W_USB_PAD, W_USB = 0.2, 0.25
a6, b6, a7, b7 = (xy('J2', p) for p in ('A6', 'B6', 'A7', 'B7'))
u1, u3, u4, u6 = (xy('U5', n) for n in (1, 3, 4, 6))
front = a6[1] + 1.045            # 0.22 mm in front of the pad row, under the receptacle body
behind = a6[1] - 1.055           # 0.23 mm behind the pads
# D- joins B7 and A7 in front of the row, D+ joins A6 and B6 behind it (as on the
# pressure node): then B7 (D-) and A6 (D+) leave side by side, 0.5 mm apart.
L = {}
L['dm_loop'] = track('USB_DM_CONN', [b7, (b7[0], front - .2), (b7[0] + .2, front), (a7[0] - .2, front), (a7[0], front - .2), a7], W_USB_PAD)
L['dp_join'] = track('USB_DP_CONN', [b6, (b6[0], behind + .2), (b6[0] - .2, behind), (a6[0] + .2, behind), (a6[0], behind - .2)], W_USB_PAD)
L['dp_stub'] = track('USB_DP_CONN', [a6, (a6[0], behind - .2)], W_USB_PAD)
L['dm_in'] = track('USB_DM_CONN', [b7, (b7[0], u4[1] + .5), (b7[0] - .5, u4[1]), u4], W_USB_PAD)
L['dp_in'] = track('USB_DP_CONN', [(a6[0], behind - .2), (a6[0], u6[1] + .5), (a6[0] - .5, u6[1]), u6], W_USB_PAD)
p13, p14 = xy('U1', 13), xy('U1', 14)
lane_dp, lane_dm = p14[0] - 1.25, p14[0] - 1.75     # left of the module's pad column
L['dp_out'] = track('USB_DP', [u1, (lane_dp + .4, u1[1]), (lane_dp, u1[1] - .4), (lane_dp, p14[1] + .4), (lane_dp + .4, p14[1]), p14], W_USB)
L['dm_out'] = track('USB_DM', [u3, (lane_dm + .4, u3[1]), (lane_dm, u3[1] - .4), (lane_dm, p13[1] + .4), (lane_dm + .4, p13[1]), p13], W_USB)
usb = dict(dp_b6=L['dp_join'] + L['dp_in'] + L['dp_out'], dp_a6=L['dp_stub'] + L['dp_in'] + L['dp_out'],
           dm_b7=L['dm_in'] + L['dm_out'], dm_a7=L['dm_loop'] + L['dm_in'] + L['dm_out'])

# VBUS: the two pad pairs sit either side of the data pads, and U5's VBUS pin is fenced
# in by the pair, so each gets a via and they meet on the bottom.
a4, a9, u5v = xy('J2', 'A4'), xy('J2', 'A9'), xy('U5', 5)
va, vb, vu = (a4[0], a4[1] - 1.5), (a9[0], a9[1] - 1.5), (u5v[0] + 1.6, u5v[1])
track('VBUS', [a4, va], 0.4); track('VBUS', [a9, vb], 0.4); track('VBUS', [u5v, vu], 0.4)
for at in (va, vb, vu): via('VBUS', at)
track('VBUS', [va, vb], 0.6, k.B_Cu)
track('VBUS', [va, (va[0], vu[1] + 1.0), (vu[0], vu[1])], 0.6, k.B_Cu)

# LCD tail pads: the four ground pads are tied together behind the row, so every
# signal leaves in front of it (towards the middle of the seat).
lg = [xy('LCD1', n) for n in (1, 5, 6, 12)]
bus_y = lg[0][1] - LCD_PAD_HALF - 0.55
for g in lg: track('GND', [g, (g[0], bus_y)], 0.3)
track('GND', [(lg[-1][0], bus_y), (lg[0][0] + 1.3, bus_y)], 0.3)
via('GND', (lg[0][0] + 1.3, bus_y))

# ---------------------------------------------------------------- GPS RF
rf_a, rf_b = xy('U4', 11), xy('J3', 5)
assert abs(rf_a[0] - rf_b[0]) < 1e-3, (rf_a, rf_b)
track('GPS_RF', [rf_a, rf_b], NETCLASS['RF']['track'])
RF_VIAS = [(rf_a[0] - 1.3, 42.1), (rf_a[0] - 1.3, 43.7), (rf_a[0] + 1.1, 42.15)]
for at in RF_VIAS: via('GND', at)
# the ground under the RF track stays whole: no bottom tracks across it
rule_area('GPS RF: solid ground under the track', (rf_a[0] - 1.9, rf_a[1] + 0.2, rf_a[0] + 1.9, BOARD_H + 0.5), (k.B_Cu,), tracks=True, vias=False, pour=False)

# ---------------------------------------------------------------- LDO escapes and thermal vias
p = {n: xy('U3', n) for n in range(1, 8)}
track('+3V3', [p[1], (p[1][0] - 1.2, p[1][1])], 0.3)                               # OUT into the 22 uF
track('+3V3', [p[2], (p[2][0] - .5, p[2][1]), (p[2][0] - .5, p[1][1])], 0.25)      # SNS to OUT
track('GND', [(p[3][0] - 1.1, p[3][1]), p[3], (p[7][0] - .3, p[3][1])], 0.3)        # GND to the cap and the pad
track('+5V', [p[6], (p[6][0] + .65, p[6][1]), (p[6][0] + .65, p[4][1]), p[4]], 0.3)  # IN to EN, round pin 5
track('+5V', [(p[6][0] + .65, p[4][1]), (p[6][0] + 1.75, p[4][1])], 0.3)            # into the 10 uF
track('GND', [p[5], (p[7][0] + .3, p[5][1])], 0.3)
# the 3.3 V rail leaves the regulator through its own via: the output cap is walled in
# by the USB pair on one side and the regulator on the other
c5 = xy('C5', 1); out_via = (c5[0], c5[1] - 1.45)
track('+3V3', [c5, out_via], 0.6); via('+3V3', out_via)
LDO_VIAS = [(p[7][0], p[7][1] - 1.65), (p[7][0], p[7][1] + 1.65)]
for at in LDO_VIAS:
    track('GND', [p[7], at], 0.5); via('GND', at)

# ---------------------------------------------------------------- BMI270 escapes (0.25 mm lands at 0.5 mm)
m = {n: xy('U6', n) for n in range(1, 15)}
c10, c11 = xy('C10', 1), xy('C11', 2)
track('+3V3', [m[5], (m[5][0], c10[1] - .3)], 0.25)                 # VDDIO straight into its 100 nF
track('GND', [m[7], (m[7][0], c11[1] - .3)], 0.25)                  # GND into the other 100 nF
track('GND', [m[6], (m[6][0], m[6][1] + .7), (m[7][0], m[6][1] + .7)], 0.25)
via('GND', (m[7][0], m[7][1] + 1.1))                              # the two ground pins' own via, on their stub
c11v = xy('C11', 1)
track('+3V3', [m[8], (c11v[0], m[8][1]), (c11v[0], c11v[1] - .3)], 0.25)   # VDD round to its 100 nF
r7 = xy('R7', 1)
track('+3V3', [m[12], (m[12][0], m[12][1] - .85), (r7[0] - .35, m[12][1] - .85), (r7[0], m[12][1] - 1.2), (r7[0], r7[1] + .2)], 0.25)  # CSB high
track('I2C_SCL', [m[13], (m[13][0], xy('R7', 2)[1] + .4), (xy('R7', 2)[0] - .3, xy('R7', 2)[1])], 0.25)
track('I2C_SDA', [m[14], (m[14][0], xy('R6', 2)[1] + .4), (xy('R6', 2)[0] + .3, xy('R6', 2)[1])], 0.25)
sdo_via = (m[1][0] - 1.25, m[1][1])
track('GND', [m[1], sdo_via], 0.25); via('GND', sdo_via)             # SDO low: address 0x68
# ... and on to the VDDIO cap's ground pad on the top layer, so the address pin never hangs on
# one via in a pour island. INT1 leaves through its own via to make room.
c10g = xy('C10', 2); gx = m[1][0] - 1.85
track('GND', [sdo_via, (gx, m[1][1]), (gx, c10g[1] - .3), (c10g[0], c10g[1])], 0.25)

# ---------------------------------------------------------------- 3.3 V and LCD fan-out
# Freerouting 1.9 gives up on a few 0.6 mm hops between parts and on the 0.7 mm LCD
# pads. Each of those gets its via here; the router then only has to join vias on
# the bottom, which is nearly empty.
def fan(ref, num, dx, dy, w=0.6):
    a = xy(ref, num); at = (a[0] + dx, a[1] + dy)
    track(NETS_OF[(ref, str(num))], [a, at], w); via(NETS_OF[(ref, str(num))], at)
    FANS.append(dict(via=at, pad=a))
    return at


FANS = []       # route.py takes out any of these the router did not use


NETS_OF = {(p_['ref'], n): net for p_ in PARTS for n, net in p_['nets'].items()}
# CAN transceiver supply: under the SOIC body from its 100 nF to pin 3, via in the middle
c6, u23 = xy('C6', 1), xy('U2', 3)
ymid = BY_REF['U2']['y']
track('+3V3', [c6, (c6[0] - .9, ymid), (u23[0], ymid), u23], 0.6); via('+3V3', (u23[0] + 1.27, ymid))
# IMU supply: both 100 nF, VDD, VDDIO, CSB and the SCL pull-up joined in front of the
# caps, with one via out; the SDA pull-up has its own. Nothing closes round the part,
# so INT1 and the ground pads keep a way out on the top layer.
c10v = xy('C10', 1); by = c10v[1] + 1.25
track('+3V3', [c10v, (c10v[0], by), (c11v[0], by), c11v], 0.6)
track('+3V3', [(c11v[0], m[8][1]), (c11v[0], r7[1] + .9), (r7[0], r7[1] + .5)], 0.25)
imu_via = ((c10v[0] + c11v[0]) / 2, by); via('+3V3', imu_via); FANS.append(dict(via=imu_via, pad=None))
fan('R6', 1, -1.2, 0); fan('U6', 4, -0.87, 0, 0.25)
track('+3V3', [xy('C1', 1), xy('U1', 2)], 0.6); fan('C1', 1, 0, 1.35); fan('C2', 1, 0, 1.4); fan('C7', 1, -1.3, 0); fan('C8', 1, -1.3, 0); fan('R1', 1, -1.3, 0); fan('U2', 1, 0, -1.9, 0.25); fan('U2', 4, 0, -1.9, 0.25); fan('C13', 1, -1.25, 0)
fan('TP2', 1, 0, 1.45)
# LCD tail: two staggered rows of vias in front of the pads (0.7 mm pads, 0.6 mm vias)
row1, row2 = 2.7, 3.9
for n in (2, 4, 7, 9, 11): fan('LCD1', n, 0, row1, 0.3 if n == 4 else 0.25)
for n in (3, 8, 10): fan('LCD1', n, 0, row2, 0.25)

# CAN: transceiver to the clamp, by hand. CANL (pin 6) is left of CANH (pin 7) at the
# part and below it at the clamp, so CANL goes round the outside.
h, l, d1, d2 = xy('U2', 7), xy('U2', 6), xy('D1', 1), xy('D1', 2)
track('CANH', [h, (h[0], d1[1] - .65), (h[0] - .65, d1[1]), d1], 0.3)
lx = d2[0] - 1.45
track('CANL', [l, (l[0], l[1] + 1.425), (lx + .4, l[1] + 1.425), (lx, l[1] + 1.825), (lx, d2[1] - .55), (lx + .55, d2[1]), d2], 0.3)

# ---------------------------------------------------------------- silk
for ref, label in (('SW1', 'RST'), ('SW2', 'USER'), ('SW3', 'BOOT')):
    text(label, (9.85, BY_REF[ref]['y']), rot=90)
for ref in ('J1', 'J4'):
    part = BY_REF[ref]
    for i in range(3):
        text(part['names'][str(i + 1)], (part['x'] + 2.54 * i, TERM_Y - 5.3), rot=90)
for label, at in PROBE_AT.items():
    text(label, (at[0], at[1] - 1.55))
text('GPS ANT', (SMA_X - 5.0, BOARD_H - 3.4), rot=90)
# IMU sensing axes, from the BMI270 datasheet section 8.2 with pin 1 top-left: +X up, +Y left
ox, oy = IMU_X - 3.6, IMU_Y + 1.3
gline((ox, oy), (ox, oy - 2.4)); gline((ox, oy - 2.4), (ox - .4, oy - 1.8)); gline((ox, oy - 2.4), (ox + .4, oy - 1.8))
gline((ox, oy), (ox - 2.4, oy)); gline((ox - 2.4, oy), (ox - 1.8, oy - .4)); gline((ox - 2.4, oy), (ox - 1.8, oy + .4))
text('X', (ox + 1.0, oy - 2.1)); text('Y', (ox - 2.1, oy + 1.0))
# back: title and what each cable is (pin names in the order they read from the back)
for i, s in enumerate(('TrackEncoder logger sender', f'surface-mount  rev {REV}', 'ESP32-S3  MAX-M10S  BMI270  CAN', 'RYAN 3D Printing & Design')):
    text(s, (BOARD_W / 2, 14 + 2.6 * i), k.B_SilkS, 1.2, thick=0.18, mirror=True)
text('CAN: GND L H', (11.8, 41.0), k.B_SilkS, 0.9, thick=0.14, mirror=True)
text('USB-C 5V', (21.5, 38.6), k.B_SilkS, 0.9, thick=0.14, mirror=True)
text('GPS', (SMA_X, 41.0), k.B_SilkS, 0.9, thick=0.14, mirror=True)
text('GND G39 3V3', (46.8, 41.0), k.B_SilkS, 0.9, thick=0.14, mirror=True)

k.SaveBoard(str(PCB), B); PRO.write_text(keep_pro)
json.dump(dict(fans=FANS, usb_mm=usb, rf_centre_to_centre=math.dist(rf_a, rf_b), rf_vias=RF_VIAS, ldo_vias=LDO_VIAS),
          open(ROOT / 'build/handroute.json', 'w'), indent=1)
print(f'placed {len(FPS)} footprints; USB D+ {usb["dp_b6"]:.2f}/{usb["dp_a6"]:.2f} mm, D- {usb["dm_b7"]:.2f}/{usb["dm_a7"]:.2f} mm (B/A side)')
