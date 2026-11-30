#!/usr/bin/env python3
"""Libraries, schematic and project files from design.py. Plain Python 3.

  python3 gen/generate.py

Writes lib/SMT.kicad_sym, lib/SMT.pretty/*, fp-lib-table, sym-lib-table,
trackencoder-smt.kicad_sch, .kicad_pro and .kicad_dru. Nothing here is edited
by hand afterwards.
"""
import json, math, os, re, shutil, uuid
from pathlib import Path
from design import *

APP = Path(os.environ.get('KICAD_APPDIR', '/home/hermes/Applications/kicad-10.0.8/AppDir'))
FPDIR = APP / 'share/kicad/footprints'
HOUSE = Path('/home/hermes/work/pressure-can-node/lib/PressureNode.pretty')
NS = uuid.UUID('6f0a3a52-3f0e-4c58-9a5e-7b1d5a5c0b01')
uid = lambda s: str(uuid.uuid5(NS, s))
q = lambda s: json.dumps(str(s), ensure_ascii=False)
ROOT_UUID = uid('root-sheet')
LIB = ROOT / 'lib'
PRETTY = LIB / 'SMT.pretty'


# ------------------------------------------------------------------ s-expression helpers
def children(text):
    """Yield (start, end) of each top-level child list of the outermost list."""
    depth = 0; i = 0; n = len(text); start = None; instr = False
    while i < n:
        ch = text[i]
        if instr:
            if ch == '\\': i += 1
            elif ch == '"': instr = False
        elif ch == '"': instr = True
        elif ch == '(':
            depth += 1
            if depth == 2: start = i
        elif ch == ')':
            if depth == 2: yield start, i + 1
            depth -= 1
        i += 1


# ------------------------------------------------------------------ footprints
def fp_esp():
    """Stock KiCad footprint, minus the 0.2 mm thermal vias under the module (below
    JLC's standard drill), minus its own keep-out (the board draws one across the
    full width) and with the courtyard cut to the module body."""
    src = (FPDIR / 'RF_Module.pretty/ESP32-S3-WROOM-1.kicad_mod').read_text()
    out = []; last = 0; dropped = 0
    for a, b in children(src):
        blk = src[a:b]
        kill = False
        if blk.startswith('(pad') and '(drill 0.2)' in blk: kill = True
        if blk.startswith('(zone'): kill = True
        if re.match(r'\((fp_line|fp_rect|fp_poly)', blk) and '"F.CrtYd"' in blk: kill = True
        if blk.startswith('(model'): kill = True
        if blk.startswith('(fp_line') and '"F.SilkS"' in blk and re.search(r'\((start|end) [-\d.]+ -12\.[5-9]', blk): kill = True   # silk on the board edge
        if kill:
            out.append(src[last:a]); last = b; dropped += 1
    out.append(src[last:])
    text = ''.join(out).rstrip()
    assert text.endswith(')')
    cy = ('\t(fp_rect (start -9.25 -12.75) (end 9.25 13.45) (stroke (width 0.05) (type solid)) (fill no) '
          f'(layer "F.CrtYd") (uuid "{uid("esp-crtyd")}"))\n')
    text = text[:-1].rstrip() + '\n' + cy + ')\n'
    text = text.replace('(footprint "ESP32-S3-WROOM-1"', '(footprint "ESP32-S3-WROOM-1"', 1)
    (PRETTY / 'ESP32-S3-WROOM-1.kicad_mod').write_text(text)
    return dropped


def fp_head(name, descr, attr):
    return (f'(footprint {q(name)}\n\t(version 20241229)\n\t(generator "smtgen")\n\t(layer "F.Cu")\n'
            f'\t(descr {q(descr)})\n'
            f'\t(property "Reference" "REF**" (at 0 0 0) (layer "F.Fab") (uuid "{uid(name+"ref")}") '
            '(effects (font (size 0.8 0.8) (thickness 0.12))))\n'
            f'\t(property "Value" {q(name)} (at 0 1.5 0) (layer "F.Fab") (hide yes) (uuid "{uid(name+"val")}") '
            '(effects (font (size 0.8 0.8) (thickness 0.12))))\n'
            f'\t(attr {attr})\n')


def line(a, b, layer, w, key):
    return (f'\t(fp_line (start {a[0]:.3f} {a[1]:.3f}) (end {b[0]:.3f} {b[1]:.3f}) (stroke (width {w}) (type solid)) '
            f'(layer {q(layer)}) (uuid "{uid(key)}"))\n')


