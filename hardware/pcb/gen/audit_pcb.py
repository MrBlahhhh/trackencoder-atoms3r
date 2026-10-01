#!/usr/bin/env python3
"""
Physical audit of the routed board -- the checks DRC does not make.

  "C:\\Program Files\\KiCad\\9.0\\bin\\python.exe" gen/audit_pcb.py

DRC answers "is this manufacturable and connected".  It does not answer
"will it work", and the things that stop a first spin working are mostly
physical rather than electrical:

  1. current capacity   every rail's narrowest track and via count against
                        the current it actually has to carry
  2. antenna keepout    copper under the module's antenna kills the radio
  3. decoupling         a bypass cap 20 mm from the pin it bypasses is
                        decoration
  4. thermal            dissipation per part against the copper it sits on
  5. pin coverage       every symbol pin has a pad to land on
  6. card slot          a socket's mouth has to face off the board
  6. courtyard overlap  a screen for parts stacked on each other

Currents come from RAIL_CURRENT below, which is design intent, not
measurement -- the polyfuse and regulator ratings that set them are named
in the comment on each entry.  Track heating uses the IPC-2221 external
formula, which is the conservative one: I = k * dT^0.44 * A^0.725 with
k = 0.048 for outer layers, 0.024 for inner.
"""

from __future__ import annotations

import collections
import fnmatch
import math
import os
import sys

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import netclasses  # noqa: E402  -- sibling module in gen/

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
BOARD = os.path.join(PROJ, "r53-kline-can-carrier.kicad_pcb")

OZ = 0.0348          # 1 oz copper, mm
DT_LIMIT = 20.0      # allowed rise over ambient, degrees C

# A track segment shorter than this is a pad escape, not a run. 1.0 mm is
# comfortably longer than the neck a fine-pitch pad forces (0.4 mm on the
# SOT-353 here) and far shorter than any real length of rail on this board.
ESCAPE_LEN = 1.0

# Worst-case continuous current per rail, amps, and where the number is from.
#
# These are THIS board's nets. The table used to carry +VBAT, +5VS, VBUS,
# VBAT_FB, SW_5V, SW_3V3 and LED_5V, inherited from the LM5164 buck design
# this pipeline was first written for. None of them exist here, so the audit
# printed seven soothing "no tracks (plane-fed)" lines about nets that were
# never on the board, while EXT_3V3 -- a real rail feeding the microSD module
# -- was not checked at all. A name that matches nothing is now an error;
# see check_rail_names(), which as of 2026-09-03 is a function rather than a
# promise. This comment claimed it for a while before anyone wrote it.
#
# Every number below is the rating of a device ON THIS BOARD, and that is the
# rule now, not a style note. The entries used to read 1.20 A for the harness
# and 2.00 A for +5V, neither traceable to anything here: 2.00 was the LM5164
# rail rating from the parent design, later rationalised in a comment as
# "margin ... a future module in the same socket may be a 2 A part". Margin
# against an imaginary part is not a budget. It also cannot happen -- F1 is a
# 0.5 A polyfuse, so nothing downstream of it will ever see 2 A for longer
# than the fuse takes to notice.
#
# The consequence of made-up numbers was three NARROW verdicts on every run,
# for copper that was always adequate for what this board's own protection
# allows. A permanent failure is a check nobody reads.
RAIL_CURRENT = {
    # F1 is a JK-nSMD050-30: holds 0.5 A, trips at 1.0 A. The copper on the
    # harness side has to survive the trip current, because between hold and
    # trip a polyfuse may sit there indefinitely without clearing.
    "OBD_VBAT":   1.00,   # J1 pin 1 to F1 -- the segment ahead of the fuse
    "VBAT_FUSED": 1.00,   # F1 to D1
    "VBAT_F":     1.00,   # D1 to the buck, the L9637D and the K-line pull-up
    # What F1's HOLD current can sustain through the buck: 0.5 A at 12 V, about
    # 85 % efficient, is 1.02 A at 5 V. That is the ceiling on this rail no
    # matter what is hung off it.
    "+5V":        1.05,
    # The XIAO's own LDO, reached back through the socket. It carries the
    # ESP32-S3 and the CAN transceiver and is good for about 0.7 A.
    "+3V3":       0.70,
    # AMS1117 to the microSD module. The card's write peaks are the load.
    "EXT_3V3":    0.50,
    # Return for the +5V ceiling above.
    "GND":        1.05,
}

