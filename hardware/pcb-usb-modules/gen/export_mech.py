#!/usr/bin/env python3
"""
Mechanical outputs for the case: mech/board-mech.json, and the populated
board as STEP and STL.

  python3 gen/export_mech.py        (re-runs itself under KiCad's Python)

Writes
  mech/board-mech.json                    every dimension the case needs, in
                                          the board's own frame, each with
                                          where the number came from
  mech/trackencoder-usb-modules.step      board + box models at real heights
  mech/trackencoder-usb-modules.stl       the same solids, tessellated
  footprints/AtomCarrier.3dshapes/mech/*.step   the box models themselves

KiCad ships no 3D models in this install and has none for the AtomS3R, the
GPS breakout or the Xinya terminal anywhere, so every part is a box (or a few
boxes) drawn from gen/mech_data.py. The AtomS3R is a 24 x 24 x 12.9 mm block
on its two header strips, NOT M5Stack's shell mesh: a STEP file cannot carry
that mesh. (stl/ and order/ keep the mesh version, from gen/export_3d.py.)
Its openings are in the JSON, not cut into the block.

Positions are read off the placed board, so this is right for whatever
gen/generate_pcb.py last placed. The routed board is not touched: the models
go on a copy, plots/board-mech.kicad_pcb.
"""

from __future__ import annotations

import json
import math
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import mech_data as md  # noqa: E402

NAME = "trackencoder-usb-modules"
PCB = os.path.join(PROJ, NAME + ".kicad_pcb")
MECH = os.path.join(PROJ, "mech")
MODELS = os.path.join(PROJ, "footprints", "AtomCarrier.3dshapes", "mech")
BOARD_MECH = os.path.join(PROJ, "plots", "board-mech.kicad_pcb")
STEP = os.path.join(MECH, NAME + ".step")
STL = os.path.join(MECH, NAME + ".stl")
JSON = os.path.join(MECH, "board-mech.json")


# --------------------------------------------------------------- STEP boxes ----