def rect(a, b, layer, w, key):
    return (f'\t(fp_rect (start {a[0]:.3f} {a[1]:.3f}) (end {b[0]:.3f} {b[1]:.3f}) (stroke (width {w}) (type solid)) '
            f'(fill no) (layer {q(layer)}) (uuid "{uid(key)}"))\n')


SMA = dict(pad_w=1.2, pad_l=4.8, leg_x=2.55, inset=0.3, body_w=6.35, overhang=9.4)


def fp_sma():
    """BAT Wireless BWSMA-KE-P001 (LCSC C496550), edge-launch SMA jack for a 1.6 mm
    board. Land pattern from LCSC's own footprint for the part: a centre-pin pad and
    two leg pads on top, two leg pads on the bottom, 4.8 x 1.2 mm, legs at +-2.55 mm,
    ending 0.3 mm from the board edge. Origin: on the board edge, on the pin axis;
    the board is at -y, the jack body hangs off at +y."""
    n = 'SMA_EdgeLaunch_BWSMA-KE-P001'; s = SMA
    yc = -(s['inset'] + s['pad_l'] / 2)
    t = fp_head(n, 'SMA jack, edge launch, 1.6 mm board, legs soldered on both faces. BAT Wireless BWSMA-KE-P001, LCSC C496550', 'smd')
    def pad(num, x, side):
        cu, mask, paste = ('F.Cu', 'F.Mask', 'F.Paste') if side == 'F' else ('B.Cu', 'B.Mask', 'B.Paste')
        return (f'\t(pad {q(num)} smd rect (at {x} {yc}) (size {s["pad_w"]} {s["pad_l"]}) (layers {q(cu)} {q(mask)} {q(paste)}) '
                f'(uuid "{uid(n+"pad"+num)}"))\n')
    # numbered as LCSC's footprint for the part numbers them, so the CPL fit in export.py can check the angle
    t += pad('5', 0, 'F') + pad('1', -s['leg_x'], 'F') + pad('2', s['leg_x'], 'F')
    t += pad('3', s['leg_x'], 'B') + pad('4', -s['leg_x'], 'B')
    hw = s['body_w'] / 2
    t += rect((-hw, 0), (hw, s['overhang']), 'F.Fab', 0.1, n + 'fab')
    t += rect((-hw, -5.1), (hw, 0), 'F.Fab', 0.1, n + 'fab2')
    t += rect((-3.45, -5.35), (3.45, s['overhang'] + 0.1), 'F.CrtYd', 0.05, n + 'cy')
    t += rect((-3.45, -5.35), (3.45, s['overhang'] + 0.1), 'B.CrtYd', 0.05, n + 'cyb')
    (PRETTY / f'{n}.kicad_mod').write_text(t + ')\n')


LCD = dict(w=17.58, h=20.82, pitch=0.7, pad_w=0.4, pad_l=3.2, pad_y=-8.41, fpc_end=-9.91, hole_dx=5.0,
           hole_from_end=2.0, aa=15.21, aa_top=1.0)


