#!/usr/bin/env python3
"""SolidCraft build script: snap-fit two-part case for the TrackEncoder USB carrier rev B.

Run:  python3 build_case.py            (build, save, export, render)
      python3 build_case.py --no-render

It writes a SolidCraft command script (build/case-build.json), runs it with
`solidcraft-cli run --param-check strict`, and saves trackencoder-usb-case.sc.
Every size is a constant in the PARAMETERS block below: change one and run again.
The numbers are baked into the command script by this generator; the .sc file is the
result, not the source.

Frames
  board frame (../mech/board-mech.json): origin at the board's top-left corner, x right,
      y DOWN toward the cable edge, z up from the board's TOP face.
  world frame (this design): X = board x, Y = -board y, Z = 0 at the case's underside.
      That is the board STEP's own frame (KiCad: y negated, z = 0 at the board underside)
      lifted by BOARD_BOT, so the STEP is inserted with a pure Z translation.
Everything below is written in board x / board y ("yb"); the helpers negate y.
"""

import json
import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.expanduser('~/.local/bin/solidcraft-cli')
BOARD_STEP = os.path.normpath(os.path.join(HERE, '..', 'mech', 'trackencoder-usb-modules.step'))
DESIGN = os.path.join(HERE, 'trackencoder-usb-case.sc')
BUILD_DIR = os.path.join(HERE, 'build')

# =========================== PARAMETERS (mm) ===========================
# ---- board, from ../mech/board-mech.json (the JSON wins over any summary) ----
BOARD_W, BOARD_D, BOARD_T = 39.0, 31.7, 1.6
HOLES = {'H1': (3.30, 3.25), 'H2': (21.70, 3.25), 'H3': (35.70, 20.05)}   # 3.2 mm holes
PIN_DEPTH = 2.0                       # deepest through-hole tail below the underside (estimate)
ATOM_X0, ATOM_Y0, ATOM_X1, ATOM_Y1 = 0.4, 7.1, 24.4, 31.1
ATOM_TOP_NOMINAL = 15.4               # above the board top (stl + 2.5 mm header plastic), as in the JSON
# Measured 2026-12-15 on the first built board: the Atom's top is 16.8 above the board top. The pin headers'
# plastic stands 1.4 off the board there, so the Atom, its USB-C and the lid all sit 1.4 higher than nominal.
ATOM_LIFT = 1.4
ATOM_TOP = ATOM_TOP_NOMINAL + ATOM_LIFT
SCREEN_C = (12.4, 19.1)               # screen / button centre
USB_CX, USB_CZ_NOMINAL = 12.4, 9.875  # USB-C cut-out centre: x, height above the board top (JSON)
USB_CZ = USB_CZ_NOMINAL + ATOM_LIFT
GROVE_ZHI = 7.6                       # top of the Grove cut-out above the board top
CAN_WIRE_X = (26.97, 29.51, 32.05)
CAN_WIRE_Z = 2.5                      # wire centre above the board top (estimate)
CAN_WIRE_OD = 2.5                     # largest wire the slot takes
TERMINAL_TOP = 8.5
GPS_TOP_PLUG = 14.5                   # GPS board + antenna plug, above the board top
UFL = (27.73, 2.04)
HEADER_PIN_X = (4.78, 20.02)          # the Atom's two header rows (pins below the board)

# ---- case shell (the K-line case's constants unless marked CHANGED) ----
WALL, FLOOR, LID_T, R_OUT = 2.4, 2.0, 2.0, 4.0
CL_X = 0.5                            # board to wall, left and right
CL_CABLE = 2.5                        # cable edge: room for the lid's snap arms (K-line CL_Z)
SMA_BODY_IN = 10.0                    # SMA connector body length inside the wall
SMA_BODY_MARGIN = 1.0                 # from the body's rear to the board's top edge
CL_TOP = SMA_BODY_IN + SMA_BODY_MARGIN   # CHANGED: 11.0, the antenna bay (K-line: 2.5)
STANDOFF_H = 4.0
STANDOFF_D = 6.5
PEG_D, PEG_UP = 2.8, 1.2
PEG_CHAMFER = 0.4                     # CHANGED: chamfer instead of the 0.5 round
POST_D, SOCKET_D, SOCKET_DEPTH = 6.0, 3.4, 2.0
POST_ROOT_R = 1.0                     # CHANGED from 1.5: H1 and H3 are 3.8 mm from a wall
SOCKET_CHAMFER = 0.3
ATOM_GAP = 0.4                        # lid underside above the Atom's top bezel (0.3 to 0.5)
FIT = 0.2                             # lid tongue to base wall
FILL_CL = 0.15                        # filler tab to notch, per side
TONGUE_W, TONGUE_H = 1.2, 3.0
TONGUE_LEAD = 0.5                     # chamfer on the tongue's lower outside edge
RIM_CHAMFER_IN = 0.6                  # base rim, inside (lead-in for tongue and hooks)
SEAM_CHAMFER = 0.4                    # base rim outside and lid seam edge
LID_TOP_CHAMFER = 1.0                 # CHANGED: 45 deg chamfer instead of the R1.5 round
FOOT_CHAMFER = 0.5                    # base underside edge (elephant foot)