def step_boxes(name, boxes):
    """An AP214 file holding axis-aligned blocks as manifold solids.

    boxes: [(x0, x1, y0, y1, z0, z1)] in mm, in the MODEL frame KiCad expects:
    x as the footprint's, y the footprint's NEGATED, z up from the board's
    top face.
    """
    L = []

    def add(text):
        L.append(text)
        return len(L) + 100

    def pt(p):
        return add("CARTESIAN_POINT('',(%.6f,%.6f,%.6f))" % p)

    def direction(d):
        return add("DIRECTION('',(%.6f,%.6f,%.6f))" % d)

    solids = []
    # Each face: outward normal, a reference direction in the face, and its
    # four corners (as (i, j, k) picks of the box's two x, y, z values) in
    # counter-clockwise order seen from outside.
    faces = [
        ((0, 0, -1), (1, 0, 0), ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0))),
        ((0, 0, 1), (1, 0, 0), ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))),
        ((0, -1, 0), (1, 0, 0), ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1))),
        ((0, 1, 0), (1, 0, 0), ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0))),
        ((-1, 0, 0), (0, 1, 0), ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0))),
        ((1, 0, 0), (0, 1, 0), ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1))),
    ]
    for x0, x1, y0, y1, z0, z1 in boxes:
        xs, ys, zs = (min(x0, x1), max(x0, x1)), (min(y0, y1), max(y0, y1)), (min(z0, z1), max(z0, z1))
        corner = {}
        vertex = {}
        for i in (0, 1):
            for j in (0, 1):
                for k in (0, 1):
                    corner[(i, j, k)] = (xs[i], ys[j], zs[k])
                    vertex[(i, j, k)] = add("VERTEX_POINT('',#%d)" % pt(corner[(i, j, k)]))
        edges = {}

        def edge(a, b):
            """-> (edge id, same sense as a->b)."""
            if (a, b) in edges:
                return edges[(a, b)], True
            if (b, a) in edges:
                return edges[(b, a)], False
            pa, pb = corner[a], corner[b]
            length = math.dist(pa, pb)
            d = tuple((pb[n] - pa[n]) / length for n in range(3))
            line = add("LINE('',#%d,#%d)" % (pt(pa), add("VECTOR('',#%d,%.6f)" % (direction(d), length))))
            edges[(a, b)] = add("EDGE_CURVE('',#%d,#%d,#%d,.T.)" % (vertex[a], vertex[b], line))
            return edges[(a, b)], True

        face_ids = []
        for normal, ref, loop in faces:
            oriented = []
            for n in range(4):
                eid, same = edge(loop[n], loop[(n + 1) % 4])
                oriented.append(add("ORIENTED_EDGE('',*,*,#%d,%s)" % (eid, ".T." if same else ".F.")))
            bound = add("FACE_OUTER_BOUND('',#%d,.T.)"
                        % add("EDGE_LOOP('',(%s))" % ",".join("#%d" % o for o in oriented)))
            plane = add("PLANE('',#%d)" % add("AXIS2_PLACEMENT_3D('',#%d,#%d,#%d)"
                                               % (pt(corner[loop[0]]), direction(normal), direction(ref))))
            face_ids.append(add("ADVANCED_FACE('',(#%d),#%d,.T.)" % (bound, plane)))
        shell = add("CLOSED_SHELL('',(%s))" % ",".join("#%d" % f for f in face_ids))
        solids.append(add("MANIFOLD_SOLID_BREP('%s',#%d)" % (name, shell)))

    head = [
        "APPLICATION_CONTEXT('core data for automotive mechanical design processes')",             # 1
        "APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#1)",   # 2
        "PRODUCT_CONTEXT('',#1,'mechanical')",                                                     # 3
        "PRODUCT('%s','%s','',(#3))" % (name, name),                                               # 4
        "PRODUCT_DEFINITION_FORMATION('','',#4)",                                                  # 5
        "PRODUCT_DEFINITION_CONTEXT('part definition',#1,'design')",                               # 6
        "PRODUCT_DEFINITION('design','',#5,#6)",                                                   # 7
        "PRODUCT_DEFINITION_SHAPE('','',#7)",                                                      # 8
        "(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))",                                    # 9
        "(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))",                                    # 10
        "(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())",                                 # 11
        "UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-07),#9,'distance_accuracy_value','confusion accuracy')",  # 12
        "(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#12))"
        "GLOBAL_UNIT_ASSIGNED_CONTEXT((#9,#10,#11))REPRESENTATION_CONTEXT('Context #1','3D Context with UNIT and UNCERTAINTY'))",  # 13
        "CARTESIAN_POINT('',(0.,0.,0.))",                                                          # 14
        "DIRECTION('',(0.,0.,1.))",                                                                # 15
        "DIRECTION('',(1.,0.,0.))",                                                                # 16
        "AXIS2_PLACEMENT_3D('',#14,#15,#16)",                                                      # 17
        "ADVANCED_BREP_SHAPE_REPRESENTATION('%s',(#17,%s),#13)" % (name, ",".join("#%d" % s for s in solids)),  # 18
        "SHAPE_DEFINITION_REPRESENTATION(#8,#18)",                                                 # 19
        "PRODUCT_RELATED_PRODUCT_CATEGORY('part',$,(#4))",                                         # 20
    ]
    out = ["ISO-10303-21;", "HEADER;", "FILE_DESCRIPTION(('%s, box model'),'2;1');" % name,
           "FILE_NAME('%s.step','2026-11-30T00:00:00',('gen/export_mech.py'),(''),'','','');" % name,
           "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));", "ENDSEC;", "DATA;"]
    out += ["#%d=%s;" % (n + 1, text) for n, text in enumerate(head)]
    out += ["#%d=%s;" % (n + 101, text) for n, text in enumerate(L)]
    out += ["ENDSEC;", "END-ISO-10303-21;"]
    return "\n".join(out) + "\n"


def fp_box(x0, x1, y0, y1, z0, z1):
    """A block given in FOOTPRINT coordinates (y down), as a model-frame box."""
    return (x0, x1, -y1, -y0, z0, z1)