# Nets in the Power netclass that are not rails, with the reason. The gate
# below requires every Power-class net to be either budgeted or named here,
# so a rail cannot be silently left out of RAIL_CURRENT -- which is exactly
# how OBD_VBAT, the segment between the terminal and the fuse, went unchecked
# until 2026-09-03. It was correct at 0.6 mm, by luck of the netclass pattern
# rather than by anything having looked.
POWER_NOT_A_RAIL = {
    "LED_DOUT": "WS2812B data through R9. In the Power class for a fat, "
                "robust run to the screw terminal, not because it carries "
                "current -- a data line draws milliamps.",
}

# Pads that sit on a rail without being supplied by it. The board file carries
# no pin names -- gen/generate_pcb.py builds footprints from pad numbers alone
# -- so the exceptions have to be named here. Keyed on the part's value rather
# than its reference, which renumbers on every run.
#
# Empty for this board. It previously held LM74700 and USBLC6 exceptions from
# the buck design; carrying them forward would have excused pins that are not
# here. The clamps on this board (SMCJ26A, PESD1CAN) sit across rails rather
# than on them and the check does not ask about them.
NOT_SUPPLY = {
    # The buck module's OUT+ is where +5V comes from, not a load on it, and
    # the module carries its own output filter. C3/C4 on the carrier are the
    # rail's bulk and bypass, and their distance from this pad says nothing.
    ("MP1584", "3"): "module OUT+, the rail's source",
}

# Parts that dissipate enough to care about: ref-prefix match -> watts.
#
# Was {LM5164, IPD068N10} -- neither is on this board, so this check silently
# examined nothing.
DISSIPATION = {
    "MP1584":  0.30,   # switching module, ~90 % at the 0.7 A this board draws
    "AMS1117": 0.35,   # LINEAR: (5.0 - 3.3) x 0.2 A sustained. See note.
}

# The AMS1117 is the one part here whose heat is a design decision rather than
# a rounding error. It is a linear regulator dropping 1.7 V, so every milliamp
# the card draws becomes heat in a SOT-223 with 78 mm2 of copper and no
# thermal vias. The number that matters is the sustained current:
#
#     100 mA   0.17 W   ~13 C rise    idle / slow logging
#     200 mA   0.35 W   ~26 C rise    <- budgeted here, SPI write bursts
#     500 mA   0.85 W   ~65 C rise    OVER BUDGET in a hot car
#
# 200 mA is the honest worst case for a microSD in SPI mode. 500 mA was the
# first figure in this table and it made the audit shout; the fix for that is
# not a bigger heatsink, it is not asking a thermal check a question about a
# current the part will not see. RAIL_CURRENT still budgets EXT_3V3 at 0.5 A
# because copper width is free margin and heat is not.
#
# The crossover is the useful fact: this rail has roughly 300 mA of headroom
# before the SOT-223 becomes the limit. Do not hang a GPS or an IMU on
# EXT_3V3 without redoing this sum -- add a second regulator, or feed the new
# part from +5V and let it make its own 3.3 V.


def ipc_width_needed(current, dt, inner):
    """Minimum track width in mm for `current` at `dt` rise (IPC-2221)."""
    k = 0.024 if inner else 0.048
    area_mil2 = (current / (k * dt ** 0.44)) ** (1.0 / 0.725)
    area_mm2 = area_mil2 * 0.0006452
    return area_mm2 / OZ