# ---- snap arms (K-line constants; positions and widths are this board's) ----
ARM_T, ARM_TIP = 1.4, 4.0             # thickness, hook bottom height above the bed
HOOK = 0.9                            # hook height off the arm face (0.7 past the wall)
HOOK_H = 2.4                          # hook height along the arm
PRELOAD = 0.1                         # groove sits this far under the hook
ARM_GAP = 0.6                         # tongue cut back this far each side of an arm (K-line 1.0)
ARM_ROOT_R = 1.0
ARMS = [                              # (name, wall, centre x, width)
    ('C1', 'cable', 3.3, 4.0),
    ('C2', 'cable', 22.1, 5.0),
    ('T1', 'top', 17.0, 6.0),
    ('T2', 'top', 34.0, 6.0),
]

# ---- openings in the cable-edge wall ----
USB_W, USB_H = 13.0, 7.5              # for a 12 x 6.5 plug overmould
NOTCH_R = 1.5                         # round at the bottom corners of each notch
CAN_SIDE = 0.47                       # slot side to the outer wires
CAN_HALF_H = 1.8                      # slot half height about the wire centre (K-line 1.8)

# ---- Atom window and support ----
WIN = 18.0
WIN_R = 1.5
WIN_CHAMFER = 1.0
PAD_D = 8.0                           # floor pad under the Atom's middle
PAD_GAP = 0.0                         # pad top below the board underside (0 = touching)

# ---- SMA bulkhead (1/4-36 UNS), in the board's top-edge wall ----
SMA_X = 8.0                           # axis, board x
SMA_Z = 14.0                          # axis height above the bed
SMA_HOLE_D = 6.5
SMA_FLAT = 5.95                       # across the flat (D-hole), flat on top
SMA_HEX_AF = 8.0                      # hex flange / nut across flats
SMA_THREAD_OUT = 9.0                  # thread standing proud of the wall (reference model only)
COAX_OD = 1.13
COAX_BEND_R = 5.0
PIGTAIL_LEN = 100.0
COIL_C = (27.0, -4.6)                 # reserved coil: centre board x, board y
COIL_Z = 12.5                         # coil centre height above the bed
COIL_R = 8.0                          # coil mean radius
COIL_TUBE_R = 1.2                     # envelope of two turns of 1.13 coax

# ---- mounting ears, tie tab, pry slots ----
EAR_HOLE_D = 4.5
EAR_R = 6.0                           # ear end radius (ear is 12 wide)
EAR_HOLE_OUT = 5.75                   # hole centre from the wall's outside
EAR_T = 3.0
EAR_YB = 11.6                         # along the wall (mid length of the case)
TIE_X0, TIE_X1 = 21.0, 38.0
TIE_OUT = 9.5
TIE_SLOT_W, TIE_SLOT_L = 2.4, 5.0
TIE_SLOT_X = (24.0, 35.0)
TIE_SLOT_FROM_WALL = 2.5
TIE_R = 3.0
PRY_W, PRY_DEPTH, PRY_H = 10.0, 1.2, 1.2
PRY_YB = 11.6

# ---- optional deboss on the lid top ----
TEXT = 'TRACKENCODER'
TEXT_H = 2.8
TEXT_FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'   # bold strokes print; built-in font if missing
TEXT_DEPTH = 0.4
TEXT_AT = (19.5, -2.0)                # centre: board x, board y (over the antenna bay)

