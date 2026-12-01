#!/usr/bin/env python3
"""
Heights and module dimensions, in one place, each with where it came from.

Used by gen/audit_house_rules.py (clearance under the GPS board, the hole
keep-clear circles) and gen/export_mech.py (mech/board-mech.json and the STEP
box models the case is drawn round). Positions are NOT here: those are read
off the placed board.

Every value is (number, source). The source starts with one of:
  measured   Matt's calipers on the part
  footprint  the KiCad footprint this board is built with
  stl        M5Stack's AtomS3R shell model (footprints/AtomCarrier.3dshapes/src)
  datasheet  the maker's drawing or the package standard, quoted from memory
             of it, not re-read for this file unless it says so
  estimate   a photo, a typical value, or a guess; check before relying on it
"""

from __future__ import annotations

BOARD_THICKNESS = (1.6, "footprint: the fab order, 1.6 mm FR4")

# ---- the case's side of the mounting (Matt, 2026-11-30) ---------------------
HOLE_DIAMETER = (3.2, "footprint: MountingHole_3.2mm_M3, for 2.8 mm case pegs")
HOLE_CLEAR = (6.5, "the owner's rule: a 6.5 mm circle clear of parts, pads and "
                   "pins on both faces, for a 6.5 mm standoff below and a 6 mm lid post above")

# ---- pin headers -------------------------------------------------------------
HEADER_PLASTIC = (2.5, "datasheet: the spacer of a standard 2.54 mm male pin header (2.5 or "
                       "2.54 by maker). It is the Atom's standoff and part of the GPS's")
SOCKET_HEIGHT = (8.5, "datasheet: a standard 2.54 mm single-row female socket body")
PIN_BELOW_BOARD = (1.4, "estimate: a standard header's or socket's 3.0 mm solder tail through a "
                        "1.6 mm board")

# ---- AtomS3R -----------------------------------------------------------------
# Footprint frame: origin mid-body across, rows at x = +/-7.62, the Grove /
# USB-C edge at y = +9.36, the far edge at y = -14.64.
ATOM_BODY = (24.0, "stl: 24.0 x 24.0 mm (M5Stack state 24 x 24 x 12.9)")
ATOM_GROVE_EDGE_Y = (9.36, "stl: Grove-end pins 4.28 mm from the Grove edge, checked on the "
                           "1:1 fit test 2026-10-01")
ATOM_CORNER_R = (2.5, "stl: body corner radius, read off the bottom face")
ATOM_BODY_HEIGHT = (12.9, "stl: z -9.51 to +3.39")
# The shell's top face is open over the screen. The screen is the button: the
# case must leave it free to be pressed, not just visible.
ATOM_WINDOW = (16.5, "stl: the shell's top opening, 16.5 x 16.5 mm, x 3.75..20.25 from the "
                     "body's left edge, y 3.75..20.25 from the Grove edge. The lit area of the "
                     "0.85 inch screen inside it is smaller and was not measured")
ATOM_WINDOW_CENTRE_FROM_GROVE = (12.0, "stl")
# Cut-outs in the shell's Grove-end face, heights from the shell's header
# face. Which is which port is from Matt's note that the USB-C is stacked over
# the Grove (2026-10-01); the cut-outs themselves are the model's.
ATOM_USBC = {"width": (9.25, "stl: shell cut-out, x 7.4..16.6 of 24, centred"),
             "z_low": (5.25, "stl: 5.25 mm above the header face"),
             "z_high": (9.5, "stl: 9.50 mm above the header face"),
             "note": "the cut-out in the shell, taller than a USB-C receptacle (about 3.3 mm). "
                     "A USB-C plug's overmould is typically 12 x 6.5 mm: size the case opening "
                     "for the plug, not for this"}
ATOM_GROVE = {"width": (12.5, "stl: shell cut-out, x 5.75..18.25 of 24, centred; 10.5 mm wide "
                              "in its lowest 2.2 mm"),
              "z_low": (0.0, "stl: open to the header face"),
              "z_high": (5.1, "stl: 5.13 mm above the header face"),
              "note": "an HY2.0-4P socket. Its plug is about 10 x 5 mm"}