def fp_lcd():
    """Seat and solder pads for the N085-1212TBWIG41-H12 panel (0.85 in, 128 x 128,
    GC9107), from the vendor drawing (DM-TFT085-483): module 17.58 x 20.82 x 1.46 mm,
    FPC tail 12.6 mm wide and 21.0 mm long leaving the bottom glass edge, 12 pads at
    0.7 mm, 0.35 x 2.45 mm, two 1.0 mm locating holes 10 mm apart and 2 mm from the
    tail's end. Seen from the front with the tail down, pad 12 is on the left and pad
    1 on the right. The tail folds 180 degrees up under the panel, which keeps that
    left-right order, so the pads sit under the top of the seat.
    Origin: centre of the panel seat. Rotation 0: tail exit (panel bottom) at +y."""
    n = 'LCD_N085-1212TBWIG41-H12'; s = LCD
    t = fp_head(n, '0.85 in 128x128 GC9107 TFT, 12-way 0.7 mm solder-tail FPC folded under the panel. Hand fitted', 'smd exclude_from_pos_files')
    for i in range(12):
        num = str(i + 1); x = 3.85 - s['pitch'] * i
        t += (f'\t(pad {q(num)} smd rect (at {x:.3f} {s["pad_y"]}) (size {s["pad_w"]} {s["pad_l"]}) (layers "F.Cu" "F.Mask") '
              f'(uuid "{uid(n+"pad"+num)}"))\n')
    hw, hh = s['w'] / 2, s['h'] / 2
    # seat outline on silk, broken into corner brackets so it never crosses a pad
    L = 3.0
    k = 0
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, cy = sx * (hw + 0.2), sy * (hh + 0.2)
            t += line((cx, cy), (cx - sx * L, cy), 'F.SilkS', 0.15, f'{n}br{k}a')
            t += line((cx, cy), (cx, cy - sy * L), 'F.SilkS', 0.15, f'{n}br{k}b'); k += 1
    t += rect((-hw, -hh), (hw, hh), 'F.Fab', 0.1, n + 'fab')
    aa = s['aa'] / 2
    t += rect((-aa, -hh + s['aa_top']), (aa, -hh + s['aa_top'] + s['aa']), 'F.Fab', 0.1, n + 'aa')
    t += rect((-hw - 0.25, -hh - 0.25), (hw + 0.25, hh + 0.25), 'F.CrtYd', 0.05, n + 'cy')
    # where the tail's two locating holes land
    hy = s['fpc_end'] + s['hole_from_end']
    for sx in (-1, 1):
        t += (f'\t(fp_circle (center {sx*s["hole_dx"]} {hy:.3f}) (end {sx*s["hole_dx"]+0.5} {hy:.3f}) (stroke (width 0.12) (type solid)) '
              f'(fill no) (layer "F.SilkS") (uuid "{uid(n+"hole"+str(sx))}"))\n')
    for txt, x in (('1', 5.0), ('12', -5.2)):
        t += (f'\t(fp_text user {q(txt)} (at {x} {s["pad_y"]+3.0} 0) (layer "F.SilkS") (uuid "{uid(n+"t"+txt)}") '
              '(effects (font (size 0.8 0.8) (thickness 0.12))))\n')
    t += (f'\t(fp_text user "LCD: FPC TAIL THIS SIDE" (at 0 {hh-1.2:.2f} 0) (layer "F.SilkS") (uuid "{uid(n+"tt")}") '
          '(effects (font (size 0.8 0.8) (thickness 0.12))))\n')
    t += (f'\t(fp_text user "FOAM TAPE SEAT" (at 0 2.0 0) (layer "F.SilkS") (uuid "{uid(n+"seat")}") '
          '(effects (font (size 0.8 0.8) (thickness 0.12))))\n')
    (PRETTY / f'{n}.kicad_mod').write_text(t + ')\n')


def footprints():
    PRETTY.mkdir(parents=True, exist_ok=True)
    dropped = fp_esp(); fp_sma(); fp_lcd()
    shutil.copyfile(HOUSE / 'USB_C_Receptacle_HRO_TYPE-C-31-M-12-edge.kicad_mod',
                    PRETTY / 'USB_C_Receptacle_HRO_TYPE-C-31-M-12-edge.kicad_mod')
    libs = sorted({p['footprint'].split(':')[0] for p in PARTS})
    rows = []
    for lib in libs:
        uri = '${KIPRJMOD}/lib/SMT.pretty' if lib == 'SMT' else '${KICAD10_FOOTPRINT_DIR}/' + lib + '.pretty'
        rows.append(f'(lib (name {q(lib)})(type "KiCad")(uri {q(uri)})(options "")(descr ""))')
    (ROOT / 'fp-lib-table').write_text('(fp_lib_table (version 7) ' + '\n'.join(rows) + ')\n')
    (ROOT / 'sym-lib-table').write_text('(sym_lib_table (version 7) (lib (name "SMT")(type "KiCad")(uri "${KIPRJMOD}/lib/SMT.kicad_sym")(options "")(descr "generated by gen/generate.py"))\n)\n')
    return dropped


# ------------------------------------------------------------------ symbols
def pin_order(part):
    keys = list(dict.fromkeys(list(part['names']) + list(part['nets'])))
    def k(s):
        m = re.match(r'([A-Za-z]*)(\d*)', s)
        return (m.group(1), int(m.group(2) or 0))
    return sorted(keys, key=k)


SYMS = {}          # name -> dict(pins=[(num,name,type,x,y,angle)], text=str)
F = '(effects (font (size 1.27 1.27)))'