# =========================== DERIVED ===========================
BOARD_BOT = FLOOR + STANDOFF_H                       # 6.0
BOARD_TOP = BOARD_BOT + BOARD_T                      # 7.6
RIM = round(BOARD_TOP + ATOM_TOP + ATOM_GAP, 3)      # 24.8: base top = lid underside
TOP = RIM + LID_T                                    # 26.8
CX0, CX1 = -CL_X, BOARD_W + CL_X
CY0, CY1 = -CL_TOP, BOARD_D + CL_CABLE               # board y of the cavity's top / cable faces
OX0, OX1, OY0, OY1 = CX0 - WALL, CX1 + WALL, CY0 - WALL, CY1 + WALL
R_IN = R_OUT - WALL
USB_X0, USB_X1 = USB_CX - USB_W / 2, USB_CX + USB_W / 2
USB_Z0 = BOARD_TOP + USB_CZ - USB_H / 2
USB_Z1 = BOARD_TOP + USB_CZ + USB_H / 2
CAN_X0 = round(CAN_WIRE_X[0] - CAN_WIRE_OD / 2 - CAN_SIDE, 3)
CAN_X1 = round(CAN_WIRE_X[-1] + CAN_WIRE_OD / 2 + CAN_SIDE, 3)
CAN_Z0 = BOARD_TOP + CAN_WIRE_Z - CAN_HALF_H
CAN_Z1 = BOARD_TOP + CAN_WIRE_Z + CAN_HALF_H
WIN_X0, WIN_X1 = SCREEN_C[0] - WIN / 2, SCREEN_C[0] + WIN / 2
WIN_Y0, WIN_Y1 = SCREEN_C[1] - WIN / 2, SCREEN_C[1] + WIN / 2
SMA_HEX_AC = SMA_HEX_AF / math.cos(math.radians(30))   # across corners, 9.24

BASE, LID = 'case base', 'case lid'
ATOM_BODY = 'AtomS3R_box (3)'         # the Atom's solid in the flattened board STEP
REF_SMA, REF_COIL = 'REF SMA bulkhead', 'REF pigtail coil'


# =========================== COMMAND SCRIPT ===========================
class Script:
    def __init__(self):
        self.cmds = []
        self.names = set()

    def cmd(self, command, **params):
        n = params.get('name')
        if n is not None and command != 'body.rename':
            if n in self.names:
                raise ValueError('repeated name ' + n)
            self.names.add(n)
        self.cmds.append({'command': command, 'params': params})

    # ---- primitives (board x / board y in, world out) ----
    def box(self, name, x0, x1, y0, y1, z0, z1, op, target, body_name=None):
        y0, y1 = min(y0, y1), max(y0, y1)
        p = dict(length=round(x1 - x0, 4), width=round(y1 - y0, 4), height=round(z1 - z0, 4),
                 corner=[round(x0, 4), round(-y1, 4), round(z0, 4)], operation=op, name=name)
        if target:
            p['targets'] = [target]
        if body_name:
            p['body_name'] = body_name
        self.cmd('solid.box', **p)

    def cyl(self, name, x, yb, z0, z1, d, op, target, axis='Z', body_name=None):
        p = dict(diameter=d, height=round(z1 - z0, 4), base=[round(x, 4), round(-yb, 4), round(z0, 4)],
                 operation=op, name=name)
        if axis != 'Z':
            p['axis'] = axis
        if target:
            p['targets'] = [target]
        if body_name:
            p['body_name'] = body_name
        self.cmd('solid.cylinder', **p)

    # ---- sketch profiles: lines and arcs with fixed points, so every sketch is at dof 0 ----
    def profile(self, name, plane, loops, offset=None):
        """loops: list of segment lists. A segment is ('L', p0, p1) or ('A', p0, p1, through)."""
        p = dict(plane=plane, name=name)
        if offset is not None:
            p['offset'] = offset
        self.cmd('sketch.create', **p)
        nl = na = 0
        for segs in loops:
            for s in segs:
                if s[0] == 'L':
                    self.cmd('sketch.line', points=[r2(s[1]), r2(s[2])])
                    nl += 1
                else:
                    self.cmd('sketch.arc.three_point', start=r2(s[1]), end=r2(s[2]), through=r2(s[3]))
                    na += 1
        ids = ['l%d' % i for i in range(1, nl + 1)] + ['a%d' % i for i in range(1, na + 1)]
        self.cmd('sketch.constraint.fix', entities=ids, fixed=True)
        self.cmd('sketch.finish')

    def extrude(self, name, distance, op, target=None, body_name=None, direction=None):
        p = dict(distance=round(distance, 4), operation=op, name=name)
        if target:
            p['targets'] = [target]
        if body_name:
            p['body_name'] = body_name
        if direction:
            p['direction'] = direction
        self.cmd('solid.extrude', **p)