ATOM_TOP_SLOT_NOTE = ("stl: the shell also has an 18 x 2.25 mm slot across the Grove-end face "
                      "just under its top rim (9.5 to 11.75 mm above the header face). Assumed "
                      "to be closed by the screen / button cover on the assembled unit; not "
                      "checked on a part")

# ---- MAX-M10S breakout on its socket ----------------------------------------
# Footprint frame: pin V at the origin, pins along +x, the board
# x -1.4..11.97, y -1.5..14.12.
GPS_BOARD = {"w": (13.37, "measured: Matt's calipers 2026-10-01"),
             "h": (15.62, "measured: Matt's calipers 2026-10-01"),
             "row_in": (1.5, "estimate: header row to the board's near edge, off a photo"),
             "v_from_edge": (1.4, "estimate: pin V to the board's side edge, off a photo; "
                                  "two photos disagreed by 0.3 mm"),
             "thickness": (1.0, "estimate: not measured"),
             "module_below": (2.4, "datasheet: u-blox MAX-M10S is 2.5 mm tall (max); it hangs "
                                   "under the board, module side down"),
             "top_parts": (2.0, "estimate: the regulator, LED and backup cell on the side that "
                                "faces up; the cell was not measured"),
             "ufl": ((9.44, 12.68), "estimate: u.FL centre from pin V, off a photo"),
             "ufl_height": (1.25, "datasheet: Hirose U.FL-R-SMT receptacle"),
             "ufl_mated": (2.5, "datasheet: U.FL plug mated height, 2.5 mm max")}

# ---- Xinya XY308-2.54-3P ------------------------------------------------------
# Footprint frame: pin 1 at the origin, pins along +x, wire entries on +y.
TERMINAL = {"body_x": ((-1.52, 6.60), "footprint: KiCad's F.Fab outline"),
            "body_y": ((-3.10, 3.40), "footprint: KiCad's F.Fab outline; +3.40 is the wire-entry face"),
            "height": (8.5, "datasheet: quoted in gen/make_models.py from Xinya's drawing; not "
                            "re-read for this file"),
            "wire_z": (2.5, "estimate: centre of the wire entry, from the pipeline's box model "
                            "(entry drawn 1.2 to 3.8 mm up)"),
            "screw_y": (-0.6, "estimate: screw centres behind the pin row, from the pipeline's "
                              "box model"),
            "pin_below": (2.0, "estimate: tail length not looked up; assume up to 2 mm")}

# ---- surface-mount parts: body size and height, by footprint name -----------
# (length along the footprint's x, width along y, height), mm. Heights are
# the package maximum.
SMT = {
    "SOIC-8_3.9x4.9mm_P1.27mm": ((4.9, 3.9, 1.75), "datasheet: JEDEC MS-012 AA, 1.75 mm max"),
    "SOT-23": ((2.9, 1.3, 1.12), "datasheet: JEDEC TO-236, 1.12 mm max"),
    "R_0805_2012Metric": ((2.0, 1.25, 0.65), "datasheet: thick-film 0805, 0.55 +/- 0.1"),
    "C_0805_2012Metric": ((2.0, 1.25, 1.45), "datasheet: 0805 MLCC, 1.25 +/- 0.2 at the thickest"),
    "C_1206_3216Metric": ((3.2, 1.6, 1.8), "datasheet: 1206 MLCC 10 uF, 1.6 +/- 0.2"),
}
# The SOIC and SOT-23 lie with their length along the footprint's y.
SMT_LENGTH_ALONG_Y = ("SOIC-8_3.9x4.9mm_P1.27mm", "SOT-23")


def gps_underside():
    """Lowest point of the GPS board assembly above the carrier: the socket,
    the GPS's own header plastic, less the module hanging under the board."""
    return SOCKET_HEIGHT[0] + HEADER_PLASTIC[0] - GPS_BOARD["module_below"][0]


def smt_height(fp_name):
    for key, (dims, _src) in SMT.items():
        if fp_name.startswith(key):
            return dims[2]
    return None