def make_symbol(part):
    name = part['sym']
    if name in SYMS: return
    pins = pin_order(part); n = len(pins)
    small = n <= 2
    longest = max([len(part['names'].get(p, '')) for p in pins] + [1])
    w = 2.54 if small else max(7.62, math.ceil((longest * 1.1 + 3) / 2.54) * 2.54)
    left = (n + 1) // 2 if not small else 1
    rows = max(left, n - left, 1)
    h = 1.27 if small else rows * 1.27 + 1.27
    body = (f'\t\t(symbol {q(name+"_0_1")}\n\t\t\t(rectangle (start {-w:.2f} {h:.2f}) (end {w:.2f} {-h:.2f}) '
            '(stroke (width 0.254) (type default)) (fill (type background)))\n\t\t)\n')
    plist = []; ptxt = ''
    for k, num in enumerate(pins):
        side = 0 if k < left else 1; i = k if side == 0 else k - left
        y = 0.0 if small else h - 2.54 - i * 2.54 + 1.27
        x = -(w + 2.54) if side == 0 else (w + 2.54); ang = 0 if side == 0 else 180
        typ = part['types'].get(num, 'passive'); label = part['names'].get(num, '' if small else num) or '~'
        plist.append((num, x, y, side))
        ptxt += (f'\t\t\t(pin {typ} line (at {x:.2f} {y:.2f} {ang}) (length 2.54) (name {q(label)} (effects (font (size 1.0 1.0)))) '
                 f'(number {q(num)} (effects (font (size 1.0 1.0)))))\n')
    prefix = re.match(r'[A-Z#]+', part['ref']).group(0)
    hide = '(pin_names (offset 0.4) (hide yes))' if small else '(pin_names (offset 0.4))'
    text = (f'\t(symbol {q(name)}\n\t\t{hide}\n\t\t(exclude_from_sim no)\n\t\t(in_bom {"yes" if part["bom"] else "no"})\n\t\t(on_board yes)\n'
            f'\t\t(property "Reference" {q(prefix)} (at {-w:.2f} {h+1.27:.2f} 0) (effects (font (size 1.27 1.27)) (justify left)))\n'
            f'\t\t(property "Value" {q(name)} (at {-w:.2f} {-h-1.27:.2f} 0) (effects (font (size 1.27 1.27)) (justify left)))\n'
            f'\t\t(property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'\t\t(property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'\t\t(property "Description" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            + body + f'\t\t(symbol {q(name+"_1_1")}\n' + ptxt + '\t\t)\n\t\t(embedded_fonts no)\n\t)\n')
    SYMS[name] = dict(pins=plist, text=text, w=w, h=h)


FLAG = ('\t(symbol "PWR_FLAG"\n\t\t(power)\n\t\t(pin_numbers (hide yes))\n\t\t(pin_names (offset 0) (hide yes))\n\t\t(exclude_from_sim no)\n\t\t(in_bom no)\n\t\t(on_board no)\n'
        '\t\t(property "Reference" "#FLG" (at 0 3.81 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        '\t\t(property "Value" "PWR_FLAG" (at 0 3.3 0) (effects (font (size 1.0 1.0))))\n'
        '\t\t(property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        '\t\t(property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        '\t\t(property "Description" "this net is driven from outside the schematic" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        '\t\t(symbol "PWR_FLAG_0_1"\n\t\t\t(polyline (pts (xy 0 0) (xy 0 1.27) (xy -1.016 1.905) (xy 0 2.54) (xy 1.016 1.905) (xy 0 1.27)) (stroke (width 0) (type default)) (fill (type none)))\n\t\t)\n'
        '\t\t(symbol "PWR_FLAG_1_1"\n\t\t\t(pin power_out line (at 0 0 90) (length 0) (name "pwr" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))\n\t\t)\n\t\t(embedded_fonts no)\n\t)\n')


def symbols():
    for p in PARTS: make_symbol(p)
    lib = '(kicad_symbol_lib\n\t(version 20241209)\n\t(generator "smtgen")\n\t(generator_version "9.0")\n'
    for name in SYMS: lib += SYMS[name]['text']
    lib += FLAG + ')\n'
    (LIB / 'SMT.kicad_sym').write_text(lib)


# ------------------------------------------------------------------ schematic
BLOCKS = [('MCU', 'ESP32-S3-WROOM-1-N8R8, reset, boot and user buttons'),
          ('Power', 'USB-C in, ESD, 0.5 A resettable fuse, 3.3 V LDO'),
          ('CAN', 'CAN (listen-only in firmware), no termination'),
          ('GPS', 'MAX-M10S, SMA jack, active-antenna bias from VCC_RF'),
          ('IMU', 'BMI270 on I2C 0x68'), ('LED', 'WS2812B status LED'),
          ('LCD', '0.85 in GC9107 panel (hand fitted), backlight switch'),
          ('IO', 'spare terminal, probe pads, mounting holes')]
ORIGIN = {'MCU': (30, 30), 'Power': (150, 30), 'CAN': (270, 30), 'GPS': (390, 30),
          'IMU': (150, 215), 'LED': (270, 160), 'LCD': (270, 250), 'IO': (390, 200)}
G = 1.27
snap = lambda v: round(round(v / G) * G, 2)


def schematic():
    out = []; lib_text = ''
    for name in SYMS: lib_text += SYMS[name]['text'].replace(f'(symbol {q(name)}', f'(symbol {q("SMT:"+name)}', 1)
    lib_text += FLAG.replace('(symbol "PWR_FLAG"', '(symbol "SMT:PWR_FLAG"', 1)
    nets_seen = {}
    def place(part, sx, sy):
        s = SYMS[part['sym']]; ref = part['ref']; su = uid('sym' + ref)
        props = [('Reference', ref, sx - s['w'], sy - s['h'] - 1.27, False), ('Value', part['value'], sx - s['w'], sy + s['h'] + 1.27, False),
                 ('Footprint', part['footprint'], sx, sy, True), ('Datasheet', '', sx, sy, True), ('Description', part['note'], sx, sy, True),
                 ('LCSC', part['lcsc'], sx, sy, True), ('MPN', part['mpn'], sx, sy, True)]
        t = (f'\t(symbol\n\t\t(lib_id {q("SMT:"+part["sym"])})\n\t\t(at {sx:.2f} {sy:.2f} 0)\n\t\t(unit 1)\n\t\t(exclude_from_sim no)\n'
             f'\t\t(in_bom {"yes" if part["bom"] else "no"})\n\t\t(on_board yes)\n\t\t(dnp no)\n\t\t(uuid "{su}")\n')
        for k, v, x, y, hide in props:
            t += (f'\t\t(property {q(k)} {q(v)} (at {x:.2f} {y:.2f} 0) (effects (font (size 1.27 1.27)) (justify left)'
                  + (' (hide yes)' if hide else '') + '))\n')
        for num, px, py, side in s['pins']:
            t += f'\t\t(pin {q(num)} (uuid "{uid("pin"+ref+num)}"))\n'
        t += (f'\t\t(instances\n\t\t\t(project {q(NAME)}\n\t\t\t\t(path "/{ROOT_UUID}" (reference {q(ref)}) (unit 1))\n\t\t\t)\n\t\t)\n\t)\n')
        out.append(t)
        for num, px, py, side in s['pins']:
            x, y = round(sx + px, 2), round(sy - py, 2)
            net = part['nets'].get(num)
            if net is None:
                out.append(f'\t(no_connect (at {x:.2f} {y:.2f}) (uuid "{uid("nc"+ref+num)}"))\n'); continue
            x2 = round(x + (2.54 if side else -2.54), 2)
            out.append(f'\t(wire (pts (xy {x:.2f} {y:.2f}) (xy {x2:.2f} {y:.2f})) (stroke (width 0) (type default)) (uuid "{uid("w"+ref+num)}"))\n')
            ang, just = (0, 'left') if side else (180, 'right')
            out.append(f'\t(global_label {q(net)} (shape passive) (at {x2:.2f} {y:.2f} {ang}) (effects (font (size 1.27 1.27)) (justify {just})) (uuid "{uid("l"+ref+num)}")\n'
                       f'\t\t(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n\t)\n')
            nets_seen.setdefault(net, (x2, y, side))
        return s
    for block, title in BLOCKS:
        ox, oy = ORIGIN[block]
        out.append(f'\t(text {q(block.upper()+": "+title)} (exclude_from_sim no) (at {ox:.2f} {oy-12:.2f} 0) (effects (font (size 2.2 2.2) (thickness 0.4) (bold yes)) (justify left bottom)) (uuid "{uid("title"+block)}"))\n')
        parts = [p for p in PARTS if p['block'] == block]
        big = [p for p in parts if len(pin_order(p)) > 3]; small = [p for p in parts if len(pin_order(p)) <= 3]
        y = oy
        for p in big:
            s = SYMS[p['sym']]
            sx, sy = snap(ox + 30.48), snap(y + s['h'] + 2.54)
            place(p, sx, sy); y = sy + s['h'] + 10.16
        col = 0
        for p in small:
            s = SYMS[p['sym']]
            if col == 0: rowh = 0
            sx, sy = snap(ox + 20.32 + col * 40.64), snap(y + 5.08)
            place(p, sx, sy); rowh = max(rowh, 2 * s['h'] + 8.89)
            col += 1
            if col == 3: col = 0; y += rowh
    # power flags: VBUS and +5V come in through a connector and a fuse, GND is the return
    for i, net in enumerate(('VBUS', '+5V', 'GND')):
        x, y = snap(150 + 25.4 * i), snap(178)
        out.append(f'\t(symbol\n\t\t(lib_id "SMT:PWR_FLAG")\n\t\t(at {x:.2f} {y:.2f} 0)\n\t\t(unit 1)\n\t\t(exclude_from_sim no)\n\t\t(in_bom no)\n\t\t(on_board no)\n\t\t(dnp no)\n\t\t(uuid "{uid("flag"+net)}")\n'
                   f'\t\t(property "Reference" {q("#FLG"+str(i+1))} (at {x:.2f} {y-3.81:.2f} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
                   f'\t\t(property "Value" "PWR_FLAG" (at {x:.2f} {y-3.3:.2f} 0) (effects (font (size 1.0 1.0))))\n'
                   f'\t\t(property "Footprint" "" (at {x:.2f} {y:.2f} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
                   f'\t\t(property "Datasheet" "" (at {x:.2f} {y:.2f} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
                   f'\t\t(property "Description" "" (at {x:.2f} {y:.2f} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
                   f'\t\t(pin "1" (uuid "{uid("flagpin"+net)}"))\n'
                   f'\t\t(instances\n\t\t\t(project {q(NAME)}\n\t\t\t\t(path "/{ROOT_UUID}" (reference {q("#FLG"+str(i+1))}) (unit 1))\n\t\t\t)\n\t\t)\n\t)\n')
        out.append(f'\t(wire (pts (xy {x:.2f} {y:.2f}) (xy {x:.2f} {y+2.54:.2f})) (stroke (width 0) (type default)) (uuid "{uid("wflag"+net)}"))\n')
        out.append(f'\t(global_label {q(net)} (shape passive) (at {x:.2f} {y+2.54:.2f} 270) (effects (font (size 1.27 1.27)) (justify right)) (uuid "{uid("lflag"+net)}")\n'
                   f'\t\t(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n\t)\n')
    notes = ['Net labels carry every connection; a label on a pin is the net that pin is on.',
             'GPIO map (firmware include/pins.h): ' + ', '.join(f'G{g}={n}' for g, n in sorted(GPIO.items())),
             'GPIO35/36/37 are the module\'s octal PSRAM: left open. No CAN termination on the board.',
             'LCD1 is fitted by hand; J1, J4 (through-hole) and J3 (both faces) are hand-soldered by JLC.']
    for i, n in enumerate(notes):
        out.append(f'\t(text {q(n)} (exclude_from_sim no) (at 30 {330+5*i:.2f} 0) (effects (font (size 1.8 1.8)) (justify left bottom)) (uuid "{uid("note"+str(i))}"))\n')
    sch = ('(kicad_sch\n\t(version 20250114)\n\t(generator "smtgen")\n\t(generator_version "9.0")\n'
           f'\t(uuid "{ROOT_UUID}")\n\t(paper "A2")\n'
           f'\t(title_block\n\t\t(title "TrackEncoder logger sender, surface-mount")\n\t\t(rev {q(REV)})\n\t\t(company "RYAN 3D Printing & Design")\n\t)\n'
           '\t(lib_symbols\n' + '\n'.join('\t' + l for l in lib_text.splitlines()) + '\n\t)\n'
           + ''.join(out) +
           '\t(sheet_instances\n\t\t(path "/"\n\t\t\t(page "1")\n\t\t)\n\t)\n\t(embedded_fonts no)\n)\n')
    (ROOT / f'{NAME}.kicad_sch').write_text(sch)
    json.dump({'root': ROOT_UUID, 'symbols': {p['ref']: uid('sym' + p['ref']) for p in PARTS}},
              open(ROOT / 'build/schematic-map.json', 'w'), indent=1)


# ------------------------------------------------------------------ project
def project():
    classes = []
    for name, v in NETCLASS.items():
        classes.append({'name': name, 'clearance': v['clearance'], 'track_width': v['track'], 'via_diameter': v['via'],
                        'via_drill': v['drill'], 'uvia_diameter': 0.3, 'uvia_drill': 0.1, 'diff_pair_width': 0.25,
                        'diff_pair_gap': 0.2, 'diff_pair_via_gap': 0.25, 'wire_width': 6, 'bus_width': 12, 'line_style': 0,
                        'pcb_color': 'rgba(0, 0, 0, 0.000)', 'schematic_color': 'rgba(0, 0, 0, 0.000)', 'priority': 0 if name != 'Default' else 2147483647})
    m = BOARD_MIN
    pro = {'board': {'design_settings': {'defaults': {}, 'rules': {
               'min_clearance': m['clearance'], 'min_track_width': m['track'], 'min_via_annular_width': m['via_annulus'],
               'min_via_diameter': 0.5, 'min_through_hole_diameter': m['hole'], 'min_copper_edge_clearance': m['edge'],
               'min_hole_to_hole': m['hole_to_hole'], 'min_hole_clearance': m['hole_clearance'], 'min_text_height': m['text'],
               'min_text_thickness': 0.1, 'min_silk_clearance': 0.0, 'min_microvia_diameter': 0.2, 'min_microvia_drill': 0.1,
               'solder_mask_to_copper_clearance': 0.0, 'use_height_for_length_calcs': True},
               'track_widths': [0.0, 0.2, 0.25, 0.3, 0.6, 0.8], 'via_dimensions': [{'diameter': 0.0, 'drill': 0.0}, {'diameter': 0.6, 'drill': 0.3}, {'diameter': 0.5, 'drill': 0.25}],
               'zones_allow_external_fillets': False}},
           'meta': {'filename': f'{NAME}.kicad_pro', 'version': 3},
           'net_settings': {'classes': classes, 'meta': {'version': 4}, 'net_colors': None,
                            'netclass_assignments': None,
                            'netclass_patterns': [{'netclass': c, 'pattern': n} for n, c in NET_CLASS.items()]},
           'pcbnew': {'page_layout_descr_file': ''},
           'schematic': {'legacy_lib_dir': '', 'legacy_lib_list': []}, 'text_variables': {}}
    (ROOT / f'{NAME}.kicad_pro').write_text(json.dumps(pro, indent=2) + '\n')
    dru = '''(version 1)
# Package-internal and connector-designed exceptions only. Everything else obeys
# the board minimums in the project file (track 0.2, clearance 0.2, edge 0.5).
(rule "USB-C shell stakes and pads reach the edge as the footprint is designed"
 (condition "A.memberOfFootprint('J2')")
 (constraint edge_clearance (min 0.3mm)))
(rule "SMA edge-launch lands end 0.3 mm from the edge (LCSC land pattern)"
 (condition "A.memberOfFootprint('J3')")
 (constraint edge_clearance (min 0.25mm)))
(rule "USB-C locating peg to package land"
 (condition "A.Type == 'Pad' && B.Type == 'Pad' && A.memberOfFootprint('J2') && B.memberOfFootprint('J2')")
 (constraint hole_clearance (min 0.19mm)))
(rule "TLV767 WSON lands to its thermal pad"
 (condition "A.Type == 'Pad' && B.Type == 'Pad' && A.memberOfFootprint('U3') && B.memberOfFootprint('U3')")
 (constraint clearance (min 0.15mm)))
'''
    (ROOT / f'{NAME}.kicad_dru').write_text(dru)


if __name__ == '__main__':
    (ROOT / 'build').mkdir(exist_ok=True)
    d = footprints(); symbols(); schematic(); project()
    print(f'libraries, schematic and project written: {len(PARTS)} parts, {len(SYMS)} symbols, '
          f'{d} items removed from the stock ESP32 footprint')