def track_current(width, dt, inner):
    k = 0.024 if inner else 0.048
    area_mil2 = (width * OZ) / 0.0006452
    return k * dt ** 0.44 * area_mil2 ** 0.725


def head(t):
    print("\n" + t)
    print("-" * len(t))


def courtyard_box(fp):
    """Board-coordinate bounding box of a footprint's courtyard.

    Summed from the courtyard graphics rather than GetCourtyard(), whose
    cached polygon is not re-transformed reliably after a rotation. On a
    saved board every position has settled, but the cache can still be the
    one built when the footprint was created at the origin.
    """
    xs, ys = [], []
    for g in fp.GraphicalItems():
        if g.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
            bb = g.GetBoundingBox()
            xs += [bb.GetLeft(), bb.GetRight()]
            ys += [bb.GetTop(), bb.GetBottom()]
    if not xs:
        return fp.GetBoundingBox(False, False)
    return pcbnew.BOX2I(pcbnew.VECTOR2I(min(xs), min(ys)),
                        pcbnew.VECTOR2I(max(xs) - min(xs), max(ys) - min(ys)))


def check_rail_names(board):
    """Both directions between RAIL_CURRENT and the board's power nets.

    Named in the comment on RAIL_CURRENT long before it existed, which is its
    own lesson: a comment cannot vouch for a check.

    Forward -- a name in the table that is not a net here. The loop below
    prints those as "no tracks (plane-fed)", which reads like a pass, and
    seven of them did exactly that for a whole revision.

    Reverse -- a net in the Power netclass with no entry. This is the one that
    matters more, because it is silent in both directions: nothing prints at
    all. OBD_VBAT, the segment from the screw terminal to the fuse, was
    missing here and nothing said so. The sibling shift-light carrier had the
    same hole and its 12 V input routed at 0.25 mm through it.

    Anything in Power that genuinely is not a rail goes in POWER_NOT_A_RAIL
    with a reason, so the exemption is a decision on the record rather than an
    omission.
    """
    on_board = {board.GetNetInfo().GetNetItem(i).GetNetname()
                for i in range(board.GetNetCount())}
    on_board.discard("")

    problems = []
    for net in sorted(RAIL_CURRENT):
        if net not in on_board:
            problems.append("RAIL_CURRENT names %r, which is not a net on "
                            "this board -- the table has gone stale" % net)

    classes, patterns = netclasses.load()
    power = set()
    for net in sorted(on_board):
        for pat, name in patterns:
            if fnmatch.fnmatch(net, pat):
                if name == "Power":
                    power.add(net)
                break
    for net in sorted(power - set(RAIL_CURRENT) - set(POWER_NOT_A_RAIL)):
        problems.append("%s is in the Power netclass and has no RAIL_CURRENT "
                        "entry, so its width is never checked against a "
                        "current" % net)
    for net in sorted(set(POWER_NOT_A_RAIL) - on_board):
        problems.append("POWER_NOT_A_RAIL exempts %r, which is not a net on "
                        "this board" % net)
    return problems