def models():
    """{footprint name prefix: (file name, [boxes])}, footprint frames."""
    hp = md.HEADER_PLASTIC[0]
    half = md.ATOM_BODY[0] / 2.0
    g = md.ATOM_GROVE_EDGE_Y[0]
    atom = [
        fp_box(6.35, 8.89, -6.35, 6.35, 0, hp),            # 1x5 header plastic
        fp_box(-8.89, -6.35, -3.81, 6.35, 0, hp),          # 1x4 header plastic
        fp_box(-half, half, g - md.ATOM_BODY[0], g, hp, hp + md.ATOM_BODY_HEIGHT[0]),
    ]
    gb = md.GPS_BOARD
    low = md.SOCKET_HEIGHT[0] + hp
    bx0, bx1 = -gb["v_from_edge"][0], gb["w"][0] - gb["v_from_edge"][0]
    by0, by1 = -gb["row_in"][0], gb["h"][0] - gb["row_in"][0]
    ux, uy = gb["ufl"][0]
    gps = [
        fp_box(-1.27, 11.43, -1.27, 1.27, 0, md.SOCKET_HEIGHT[0]),              # socket
        fp_box(-1.27, 11.43, -1.27, 1.27, md.SOCKET_HEIGHT[0], low),            # its own header plastic
        fp_box(bx0, bx1, by0, by1, low, low + gb["thickness"][0]),              # the board
        fp_box(0.43, 10.13, 3.0, 13.1, low - gb["module_below"][0], low),       # MAX-M10S, under
        fp_box(ux - 1.5, ux + 1.5, uy - 1.5, uy + 1.5, low + gb["thickness"][0],
               low + gb["thickness"][0] + gb["ufl_height"][0]),                 # u.FL
    ]
    t = md.TERMINAL
    term = [fp_box(t["body_x"][0][0], t["body_x"][0][1], t["body_y"][0][0], t["body_y"][0][1],
                   0, t["height"][0])]
    for i in range(3):
        x = i * 2.54
        term.append(fp_box(x - 0.95, x + 0.95, t["screw_y"][0] - 0.95, t["screw_y"][0] + 0.95,
                           t["height"][0], t["height"][0] + 0.15))              # screw head
    out = {"AtomS3R_Header": ("AtomS3R_box.step", atom),
           "MAX-M10S_Socket": ("MAX-M10S_box.step", gps),
           "TerminalBlock_Xinya_XY308-2.54-3P": ("XY308_3P_box.step", term)}
    for key, ((length, width, height), _src) in md.SMT.items():
        lx, ly = (width, length) if key in md.SMT_LENGTH_ALONG_Y else (length, width)
        out[key] = (key.replace(".", "p") + "_box.step",
                    [fp_box(-lx / 2, lx / 2, -ly / 2, ly / 2, 0, height)])
    return out


# ------------------------------------------------------------ under pcbnew ----

def src(text):
    return text