def r2(p):
    return [round(p[0], 5), round(p[1], 5)]


def poly(pts):
    return [('L', pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]


def rrect(x0, y0, x1, y1, radii):
    """Rounded rectangle in sketch coordinates; radii for the corners (x0,y0) (x1,y0) (x1,y1) (x0,y1)."""
    if not isinstance(radii, (list, tuple)):
        radii = [radii] * 4
    k = 1 - math.sqrt(0.5)
    corners = [(x0, y0, 1, 1), (x1, y0, -1, 1), (x1, y1, -1, -1), (x0, y1, 1, -1)]
    ent, ext, arcs = [], [], []
    for i, ((cx, cy, sx, sy), r) in enumerate(zip(corners, radii)):
        if r <= 0:
            ent.append((cx, cy)); ext.append((cx, cy)); arcs.append(None)
            continue
        a, b = (cx, cy + sy * r), (cx + sx * r, cy)      # on the vertical side, on the horizontal side
        mid = (cx + sx * r * k, cy + sy * r * k)
        if i in (0, 2):        # arriving along the vertical side
            ent.append(a); ext.append(b)
        else:
            ent.append(b); ext.append(a)
        arcs.append((ent[-1], ext[-1], mid))
    segs = []
    for i in range(4):
        if arcs[i]:
            segs.append(('A', arcs[i][0], arcs[i][1], arcs[i][2]))
        j = (i + 1) % 4
        if math.dist(ext[i], ent[j]) > 1e-9:
            segs.append(('L', ext[i], ent[j]))
    return segs


def circle_loop(cx, cy, r):
    """A circle as two half arcs (keeps every curve fixable by id)."""
    return [('A', (cx - r, cy), (cx + r, cy), (cx, cy + r)), ('A', (cx + r, cy), (cx - r, cy), (cx, cy - r))]


def XY(z):
    return {'origin': [0, 0, round(z, 4)], 'x_dir': [1, 0, 0], 'y_dir': [0, 1, 0]}      # normal +Z


def YZ(x):
    return {'origin': [round(x, 4), 0, 0], 'x_dir': [0, 1, 0], 'y_dir': [0, 0, 1]}      # (world y, z), normal +X


def XZ(yb):
    return {'origin': [0, round(-yb, 4), 0], 'x_dir': [1, 0, 0], 'y_dir': [0, 0, 1]}    # (x, z), normal -Y = +yb


def wall_yb(wall, n):
    """Board y of a point n mm into the cavity from a wall's inner face."""
    return CY0 + n if wall == 'top' else CY1 - n


def hook_pts(wall):
    t = ARM_TIP
    nh = [(FIT + 0.05, t), (FIT, t), (FIT - HOOK, t + HOOK), (FIT - HOOK, t + HOOK_H - HOOK),
          (FIT, t + HOOK_H), (FIT + 0.05, t + HOOK_H)]
    return [(-wall_yb(wall, n), h) for n, h in nh]


def groove_pts(wall):
    # The hook leads in along h = t + FIT - n and returns along h = t + HOOK_H - FIT + n. The groove's
    # lower face sits 0.25 under the lead-in, its upper face PRELOAD under the return, its floor 0.2
    # past the hook's crest.
    t = ARM_TIP
    gn = FIT - HOOK - 0.2
    lower = lambda n: t + FIT - n - 0.25
    upper = lambda n: t + HOOK_H - FIT + n - PRELOAD
    nh = [(0.05, lower(0.05)), (gn, lower(gn)), (gn, upper(gn)), (0.05, upper(0.05))]
    return [(-wall_yb(wall, n), h) for n, h in nh]


def build_commands(with_board=True, with_refs=True, with_text=True):
    S = Script()
    W = lambda yb: -yb

    # ================= BASE =================
    S.profile('Base outline', XY(0), [rrect(OX0, W(OY1), OX1, W(OY0), R_OUT)])
    S.extrude('Base block', RIM, 'new', body_name=BASE)
    S.cmd('solid.chamfer', edges=[[19.5, W(OY0), 0]], distance=FOOT_CHAMFER, body=BASE, name='Base foot chamfer')
    S.cmd('solid.chamfer', edges=[[19.5, W(OY0), RIM]], distance=SEAM_CHAMFER, body=BASE, name='Base rim chamfer outside')
    S.profile('Cavity outline', XY(FLOOR), [rrect(CX0, W(CY1), CX1, W(CY0), R_IN)])
    S.extrude('Cavity', RIM - FLOOR + 1, 'cut', BASE)
    S.cmd('solid.chamfer', edges=[[19.5, W(CY0), RIM]], distance=RIM_CHAMFER_IN, body=BASE, name='Base rim chamfer inside')

    # standoffs with locating pegs, and the pad under the Atom
    for h, (x, y) in HOLES.items():
        S.cyl('Standoff ' + h, x, y, FLOOR - 0.5, BOARD_BOT, STANDOFF_D, 'join', BASE)
        S.cyl('Peg ' + h, x, y, BOARD_BOT - 1.0, BOARD_TOP + PEG_UP, PEG_D, 'join', BASE)
        S.cmd('solid.chamfer', edges=[[x + PEG_D / 2, W(y), BOARD_TOP + PEG_UP]], distance=PEG_CHAMFER, body=BASE,
              name='Peg chamfer ' + h)
    S.cyl('Atom support pad', SCREEN_C[0], SCREEN_C[1], FLOOR - 0.5, BOARD_BOT - PAD_GAP, PAD_D, 'join', BASE)

    # mounting ears and the harness tie tab, at floor level
    for side, xw, sx in (('left', OX0, -1), ('right', OX1, 1)):
        xc = xw + sx * EAR_HOLE_OUT
        xin = xw - sx * 1.4
        ya, yb_ = W(EAR_YB) - EAR_R, W(EAR_YB) + EAR_R
        outline = [('L', (xin, ya), (xc, ya)), ('A', (xc, ya), (xc, yb_), (xc + sx * EAR_R, W(EAR_YB))),
                   ('L', (xc, yb_), (xin, yb_)), ('L', (xin, yb_), (xin, ya))]
        S.profile('Ear %s outline' % side, XY(0), [outline, circle_loop(xc, W(EAR_YB), EAR_HOLE_D / 2)])
        S.extrude('Ear ' + side, EAR_T, 'join', BASE)
    tie = rrect(TIE_X0, W(OY1 + TIE_OUT), TIE_X1, W(OY1 - 1.4), [TIE_R, TIE_R, 0, 0])
    slots = [rrect(x - TIE_SLOT_W / 2, W(OY1 + TIE_SLOT_FROM_WALL + TIE_SLOT_L), x + TIE_SLOT_W / 2,
                   W(OY1 + TIE_SLOT_FROM_WALL), 1.0) for x in TIE_SLOT_X]
    S.profile('Tie tab outline', XY(0), [tie] + slots)
    S.extrude('Tie tab', EAR_T, 'join', BASE)

    # openings: notches open at the rim, bottom corners rounded, closed by the lid's filler tabs
    for nm, x0, x1, zb in (('USB', USB_X0, USB_X1, USB_Z0), ('CAN', CAN_X0, CAN_X1, CAN_Z0)):
        zt = RIM + 1
        r = NOTCH_R
        k = 1 - math.sqrt(0.5)
        segs = [('L', (x0, zt), (x0, zb + r)), ('A', (x0, zb + r), (x0 + r, zb), (x0 + r * k, zb + r * k)),
                ('L', (x0 + r, zb), (x1 - r, zb)), ('A', (x1 - r, zb), (x1, zb + r), (x1 - r * k, zb + r * k)),
                ('L', (x1, zb + r), (x1, zt)), ('L', (x1, zt), (x0, zt))]
        S.profile('Notch %s outline' % nm, XZ(CY1 - 0.5), [segs])
        S.extrude('Notch ' + nm, WALL + 1.5, 'cut', BASE)

    # snap grooves
    for nm, wall, a, w in ARMS:
        S.profile('Groove %s outline' % nm, YZ(a - w / 2 - 0.5), [poly(groove_pts(wall))])
        S.extrude('Groove ' + nm, w + 1.0, 'cut', BASE)

    # pry slots at the seam, left and right
    S.box('Pry slot left', OX0 - 1, OX0 + PRY_DEPTH, PRY_YB - PRY_W / 2, PRY_YB + PRY_W / 2, RIM - PRY_H, RIM + 1, 'cut', BASE)
    S.box('Pry slot right', OX1 - PRY_DEPTH, OX1 + 1, PRY_YB - PRY_W / 2, PRY_YB + PRY_W / 2, RIM - PRY_H, RIM + 1, 'cut', BASE)

    # SMA D-hole through the top-edge wall, flat on top (prints as a short bridge)
    f = SMA_FLAT - SMA_HOLE_D / 2
    hw = math.sqrt((SMA_HOLE_D / 2) ** 2 - f ** 2)
    dseg = [('A', (SMA_X - hw, SMA_Z + f), (SMA_X + hw, SMA_Z + f), (SMA_X, SMA_Z - SMA_HOLE_D / 2)),
            ('L', (SMA_X + hw, SMA_Z + f), (SMA_X - hw, SMA_Z + f))]
    S.profile('SMA D-hole outline', XZ(OY0 - 1), [dseg])
    S.extrude('SMA D-hole', WALL + 2, 'cut', BASE)

    # ================= LID =================
    S.profile('Lid outline', XY(RIM), [rrect(OX0, W(OY1), OX1, W(OY0), R_OUT)])
    S.extrude('Lid plate', LID_T, 'new', body_name=LID)
    S.cmd('solid.chamfer', edges=[[19.5, W(OY0), TOP]], distance=LID_TOP_CHAMFER, body=LID, name='Lid top chamfer')
    S.cmd('solid.chamfer', edges=[[19.5, W(OY0), RIM]], distance=SEAM_CHAMFER, body=LID, name='Lid seam chamfer')
    S.profile('Window outline', XY(RIM - 1), [rrect(WIN_X0, W(WIN_Y1), WIN_X1, W(WIN_Y0), WIN_R)])
    S.extrude('Atom window', LID_T + 2, 'cut', LID)
    S.cmd('solid.chamfer', edges=[[SCREEN_C[0], W(WIN_Y0), TOP]], distance=WIN_CHAMFER, body=LID, name='Window chamfer')

    # clamp posts down to the board top, with a socket for each peg
    for h, (x, y) in HOLES.items():
        S.cyl('Clamp post ' + h, x, y, BOARD_TOP, RIM + 0.5, POST_D, 'join', LID)
        S.cmd('solid.fillet', edges=[[x, W(y) - POST_D / 2, RIM]], radius=POST_ROOT_R, body=LID, name='Post root round ' + h)
        S.cyl('Peg socket ' + h, x, y, BOARD_TOP - 1, BOARD_TOP + SOCKET_DEPTH, SOCKET_D, 'cut', LID)
        S.cmd('solid.chamfer', edges=[[x + SOCKET_D / 2, W(y), BOARD_TOP]], distance=SOCKET_CHAMFER, body=LID,
              name='Socket chamfer ' + h)

    # tongue: TONGUE_W wide, TONGUE_H deep, FIT inside the base wall
    o = rrect(CX0 + FIT, W(CY1 - FIT), CX1 - FIT, W(CY0 + FIT), R_IN - FIT)
    i = rrect(CX0 + FIT + TONGUE_W, W(CY1 - FIT - TONGUE_W), CX1 - FIT - TONGUE_W, W(CY0 + FIT + TONGUE_W),
              max(R_IN - FIT - TONGUE_W, 0.2))
    S.profile('Tongue outline', XY(RIM - TONGUE_H), [o, i])
    S.extrude('Tongue', TONGUE_H + 0.5, 'join', LID)
    S.cmd('solid.chamfer', edges=[[19.5, W(CY0 + FIT), RIM - TONGUE_H]], distance=TONGUE_LEAD, body=LID, name='Tongue lead-in')
    # CHANGED: no tongue beside the Atom (0.9 mm from the left wall) or the GPS board (0.93 mm from the right wall)
    # (carried on to the cable-edge corner, so no stub of tongue is left between the Atom and arm C1)
    S.box('Tongue relief Atom', CX0 - 0.5, CX0 + FIT + TONGUE_W + 0.5, ATOM_Y0 - 1.0, CY1 - FIT + 0.01, RIM - TONGUE_H - 1, RIM, 'cut', LID)
    S.box('Tongue relief GPS', CX1 - FIT - TONGUE_W - 0.5, CX1 + 0.5, 0.6 - 1.0, 16.22 + 0.78, RIM - TONGUE_H - 1, RIM, 'cut', LID)
    # the USB plug's overmould passes under the tongue: trim it to the filler's lower edge
    # (and out to the arm gaps either side when they are within 1 mm, so no fin of tongue is left between)
    ux0, ux1 = USB_X0 + FILL_CL, USB_X1 - FILL_CL
    for nm, wall, a, w in ARMS:
        if wall == 'cable':
            g0, g1 = a - w / 2 - ARM_GAP, a + w / 2 + ARM_GAP
            if 0 <= ux0 - g1 < 1.0:
                ux0 = g1 - 0.01
            if 0 <= g0 - ux1 < 1.0:
                ux1 = g0 + 0.01
    S.box('Tongue relief USB', ux0, ux1, CY1 - FIT - TONGUE_W - 0.5, CY1 - FIT + 0.01,
          RIM - TONGUE_H - 1, USB_Z1, 'cut', LID)

    # filler tabs close the notches down to each opening's top edge
    for nm, x0, x1, zt in (('USB', USB_X0, USB_X1, USB_Z1), ('CAN', CAN_X0, CAN_X1, CAN_Z1)):
        S.box('Filler ' + nm, x0 + FILL_CL, x1 - FILL_CL, CY1 - FIT, OY1, zt, RIM + 0.5, 'join', LID)

    # snap arms: clear the tongue either side, hang the arm from the plate, hook at the tip
    for nm, wall, a, w in ARMS:
        ya, yb_ = wall_yb(wall, FIT - 0.1), wall_yb(wall, FIT + TONGUE_W + 0.1)
        S.box('Arm gap ' + nm, a - w / 2 - ARM_GAP, a + w / 2 + ARM_GAP, ya, yb_, RIM - TONGUE_H - 1, RIM, 'cut', LID)
        S.box('Arm ' + nm, a - w / 2, a + w / 2, wall_yb(wall, FIT), wall_yb(wall, FIT + ARM_T), ARM_TIP, RIM + 0.5, 'join', LID)
        S.profile('Hook %s outline' % nm, YZ(a - w / 2), [poly(hook_pts(wall))])
        S.extrude('Hook ' + nm, w, 'join', LID)
        S.cmd('solid.fillet', edges=[[a, W(wall_yb(wall, FIT + ARM_T)), RIM]], radius=ARM_ROOT_R, body=LID,
              name='Arm root round ' + nm)

    if with_text:
        S.cmd('sketch.create', plane=XY(TOP), name='Deboss text')
        tp = dict(text=TEXT, at=[TEXT_AT[0], W(TEXT_AT[1]) - TEXT_H / 2], height=TEXT_H, align='center')
        if os.path.exists(TEXT_FONT):
            tp['font'] = TEXT_FONT
        S.cmd('sketch.text', **tp)
        S.cmd('sketch.finish')
        S.cmd('solid.emboss', sketch='Deboss text', depth=TEXT_DEPTH, mode='deboss', targets=[LID],
              face=[2.0, W(TEXT_AT[1]), TOP], name='Deboss')

    S.cmd('appearance.assign', bodies=[BASE], color='#4a5560')
    S.cmd('appearance.assign', bodies=[LID], color='#d9822b')

    # ================= REFERENCE PARTS (envelopes for the checks, not printed) =================
    if with_refs:
        S.cmd('component.create', name='reference parts', activate=True, grounded=True)
        # axis along world -Y (= +board y): base at the outer end of the thread
        y_out = OY0 - SMA_THREAD_OUT
        S.cmd('solid.cylinder', diameter=6.35, height=round(SMA_THREAD_OUT + WALL + 0.5, 4), base=[SMA_X, W(y_out), SMA_Z],
              axis=[0, -1, 0], operation='new', name='REF SMA thread', body_name=REF_SMA)
        # the thread's own flat (about 5.8 across), under the hole's flat
        S.box('REF SMA thread flat', SMA_X - 4, SMA_X + 4, y_out - 1, CY0 + 0.2, SMA_Z + 5.8 - 6.35 / 2, SMA_Z + 4, 'cut', REF_SMA)
        S.cmd('solid.cylinder', diameter=round(SMA_HEX_AC, 3), height=2.0, base=[SMA_X, W(CY0), SMA_Z], axis=[0, -1, 0],
              operation='join', targets=[REF_SMA], name='REF SMA flange (hex envelope)')
        S.cmd('solid.cylinder', diameter=6.0, height=round(SMA_BODY_IN - 1.5, 4), base=[SMA_X, W(CY0 + 1.5), SMA_Z],
              axis=[0, -1, 0], operation='join', targets=[REF_SMA], name='REF SMA body')
        S.cmd('solid.cylinder', diameter=round(SMA_HEX_AC, 3), height=2.2, base=[SMA_X, W(OY0 - 2.2), SMA_Z], axis=[0, -1, 0],
              operation='join', targets=[REF_SMA], name='REF SMA nut (hex envelope)')
        S.cmd('solid.torus', major=COIL_R, minor=COIL_TUBE_R, center=[0, 0, 0], operation='new', name='REF coil',
              body_name=REF_COIL)
        S.cmd('solid.move', bodies=[REF_COIL], axis=[1, 0, 0], angle='90 deg', origin=[0, 0, 0],
              translate=[COIL_C[0], W(COIL_C[1]), COIL_Z], name='REF coil placement')
        S.cmd('appearance.assign', bodies=[REF_SMA], color='#c8a030')
        S.cmd('appearance.assign', bodies=[REF_COIL], color='#202020')
        S.cmd('component.activate', component='root')

    if with_board:
        S.cmd('file.insert_step', path=BOARD_STEP, name='board', flatten=True,
              matrix=[1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, BOARD_BOT])
        if ATOM_LIFT:
            # The board STEP has the Atom at its nominal height; show it where it was measured.
            S.cmd('solid.move', bodies=[ATOM_BODY], axis=[0, 0, 1], angle='0 deg', origin=[0, 0, 0],
                  translate=[0, 0, ATOM_LIFT], name='Atom at its measured height')
    S.cmds = [c for c in S.cmds if c is not None]
    return S.cmds


def run_script(cmds, path, extra=()):
    os.makedirs(BUILD_DIR, exist_ok=True)
    with open(path, 'w') as f:
        json.dump({'commands': cmds}, f, indent=1)
    out = path.replace('.json', '.results.json')
    args = [CLI, 'run', path, '--param-check', 'strict', '--results', '--json-out', out, *extra]
    done = subprocess.run(args, capture_output=True, text=True)
    if done.returncode:
        sys.stderr.write(done.stderr[-3000:])
        raise SystemExit('solidcraft-cli failed on ' + path)
    if done.stderr.strip():
        sys.stderr.write(done.stderr[-2000:])
    return json.load(open(out))


def main():
    with_text = '--no-text' not in sys.argv
    cmds = build_commands(with_text=with_text)
    cmds.append({'command': 'document.inspect', 'params': {'measure': False}})
    res = run_script(cmds, os.path.join(BUILD_DIR, 'case-build.json'), ['--save', DESIGN])
    res = res['results'] if isinstance(res, dict) else res
    insp = res[-1]
    bad = 0
    for f in insp['timeline']:
        if f.get('error') or f.get('warning'):
            bad += 1
            print('FEATURE %s: error=%s warning=%s' % (f.get('name'), f.get('error'), f.get('warning')))
    for s in insp.get('sketches', []):
        if s['dof'] or s['status'] != 'solved':
            bad += 1
            print('SKETCH %s: dof %s, %s' % (s['name'], s['dof'], s['status']))
    print('built %s: %d timeline features, %d with a warning or error or open sketch' % (
        os.path.basename(DESIGN), len(insp['timeline']), bad))
    print('outside %.1f x %.1f x %.1f (shell), rim %.1f' % (OX1 - OX0, OY1 - OY0, TOP, RIM))


if __name__ == '__main__':
    main()