def main():
    board = pcbnew.LoadBoard(BOARD)
    fails = []
    # Findings about the BOARD go in `fails`: a track thin against a stated
    # budget is a judgement for a human, and this file has always returned 0
    # on those. `stale` is a different kind of thing -- it means a table in
    # THIS FILE no longer describes the board, so the checks it drives are not
    # running. That is fatal.
    stale = []

    # ------------------------------------------------ 1. current capacity ----
    head("1. Rail current capacity")
    inner_layers = {pcbnew.B_Cu, pcbnew.F_Cu}   # rev C: the pours are outer

    # A rail named here that is not on the board is a stale table, not a
    # clean board. Say so instead of printing "plane-fed" and moving on.
    on_board = {board.GetNetInfo().GetNetItem(i).GetNetname()
                for i in range(board.GetNetInfo().GetNetCount())}
    phantom = sorted(n for n in RAIL_CURRENT if n not in on_board)
    if phantom:
        print("    FAIL  RAIL_CURRENT names %d net(s) that do not exist on "
              "this board:" % len(phantom))
        for n in phantom:
            print("            %s" % n)
        print("          The table is describing a different design. Every")
        print("          one of these would otherwise print as 'plane-fed'.")
        fails.append("RAIL_CURRENT names nets not on this board: %s"
                     % ", ".join(phantom))

    unchecked = sorted(n for n in on_board
                       if n and n not in RAIL_CURRENT
                       and (n.startswith(("+", "VBAT", "EXT_")) or n == "GND"))
    if unchecked:
        print("    NOTE  rail-shaped nets with no current budget: %s"
              % ", ".join(unchecked))

    planes = {z.GetNetname() for z in board.Zones()
              if not z.GetIsRuleArea() and z.GetLayer() in inner_layers}
    by_net = collections.defaultdict(list)
    vias = collections.Counter()
    for t in board.GetTracks():
        net = t.GetNetname()
        if t.GetClass() == "PCB_VIA":
            vias[net] += 1
            continue
        st, en = t.GetStart(), t.GetEnd()
        length = pcbnew.ToMM(int(((st.x - en.x) ** 2
                                  + (st.y - en.y) ** 2) ** 0.5))
        by_net[net].append((pcbnew.ToMM(t.GetWidth()),
                            t.GetLayer() in inner_layers, length))
    print("    %-9s %6s %7s %8s %8s  %s"
          % ("net", "need", "min w", "that w", "vias", "verdict"))
    stale.extend(check_rail_names(board))
    for net, amps in sorted(RAIL_CURRENT.items()):
        segs = by_net.get(net)
        if not segs:
            print("    %-9s %6.2fA  -- no tracks (plane-fed)" % (net, amps))
            continue
        if net in planes:
            # A plane net's narrowest track is a pad escape a via or two
            # long, not the path the current takes.  Judging the plane by
            # it condemned GND on its 0.3 mm stubs while 90 vias carried
            # the actual return.
            print("    %-9s %6.2fA  -- inner plane with %d vias; its tracks "
                  "are pad escapes" % (net, amps, vias[net]))
            continue
        # Judge the rail on its RUNS, not on the stub that enters a pad.
        # A 0.6 mm track cannot physically enter a SOT-353 pad 0.35 mm wide
        # on 0.65 mm pitch, so the router necks down for the last few tenths
        # of a millimetre and the narrowest-segment statistic then condemns
        # the whole rail. IPC-2221 sizes conductors for their length; a
        # 0.4 mm stub is dominated by the pad and the copper either side of
        # it. This is the same exemption already made for plane nets a few
        # lines up -- it just also applies to a rail routed as track.
        #
        # The escapes are reported rather than dropped: an exemption you
        # cannot see is indistinguishable from a check that stopped running.
        runs = [(w, i) for w, i, ln in segs if ln >= ESCAPE_LEN]
        escapes = [(w, ln) for w, i, ln in segs
                   if ln < ESCAPE_LEN and w < min((r[0] for r in runs),
                                                  default=w)]
        if not runs:
            print("    %-9s %6.2fA  -- only pad escapes, no run to judge"
                  % (net, amps))
            continue
        w, inner = min(runs)
        need = ipc_width_needed(amps, DT_LIMIT, inner)
        cap = track_current(w, DT_LIMIT, inner)
        ok = w >= need
        print("    %-9s %6.2fA %6.3f %7.2fA %8d  %s"
              % (net, amps, w, cap, vias[net], "ok" if ok else "NARROW"))
        if escapes:
            note = ", ".join("%.2f x %.2f mm" % (w_, l_)
                             for w_, l_ in sorted(escapes))
            print("    %-9s   exempt: %s (pad escape, not a run)"
                  % ("", note))
        if not ok:
            fails.append("%s: narrowest track %.3f mm carries %.2f A at %d C "
                         "rise, needs %.3f mm for %.2f A"
                         % (net, w, cap, DT_LIMIT, need, amps))

    # ------------------------------------------------ 6. courtyard overlap ----
    head("6. Courtyard overlaps")
    # Every pair, not just the hand-placed ones. Uses pcbnew's own geometry,
    # which applies the footprint transform correctly -- reading the file by
    # hand does not, because footprint graphics are stored in local
    # coordinates and a rotated part comes out with its axes swapped.
    seen = []
    for fp in board.GetFootprints():
        bb = fp.GetBoundingBox(False, False)
        seen.append((fp.GetReference(), bb.GetLeft() / 1e6, bb.GetTop() / 1e6,
                     bb.GetRight() / 1e6, bb.GetBottom() / 1e6))
    clashes = []
    for i in range(len(seen)):
        for j in range(i + 1, len(seen)):
            r1, ax1, ay1, ax2, ay2 = seen[i]
            r2, bx1, by1, bx2, by2 = seen[j]
            ox, oy = min(ax2, bx2) - max(ax1, bx1), min(ay2, by2) - max(ay1, by1)
            if ox > 0.01 and oy > 0.01:
                clashes.append("%s x %s overlap %.2f x %.2f mm" % (r1, r2, ox, oy))
    # A bounding box is bigger than a courtyard, so near-neighbours show up
    # here that DRC is happy with. This is a screen, not the gate -- DRC in
    # gen/build_board.py is the gate.
    print("    %d footprints, %d bounding-box overlaps (screen only)"
          % (len(seen), len(clashes)))
    for c in clashes[:6]:
        print("      " + c)

    # ------------------------------------------------ 6. card slot faces out ----
    head("7. Card slots face a board edge")
    # A microSD card goes in contacts-first, so the socket's spring contacts
    # -- and the tails that solder to the numbered pads -- are at the BACK of
    # the slot. The mouth is therefore opposite the pads, and it has to face
    # off the board or the card cannot be inserted at all.
    #
    # This board shipped a revision with the socket at 0 degrees, mouth
    # pointing into the laminate. Nothing caught it: the netlist is identical
    # either way, DRC has no opinion about which way a connector faces, and
    # the fab layer's outline on the pad side reads like a card if you want
    # it to. The pads are the evidence, so this measures the pads.
    bx = board.GetBoardEdgesBoundingBox()
    bl, br_, bt, bb = (bx.GetLeft() / 1e6, bx.GetRight() / 1e6,
                       bx.GetTop() / 1e6, bx.GetBottom() / 1e6)
    slots = 0
    for fp in board.GetFootprints():
        # The library nickname comes back empty on a loaded board, so match on
        # the footprint name alone.
        name = str(fp.GetFPID().GetLibItemName()).lower()
        if "microsd" not in name and "sd_card" not in name:
            continue
        slots += 1
        cx = fp.GetPosition().x / 1e6
        cy = fp.GetPosition().y / 1e6
        pads = [p for p in fp.Pads() if p.GetNumber().isdigit()
                and int(p.GetNumber()) <= 8]
        if not pads:
            continue
        px = sum(p.GetPosition().x / 1e6 for p in pads) / len(pads)
        py = sum(p.GetPosition().y / 1e6 for p in pads) / len(pads)
        # Mouth points away from the contact block.
        mx, my = cx - (px - cx), cy - (py - cy)
        dx, dy = mx - cx, my - cy
        if abs(dx) >= abs(dy):
            edge, gap = ("right", br_ - cx) if dx > 0 else ("left", cx - bl)
        else:
            edge, gap = ("bottom", bb - cy) if dy > 0 else ("top", cy - bt)
        ok = gap < 12.0
        print("    %s %-5s mouth faces %-6s %5.1f mm of board that way"
              % ("ok  " if ok else "FAR ", fp.GetReference(), edge, gap))
        if not ok:
            fails.append("%s: card slot mouth faces %s with %.0f mm of board "
                         "in the way -- the card cannot be inserted"
                         % (fp.GetReference(), edge, gap))
    if not slots:
        print("    no card sockets on this board")

    # -------------------------------------------------- 2. antenna keepout ----
    head("2. ESP32 antenna keepout")
    # Settled, and the answer is that this board does not need one.
    #
    # The parent board carried this as an open item because a DevKitC-1 has
    # an onboard PCB antenna and copper under it detunes the radio -- but
    # which end of the module it sat over could not be established without
    # Espressif's DXF.
    #
    # The XIAO is a different case. Opening Seeed's own KiCad PCB for the
    # part and asking it for its antenna gives ANT1 = U.FL-R-SMT-1, a
    # CONNECTOR, at (4.04, 19.41) in module coordinates. The XIAO radiates
    # from an external antenna on a pigtail, not from copper on the module,
    # so ground plane under the module does not detune anything -- and
    # cutting a hole in the plane to protect an antenna that is not there
    # would remove return path this board does need, under the CAN pair.
    #
    # What DOES matter is mechanical: the U.FL sits on top of the module,
    # which is itself ~8.5 mm up on the sockets, so nothing on this board
    # can foul it. That is checked by the courtyard rules, not here.
    print("    not required: the XIAO's antenna is external, on a U.FL at")
    print("    module (4.04, 19.41) -- confirmed from Seeed's own PCB file.")
    print("    No copper is removed for an antenna that is not on the module.")
    # ----------------------------------------------------- 3. decoupling ----
    head("3. Decoupling cap distance to the pin it bypasses")
    planes = {z.GetNetname() for z in board.Zones()
              if not z.GetIsRuleArea() and z.GetLayer() in inner_layers}
    print("    Rails on an inner plane are fed by the plane pair, not by a")
    print("    track, so distance to the nearest cap says little about them:")
    print("    %s. Only trace-fed rails are judged here."
          % ", ".join(sorted(planes)) if planes else "    (none)")
    caps = []
    for f in board.GetFootprints():
        if not f.GetReference().startswith("C"):
            continue
        nets = {p.GetNetname() for p in f.Pads()}
        if "GND" in nets and len(nets) == 2:
            rail = (nets - {"GND"}).pop()
            caps.append((rail, f))
    worst = []
    for f in board.GetFootprints():
        if not f.GetReference().startswith("U"):
            continue
        for pad in f.Pads():
            net = pad.GetNetname()
            if net not in ("+3V3", "+5V", "+VBAT", "VBUS"):
                continue
            if net in planes:
                continue                     # plane-fed, distance is moot
            if any(k in f.GetValue() and pad.GetNumber() == n
                   for k, n in NOT_SUPPLY):
                continue                     # on the rail, not fed by it
            near = [(math.dist((pad.GetPosition().x, pad.GetPosition().y),
                               (c.GetPosition().x, c.GetPosition().y)) / 1e6, c)
                    for rail, c in caps if rail == net]
            if not near:
                continue
            d, c = min(near)
            worst.append((d, f.GetReference(), pad.GetNumber(), net,
                          c.GetReference()))
    worst.sort(reverse=True)
    for d, ref, pin, net, cref in worst[:8]:
        flag = "FAR " if d > 6.0 else "ok  "
        print("    %s %-4s pin %-3s %-6s nearest cap %-4s %5.1f mm"
              % (flag, ref, pin, net, cref, d))
        if d > 6.0:
            fails.append("%s pin %s (%s): nearest %s bypass is %.1f mm away"
                         % (ref, pin, net, net, d))

    # -------------------------------------------------------- 4. thermal ----
    head("4. Dissipation against copper area")
    for f in board.GetFootprints():
        watts = next((w for k, w in DISSIPATION.items()
                      if k in f.GetValue()),
                     None)
        if watts is None:
            continue
        bb = f.GetBoundingBox()
        area = pcbnew.ToMM(bb.GetWidth()) * pcbnew.ToMM(bb.GetHeight())
        # A rough plane-coupled rise: 1 cm^2 of 1 oz copper is ~ 60 C/W.
        tvias = sum(1 for p in f.Pads()
                    if p.GetAttribute() == 0 and p.GetSizeX() <= 6e5)
        # Each via into the plane is worth roughly 100 C/W in parallel with
        # the pad's own spreading resistance.
        rth = 60.0 * (100.0 / max(area, 1.0))
        if tvias:
            rth = 1.0 / (1.0 / rth + tvias / 100.0)
        rise = watts * rth
        print("    %-4s %-22s %.2f W over %5.1f mm2, %d thermal vias "
              "-> ~%.0f C rise"
              % (f.GetReference(), f.GetValue()[:22], watts, area, tvias, rise))
        if rise > 40.0:
            fails.append("%s rises ~%.0f C above ambient" % (f.GetReference(),
                                                             rise))

    # --------------------------------------------------- 5. pin coverage ----
    head("5. Every pad has a net, every part has pads")
    dangling = []
    for f in board.GetFootprints():
        pads = list(f.Pads())
        if not pads:
            dangling.append("%s has no pads" % f.GetReference())
            continue
        blank = [p.GetNumber() for p in pads
                 if not p.GetNetname() and p.GetNumber().strip()]
        if blank and not f.GetReference().startswith(("H", "TP")):
            dangling.append("%s pads with no net: %s"
                            % (f.GetReference(), ",".join(blank[:6])))
    if dangling:
        for d in dangling[:10]:
            print("    " + d)
    else:
        print("    ok  every pad on every part carries a net")

    # ------------------------------------------------ 6. overlapping holes ----
    head("6. Drilled holes that overlap each other")
    print("    DRC checks hole-to-hole clearance between different nets, so")
    print("    two vias on the same net can sit on the same point and pass.")
    print("    The fab drills that spot twice: the second hit lands in a hole")
    print("    and either breaks the bit or leaves a torn barrel.")
    holes = []
    for t in board.GetTracks():
        if t.GetClass() != "PCB_VIA":
            continue
        p = t.GetPosition()
        holes.append((pcbnew.ToMM(p.x), pcbnew.ToMM(p.y),
                      pcbnew.ToMM(t.GetDrill()) / 2.0,
                      "via %s" % t.GetNetname()))
    for f in board.GetFootprints():
        for pad in f.Pads():
            d = pcbnew.ToMM(pad.GetDrillSize().x)
            if d <= 0:
                continue
            p = pad.GetPosition()
            holes.append((pcbnew.ToMM(p.x), pcbnew.ToMM(p.y), d / 2.0,
                          "%s.%s" % (f.GetReference(), pad.GetNumber())))
    holes.sort()
    clashes = []
    for i, (x1, y1, r1, w1) in enumerate(holes):
        for x2, y2, r2, w2 in holes[i + 1:]:
            if x2 - x1 > r1 + r2 + 0.25:
                break
            gap = math.dist((x1, y1), (x2, y2)) - r1 - r2
            if gap < 0.25:
                clashes.append((gap, x1, y1, w1, w2))
    if clashes:
        for gap, x, y, w1, w2 in sorted(clashes)[:10]:
            how = "coincident" if gap < -0.05 else "%.2f mm apart" % max(gap, 0)
            print("    %-14s %-14s at (%.2f, %.2f)  %s" % (w1, w2, x, y, how))
        fails.append("%d pairs of drilled holes are closer than 0.25 mm, "
                     "including %d on the same point"
                     % (len(clashes), sum(1 for c in clashes if c[0] < -0.05)))
    else:
        print("    ok  %d holes, none closer than 0.25 mm" % len(holes))

    head("Summary")
    if not fails and not stale:
        print("    Nothing flagged.")
    for f in dict.fromkeys(fails):
        print("  - " + f)
    if stale:
        print("\n    STALE TABLE -- these checks did not run:")
        for f in dict.fromkeys(stale):
            print("  - " + f)
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