def under_kicad():
    import pcbnew
    from pcbnew import ToMM

    board = pcbnew.LoadBoard(PCB)
    os.makedirs(MODELS, exist_ok=True)
    os.makedirs(MECH, exist_ok=True)
    table = models()
    for key, (fname, boxes) in table.items():
        with open(os.path.join(MODELS, fname), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(step_boxes(fname[:-5], boxes))

    # ---- the board copy with the box models on --------------------------------
    fitted = []
    for fp in board.GetFootprints():
        name = fp.GetFPID().GetLibItemName().wx_str()
        fp.Models().clear()
        for key, (fname, _b) in table.items():
            if name.startswith(key):
                m = pcbnew.FP_3DMODEL()
                m.m_Filename = os.path.join(MODELS, fname).replace("\\", "/")
                m.m_Show = True
                fp.Models().push_back(m)
                fitted.append("%s %s" % (fp.GetReference(), fname))
    os.makedirs(os.path.dirname(BOARD_MECH), exist_ok=True)
    pcbnew.SaveBoard(BOARD_MECH, board)
    print("  models on %d footprints: %s" % (len(fitted), ", ".join(f.split()[0] for f in fitted)))

    # ---- the numbers ------------------------------------------------------------
    board = pcbnew.LoadBoard(PCB)
    xs, ys, radius = [], [], None
    for d in board.GetDrawings():
        if d.GetLayer() != pcbnew.Edge_Cuts:
            continue
        xs += [ToMM(d.GetStart().x), ToMM(d.GetEnd().x)]
        ys += [ToMM(d.GetStart().y), ToMM(d.GetEnd().y)]
        if d.GetShape() == pcbnew.SHAPE_T_ARC:
            radius = round(ToMM(d.GetRadius()), 3)
    W, H = round(max(xs) - min(xs), 3), round(max(ys) - min(ys), 3)
    fps = {fp.GetReference(): fp for fp in board.GetFootprints()}

    def r(v):
        return round(v, 3)

    def pos(fp):
        return ToMM(fp.GetPosition().x), ToMM(fp.GetPosition().y)

    def to_board(fp, lx, ly):
        """A footprint-frame point in board coordinates (KiCad turns a
        footprint counter-clockwise on a y-down board)."""
        a = math.radians(fp.GetOrientationDegrees())
        px, py = pos(fp)
        return px + lx * math.cos(a) + ly * math.sin(a), py - lx * math.sin(a) + ly * math.cos(a)

    def rect(fp, x0, x1, y0, y1):
        (ax, ay), (bx, by) = to_board(fp, x0, y0), to_board(fp, x1, y1)
        return {"x0": r(min(ax, bx)), "y0": r(min(ay, by)), "x1": r(max(ax, bx)), "y1": r(max(ay, by))}

    def centre(rc):
        return [r((rc["x0"] + rc["x1"]) / 2), r((rc["y0"] + rc["y1"]) / 2)]

    atom = next(fp for fp in fps.values() if fp.GetValue() == "AtomS3R")
    gps = next(fp for fp in fps.values() if "MAX-M10S" in fp.GetValue())
    term = next(fp for fp in fps.values() if "TerminalBlock" in str(fp.GetFPIDAsString()))
    hp = md.HEADER_PLASTIC[0]
    half = md.ATOM_BODY[0] / 2.0
    g = md.ATOM_GROVE_EDGE_Y[0]

    doc = {
        "board": "TrackEncoder USB carrier, modules, rev B (trackencoder-usb-modules)",
        "generated_by": "gen/export_mech.py from the placed board and gen/mech_data.py",
        "units": "mm",
        "frame": {
            "origin": "the board's top-left corner, seen from the component side with the cable "
                      "edge at the bottom",
            "x": "right", "y": "down (toward the cable edge)",
            "z": "up from the board's TOP face (z = 0 is the component-side surface; the "
                 "underside is at z = -thickness)",
            "step_and_stl_frame": "the STEP and STL use KiCad's export frame instead: same origin "
                                  "corner and x, but y is NEGATED (y_file = -y here) and z = 0 is "
                                  "the board's UNDERSIDE (z_file = z here + thickness)",
        },
        "sources": "every block has a 'src' saying where its numbers came from: 'measured' "
                   "(Matt's calipers), 'footprint' (the KiCad footprint and the placement), 'stl' "
                   "(M5Stack's AtomS3R shell model), 'datasheet' (maker's drawing or package "
                   "standard, quoted from memory, not re-read), 'estimate' (photo, typical "
                   "value or guess). x / y positions of everything are 'footprint': read off the "
                   "placed board.",
        "outline": {"width": W, "height": H, "corner_radius": radius, "shape": "rectangle, four rounded corners",
                    "thickness": md.BOARD_THICKNESS[0],
                    "src": "footprint: Edge.Cuts of the board file; thickness is the fab order's 1.6 mm"},
        "cable_edge": {"edge": "bottom", "y": H,
                       "what": "the only edge anything plugs into or wires leave from: the Atom's "
                               "USB-C and Grove port, and the CAN terminal's three wires",
                       "src": "footprint"},
    }

    holes = []
    for ref, fp in sorted(fps.items()):
        if ref.startswith("H"):
            x, y = pos(fp)
            holes.append({"ref": ref, "x": r(x), "y": r(y), "diameter": md.HOLE_DIAMETER[0],
                          "keep_clear_diameter": md.HOLE_CLEAR[0]})
    doc["holes"] = {"list": holes,
                    "plating": "not plated, no copper land",
                    "keep_clear": "inside keep_clear_diameter there is no part, pad or pin on "
                                  "either face (gen/audit_house_rules.py tests it); tracks under "
                                  "solder mask may cross it",
                    "src": "footprint: MountingHole_3.2mm_M3; " + md.HOLE_CLEAR[1]}

    # ---- AtomS3R -----------------------------------------------------------
    body = rect(atom, -half, half, g - md.ATOM_BODY[0], g)
    win0 = md.ATOM_WINDOW_CENTRE_FROM_GROVE[0] - md.ATOM_WINDOW[0] / 2
    window = rect(atom, -md.ATOM_WINDOW[0] / 2, md.ATOM_WINDOW[0] / 2,
                  g - win0 - md.ATOM_WINDOW[0], g - win0)
    face_y = body["y1"]

    def opening(o):
        return {"face": "the Atom's cable-end face, the plane y = %.2f" % face_y,
                "centre_x": r(pos(atom)[0]), "y": face_y,
                "width": o["width"][0],
                "z_low": r(hp + o["z_low"][0]), "z_high": r(hp + o["z_high"][0]),
                "centre_z": r(hp + (o["z_low"][0] + o["z_high"][0]) / 2),
                "height": r(o["z_high"][0] - o["z_low"][0]),
                "note": o["note"],
                "src": "%s; %s to %s; plus the %.1f mm header plastic it stands on"
                       % (o["width"][1], o["z_low"][1], o["z_high"][1], hp)}

    doc["atoms3r"] = {
        "ref": atom.GetReference(),
        "outline": body, "corner_radius": md.ATOM_CORNER_R[0],
        "z_bottom": hp, "z_top": r(hp + md.ATOM_BODY_HEIGHT[0]),
        "src": "%s. %s. Height %s. It stands on: %s" % (md.ATOM_BODY[1], md.ATOM_GROVE_EDGE_Y[1],
                                                         md.ATOM_BODY_HEIGHT[1], md.HEADER_PLASTIC[1]),
        "inset_from_cable_edge": r(H - face_y),
        "header_strips": {"five_pin": rect(atom, 6.35, 8.89, -6.35, 6.35),
                          "four_pin": rect(atom, -8.89, -6.35, -3.81, 6.35),
                          "z_bottom": 0, "z_top": hp,
                          "src": "footprint for the rows; datasheet for the 2.54 mm strip width and plastic height"},
        "screen_window": {"rect": window, "centre": centre(window), "z": r(hp + md.ATOM_BODY_HEIGHT[0]),
                          "note": "the screen is also the button: leave it free to be pressed. "
                                  "Pressing it loads the board about 10 mm from the nearest line "
                                  "between two mounting holes; see 'support'",
                          "src": md.ATOM_WINDOW[1]},
        "usb_c_opening": opening(md.ATOM_USBC),
        "grove_opening": opening(md.ATOM_GROVE),
        "top_slot_note": md.ATOM_TOP_SLOT_NOTE,
        "nothing_under_it": "no part and no pad is placed under the Atom; %.1f mm between the "
                            "board and its underside" % hp,
    }

    # ---- GPS ---------------------------------------------------------------
    gb = md.GPS_BOARD
    low = md.SOCKET_HEIGHT[0] + hp
    gx0, gx1 = -gb["v_from_edge"][0], gb["w"][0] - gb["v_from_edge"][0]
    gy0, gy1 = -gb["row_in"][0], gb["h"][0] - gb["row_in"][0]
    ufl = to_board(gps, *gb["ufl"][0])
    gps_rect = rect(gps, gx0, gx1, gy0, gy1)
    edges = {"top": ufl[1], "left": ufl[0], "right": W - ufl[0], "bottom": H - ufl[1]}
    way = min(edges, key=edges.get)
    under = []
    for ref, fp in sorted(fps.items()):
        name = fp.GetFPID().GetLibItemName().wx_str()
        h = md.smt_height(name)
        if h is None:
            continue
        x, y = pos(fp)
        if gps_rect["x0"] < x < gps_rect["x1"] and gps_rect["y0"] < y < gps_rect["y1"]:
            under.append((h, ref))
    doc["gps_board"] = {
        "ref": gps.GetReference(),
        "outline": gps_rect,
        "z_bottom": low, "z_top": r(low + gb["thickness"][0]),
        "lowest_point": {"z": r(low - gb["module_below"][0]),
                         "what": "the MAX-M10S module, hanging under the board (module side down)",
                         "rect": rect(gps, 0.43, 10.13, 3.0, 13.1),
                         "src": gb["module_below"][1] + "; its position under the board is an estimate"},
        "highest_point": {"z": r(low + gb["thickness"][0] + gb["top_parts"][0]),
                          "src": gb["top_parts"][1]},
        "socket": {"rect": rect(gps, -1.27, 11.43, -1.27, 1.27), "z_bottom": 0,
                   "z_top": md.SOCKET_HEIGHT[0], "src": md.SOCKET_HEIGHT[1]},
        "src": "outline: %s x %s (%s); its position on the socket: %s; %s. Heights: %s + %s; board "
               "thickness %s" % (gb["w"][0], gb["h"][0], gb["w"][1], gb["row_in"][1], gb["v_from_edge"][1],
                                 md.SOCKET_HEIGHT[1], md.HEADER_PLASTIC[1], gb["thickness"][1]),
        "u_fl": {"x": r(ufl[0]), "y": r(ufl[1]), "faces": "up",
                 "z_seat": r(low + gb["thickness"][0]),
                 "z_top": r(low + gb["thickness"][0] + gb["ufl_height"][0]),
                 "z_top_with_plug": r(low + gb["thickness"][0] + gb["ufl_mated"][0]),
                 "pigtail_leaves": "over the %s edge, %.2f mm from the connector's centre; nothing "
                                   "on the board is in its way" % (way, edges[way]),
                 "src": "position: %s. Heights: %s; %s" % (gb["ufl"][1], gb["ufl_height"][1], gb["ufl_mated"][1])},
        "parts_under_it": {"tallest": {"ref": max(under)[1], "height": max(under)[0]} if under else None,
                           "clearance": r(low - gb["module_below"][0] - (max(under)[0] if under else 0)),
                           "refs": sorted(u[1] for u in under),
                           "src": "datasheet package heights (gen/mech_data.py SMT) against the lowest point above"},
    }

    # ---- terminal ----------------------------------------------------------
    t = md.TERMINAL
    pads = sorted(term.Pads(), key=lambda p: p.GetPosition().x)
    tbody = rect(term, t["body_x"][0][0], t["body_x"][0][1], t["body_y"][0][0], t["body_y"][0][1])
    doc["can_terminal"] = {
        "ref": term.GetReference(), "part": "Xinya XY308-2.54-3P",
        "outline": tbody, "z_bottom": 0, "z_top": t["height"][0],
        "src": "%s; %s; height: %s" % (t["body_x"][1], t["body_y"][1], t["height"][1]),
        "wire_entry_face": {"y": tbody["y1"], "inset_from_cable_edge": r(H - tbody["y1"])},
        "wire_entries": [{"net": p.GetNetname(), "x": r(ToMM(p.GetPosition().x)), "y": tbody["y1"],
                          "z": t["wire_z"][0]} for p in pads],
        "wire_entries_src": "x from the footprint's pins (2.54 mm pitch); z: " + t["wire_z"][1],
        "screws": [{"net": p.GetNetname(), "x": r(ToMM(p.GetPosition().x)),
                    "y": r(ToMM(p.GetPosition().y) + t["screw_y"][0]), "z": t["height"][0]} for p in pads],
        "screws_src": "x from the footprint's pins; y: " + t["screw_y"][1] + ". Driven from above: "
                      "the lid needs an opening over them, or the wires go in before the lid",
    }

    # ---- SMT ---------------------------------------------------------------
    smt = []
    for ref, fp in sorted(fps.items()):
        name = fp.GetFPID().GetLibItemName().wx_str()
        for key, ((length, width, height), source) in md.SMT.items():
            if name.startswith(key):
                lx, ly = (width, length) if key in md.SMT_LENGTH_ALONG_Y else (length, width)
                smt.append({"ref": ref, "value": fp.GetValue(), "package": key,
                            "outline": rect(fp, -lx / 2, lx / 2, -ly / 2, ly / 2),
                            "z_bottom": 0, "z_top": height, "src": source})
    doc["smt_parts"] = smt
    doc["tallest_smt_part"] = max(smt, key=lambda p: p["z_top"])

    # ---- pads, pins, back --------------------------------------------------
    tps, pins = [], []
    for ref, fp in sorted(fps.items()):
        for pad in fp.Pads():
            if pad.GetDrillSize().x <= 0 or ref.startswith("H"):
                continue
            x, y = ToMM(pad.GetPosition().x), ToMM(pad.GetPosition().y)
            if ref.startswith("TP"):
                tps.append({"ref": ref, "net": pad.GetNetname(), "x": r(x), "y": r(y),
                            "pad": r(ToMM(pad.GetSize().x)), "drill": r(ToMM(pad.GetDrillSize().x))})
            else:
                below = t["pin_below"][0] if fp is term else md.PIN_BELOW_BOARD[0]
                pins.append({"ref": ref, "pad": pad.GetNumber(), "net": pad.GetNetname(),
                             "x": r(x), "y": r(y), "below_board": below})
    doc["probe_pads"] = {"list": tps, "note": "bare drilled pads, nothing fitted; a wire soldered "
                                              "in one sticks out of the back",
                         "src": "footprint: TestPoint_THTPad_1.5x1.5mm_Drill0.7mm"}
    doc["below_the_board"] = {
        "deepest": {"z": r(-md.BOARD_THICKNESS[0] - max(p["below_board"] for p in pins)),
                    "below_underside": max(p["below_board"] for p in pins),
                    "what": "the terminal's pins; header and socket pins about %.1f mm" % md.PIN_BELOW_BOARD[0]},
        "pins": pins,
        "src": "%s. Terminal: %s. Nothing else is on the back but silkscreen"
               % (md.PIN_BELOW_BOARD[1], t["pin_below"][1]),
    }
    logo = next((fp for ref, fp in fps.items() if ref.startswith("LOGO")), None)
    if logo is not None:
        lx, ly = [], []
        for gi in logo.GraphicalItems():
            if gi.GetLayer() == pcbnew.B_SilkS:
                bb = gi.GetBoundingBox()
                lx += [ToMM(bb.GetLeft()), ToMM(bb.GetRight())]
                ly += [ToMM(bb.GetTop()), ToMM(bb.GetBottom())]
        doc["logo_on_back"] = {"rect": {"x0": r(min(lx)), "y0": r(min(ly)), "x1": r(max(lx)), "y1": r(max(ly))},
                               "note": "silkscreen on the underside, flat; a standoff or rib over it hides it",
                               "src": "footprint"}

    # ---- envelope and support ----------------------------------------------
    doc["envelope"] = {
        "above_board": {"z": doc["atoms3r"]["z_top"], "what": "the AtomS3R's top (its screen)"},
        "gps_with_antenna_plug": doc["gps_board"]["u_fl"]["z_top_with_plug"],
        "below_board": doc["below_the_board"]["deepest"]["z"],
        "src": "from the blocks above",
    }
    hl = [(h["x"], h["y"]) for h in holes]
    cx, cy = doc["atoms3r"]["screen_window"]["centre"]
    best = None
    for i in range(len(hl)):
        for j in range(i + 1, len(hl)):
            (x1, y1), (x2, y2) = hl[i], hl[j]
            dist = abs((x2 - x1) * (cy - y1) - (cx - x1) * (y2 - y1)) / math.hypot(x2 - x1, y2 - y1)
            if best is None or dist < best[0]:
                best = (dist, holes[i]["ref"], holes[j]["ref"])
    doc["support"] = {
        "note": "three holes cannot bracket the Atom on this outline: the Atom fills the "
                "bottom-left of the board. The screen / button centre is %.1f mm outside the line "
                "%s-%s. The back of the board under the Atom is free of parts (only the header "
                "pins listed in below_the_board, and the logo print), so a rib or pad from the "
                "case floor under the Atom's free corner will take the button press"
                % (best[0], best[1], best[2]),
        "button_centre": [cx, cy],
        "src": "footprint; the suggestion is a judgement, not a measurement",
    }

    with open(JSON, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
        fh.write("\n")
    print("  wrote %s" % os.path.relpath(JSON, PROJ))


# ----------------------------------------------------------------- driver ----

def stl_bounds(path):
    data = open(path, "rb").read()
    lo, hi = [1e9] * 3, [-1e9] * 3
    if data[:5] == b"solid" and b"facet normal" in data[:400]:
        # kicad-cli writes ASCII STL.
        n = 0
        for line in data.decode("ascii", "replace").splitlines():
            line = line.strip()
            if line.startswith("vertex"):
                v = [float(t) for t in line.split()[1:4]]
                for k in range(3):
                    lo[k] = min(lo[k], v[k])
                    hi[k] = max(hi[k], v[k])
            elif line.startswith("facet"):
                n += 1
        return n, lo, hi
    n = struct.unpack("<I", data[80:84])[0]
    for i in range(n):
        v = struct.unpack("<9f", data[84 + i * 50 + 12:84 + i * 50 + 48])
        for k in range(9):
            lo[k % 3] = min(lo[k % 3], v[k])
            hi[k % 3] = max(hi[k % 3], v[k])
    return n, lo, hi


def main():
    if len(sys.argv) == 2 and sys.argv[1] == "--kicad":
        under_kicad()
        return
    from build_board import kicad_python
    from export_plots import find_cli, run

    subprocess.run([kicad_python(), os.path.abspath(__file__), "--kicad"], check=True)
    cli = find_cli()
    run(cli, ["pcb", "export", "step", "--force", "--no-dnp", "-o", STEP, BOARD_MECH], "step")
    run(cli, ["pcb", "export", "stl", "--force", "--no-dnp", "-o", STL, BOARD_MECH], "stl")
    n, lo, hi = stl_bounds(STL)
    solids = open(STEP, encoding="utf-8", errors="replace").read().count("MANIFOLD_SOLID_BREP")
    print("  %s: %d solids" % (os.path.relpath(STEP, PROJ), solids))
    print("  %s: %d triangles, x %.2f..%.2f  y %.2f..%.2f  z %.2f..%.2f"
          % (os.path.relpath(STL, PROJ), n, lo[0], hi[0], lo[1], hi[1], lo[2], hi[2]))
    with open(JSON, encoding="utf-8") as fh:
        doc = json.load(fh)
    doc["files"] = {
        "step": {"file": os.path.basename(STEP), "solids": solids},
        "stl": {"file": os.path.basename(STL), "triangles": n,
                "bounds": {"x": [round(lo[0], 3), round(hi[0], 3)], "y": [round(lo[1], 3), round(hi[1], 3)],
                           "z": [round(lo[2], 3), round(hi[2], 3)]}},
        "note": "box models from gen/mech_data.py, not maker's CAD: KiCad has no 3D model for any "
                "part here. The AtomS3R is a plain 24 x 24 x 12.9 block (square corners, no "
                "openings cut); through-hole pins below the board are not modelled. Frame: see "
                "frame.step_and_stl_frame",
    }
    with open(JSON, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
        fh.write("\n")


if __name__ == "__main__":
    main()
